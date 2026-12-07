"""Etapa 1 - Coleta de rastros ADS-B.

Fontes suportadas:
  * OpenSky Network (primária): /states/all, /flights/* e /tracks
  * adsb.lol (fallback, sem conta): /v2/point/{lat}/{lon}/{raio_nm}

Uso (sempre a partir da raiz do projeto):
    python 03_scripts/01_coleta.py --modo teste
    python 03_scripts/01_coleta.py --modo sampling --duracao-h 72
    python 03_scripts/01_coleta.py --modo historico
    python 03_scripts/01_coleta.py --modo adsblol --intervalo 300

Credenciais do OpenSky (OAuth2 client credentials) via variáveis de ambiente:
    OPENSKY_CLIENT_ID=...  OPENSKY_CLIENT_SECRET=...
Sem elas, o script usa acesso anônimo (400 créditos/dia).
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import config as cfg

API = "https://opensky-network.org/api"
TOKEN_URL = "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
ADSBLOL_URL = "https://api.adsb.lol/v2/point/{lat}/{lon}/{raio}"


# ---------------------------------------------------------------------------
# Infraestrutura de requisições
# ---------------------------------------------------------------------------
def criar_sessao() -> requests.Session:
    """Sessão com retry automático para 429/5xx e User-Agent identificável."""
    sessao = requests.Session()
    retry = Retry(
        total=5,
        connect=5,
        read=3,
        backoff_factor=2,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "POST"]),
        respect_retry_after_header=True,
    )
    sessao.mount("https://", HTTPAdapter(max_retries=retry))
    sessao.headers.update({"User-Agent": "GeoBH-ADS-B/1.0 (projeto academico)"})
    return sessao


class TokenManager:
    """Gerencia o token OAuth2 do OpenSky, renovando antes de expirar.

    Implementação baseada no exemplo oficial da documentação:
    https://openskynetwork.github.io/opensky-api/rest.html
    """

    def __init__(self, sessao: requests.Session) -> None:
        self.sessao = sessao
        self.client_id = os.getenv("OPENSKY_CLIENT_ID", "").strip()
        self.client_secret = os.getenv("OPENSKY_CLIENT_SECRET", "").strip()
        self._token: str | None = None
        self._expira_em: datetime | None = None
        self.desativado = False

    @property
    def disponivel(self) -> bool:
        return bool(self.client_id and self.client_secret) and not self.desativado

    def headers(self) -> dict[str, str]:
        if not self.disponivel:
            return {}
        token = self._token_valido()
        return {"Authorization": f"Bearer {token}"} if token else {}

    def _token_valido(self) -> str:
        if self._token and self._expira_em and datetime.now() < self._expira_em:
            return self._token
        try:
            resposta = self.sessao.post(
                TOKEN_URL,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
                timeout=30,
            )
            resposta.raise_for_status()
            dados = resposta.json()
            self._token = dados["access_token"]
            self._expira_em = datetime.now() + timedelta(
                seconds=int(dados.get("expires_in", 1800)) - 60
            )
            print("  [auth] token OAuth2 obtido.")
            return self._token
        except Exception as exc:  # credenciais inválidas ou rede fora
            print(f"  [auth] falha ({exc}). Seguindo em modo anônimo.")
            self.desativado = True
            return ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def agora_arquivo() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def salvar(prefixo: str, payload: dict) -> Path:
    """Grava o JSON cru em 01_raw_data, sem nenhuma edição."""
    cfg.garantir_pastas()
    caminho = cfg.DIR_RAW / f"{prefixo}_{agora_arquivo()}.json"
    with caminho.open("w", encoding="utf-8") as arquivo:
        json.dump(payload, arquivo, ensure_ascii=False, separators=(",", ":"))
    return caminho


def epoch(data_iso: str) -> int:
    """Converte 'AAAA-MM-DD' para timestamp Unix em UTC."""
    return int(datetime.strptime(data_iso, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------
def consultar_states(sessao: requests.Session, tokens: TokenManager) -> dict | None:
    """Consulta /states/all dentro da bbox definida em config.py."""
    params = {
        "lamin": cfg.BBOX[0],
        "lomin": cfg.BBOX[1],
        "lamax": cfg.BBOX[2],
        "lomax": cfg.BBOX[3],
    }
    resposta = sessao.get(
        f"{API}/states/all", params=params, headers=tokens.headers(), timeout=45
    )
    if resposta.status_code == 429:
        espera = int(resposta.headers.get("X-Rate-Limit-Retry-After-Seconds", 60))
        print(f"  [opensky] cota esgotada, aguardando {espera}s...")
        time.sleep(min(espera, 300))
        return None
    if resposta.status_code in (401, 403):
        print("  [opensky] 401/403 - verificar credenciais OAuth2.")
        return None
    resposta.raise_for_status()
    return resposta.json()


def amostra_opensky(sessao: requests.Session, tokens: TokenManager) -> dict | None:
    obj = consultar_states(sessao, tokens)
    if obj is None:
        return None
    return {
        "collected_at": agora_iso(),
        "source": "opensky",
        "time": obj.get("time"),
        "states": obj.get("states") or [],
    }


def amostra_adsblol(sessao: requests.Session) -> dict | None:
    url = ADSBLOL_URL.format(
        lat=cfg.COLETA["adsblol_lat"],
        lon=cfg.COLETA["adsblol_lon"],
        raio=cfg.COLETA["adsblol_raio_nm"],
    )
    resposta = sessao.get(url, timeout=30)
    if resposta.status_code == 429:
        print("  [adsb.lol] limite de requisições atingido; aguardando 60s.")
        time.sleep(60)
        return None
    resposta.raise_for_status()
    dados = resposta.json()
    return {
        "collected_at": agora_iso(),
        "source": "adsblol",
        "now": dados.get("now"),
        "ac": dados.get("ac") or [],
    }


def loop_amostragem(func, prefixo: str, intervalo: int, duracao_h: float, max_chamadas: int | None) -> None:
    """Executa a amostragem em loop até atingir duração ou número de chamadas."""
    inicio = time.monotonic()
    limite = duracao_h * 3600
    chamadas = 0

    while time.monotonic() - inicio < limite:
        if max_chamadas is not None and chamadas >= max_chamadas:
            print(f"  limite de {max_chamadas} chamadas atingido.")
            break
        chamadas += 1
        try:
            payload = func()
        except Exception as exc:
            # Timeout/rede instável não pode encerrar a coleta contínua.
            print(f"[{chamadas:04d}] falha temporária ({type(exc).__name__}: {exc}); tentando na próxima")
            time.sleep(intervalo)
            continue
        if payload is not None:
            caminho = salvar(prefixo, payload)
            n = len(payload.get("states", payload.get("ac", [])))
            print(f"[{chamadas:04d}] {agora_iso()} - {n} aeronaves -> {caminho.name}")
        else:
            print(f"[{chamadas:04d}] sem resposta; tentando novamente.")
        time.sleep(intervalo)


# ---------------------------------------------------------------------------
# Modos
# ---------------------------------------------------------------------------
def modo_teste(sessao: requests.Session, tokens: TokenManager) -> None:
    """Uma chamada de cada fonte, apenas para conferir conectividade."""
    print("Testando OpenSky...")
    obj = amostra_opensky(sessao, tokens)
    print(f"  OpenSky: {len(obj['states']) if obj else 'falha'} estados")

    print("Testando adsb.lol...")
    obj2 = amostra_adsblol(sessao)
    print(f"  adsb.lol: {len(obj2['ac']) if obj2 else 'falha'} aeronaves")


def modo_historico(sessao: requests.Session, tokens: TokenManager) -> None:
    """Busca voos de partida/chegada em SBCF e as trajetórias de cada um.

    A API limita a janela de /flights/* a (no máximo) 2 dias; usamos janelas
    de 1 dia para evitar erros. /tracks só cobre os últimos 30 dias.
    """
    if not tokens.disponivel:
        raise SystemExit(
            "modo historico exige conta OpenSky: defina OPENSKY_CLIENT_ID e "
            "OPENSKY_CLIENT_SECRET (veja 03_scripts/README.md)."
        )

    inicio = epoch(cfg.COLETA["historico_inicio"])
    fim = epoch(cfg.COLETA["historico_fim"])
    if fim <= inicio:
        raise SystemExit("historico_fim deve ser posterior a historico_inicio.")

    todos_voos: list[dict] = []
    atual = inicio
    while atual < fim:
        proximo = min(atual + 86400, fim)
        for tipo in ("departure", "arrival"):
            resposta = sessao.get(
                f"{API}/flights/{tipo}",
                params={"airport": "SBCF", "begin": atual, "end": proximo},
                headers=tokens.headers(),
                timeout=60,
            )
            if resposta.status_code == 404:
                print(f"  {tipo} {datetime.fromtimestamp(atual, timezone.utc).date()}: sem voos")
                continue
            if resposta.status_code == 400:
                print(f"  {tipo}: janela rejeitada pela API (400); ajuste historico_* em config.py")
                continue
            if resposta.status_code == 429:
                print("  cota de /flights esgotada; encerrando histórico.")
                break
            resposta.raise_for_status()
            voos = resposta.json() or []
            for voo in voos:
                voo["tipo"] = tipo
            todos_voos.extend(voos)
            print(f"  {tipo} {datetime.fromtimestamp(atual, timezone.utc).date()}: {len(voos)} voos")
        atual = proximo

    # Remove duplicatas (um voo pode aparecer em janelas adjacentes).
    unicos: dict[tuple, dict] = {}
    for voo in todos_voos:
        chave = (voo.get("icao24"), voo.get("firstSeen"))
        if chave not in unicos:
            unicos[chave] = voo
    voos = list(unicos.values())
    print(f"Total de voos únicos: {len(voos)}")

    if voos:
        caminho = salvar(
            "opensky_flights",
            {"collected_at": agora_iso(), "source": "opensky_flights", "flights": voos},
        )
        print(f"Metadados salvos: {caminho.name}")

    max_tracks = int(cfg.COLETA["max_tracks"])
    for indice, voo in enumerate(voos[:max_tracks], start=1):
        icao = voo.get("icao24")
        if not icao:
            continue
        inicio_voo = voo.get("firstSeen") or 0
        fim_voo = voo.get("lastSeen") or inicio_voo
        meio = (inicio_voo + fim_voo) // 2 or inicio_voo
        resposta = sessao.get(
            f"{API}/tracks",
            params={"icao24": icao, "time": meio},
            headers=tokens.headers(),
            timeout=45,
        )
        if resposta.status_code != 200:
            continue
        dados = resposta.json()
        if not dados or not dados.get("path"):
            continue
        salvar(
            "opensky_track",
            {
                "collected_at": agora_iso(),
                "source": "opensky_track",
                "icao24": icao,
                "callsign": voo.get("callsign"),
                "path": dados["path"],
            },
        )
        if indice % 25 == 0:
            print(f"  tracks processados: {indice}/{min(len(voos), max_tracks)}")

    print("Histórico concluído.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modo", choices=["sampling", "historico", "adsblol", "teste"],
                        default=cfg.COLETA["modo"])
    parser.add_argument("--intervalo", type=int, default=cfg.COLETA["intervalo_s"],
                        help="segundos entre amostras")
    parser.add_argument("--duracao-h", type=float, default=cfg.COLETA["duracao_h"])
    parser.add_argument("--max-chamadas", type=int, default=cfg.COLETA["max_chamadas"])
    args = parser.parse_args()

    cfg.garantir_pastas()
    sessao = criar_sessao()
    tokens = TokenManager(sessao)

    print(f"Modo: {args.modo} | bbox: {cfg.BBOX}")
    if not tokens.disponivel:
        por_dia = 86400 / max(args.intervalo, 1)
        print(f"Acesso anônimo: ~{por_dia:.0f} chamadas/dia (cota = 400).")
        if por_dia > 400 and args.modo == "sampling":
            print("AVISO: Intervalo muito curto para cota anônima. Use --intervalo 240.")

    if args.modo == "teste":
        modo_teste(sessao, tokens)
    elif args.modo == "historico":
        modo_historico(sessao, tokens)
    elif args.modo == "adsblol":
        loop_amostragem(lambda: amostra_adsblol(sessao), "adsblol",
                        args.intervalo, args.duracao_h, args.max_chamadas)
    else:
        loop_amostragem(lambda: amostra_opensky(sessao, tokens), "opensky_states",
                        args.intervalo, args.duracao_h, args.max_chamadas)


if __name__ == "__main__":
    main()
