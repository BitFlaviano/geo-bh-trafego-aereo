"""Painel web local do projeto (somente leitura, sem dependências extras).

Uso, a partir da raiz do projeto:
    python 05_web/server.py

Páginas:
    http://localhost:8765/          painel de status, galeria e tabelas
    http://localhost:8765/realtime  mapa de BH com aeronaves em tempo real;
                                   clique num avião para ver origem/destino
                                   (cruzamento com a API ADSBdb); filtros,
                                   delimitações e consulta SQL sobre dados ao vivo

O mapa em tempo real reaproveita a amostra mais recente já coletada pelo
script 01_coleta.py (que roda a cada 4 min), sem gastar créditos extras do
OpenSky, e acrescenta o adsb.lol quando ele cobre a região.
O navegador atualiza os marcadores a cada 15 s sem recarregar a página.
"""
from __future__ import annotations

import html
import json
import mimetypes
import re
import socket
import sqlite3
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests
from shapely.geometry import Point, shape

# Console do Windows usa cp1252 por padrão; evita UnicodeEncodeError no log.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RAIZ = Path(__file__).resolve().parents[1]
PORTA = 8765
ATUALIZAR_A_CADA_S = 30

OPENSKY_API = "https://opensky-network.org/api"
ADSBLOL_URL = "https://api.adsb.lol/v2/point/{lat}/{lon}/{raio}"
ADSBDB_CALLSIGN = "https://api.adsbdb.com/v0/callsign/{callsign}"
ADSBDB_AIRCRAFT = "https://api.adsbdb.com/v0/aircraft/{icao24}"
INTERVALO_AMOSTRA_S = 10    # lê o JSON mais recente da coleta (sem chamada à API)
INTERVALO_ADSBLOL_S = 30
VALIDADE_ROTA_S = 12 * 3600  # cache da rota por callsign

BBOX = (-20.60, -44.70, -19.30, -43.10)  # lat_min, lon_min, lat_max, lon_max
AEROPORTOS = {
    "SBCF": ("Confins / Tancredo Neves", -19.635710, -43.966928),
    "SBBH": ("Pampulha / Carlos Drummond", -19.850740, -43.950316),
}

CAMINHO_AVIAO = (
    "M12 2 L13.8 9 L21 13 L21 15 L13.8 13 L13.5 18 L16 20 L16 21.5 "
    "L12 20.5 L8 21.5 L8 20 L10.5 18 L10.2 13 L3 15 L3 13 L10.2 9 Z"
)
_SVG_FAVICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    f'<path d="{CAMINHO_AVIAO}" fill="#0f2b46"/></svg>'
)
LINK_FAVICON = (
    '<link rel="icon" type="image/svg+xml" '
    'href="data:image/svg+xml,' + urllib.parse.quote(_SVG_FAVICON, safe="") + '">'
)

MIME_EXTRA = {
    ".md": "text/plain; charset=utf-8",
    ".py": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".gpkg": "application/octet-stream",
}

# ---------------------------------------------------------------------------
# Cache das APIs
# ---------------------------------------------------------------------------
_sessao = requests.Session()
_sessao.headers.update({"User-Agent": "GeoBH-Project/1.0 (projeto academico)"})
_cache: dict[str, dict] = {
    "opensky": {"tempo": 0.0, "dados": [], "erro": None},
    "adsblol": {"tempo": 0.0, "dados": [], "erro": None},
}
_trava = threading.Lock()
_rotas: dict[str, dict] = {}
_trava_rotas = threading.Lock()
_prefetch_ativo = False
_ultima_rota = 0.0
INTERVALO_ROTAS_S = 1.5  # espaçamento mínimo entre consultas ao ADSBdb


_limites: dict[str, dict] | None = None
_aeroportos: list[dict] | None = None
_cache_area: dict[str, dict] = {}

# Áreas maiores consultadas sob demanda quando MG ou Brasil são selecionados.
AREAS = {
    "mg": {
        "bbox": (-23.5, -52.5, -14.0, -39.0),
        "ttl_s": 15 * 60,
        "nome": "Minas Gerais",
    },
    "brasil": {
        "bbox": (-34.5, -74.5, 5.5, -34.0),
        "ttl_s": 30 * 60,
        "nome": "Brasil",
    },
}


def carregar_aeroportos() -> list[dict]:
    """Lê a base do OurAirports já processada e classifica por delimitação."""
    global _aeroportos
    if _aeroportos is not None:
        return _aeroportos
    _aeroportos = []
    caminho = RAIZ / "02_processed_data" / "aeroportos_brasil.csv"
    if not caminho.exists():
        return _aeroportos
    try:
        import csv

        with caminho.open("r", encoding="utf-8-sig", newline="") as arquivo:
            linhas = list(csv.DictReader(arquivo))
    except OSError as exc:
        print(f"Aviso: falha ao ler aeroportos: {exc}")
        return _aeroportos

    limites = carregar_limites()
    for linha in linhas:
        try:
            lat = float(linha["latitude_deg"])
            lon = float(linha["longitude_deg"])
        except (KeyError, TypeError, ValueError):
            continue
        ponto = Point(lon, lat)
        dentro = [
            ident for ident, limite in limites.items()
            if limite["geometria"].covers(ponto)
        ]
        relevante = (
            linha.get("type") in ("large_airport", "medium_airport")
            or linha.get("scheduled_service") == "yes"
        )
        _aeroportos.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "ident": linha.get("ident"),
                "iata": linha.get("iata_code"),
                "nome": linha.get("name"),
                "municipio": linha.get("municipality"),
                "tipo": linha.get("type"),
                "dentro": dentro,
                "relevante": bool(relevante),
            },
        })
    return _aeroportos


def carregar_limites() -> dict[str, dict]:
    """Carrega do cache os limites de BH, RMBH, MG e Brasil (GeoJSON simplificado)."""
    global _limites
    if _limites is not None:
        return _limites
    _limites = {}
    caminho = RAIZ / "02_processed_data" / "limites_regiao.json"
    if not caminho.exists():
        return _limites
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        for feicao in dados.get("features", []):
            ident = feicao["properties"]["id"]
            _limites[ident] = {
                "feature": feicao,
                "geometria": shape(feicao["geometry"]),
                "nome": feicao["properties"]["nome"],
            }
    except (json.JSONDecodeError, OSError, KeyError, ValueError) as exc:
        print(f"Aviso: falha ao ler limites: {exc}")
        _limites = {}
    return _limites


def agora_brasilia() -> str:
    return datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M:%S")


def ler_ultima_amostra() -> tuple[list[dict], str | None]:
    """Lê o JSON mais recente gravado pela coleta contínua, sem chamar a API."""
    arquivos = listar(RAIZ / "01_raw_data", "opensky_states_*.json")
    if not arquivos:
        return [], "nenhuma amostra coletada ainda"
    ultimo = max(arquivos, key=lambda p: p.stat().st_mtime)
    try:
        objeto = json.loads(ultimo.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return [], f"falha ao ler {ultimo.name}: {exc}"

    aeronaves = []
    for s in objeto.get("states") or []:
        if len(s) < 14 or s[8] or s[5] is None or s[6] is None:
            continue
        aeronaves.append({
            "icao24": s[0],
            "callsign": (s[1] or "").strip() or "SEM CALLSIGN",
            "lat": float(s[6]),
            "lon": float(s[5]),
            "altitude_m": s[7] if s[7] is not None else s[13],
            "velocity_ms": s[9],
            "true_track": s[10],
            "source": "OpenSky",
            "arquivo": ultimo.name,
        })
    return aeronaves, None


def buscar_adsblol() -> tuple[list[dict], str | None]:
    """Aeronaves ao redor de Confins segundo a rede comunitária adsb.lol."""
    lat, lon = AEROPORTOS["SBCF"][1], AEROPORTOS["SBCF"][2]
    url = ADSBLOL_URL.format(lat=lat, lon=lon, raio=150)
    resposta = _sessao.get(url, timeout=20)
    if resposta.status_code == 429:
        raise RuntimeError("limite do adsb.lol atingido")
    resposta.raise_for_status()
    corpo = resposta.json()
    agora_ms = corpo.get("now")
    aeronaves = []
    for a in corpo.get("ac") or []:
        if a.get("lat") is None or a.get("lon") is None:
            continue

        # O adsb.lol segue o formato readsb: altitude em PÉS e velocidade em nós.
        alt_pes = a.get("alt_baro")
        if not isinstance(alt_pes, (int, float)):
            alt_pes = a.get("alt_geom")
        alt_m = (float(alt_pes) * 0.3048
                 if isinstance(alt_pes, (int, float)) else None)

        callsign = (
            a.get("flight") or a.get("callsign") or a.get("call") or "SEM CALLSIGN"
        ).strip()
        icao = a.get("icao") or a.get("icao24") or a.get("hex") or a.get("addr")
        # Sem identificador, usamos o callsign; se nem assim houver, descartamos
        # para não agrupar vários aviões diferentes sob a mesma chave.
        chave = str(icao or callsign).strip()
        if not chave or chave == "SEM CALLSIGN":
            continue

        velocidade = a.get("gs")
        aeronaves.append({
            "icao24": chave,
            "callsign": callsign,
            "lat": float(a["lat"]),
            "lon": float(a["lon"]),
            "altitude_m": alt_m,
            "velocity_ms": (float(velocidade) * 0.514444
                            if isinstance(velocidade, (int, float)) else None),
            "true_track": a.get("track", a.get("trk")),
            "source": "adsb.lol",
            "timestamp": agora_ms,
        })
    return aeronaves, None


def estados_para_aeronaves(estados: list, rotulo: str) -> list[dict]:
    """Normaliza state vectors do OpenSky para o formato usado no mapa."""
    aeronaves = []
    for s in estados or []:
        if len(s) < 14 or s[8] or s[5] is None or s[6] is None:
            continue
        aeronaves.append({
            "icao24": s[0],
            "callsign": (s[1] or "").strip() or "SEM CALLSIGN",
            "lat": float(s[6]),
            "lon": float(s[5]),
            "altitude_m": s[7] if s[7] is not None else s[13],
            "velocity_ms": s[9],
            "true_track": s[10],
            "source": rotulo,
        })
    return aeronaves


def buscar_opensky_area(ident: str) -> tuple[list[dict], str | None]:
    """Ampla a consulta para MG/Brasil, com cache longo para economizar créditos."""
    area = AREAS[ident]
    cached = _cache_area.get(ident)
    agora = time.time()
    if cached and agora - cached["tempo"] < area["ttl_s"]:
        return cached["dados"], cached.get("erro")
    lamin, lomin, lamax, lomax = area["bbox"]
    try:
        resposta = _sessao.get(
            f"{OPENSKY_API}/states/all",
            params={"lamin": lamin, "lomin": lomin, "lamax": lamax, "lomax": lomax},
            timeout=45,
        )
        if resposta.status_code == 429:
            raise RuntimeError("cota diária do OpenSky esgotada")
        resposta.raise_for_status()
        dados = estados_para_aeronaves(resposta.json().get("states") or [], "OpenSky-área")
        _cache_area[ident] = {"tempo": agora, "dados": dados, "erro": None}
        return dados, None
    except Exception as exc:
        if cached:
            return cached["dados"], str(exc)
        _cache_area[ident] = {"tempo": agora, "dados": [], "erro": str(exc)}
        return [], str(exc)


def consultar_rota(callsign: str, icao24: str = "") -> dict:
    """Cruza o callsign com o ADSBdb para obter origem/destino e dados da aeronave.

    A rota devolvida é a rota prevista para o callsign, não uma posição real
    de partida/chegada — isso é explicitado no painel.
    """
    callsign = (callsign or "").strip().upper()
    icao24 = (icao24 or "").strip().lower()
    chave = callsign or icao24
    if not chave or chave == "SEM CALLSIGN":
        return {"disponivel": False, "motivo": "Aeronave sem callsign"}

    cached = _rotas.get(chave)
    if cached and time.time() - cached["tempo"] < VALIDADE_ROTA_S:
        return cached["dados"]

    resultado: dict = {
        "disponivel": False,
        "callsign": callsign,
        "fonte": "ADSBdb",
        "motivo": "Rota não encontrada para este callsign",
    }
    try:
        resposta = _sessao.get(
            ADSBDB_CALLSIGN.format(callsign=urllib.parse.quote(callsign)), timeout=15
        )
        if resposta.status_code == 200:
            rota = (resposta.json().get("response") or {}).get("flightroute") or {}
            if rota:
                def ponto(bloco: dict) -> dict:
                    return {
                        "icao": bloco.get("icao_code"),
                        "iata": bloco.get("iata_code"),
                        "cidade": bloco.get("municipality"),
                        "nome": bloco.get("name"),
                        "pais": bloco.get("country_name"),
                        "pais_iso": bloco.get("country_iso_name"),
                    }

                companhia = rota.get("airline") or {}
                origem = ponto(rota.get("origin") or {})
                destino = ponto(rota.get("destination") or {})
                resultado = {
                    "disponivel": True,
                    "callsign": callsign,
                    "iata": rota.get("callsign_iata"),
                    "companhia": companhia.get("name"),
                    "origem": origem,
                    "destino": destino,
                    "internacional": bool(
                        origem.get("pais_iso") and destino.get("pais_iso")
                        and origem["pais_iso"] != destino["pais_iso"]
                    ),
                    "fonte": "ADSBdb",
                }
    except Exception as exc:
        resultado["motivo"] = f"Falha ao consultar rota: {exc}"

    if icao24:
        try:
            resposta = _sessao.get(
                ADSBDB_AIRCRAFT.format(icao24=urllib.parse.quote(icao24)), timeout=15
            )
            if resposta.status_code == 200:
                dados = (resposta.json().get("response") or {}).get("aircraft") or {}
                resultado["aeronave"] = {
                    "tipo": dados.get("type") or dados.get("icao_type"),
                    "matricula": dados.get("registration"),
                    "operador": dados.get("registered_owner"),
                }
        except Exception:
            pass

    _rotas[chave] = {"tempo": time.time(), "dados": resultado}
    return resultado


def agendar_prefetch_rotas(lista: list[dict]) -> None:
    """Pré-carrega rotas em segundo plano, com ritmo lento e cache de 12 h."""
    global _prefetch_ativo
    pendentes = []
    for aeronave in lista:
        callsign = (aeronave.get("callsign") or "").strip().upper()
        if not callsign or callsign == "SEM CALLSIGN":
            continue
        cached = _rotas.get(callsign)
        if cached and time.time() - cached["tempo"] < VALIDADE_ROTA_S:
            continue
        pendentes.append(callsign)

    if not pendentes:
        return
    with _trava_rotas:
        if _prefetch_ativo:
            return
        _prefetch_ativo = True
    threading.Thread(target=_prefetch, args=(pendentes[:40],), daemon=True).start()


def _prefetch(callsigns: list[str]) -> None:
    global _ultima_rota, _prefetch_ativo
    try:
        for callsign in callsigns:
            espera = INTERVALO_ROTAS_S - (time.time() - _ultima_rota)
            if espera > 0:
                time.sleep(espera)
            # Sem icao24: buscamos só a rota; detalhes da aeronave vêm no clique.
            consultar_rota(callsign, "")
            _ultima_rota = time.time()
    finally:
        with _trava_rotas:
            _prefetch_ativo = False


def buscar_com_cache(chave: str, intervalo: int, funcao) -> None:
    with _trava:
        atual = time.time()
        ultimo = _cache[chave]["tempo"]
        if 0 < atual - ultimo < intervalo:
            return
    try:
        dados, erro = funcao()
        with _trava:
            _cache[chave] = {"tempo": time.time(), "dados": dados, "erro": erro}
    except Exception as exc:
        with _trava:
            _cache[chave]["erro"] = str(exc)
            _cache[chave]["tempo"] = time.time()


def aircraft_status(limite: str = "todas") -> dict:
    """Reúne as aeronaves da última amostra e do adsb.lol para o mapa."""
    buscar_com_cache("opensky", INTERVALO_AMOSTRA_S, ler_ultima_amostra)
    buscar_com_cache("adsblol", INTERVALO_ADSBLOL_S, buscar_adsblol)

    with _trava:
        opensky = list(_cache["opensky"]["dados"])
        adsblol = list(_cache["adsblol"]["dados"])
        erro_open = _cache["opensky"]["erro"]
        erro_adsb = _cache["adsblol"]["erro"]
        tempo_open = _cache["opensky"]["tempo"]
        tempo_adsb = _cache["adsblol"]["tempo"]

    # OpenSky tem prioridade em caso de duplicidade.
    unicos: dict[str, dict] = {}
    for aeronave in adsblol + opensky:
        chave = aeronave.get("icao24") or aeronave.get("callsign")
        if chave:
            unicos[chave] = aeronave
    lista = sorted(unicos.values(), key=lambda a: (a.get("callsign") or ""))

    # Para MG/Brasil, amplia a área consultada no OpenSky (cache de 15/30 min).
    erro_area = None
    if limite in AREAS:
        avioes_area, erro_area = buscar_opensky_area(limite)
        por_id = {a.get("icao24") or a.get("callsign"): a for a in lista}
        for aviao in avioes_area:
            por_id[aviao.get("icao24") or aviao.get("callsign")] = aviao
        lista = sorted(por_id.values(), key=lambda a: (a.get("callsign") or ""))

    # Cruza cada avião com a rota já em cache e dispara o pré-carregamento.
    agendar_prefetch_rotas(lista)
    for aeronave in lista:
        chave = (aeronave.get("callsign") or "").strip().upper() or aeronave.get("icao24")
        cached = _rotas.get(chave)
        if cached and cached["dados"].get("disponivel"):
            rota = cached["dados"]
            aeronave["origem"] = rota.get("origem")
            aeronave["destino"] = rota.get("destino")
            aeronave["companhia"] = rota.get("companhia")
            aeronave["aeronave"] = rota.get("aeronave")
            aeronave["internacional"] = rota.get("internacional")
            aeronave["rota_status"] = "ok"
        else:
            aeronave["internacional"] = None
            aeronave["rota_status"] = (
                "pendente" if chave and chave != "SEM CALLSIGN" else "indisponivel"
            )

    # Classifica cada avião dentro das delimitações (BH, RMBH, MG, Brasil).
    limites = carregar_limites()
    contagens = {ident: 0 for ident in limites}
    for aeronave in lista:
        ponto = Point(aeronave["lon"], aeronave["lat"])
        aeronave["dentro"] = [
            ident for ident, limite in limites.items()
            if limite["geometria"].covers(ponto)
        ]
        for ident in aeronave["dentro"]:
            contagens[ident] += 1
    delimitacoes = [
        {"id": ident, "nome": limite["nome"], "contagem": contagens[ident]}
        for ident, limite in limites.items()
    ]

    def info(chave: str, tempo: float, erro: str | None) -> dict:
        return {
            "ultima_atualizacao": (
                datetime.fromtimestamp(tempo, timezone(timedelta(hours=-3))).strftime("%H:%M:%S")
                if tempo else "ainda não consultada"
            ),
            "aeronaves": len(_cache[chave]["dados"]),
            "erro": erro,
        }

    salvar_geojson_vivo(limite, lista)

    return {
        "agora": agora_brasilia(),
        "aircraft": lista,
        "delimitacoes": delimitacoes,
        "area": {"id": limite, "erro": erro_area},
        "fontes": {
            "opensky": info("opensky", tempo_open, erro_open),
            "adsblol": info("adsblol", tempo_adsb, erro_adsb),
        },
        "intervalo_opensky_s": INTERVALO_AMOSTRA_S,
    }


def geojson_de_aeronaves(aeronaves: list[dict]) -> dict:
    """Converte a lista normalizada em FeatureCollection WGS84 para o QGIS."""
    feicoes = []
    for a in aeronaves:
        origem = a.get("origem") or {}
        destino = a.get("destino") or {}
        alt = a.get("altitude_m")
        velocidade = a.get("velocity_ms")
        feicoes.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [a.get("lon"), a.get("lat")],
            },
            "properties": {
                "icao24": a.get("icao24"),
                "callsign": a.get("callsign"),
                "altitude_m": alt,
                "altitude_ft": alt * 3.28084 if alt is not None else None,
                "velocidade_kmh": velocidade * 3.6 if velocidade is not None else None,
                "rumo": a.get("true_track"),
                "fonte": a.get("source"),
                "companhia": a.get("companhia"),
                "origem": origem.get("cidade"),
                "destino": destino.get("cidade"),
                "internacional": a.get("internacional"),
                "dentro": ",".join(a.get("dentro") or []),
            },
        })
    return {"type": "FeatureCollection", "features": feicoes}


def salvar_geojson_vivo(limite: str, aeronaves: list[dict]) -> None:
    """Grava um GeoJSON local que o QGIS pode recarregar sem usar URL."""
    pasta = RAIZ / "04_outputs" / "qgis"
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"voos_ao_vivo_{limite}.geojson"
    try:
        caminho.write_text(
            json.dumps(geojson_de_aeronaves(aeronaves), ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"Aviso: falha ao salvar {caminho.name}: {exc}")


def escritor_vivo() -> None:
    """Mantém os cinco GeoJSONs locais atualizados a cada 15 s."""
    while True:
        try:
            for limite in ("todas", "bh", "rmbh", "mg", "brasil"):
                aircraft_status(limite)
        except Exception as exc:
            print(f"Aviso no escritor vivo: {exc}")
        time.sleep(15)


# ---------------------------------------------------------------------------
# Consultas SQL sobre os dados ao vivo
# ---------------------------------------------------------------------------
def autorizar_sql(acao, arg1, arg2, banco, origem) -> int:
    """Permite apenas leitura (SELECT), bloqueando escrita e comandos de sistema."""
    permitidas = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        getattr(sqlite3, "SQLITE_RECURSIVE", -1),
    }
    return sqlite3.SQLITE_OK if acao in permitidas else sqlite3.SQLITE_DENY


def preparar_sql(texto: str) -> str:
    """Aceita SQL padrão ou a forma curta: SELECT * FROM altitude > 1500."""
    consulta = (texto or "").strip().rstrip(";").strip()
    if not consulta:
        raise ValueError("Consulta vazia.")
    if ";" in consulta:
        raise ValueError("Envie apenas uma consulta por vez.")
    if not re.match(r"(?i)^\s*(select|with)\b", consulta):
        raise ValueError("Apenas consultas SELECT são permitidas.")
    if re.search(
        r"(?i)\b(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|vacuum)\b",
        consulta,
    ):
        raise ValueError("Comando de escrita não permitido.")

    partes = re.match(r"(?i)^\s*select\s+(.+?)\s+from\s+(.+)$", consulta, re.S)
    if not partes:
        raise ValueError("Use: SELECT ... FROM voos WHERE ...")
    campos, resto = partes.group(1).strip(), partes.group(2).strip()

    if re.match(r"(?i)^(voos|aircraft)\b", resto):
        resto = re.sub(r"(?i)^(voos|aircraft)\b", "voos", resto, count=1)
        if not re.search(r"(?i)\bwhere\b", resto):
            consulta = f"SELECT {campos} FROM {resto} WHERE 1=1"
        else:
            consulta = f"SELECT {campos} FROM {resto}"
    else:
        # Sintaxe reduzida: o que vem depois de FROM é a condição WHERE.
        consulta = f"SELECT {campos} FROM voos WHERE {resto}"

    if not re.search(r"(?i)\blimit\b", consulta):
        consulta += " LIMIT 500"
    return consulta


def executar_consulta_sql(texto: str, limite: str = "todas") -> dict:
    """Busca dados frescos no adsb.lol e executa o SELECT numa tabela em memória."""
    if time.time() - _cache["adsblol"]["tempo"] >= 10:
        buscar_com_cache("adsblol", 0, buscar_adsblol)

    aeronaves = aircraft_status(limite)["aircraft"]
    banco = sqlite3.connect(":memory:")
    banco.execute("""
        CREATE TABLE voos (
            id TEXT COLLATE NOCASE,
            icao24 TEXT COLLATE NOCASE,
            callsign TEXT COLLATE NOCASE,
            altitude REAL,       # altitude barométrica (m, referida ao nível do mar)
            agl_m REAL,          # altura sobre o terreno; nula nos dados ao vivo
            velocidade REAL,
            rumo REAL,
            lat REAL,
            lon REAL,
            fonte TEXT COLLATE NOCASE,
            companhia TEXT,
            origem TEXT,
            destino TEXT,
            pais_origem TEXT COLLATE NOCASE,
            pais_destino TEXT COLLATE NOCASE,
            internacional INTEGER,
            dentro TEXT
        )
    """)
    for a in aeronaves:
        origem = a.get("origem") or {}
        destino = a.get("destino") or {}
        internacional = a.get("internacional")
        banco.execute(
            "INSERT INTO voos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                a.get("callsign"), a.get("icao24"), a.get("callsign"),
                a.get("altitude_m"), a.get("agl_m"), a.get("velocity_ms"), a.get("true_track"),
                a.get("lat"), a.get("lon"), a.get("source"), a.get("companhia"),
                origem.get("cidade"), destino.get("cidade"),
                origem.get("pais_iso"), destino.get("pais_iso"),
                1 if internacional is True else (0 if internacional is False else None),
                ",".join(a.get("dentro") or []),
            ),
        )
    banco.commit()
    banco.set_authorizer(autorizar_sql)

    consulta = preparar_sql(texto)
    cursor = banco.execute(consulta)
    colunas = [d[0] for d in cursor.description]
    linhas = [dict(zip(colunas, linha)) for linha in cursor.fetchall()]
    banco.close()

    return {
        "consulta": consulta,
        "colunas": colunas,
        "linhas": linhas,
        "total": len(linhas),
        "aeronaves_consultadas": len(aeronaves),
        "agora": agora_brasilia(),
        "area": limite,
        "fonte": "adsb.lol + OpenSky (dados ao vivo)",
    }


# ---------------------------------------------------------------------------
# Estado do painel estático
# ---------------------------------------------------------------------------
def listar(pasta: Path, padrao: str) -> list[Path]:
    return sorted(pasta.glob(padrao)) if pasta.exists() else []


def status() -> dict:
    amostras = listar(RAIZ / "01_raw_data", "*.json")
    ultima = max((a.stat().st_mtime for a in amostras), default=None)
    processados = listar(RAIZ / "02_processed_data", "*.gpkg")
    saidas = [
        a for a in listar(RAIZ / "04_outputs", "*")
        if a.is_file() and a.name.lower() != "readme.md"
    ]
    return {
        "agora": agora_brasilia(),
        "amostras": len(amostras),
        "ultima_amostra": (
            datetime.fromtimestamp(ultima).strftime("%d/%m/%Y %H:%M:%S")
            if ultima else "nenhuma ainda"
        ),
        "camadas_processadas": len(processados),
        "produtos": len(saidas),
        "arquivos_raw": [a.name for a in amostras[-8:]],
        "imagens": [a.name for a in saidas if a.suffix.lower() in (".png", ".jpg", ".jpeg")],
        "tabelas": [a.name for a in saidas if a.suffix.lower() == ".csv"],
    }


def cartao(titulo: str, valor, cor: str) -> str:
    return f"""
    <div class="card" style="border-top-color:{cor}">
      <div class="card-titulo">{html.escape(titulo)}</div>
      <div class="card-valor">{html.escape(str(valor))}</div>
    </div>"""


def galeria(imagens: list[str]) -> str:
    if not imagens:
        return """
        <div class="vazio">
          <strong>Aguardando os primeiros produtos.</strong><br>
          Assim que os scripts 02, 03 e 04 rodarem, os mapas aparecem aqui.
        </div>"""
    itens = []
    for nome in imagens:
        seguro = html.escape(nome)
        url = "/outputs/" + urllib.parse.quote(nome)
        itens.append(f"""
        <figure class="figura">
          <a href="{url}" target="_blank"><img src="{url}" alt="{seguro}"></a>
          <figcaption>{seguro}</figcaption>
        </figure>""")
    return '<div class="grade">' + "".join(itens) + "</div>"


def tabelas(nomes: list[str]) -> str:
    if not nomes:
        return '<p class="vazio">Nenhuma tabela final ainda.</p>'
    blocos = []
    for nome in nomes:
        caminho = RAIZ / "04_outputs" / nome
        try:
            linhas = caminho.read_text(encoding="utf-8-sig").splitlines()[:9]
        except (UnicodeDecodeError, OSError):
            continue
        if not linhas:
            continue
        separador = ";" if linhas[0].count(";") >= linhas[0].count(",") else ","
        cabecalho = "".join(f"<th>{html.escape(c)}</th>" for c in linhas[0].split(separador))
        corpo = ""
        for linha in linhas[1:]:
            corpo += "<tr>" + "".join(
                f"<td>{html.escape(c)}</td>" for c in linha.split(separador)
            ) + "</tr>"
        blocos.append(f"""
        <div class="tabela-bloco">
          <h3>{html.escape(nome)}</h3>
          <div class="rolagem"><table><thead>{cabecalho}</thead><tbody>{corpo}</tbody></table></div>
        </div>""")
    return "".join(blocos) if blocos else '<p class="vazio">Nenhuma tabela legível ainda.</p>'


def pagina() -> str:
    s = status()
    cards = (
        cartao("Amostras coletadas", s["amostras"], "#2b8cbe")
        + cartao("Última amostra", s["ultima_amostra"], "#41b6c4")
        + cartao("Camadas processadas", s["camadas_processadas"], "#7bccc4")
        + cartao("Produtos finais", s["produtos"], "#c44e52")
    )
    raw = "".join(f"<li>{html.escape(a)}</li>" for a in s["arquivos_raw"]) or "<li>nenhum</li>"

    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="{ATUALIZAR_A_CADA_S}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Painel do projeto - RMBH</title>
{LINK_FAVICON}
<style>
  :root {{ --fundo:#f5f6f7; --cartao:#fff; --texto:#1f2933; --muted:#64748b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
          background:var(--fundo); color:var(--texto); }}
  header {{ background:#0f2b46; color:white; padding:24px 32px; }}
  header h1 {{ margin:0 0 6px; font-size:24px; }}
  header p {{ margin:0; opacity:.8; font-size:14px; }}
  header a {{ color:#8ecae6; }}
  main {{ max-width:1400px; margin:0 auto; padding:24px 32px 60px; }}
  h2 {{ font-size:18px; margin:32px 0 14px; border-left:4px solid #2b8cbe; padding-left:10px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:14px; }}
  .card {{ background:var(--cartao); border-radius:8px; padding:16px 18px;
           border-top:4px solid #2b8cbe; box-shadow:0 1px 4px #0001; }}
  .card-titulo {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.05em; }}
  .card-valor {{ font-size:20px; font-weight:600; margin-top:8px; word-break:break-word; }}
  .grade {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(420px,1fr)); gap:18px; }}
  .figura {{ margin:0; background:var(--cartao); border-radius:8px; padding:12px;
             box-shadow:0 1px 4px #0001; }}
  .figura img {{ width:100%; display:block; border-radius:4px; }}
  .figura figcaption {{ margin-top:8px; font-size:13px; color:var(--muted); }}
  .vazio {{ padding:24px; background:#fff8e1; border:1px dashed #d9a441; border-radius:8px; }}
  .tabela-bloco {{ background:var(--cartao); border-radius:8px; padding:14px 18px; margin-bottom:16px;
                   box-shadow:0 1px 4px #0001; }}
  .tabela-bloco h3 {{ margin:0 0 10px; font-size:14px; }}
  .rolagem {{ overflow-x:auto; }}
  table {{ border-collapse:collapse; width:100%; font-size:12px; }}
  th,td {{ border-bottom:1px solid #e2e8f0; padding:6px 8px; text-align:left; white-space:nowrap; }}
  th {{ background:#eef4f8; }}
  ul {{ columns:2; font-size:13px; color:var(--muted); }}
  .links a {{ display:inline-block; margin:0 12px 8px 0; color:#0f6fb0; }}
  .destaque {{ display:inline-block; margin-top:12px; padding:10px 16px; background:#2b8cbe;
               color:white; border-radius:6px; text-decoration:none; font-weight:600; }}
  footer {{ color:var(--muted); font-size:12px; padding:0 32px 30px; }}
  code {{ background:#e8edf2; padding:2px 5px; border-radius:3px; }}
</style>
</head>
<body>
<header>
  <h1>Painel do projeto - análise geoespacial da RMBH</h1>
  <p>Tráfego aéreo de baixa altitude e exposição da população | Atualizado em {s['agora']} | recarrega a cada {ATUALIZAR_A_CADA_S}s
     &nbsp; <a class="destaque" href="/realtime"><svg width="15" height="15" viewBox="0 0 24 24" style="vertical-align:middle;margin-right:5px"><path d="M12 2 L13.8 9 L21 13 L21 15 L13.8 13 L13.5 18 L16 20 L16 21.5 L12 20.5 L8 21.5 L8 20 L10.5 18 L10.2 13 L3 15 L3 13 L10.2 9 Z" fill="#ffffff"/></svg>Ver aviões em tempo real →</a></p>
</header>
<main>
  <h2>Status da coleta e dos produtos</h2>
  <div class="cards">{cards}</div>

  <h2>Últimas amostras recebidas</h2>
  <ul>{raw}</ul>

  <h2>Mapas e gráficos</h2>
  {galeria(s['imagens'])}

  <h2>Tabelas</h2>
  {tabelas(s['tabelas'])}

  <h2>Arquivos do projeto</h2>
  <div class="links">
    <a href="/file/PLANO_DO_PROJETO.md" target="_blank">PLANO_DO_PROJETO.md</a>
    <a href="/file/COMO_EXECUTAR.md" target="_blank">COMO_EXECUTAR.md</a>
    <a href="/file/requirements.txt" target="_blank">requirements.txt</a>
    <a href="/file/03_scripts/config.py" target="_blank">config.py</a>
    <a href="/file/03_scripts/01_coleta.py" target="_blank">01_coleta.py</a>
    <a href="/file/03_scripts/02_limpeza.py" target="_blank">02_limpeza.py</a>
    <a href="/file/03_scripts/03_analise.py" target="_blank">03_analise.py</a>
    <a href="/file/03_scripts/04_mapas.py" target="_blank">04_mapas.py</a>
    <a href="/file/05_web/server.py" target="_blank">server.py</a>
  </div>
</main>
<footer>
  Painel somente leitura. Servidor local em <code>http://localhost:{PORTA}</code>.
</footer>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Mapa em tempo real
# ---------------------------------------------------------------------------
def pagina_realtime() -> str:
    return """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Aviões em tempo real - RMBH</title>
__FAVICON__
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,"Segoe UI",sans-serif; color:#1f2933; }
  #app { display:flex; height:100vh; height:100dvh; position:relative; }
  #painel { width:340px; min-width:340px; padding:20px; background:#0f2b46; color:#e8f1f8;
            overflow-y:auto; }
  #painel-toggle { display:none; }
  #painel-fechar { display:none; }
  #painel h1 { font-size:20px; margin:0 0 6px; }
  #painel .sub { font-size:12px; opacity:.75; margin-bottom:18px; }
  .caixa { background:#ffffff12; border-radius:8px; padding:12px 14px; margin-bottom:12px; }
  .rotulo { font-size:11px; text-transform:uppercase; letter-spacing:.06em; opacity:.7; }
  .numero { font-size:26px; font-weight:700; margin-top:4px; }
  .linha { display:flex; justify-content:space-between; font-size:12px; margin:4px 0; }
  .ponto { display:inline-block; width:11px; height:11px; border-radius:50%; margin-right:6px; }
  .aviao { width:28px; height:28px; display:flex; align-items:center; justify-content:center; }
  .aviao svg { transform-origin:50% 50%; filter:drop-shadow(0 1px 2px #0008); }
  .detalhes { font-size:13px; line-height:1.6; margin-top:8px; }
  .detalhes .rota-linha { font-size:15px; font-weight:700; color:#fff; }
  .detalhes .seta { color:#8ecae6; }
  .detalhes .aviso { opacity:.7; font-size:11px; }
  .rota { margin-top:6px; padding-top:6px; border-top:1px solid #e2e8f0; }
  .controle { margin:10px 0; }
  .controle input[type=range] { width:100%; accent-color:#2b8cbe; }
  .aviso-filtro { font-size:11px; opacity:.7; margin-top:6px; line-height:1.4; }
  .botoes-limites { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }
  .botoes-limites button { background:#ffffff18; color:#e8f1f8; border:1px solid #ffffff40;
                           padding:6px 10px; font-size:12px; }
  .botoes-limites button.ativo { background:#2b8cbe; border-color:#2b8cbe; color:#fff; }
  #sql-query { width:100%; background:#0a1f33; color:#e8f1f8; border:1px solid #ffffff40;
               border-radius:5px; padding:8px; font-family:Consolas,monospace; font-size:12px; }
  .botoes-sql { display:flex; flex-wrap:wrap; gap:5px; margin-top:7px; }
  .botoes-sql button { background:#ffffff18; color:#e8f1f8; border:1px solid #ffffff40;
                       padding:5px 8px; font-size:11px; }
  .botoes-sql button.primario { background:#2b8cbe; border-color:#2b8cbe; color:#fff; }
  #sql-resultado { background:#fff; color:#1f2933; border-radius:5px; padding:6px;
                   margin-top:8px; max-height:230px; overflow:auto; font-size:11px; }
  .grafico { background:#fff; border-radius:6px; padding:6px; margin-top:6px;
             height:150px; position:relative; }
  .grafico canvas { max-height:100% !important; }
  .titulo-grafico { font-size:11px; opacity:.75; margin-top:9px; }
  label { font-size:13px; display:block; margin:16px 0 8px; }
  button { background:#2b8cbe; color:#fff; border:0; border-radius:6px; padding:9px 14px;
           font-size:13px; cursor:pointer; }
  #painel a { color:#8ecae6; font-size:13px; }
  .fonte { font-size:11px; opacity:.75; margin-top:14px; line-height:1.5; }
  #mapa { flex:1; height:100%; }
  .leaflet-popup-content { font-size:13px; line-height:1.5; }
  @media (max-width:800px) {
    #app { flex-direction:column; }
    #mapa { order:1; width:100%; height:auto; flex:1 1 auto; min-height:100%; }
    #painel {
      order:2; position:absolute; left:0; right:0; bottom:0; z-index:1000;
      width:100%; min-width:0; height:auto; max-height:62vh; padding:16px;
      border-radius:14px 14px 0 0; box-shadow:0 -4px 18px #0007;
      transform:translateY(105%); transition:transform .25s ease;
    }
    #painel.aberto { transform:translateY(0); }
    #painel-toggle {
      display:block; position:absolute; left:12px; top:12px; z-index:1000;
      background:#0f2b46; color:#fff; border:1px solid #8ecae6;
      box-shadow:0 2px 8px #0006;
    }
    #painel-fechar {
      display:block; width:100%; margin-bottom:10px; background:#2b8cbe;
    }
    .leaflet-control-zoom { top:12px; right:12px; }
  }
</style>
</head>
<body>
<div id="app">
  <button id="painel-toggle" title="Abrir controles">⚙ Controles</button>
  <aside id="painel">
    <button id="painel-fechar">✕ Fechar controles</button>
    <h1><svg width="22" height="22" viewBox="0 0 24 24" style="vertical-align:middle;margin-right:6px"><path d="M12 2 L13.8 9 L21 13 L21 15 L13.8 13 L13.5 18 L16 20 L16 21.5 L12 20.5 L8 21.5 L8 20 L10.5 18 L10.2 13 L3 15 L3 13 L10.2 9 Z" fill="#8ecae6"/></svg>Aviões em tempo real · RMBH</h1>
    <div class="sub">Região Metropolitana de Belo Horizonte</div>

    <div class="caixa">
      <div class="rotulo">Aeronaves visíveis (após filtros)</div>
      <div class="numero" id="total">0</div>
      <div class="linha"><span>No ar (sem filtro)</span><b id="noAr">0</b></div>
      <div class="linha"><span>Baixa altitude (&lt;1500 m)</span><b id="baixa">0</b></div>
      <div class="linha"><span>Atualizado às</span><b id="hora">--</b></div>
    </div>

    <div class="caixa">
      <div class="rotulo">Voo selecionado (clique num avião)</div>
      <div class="detalhes" id="detalhes">Clique em um avião no mapa para ver de onde vem e para onde vai.</div>
    </div>

    <div class="caixa">
      <div class="rotulo">Fontes</div>
      <div class="linha"><span>OpenSky</span><b id="n-open">0</b></div>
      <div class="linha"><span>Última consulta</span><b id="t-open">--</b></div>
      <div class="linha"><span>adsb.lol</span><b id="n-adsb">0</b></div>
      <div class="linha"><span>Última consulta</span><b id="t-adsb">--</b></div>
      <div class="fonte" id="erros"></div>
    </div>

    <div class="caixa">
      <div class="rotulo">Legenda (cor = altitude)</div>
      <div class="linha"><span><svg width="18" height="18" viewBox="0 0 24 24" style="vertical-align:middle"><path d="M12 2 L13.8 9 L21 13 L21 15 L13.8 13 L13.5 18 L16 20 L16 21.5 L12 20.5 L8 21.5 L8 20 L10.5 18 L10.2 13 L3 15 L3 13 L10.2 9 Z" fill="#d73027"/></svg> 0–1500 m</span><span>mais próximo do solo</span></div>
      <div class="linha"><span><svg width="18" height="18" viewBox="0 0 24 24" style="vertical-align:middle"><path d="M12 2 L13.8 9 L21 13 L21 15 L13.8 13 L13.5 18 L16 20 L16 21.5 L12 20.5 L8 21.5 L8 20 L10.5 18 L10.2 13 L3 15 L3 13 L10.2 9 Z" fill="#fdae61"/></svg> 1500–5000 m</span><span></span></div>
      <div class="linha"><span><svg width="18" height="18" viewBox="0 0 24 24" style="vertical-align:middle"><path d="M12 2 L13.8 9 L21 13 L21 15 L13.8 13 L13.5 18 L16 20 L16 21.5 L12 20.5 L8 21.5 L8 20 L10.5 18 L10.2 13 L3 15 L3 13 L10.2 9 Z" fill="#2b8cbe"/></svg> &gt;5000 m</span><span>cruzeiro</span></div>
    </div>

    <div class="caixa">
      <div class="rotulo">Filtros</div>
      <div class="controle">
        <div class="linha"><span>Altitude mínima</span><b id="min-val">0 m</b></div>
        <input type="range" id="alt-min" min="0" max="13000" step="100" value="0">
      </div>
      <div class="controle">
        <div class="linha"><span>Altitude máxima</span><b id="max-val">13.000 m</b></div>
        <input type="range" id="alt-max" min="0" max="13000" step="100" value="13000">
      </div>
      <label><input type="checkbox" id="filtro"> Até 1500 m (atalho)</label>
      <label><input type="checkbox" id="intl"> Somente voos internacionais</label>
      <div class="aviso-filtro">Rotas são carregadas em segundo plano; o filtro internacional pode levar alguns segundos para mostrar todos os aviões.</div>
    </div>

    <div class="caixa">
      <div class="rotulo">Delimitações (clique para expandir)</div>
      <div id="botoes-limites" class="botoes-limites">
        <button data-limite="todas" class="ativo">Todas</button>
      </div>
      <div class="aviso-filtro" id="contagem-limites">Contagens por delimitação atualizadas a cada 15 s.</div>
      <div class="aviso-filtro" id="aeroportos-info">Aeroportos: 0 (selecione uma delimitação)</div>
    </div>

    <div class="caixa">
      <div class="rotulo">Gráficos sobre o mapa</div>
      <div class="botoes-sql">
        <button id="calor-toggle">🔥 Calor</button>
        <button id="graficos-toggle">Mostrar/ocultar</button>
      </div>
      <div id="area-graficos">
        <div class="titulo-grafico">Aeronaves por faixa de altitude</div>
        <div class="grafico"><canvas id="graf-altitude"></canvas></div>
        <div class="titulo-grafico">Internacional × doméstico × sem rota</div>
        <div class="grafico"><canvas id="graf-tipo"></canvas></div>
        <div class="titulo-grafico">Aviões visíveis (últimas leituras)</div>
        <div class="grafico"><canvas id="graf-historico"></canvas></div>
      </div>
    </div>

    <div class="caixa">
      <div class="rotulo">Consulta SQL (dados ao vivo)</div>
      <input id="sql-query" type="text" spellcheck="false" value="SELECT * FROM voos WHERE altitude > 1500">
      <div class="botoes-sql">
        <button data-exemplo="SELECT * FROM voos WHERE id = 'TAM8071'">ID TAM8071</button>
        <button data-exemplo="SELECT * FROM voos WHERE altitude > 1500">Altitude &gt; 1500</button>
        <button data-exemplo="SELECT * FROM voos WHERE internacional = 1">Internacionais</button>
        <button data-exemplo="SELECT * FROM voos WHERE dentro LIKE '%mg%'">Em MG</button>
      </div>
      <div class="botoes-sql">
        <button id="sql-run" class="primario">Executar</button>
        <button id="sql-limpar">Limpar</button>
      </div>
      <div class="aviso-filtro" id="sql-info">Tabela: voos. Colunas: id, icao24, callsign, altitude, velocidade, rumo, lat, lon, fonte, companhia, origem, destino, pais_origem, pais_destino, internacional, dentro.</div>
      <div id="sql-resultado"></div>
    </div>

    <button id="centro">Centralizar em Confins</button>
    <p><a href="/">← Voltar ao painel</a></p>
    <p class="fonte">Dados: OpenSky Network e adsb.lol (ADS-B). Limites: © OpenStreetMap contributors (ODbL). Fundo: Esri.
       Atualização automática a cada 15 s no navegador. Os dados do OpenSky vêm
       da amostra mais recente da coleta contínua (a cada 4 min), sem gastar
       créditos extras.</p>
  </aside>
  <div id="mapa"></div>
</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.heat@0.2.0/dist/leaflet-heat.js"></script>
<script src="https://unpkg.com/chart.js@4.4.1/dist/chart.umd.js"></script>
<script>
const mapa = L.map('mapa', {zoomControl:false}).fitBounds([[-20.6,-44.7],[-19.3,-43.1]]);
L.control.zoom({position:'topright'}).addTo(mapa);

// ---- mapa de calor (densidade dos aviões) -------------------------------
let camadaCalor = null;
let calorAtivo = false;
if (typeof L.heatLayer === 'function') {
  camadaCalor = L.heatLayer([], {
    radius:28, blur:22, maxZoom:11,
    gradient:{0.2:'#2b8cbe', 0.45:'#fdae61', 0.75:'#d73027', 1.0:'#67000d'}
  });
} else {
  const bt = document.getElementById('calor-toggle');
  bt.disabled = true;
  bt.textContent = 'Calor indisponível';
}
document.getElementById('calor-toggle').addEventListener('click', () => {
  if (!camadaCalor) return;
  calorAtivo = !calorAtivo;
  if (calorAtivo) camadaCalor.addTo(mapa); else mapa.removeLayer(camadaCalor);
  document.getElementById('calor-toggle').textContent =
    calorAtivo ? '🔥 Calor: ON' : '🔥 Calor';
});

// ---- gráficos -----------------------------------------------------------
let grafAlt = null, grafTipo = null, grafHist = null;
const historico = [];
try {
  if (typeof Chart !== 'undefined') {
    Chart.defaults.color = '#1f2933';
    Chart.defaults.font.size = 10;
    const base = {responsive:true, maintainAspectRatio:false};
    grafAlt = new Chart(document.getElementById('graf-altitude'), {
      type:'bar',
      data:{labels:['0-1,5 km','1,5-5 km','5-10 km','>10 km'],
            datasets:[{data:[0,0,0,0],
                       backgroundColor:['#d73027','#fdae61','#41b6c4','#2b8cbe'],
                       borderRadius:4}]},
      options:{...base, plugins:{legend:{display:false}},
               scales:{y:{beginAtZero:true, ticks:{precision:0}}}}
    });
    grafTipo = new Chart(document.getElementById('graf-tipo'), {
      type:'doughnut',
      data:{labels:['Internacional','Doméstico','Sem rota'],
            datasets:[{data:[0,0,0],
                       backgroundColor:['#2b8cbe','#41b6c4','#cbd5e1']}]},
      options:{...base, plugins:{legend:{display:true, position:'bottom',
                                         labels:{boxWidth:10, font:{size:9}}}}}
    });
    grafHist = new Chart(document.getElementById('graf-historico'), {
      type:'line',
      data:{labels:[], datasets:[{data:[], borderColor:'#2b8cbe',
                                  backgroundColor:'#2b8cbe33', fill:true,
                                  tension:0.3, pointRadius:0}]},
      options:{...base, plugins:{legend:{display:false}},
               scales:{y:{beginAtZero:true, ticks:{precision:0}}}}
    });
  }
} catch (e) { /* CDN indisponível: o mapa continua funcionando */ }

document.getElementById('graficos-toggle').addEventListener('click', () => {
  const area = document.getElementById('area-graficos');
  area.style.display = area.style.display === 'none' ? 'block' : 'none';
});
if (window.innerWidth <= 800) {
  document.getElementById('area-graficos').style.display = 'none';
}
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
  {attribution:'Tiles © Esri', maxZoom:18}).addTo(mapa);

const aeroportos = [
  {nome:'SBCF - Confins', lat:-19.635710, lon:-43.966928},
  {nome:'SBBH - Pampulha', lat:-19.850740, lon:-43.950316}
];
aeroportos.forEach(a => L.marker([a.lat,a.lon]).addTo(mapa)
  .bindPopup('<b>'+a.nome+'</b>').bindTooltip(a.nome));

const marcadores = {};
const trilhas = {};
const filtro = document.getElementById('filtro');
const altMin = document.getElementById('alt-min');
const altMax = document.getElementById('alt-max');
const soIntl = document.getElementById('intl');

let limiteAtual = 'todas';
let camadaLimite = null;
let contornoBH = null;
const geoLimites = {};
const camadaAeroportos = L.layerGroup().addTo(mapa);
let baseAeroportos = [];

function desenharLimite(id) {
  if (camadaLimite) { mapa.removeLayer(camadaLimite); camadaLimite = null; }
  if (id === 'todas' || !geoLimites[id]) return;
  camadaLimite = L.geoJSON(geoLimites[id], {
    style: {color:'#7b1fa2', weight:4, opacity:0.9, fillColor:'#7b1fa2',
            fillOpacity:0.03, dashArray:'6 4'}
  }).addTo(mapa);
  mapa.fitBounds(camadaLimite.getBounds(), {padding:[20,20]});
}

function marcarBotao(id) {
  document.querySelectorAll('#botoes-limites button').forEach(b =>
    b.classList.toggle('ativo', b.dataset.limite === id));
}

function desenharContornoBH() {
  if (!geoLimites['bh'] || contornoBH) return;
  contornoBH = L.geoJSON(geoLimites['bh'], {
    style: {color:'#7b1fa2', weight:2, opacity:0.75, fill:false, dashArray:'4 4'}
  }).addTo(mapa);
}

function montarBotoes(features) {
  const area = document.getElementById('botoes-limites');
  features.forEach(f => {
    geoLimites[f.properties.id] = f;
    const botao = document.createElement('button');
    botao.dataset.limite = f.properties.id;
    botao.textContent = f.properties.nome;
    botao.addEventListener('click', () => {
      limiteAtual = f.properties.id;
      marcarBotao(limiteAtual);
      desenharLimite(limiteAtual);
      atualizarAeroportos();
      atualizar();
    });
    area.appendChild(botao);
  });
  area.querySelector('button[data-limite="todas"]').addEventListener('click', () => {
    limiteAtual = 'todas';
    marcarBotao('todas');
    desenharLimite('todas');
    mapa.fitBounds([[-20.6,-44.7],[-19.3,-43.1]]);
    atualizarAeroportos();
    atualizar();
  });
  desenharContornoBH();  // referência permanente em volta de Belo Horizonte
}
fetch('/api/boundaries').then(r => r.json())
  .then(d => montarBotoes(d.features || []))
  .catch(() => {});

function atualizarAeroportos() {
  camadaAeroportos.clearLayers();
  const alvo = limiteAtual;
  if (alvo === 'todas') {
    document.getElementById('aeroportos-info').textContent =
      'Aeroportos: 0 (selecione uma delimitação)';
    return;
  }
  let total = 0;
  baseAeroportos.forEach(f => {
    const p = f.properties || {};
    if (!(p.dentro || []).includes(alvo)) return;
    // No Brasil, mostra aeroportos relevantes para não desenhar 5.700 pontos.
    if (alvo === 'brasil' && !p.relevante) return;
    const lon = f.geometry.coordinates[0], lat = f.geometry.coordinates[1];
    L.circleMarker([lat, lon], {
      radius:3, color:'#4a148c', weight:1, fillColor:'#9c6fc4', fillOpacity:0.85
    })
      .bindTooltip(p.nome || p.ident, {direction:'top', offset:[0,-4]})
      .bindPopup('<b>'+esc(p.nome || p.ident)+'</b><br>'+
                 'Código: '+esc(p.iata || p.ident)+'<br>'+
                 'Município: '+esc(p.municipio || '-')+'<br>'+
                 'Tipo: '+esc(p.tipo || '-'))
      .addTo(camadaAeroportos);
    total++;
  });
  document.getElementById('aeroportos-info').textContent = 'Aeroportos: '+total;
}
fetch('/api/airports').then(r => r.json())
  .then(d => { baseAeroportos = d.features || []; atualizarAeroportos(); })
  .catch(() => {});

let sqlIds = null;

function mostrarResultadoSql(d) {
  const area = document.getElementById('sql-resultado');
  const info = document.getElementById('sql-info');
  if (d.erro) {
    area.innerHTML = '<div style="color:#b91c1c">'+esc(d.erro)+'</div>';
    info.textContent = 'Erro na consulta.';
    return;
  }
  info.textContent = d.total+' resultado(s) de '+d.aeronaves_consultadas+' aeronaves'
    + (d.area && d.area !== 'todas' ? ' (área: '+d.area+')' : '')
    + ' · '+d.agora+' · '+d.consulta;
  if (!d.linhas.length) {
    area.innerHTML = '<div style="color:#64748b">Nenhum avião satisfaz a consulta.</div>';
    return;
  }
  const colunas = d.colunas;
  let tabela = '<table><thead><tr>'+colunas.map(c => '<th>'+esc(c)+'</th>').join('')+'</tr></thead><tbody>';
  d.linhas.slice(0, 50).forEach(linha => {
    tabela += '<tr>'+colunas.map(c => '<td>'+esc(linha[c])+'</td>').join('')+'</tr>';
  });
  area.innerHTML = tabela + '</tbody></table>';
}

async function executarSql() {
  const consulta = document.getElementById('sql-query').value;
  try {
    const resposta = await fetch('/api/sql?q='+encodeURIComponent(consulta)
                                 + '&limite='+encodeURIComponent(limiteAtual));
    const dados = await resposta.json();
    sqlIds = dados.erro ? null : new Set(
      dados.linhas.flatMap(l => [l.icao24, l.id, l.callsign]).filter(Boolean)
    );
    mostrarResultadoSql(dados);
    atualizar();
  } catch (e) {
    document.getElementById('sql-resultado').innerHTML = '<div style="color:#b91c1c">Falha: '+esc(e)+'</div>';
  }
}

document.getElementById('sql-run').addEventListener('click', executarSql);
document.querySelectorAll('[data-exemplo]').forEach(botao =>
  botao.addEventListener('click', () => {
    document.getElementById('sql-query').value = botao.dataset.exemplo;
    executarSql();
  })
);
document.getElementById('sql-limpar').addEventListener('click', () => {
  sqlIds = null;
  document.getElementById('sql-resultado').innerHTML = '';
  document.getElementById('sql-info').textContent =
    'Tabela: voos. Colunas: id, icao24, callsign, altitude, velocidade, rumo, lat, lon, fonte, companhia, origem, destino, pais_origem, pais_destino, internacional, dentro.';
  atualizar();
});

function esc(v) { return String(v==null?'-':v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function cor(alt) { return alt==null ? '#6b7280' : alt<=1500 ? '#d73027' : alt<=5000 ? '#fdae61' : '#2b8cbe'; }
function numero(v, casas=0) { return v==null ? '-' : Number(v).toLocaleString('pt-BR',{maximumFractionDigits:casas}); }

const PLANO_SVG = 'M12 2 L13.8 9 L21 13 L21 15 L13.8 13 L13.5 18 L16 20 L16 21.5 L12 20.5 L8 21.5 L8 20 L10.5 18 L10.2 13 L3 15 L3 13 L10.2 9 Z';
function iconeAviao(a) {
  const rumo = (a.true_track==null || !isFinite(a.true_track)) ? 0 : Number(a.true_track);
  const html = '<div class="aviao"><svg width="26" height="26" viewBox="0 0 24 24" style="transform:rotate('+rumo+'deg)">' +
    '<path d="'+PLANO_SVG+'" fill="'+cor(a.altitude_m)+'" stroke="#ffffff" stroke-width="0.7" stroke-linejoin="round"/></svg></div>';
  return L.divIcon({html:html, className:'', iconSize:[28,28], iconAnchor:[14,14]});
}

function formatarRota(d) {
  if (!d.disponivel) return '<span class="aviso">'+esc(d.motivo||'Rota indisponível')+'</span>';
  const o=d.origem||{}, t=d.destino||{};
  const codigo = x => esc(x.iata || x.icao || '?');
  const cidade = x => esc(x.cidade || x.nome || '?');
  let s = '<div class="rota-linha">'+cidade(o)+' ('+codigo(o)+') <span class="seta">→</span> '+cidade(t)+' ('+codigo(t)+')</div>';
  s += '<div>'+esc(d.companhia||'Companhia não informada')+(d.iata?' · '+esc(d.iata):'')+'</div>';
  if (d.aeronave) s += '<div class="aviso">'+esc(d.aeronave.tipo||'')+(d.aeronave.matricula?' · '+esc(d.aeronave.matricula):'')+'</div>';
  s += '<div class="aviso">Rota prevista pelo callsign (ADSBdb), não o ponto real de partida/chegada.</div>';
  return s;
}

async function carregarRota(cs, icao, alvo) {
  if (!cs || cs === 'SEM CALLSIGN') {
    alvo.innerHTML = '<span class="aviso">Sem callsign: rota indisponível.</span>';
    return;
  }
  alvo.innerHTML = '<span class="aviso">Consultando rota...</span>';
  try {
    const r = await fetch('/api/route?callsign='+encodeURIComponent(cs)+'&icao24='+encodeURIComponent(icao||''));
    const d = await r.json();
    const html = formatarRota(d);
    alvo.innerHTML = html;
    document.getElementById('detalhes').innerHTML =
      '<div style="font-weight:700;color:#8ecae6">'+esc(cs)+'</div>' + html;
  } catch (e) {
    alvo.innerHTML = '<span class="aviso">Falha ao consultar a rota.</span>';
  }
}

mapa.on('popupopen', function(e) {
  const el = e.popup.getElement();
  const alvo = el && el.querySelector('.rota');
  if (alvo) carregarRota(alvo.dataset.callsign, alvo.dataset.icao, alvo);
});

async function atualizar() {
  try {
    const resp = await fetch('/api/aircraft?limite='+encodeURIComponent(limiteAtual),
                             {cache:'no-store'});
    const dados = await resp.json();
    const vistos = new Set();
    const visiveisLista = [];
    let visiveis = 0, baixasVisiveis = 0;

    (dados.aircraft || []).forEach(a => {
      const altitude = a.altitude_m;
      const minimo = Number(altMin.value), maximo = Number(altMax.value);
      if (altitude == null || altitude < minimo || altitude > maximo) return;
      if (filtro.checked && altitude > 1500) return;
      if (soIntl.checked && a.internacional !== true) return;
      if (limiteAtual !== 'todas' && !(a.dentro || []).includes(limiteAtual)) return;
      if (sqlIds && !(sqlIds.has(a.icao24) || sqlIds.has(a.callsign))) return;
      visiveis++;
      visiveisLista.push(a);
      if (altitude <= 1500) baixasVisiveis++;
      const chave = a.icao24 || a.callsign;
      vistos.add(chave);
      const icone = iconeAviao(a);
      if (!marcadores[chave]) {
        marcadores[chave] = L.marker([a.lat,a.lon], {icon:icone, keyboard:false}).addTo(mapa);
        trilhas[chave] = [];
      } else {
        marcadores[chave].setLatLng([a.lat,a.lon]);
        marcadores[chave].setIcon(icone);
      }
      trilhas[chave].push([a.lat,a.lon]);
      if (trilhas[chave].length > 14) trilhas[chave].shift();
      if (trilhas[chave].length > 1) {
        if (!trilhas[chave].linha) {
          trilhas[chave].linha = L.polyline(trilhas[chave], {color:cor(altitude), weight:2, opacity:0.45}).addTo(mapa);
        } else {
          trilhas[chave].linha.setLatLngs(trilhas[chave]);
          trilhas[chave].linha.setStyle({color:cor(altitude)});
        }
      }
      marcadores[chave].bindPopup(
        '<b>'+esc(a.callsign)+'</b><br>'+
        'ICAO24: '+esc(a.icao24)+'<br>'+
        'Altitude: '+numero(altitude)+' m ('+numero(altitude!=null?altitude*3.28084:null)+' ft)<br>'+
        'Velocidade: '+numero(a.velocity_ms!=null?a.velocity_ms*3.6:null)+' km/h<br>'+
        'Rumo: '+numero(a.true_track)+'°<br>'+
        'Fonte: '+esc(a.source)+
        '<div class="rota" data-callsign="'+esc(a.callsign)+'" data-icao="'+esc(a.icao24)+'">Consultando rota...</div>'
      );
    });

    Object.keys(marcadores).forEach(chave => {
      if (!vistos.has(chave)) {
        mapa.removeLayer(marcadores[chave]);
        if (trilhas[chave] && trilhas[chave].linha) mapa.removeLayer(trilhas[chave].linha);
        delete marcadores[chave];
        delete trilhas[chave];
      }
    });

    document.getElementById('total').textContent = visiveis;
    document.getElementById('noAr').textContent = (dados.aircraft||[]).length;
    document.getElementById('baixa').textContent = baixasVisiveis;
    document.getElementById('hora').textContent = dados.agora;

    // Atualiza calor e gráficos com o mesmo conjunto filtrado do mapa.
    if (camadaCalor) {
      camadaCalor.setLatLngs(visiveisLista.map(a => [
        a.lat, a.lon,
        a.altitude_m == null ? 0.3 :
        a.altitude_m <= 1500 ? 1.0 : a.altitude_m <= 5000 ? 0.7 : 0.45
      ]));
    }
    if (grafAlt) {
      const faixas = [0, 0, 0, 0];
      visiveisLista.forEach(a => {
        const al = a.altitude_m;
        if (al == null) return;
        if (al <= 1500) faixas[0]++;
        else if (al <= 5000) faixas[1]++;
        else if (al <= 10000) faixas[2]++;
        else faixas[3]++;
      });
      grafAlt.data.datasets[0].data = faixas;
      grafAlt.update('none');
    }
    if (grafTipo) {
      const intl = visiveisLista.filter(a => a.internacional === true).length;
      const dom = visiveisLista.filter(a => a.internacional === false).length;
      grafTipo.data.datasets[0].data = [intl, dom, visiveisLista.length - intl - dom];
      grafTipo.update('none');
    }
    if (grafHist) {
      historico.push({
        t: new Date().toLocaleTimeString('pt-BR', {hour:'2-digit', minute:'2-digit'}),
        n: visiveisLista.length
      });
      if (historico.length > 30) historico.shift();
      grafHist.data.labels = historico.map(h => h.t);
      grafHist.data.datasets[0].data = historico.map(h => h.n);
      grafHist.update('none');
    }
    const contagens = (dados.delimitacoes || []).map(d => d.nome + ': ' + d.contagem).join(' | ');
    document.getElementById('contagem-limites').textContent =
      (contagens || 'Limites ainda não carregados.')
      + (dados.area && dados.area.erro ? ' | Aviso: '+dados.area.erro : '');
    document.getElementById('n-open').textContent = dados.fontes.opensky.aeronaves;
    document.getElementById('t-open').textContent = dados.fontes.opensky.ultima_atualizacao;
    document.getElementById('n-adsb').textContent = dados.fontes.adsblol.aeronaves;
    document.getElementById('t-adsb').textContent = dados.fontes.adsblol.ultima_atualizacao;
    const erros = [dados.fontes.opensky.erro, dados.fontes.adsblol.erro].filter(Boolean);
    document.getElementById('erros').textContent = erros.length ? 'Avisos: '+erros.join(' | ') : '';
  } catch (e) {
    document.getElementById('erros').textContent = 'Falha ao consultar o servidor: '+e;
  }
}

function aoMudarFiltro() {
  document.getElementById('min-val').textContent = numero(Number(altMin.value))+' m';
  document.getElementById('max-val').textContent = numero(Number(altMax.value))+' m';
  atualizar();
}
altMin.addEventListener('input', aoMudarFiltro);
altMax.addEventListener('input', () => {
  if (Number(altMax.value) > 1500) filtro.checked = false;
  aoMudarFiltro();
});
filtro.addEventListener('change', () => {
  if (filtro.checked) altMax.value = 1500;
  aoMudarFiltro();
});
soIntl.addEventListener('change', aoMudarFiltro);
function alternarPainel(abrir) {
  document.getElementById('painel').classList.toggle('aberto', abrir);
  setTimeout(() => mapa.invalidateSize(), 280);
}
document.getElementById('painel-toggle').addEventListener('click', () => alternarPainel(true));
document.getElementById('painel-fechar').addEventListener('click', () => alternarPainel(false));
window.addEventListener('resize', () => mapa.invalidateSize());

document.getElementById('centro').onclick = () => mapa.flyTo([-19.635710,-43.966928], 10);
setInterval(atualizar, 15000);
atualizar();
</script>
</body>
</html>""".replace("__FAVICON__", LINK_FAVICON)


# ---------------------------------------------------------------------------
# Servidor HTTP
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, formato: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {formato % args}")

    def _enviar(self, conteudo: bytes, tipo: str, codigo: int = 200) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(conteudo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(conteudo)

    def _arquivo(self, caminho: Path) -> None:
        if not caminho.is_file():
            self._enviar(b"Arquivo nao encontrado", "text/plain; charset=utf-8", 404)
            return
        try:
            conteudo = caminho.read_bytes()
        except OSError:
            self._enviar(b"Erro ao ler arquivo", "text/plain; charset=utf-8", 500)
            return
        tipo = MIME_EXTRA.get(caminho.suffix.lower())
        if tipo is None:
            tipo = mimetypes.guess_type(caminho.name)[0] or "application/octet-stream"
        self._enviar(conteudo, tipo)

    def do_GET(self) -> None:
        caminho_url = urllib.parse.urlparse(self.path).path

        if caminho_url == "/":
            self._enviar(pagina().encode("utf-8"), "text/html; charset=utf-8")
            return
        if caminho_url == "/realtime":
            self._enviar(pagina_realtime().encode("utf-8"), "text/html; charset=utf-8")
            return
        if caminho_url == "/api/status":
            self._enviar(
                json.dumps(status(), ensure_ascii=False, indent=2).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if caminho_url == "/api/aircraft":
            parametros = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            limite = (parametros.get("limite") or ["todas"])[0]
            self._enviar(
                json.dumps(aircraft_status(limite), ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if caminho_url == "/api/geojson" or caminho_url.startswith("/geojson/"):
            if caminho_url.startswith("/geojson/"):
                limite = caminho_url[len("/geojson/"):].removesuffix(".geojson")
                if limite not in ("todas", "bh", "rmbh", "mg", "brasil"):
                    self._enviar(b"Area desconhecida", "text/plain; charset=utf-8", 404)
                    return
            else:
                parametros = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                limite = (parametros.get("limite") or ["todas"])[0]
            colecao = geojson_de_aeronaves(aircraft_status(limite)["aircraft"])
            self._enviar(
                json.dumps(colecao, ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if caminho_url == "/api/airports":
            self._enviar(
                json.dumps(
                    {"type": "FeatureCollection", "features": carregar_aeroportos()},
                    ensure_ascii=False,
                ).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if caminho_url == "/api/sql":
            parametros = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            consulta = (parametros.get("q") or [""])[0]
            limite_sql = (parametros.get("limite") or ["todas"])[0]
            try:
                resposta_sql = executar_consulta_sql(consulta, limite_sql)
            except Exception as exc:
                resposta_sql = {"erro": f"{type(exc).__name__}: {exc}"}
            self._enviar(
                json.dumps(resposta_sql, ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if caminho_url == "/api/boundaries":
            limites = carregar_limites()
            self._enviar(
                json.dumps(
                    {
                        "type": "FeatureCollection",
                        "features": [limite["feature"] for limite in limites.values()],
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if caminho_url == "/api/route":
            parametros = urllib.parse.parse_qs(
                urllib.parse.urlparse(self.path).query
            )
            callsign = (parametros.get("callsign") or [""])[0]
            icao24 = (parametros.get("icao24") or [""])[0]
            self._enviar(
                json.dumps(consultar_rota(callsign, icao24), ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return

        prefixos = {"/outputs/": RAIZ / "04_outputs", "/file/": RAIZ}
        for prefixo, base in prefixos.items():
            if caminho_url.startswith(prefixo):
                relativo = urllib.parse.unquote(caminho_url[len(prefixo):])
                destino = (base / relativo).resolve()
                if RAIZ.resolve() not in destino.parents and destino != RAIZ.resolve():
                    self._enviar(b"Acesso negado", "text/plain; charset=utf-8", 403)
                    return
                self._arquivo(destino)
                return

        self._enviar(b"Pagina nao encontrada", "text/plain; charset=utf-8", 404)


def ips_da_rede() -> list[str]:
    """IPs IPv4 locais para as pessoas na mesma rede acessarem o painel."""
    encontrados = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")):
                encontrados.add(ip)
    except OSError:
        pass
    return sorted(encontrados)


def main() -> None:
    # Grava GeoJSONs locais para o QGIS mesmo sem ninguém no navegador.
    threading.Thread(target=escritor_vivo, daemon=True).start()
    servidor = ThreadingHTTPServer(("0.0.0.0", PORTA), Handler)
    print(f"Painel: http://localhost:{PORTA}")
    print(f"Mapa em tempo real: http://localhost:{PORTA}/realtime")
    for ip in ips_da_rede():
        print(f"Acesso na rede: http://{ip}:{PORTA}/realtime")
    print("Pressione Ctrl+C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
