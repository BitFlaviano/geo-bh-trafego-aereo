"""Etapa 2 - Limpeza, padronização e reprojeção dos rastros.

Lê todos os JSON de 01_raw_data (OpenSky states, OpenSky tracks, adsb.lol),
normaliza para um esquema único, aplica os filtros de config.py e grava em
02_processed_data:

  voos_limpos.gpkg          - todas as observações válidas, em EPSG:31983
  voos_baixa_altitude.gpkg  - apenas o recorte de baixa altitude
  trajetorias_linhas.gpkg   - linhas reconstruídas por aeronave/voo
  voos_metadados.csv        - metadados de voos (/flights/*), quando houver

Uso: python 03_scripts/02_limpeza.py
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString

import config as cfg

COLUNAS = [
    "icao24", "callsign", "timestamp_utc", "lon", "lat",
    "altitude_m", "velocity_ms", "true_track", "on_ground", "source", "origem_arquivo",
]


# ---------------------------------------------------------------------------
# Conversões
# ---------------------------------------------------------------------------
def numero(valor) -> float | None:
    """Converte para float, devolvendo None quando não for possível."""
    try:
        resultado = float(valor)
        return resultado if np.isfinite(resultado) else None
    except (TypeError, ValueError):
        return None


def booleano(valor) -> bool:
    """Interpreta o flag on_ground vindos de formatos diferentes."""
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return bool(valor)
    return str(valor).strip().lower() in ("true", "1", "sim", "t", "yes")


def carregar(caminho: Path):
    try:
        with caminho.open("r", encoding="utf-8") as arquivo:
            return json.load(arquivo)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"  ignorando {caminho.name}: JSON inválido ({exc})")
        return None


# ---------------------------------------------------------------------------
# Extração por formato
# ---------------------------------------------------------------------------
def extrair_estados(obj: dict, origem: str) -> list[dict]:
    """Converte o array de state vectors do OpenSky (índices 0..16)."""
    linhas = []
    tempo_amostra = obj.get("time")
    for s in obj.get("states") or []:
        if not isinstance(s, (list, tuple)) or len(s) < 14:
            continue
        timestamp = s[3] if s[3] is not None else (s[4] if s[4] is not None else tempo_amostra)
        alt_baro = numero(s[7])
        alt_geom = numero(s[13])
        linhas.append({
            "icao24": s[0],
            "callsign": s[1],
            "timestamp_utc": timestamp,
            "lon": numero(s[5]),
            "lat": numero(s[6]),
            "altitude_m": alt_baro if alt_baro is not None else alt_geom,
            "velocity_ms": numero(s[9]),
            "true_track": numero(s[10]),
            "on_ground": booleano(s[8]),
            "source": "opensky_states",
            "origem_arquivo": origem,
        })
    return linhas


def extrair_adsblol(obj: dict, origem: str) -> list[dict]:
    """Converte a resposta do adsb.lol (epoch em milissegundos, velocity em nós)."""
    agora_ms = obj.get("now")
    timestamp_padrao = numero(agora_ms) / 1000 if agora_ms is not None else None
    linhas = []
    for a in obj.get("ac") or []:
        alt = a.get("alt_baro")
        alt = numero(alt) if not isinstance(alt, str) else None
        if alt is None:
            alt = numero(a.get("alt_geom"))
        velocidade_no = numero(a.get("gs"))
        linhas.append({
            "icao24": a.get("icao") or a.get("icao24"),
            "callsign": a.get("flight"),
            "timestamp_utc": timestamp_padrao,
            "lon": numero(a.get("lon")),
            "lat": numero(a.get("lat")),
            "altitude_m": alt,
            "velocity_ms": velocidade_no * 0.514444 if velocidade_no is not None else None,
            "true_track": numero(a.get("track")),
            "on_ground": booleano(a.get("alt_baro") == "ground"),
            "source": "adsblol",
            "origem_arquivo": origem,
        })
    return linhas


def extrair_tracks(obj: dict, origem: str) -> list[dict]:
    """Converte os waypoints de /tracks: [tempo, lat, lon, alt, rumo, solo]."""
    linhas = []
    for w in obj.get("path") or []:
        if not isinstance(w, (list, tuple)) or len(w) < 6:
            continue
        linhas.append({
            "icao24": obj.get("icao24"),
            "callsign": obj.get("callsign") or obj.get("calllsign"),
            "timestamp_utc": w[0],
            "lon": numero(w[2]),
            "lat": numero(w[1]),
            "altitude_m": numero(w[3]),
            "true_track": numero(w[4]),
            "velocity_ms": None,
            "on_ground": booleano(w[5]),
            "source": "opensky_track",
            "origem_arquivo": origem,
        })
    return linhas


def extrair_metadados(obj: dict) -> list[dict]:
    """Metadados de /flights/* (não são pontos, vão para CSV separado)."""
    metadados = []
    for voo in obj.get("flights") or []:
        metadados.append({
            "icao24": voo.get("icao24"),
            "callsign": voo.get("callsign"),
            "first_seen": voo.get("firstSeen"),
            "last_seen": voo.get("lastSeen"),
            "origem": voo.get("departureAirport"),
            "destino": voo.get("arrivalAirport"),
            "tipo": voo.get("tipo"),
        })
    return metadados


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def limpar(df: pd.DataFrame) -> pd.DataFrame:
    """Aplica filtros e cria colunas temporais derivadas."""
    df["timestamp_utc"] = pd.to_numeric(df["timestamp_utc"], errors="coerce")

    # Descarta timestamps em milissegundos (não convertidos) e datas absurdas.
    df = df[df["timestamp_utc"].between(1_000_000_000, 10_000_000_000)].copy()
    df["timestamp_utc"] = df["timestamp_utc"].astype("int64")

    for coluna in ("lat", "lon", "altitude_m", "velocity_ms", "true_track"):
        df[coluna] = pd.to_numeric(df[coluna], errors="coerce")
    df["on_ground"] = df["on_ground"].apply(booleano)

    df = df.dropna(subset=["lat", "lon"])
    df = df[~df["on_ground"]]  # remove aeronaves em solo
    df = df[
        df["lat"].between(cfg.BBOX[0], cfg.BBOX[2])
        & df["lon"].between(cfg.BBOX[1], cfg.BBOX[3])
    ]

    df["callsign"] = (
        df["callsign"].fillna("").astype(str).str.strip().str.upper().replace("", None)
    )
    df = df.drop_duplicates(subset=["icao24", "timestamp_utc"], keep="first")

    df["dt_utc"] = pd.to_datetime(df["timestamp_utc"], unit="s", utc=True)
    df["dt_local"] = df["dt_utc"].dt.tz_convert(cfg.FUSO_HORARIO)
    df["hora"] = df["dt_local"].dt.hour
    df["data_local"] = df["dt_local"].dt.strftime("%Y-%m-%d")
    df["periodo"] = np.where(
        (df["hora"] >= cfg.INICIO_DIA) & (df["hora"] < cfg.INICIO_NOITE),
        "diurno", "noturno",
    )
    return df.sort_values("timestamp_utc").reset_index(drop=True)


def construir_trajetorias(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Agrupa pontos próximos no tempo por aeronave e gera LineStrings.

    Heurística: um intervalo maior que GAP_VOO_MIN_MINUTOS entre duas
    observações da mesma aeronave inicia um novo voo.
    """
    if gdf.empty:
        return gpd.GeoDataFrame(columns=["icao24", "voo_id", "n_pontos", "geometry"],
                                geometry="geometry", crs=cfg.CRS_METRICO)

    g = gdf.copy().sort_values(["icao24", "timestamp_utc"])
    g["x"] = g.geometry.x
    g["y"] = g.geometry.y
    g["gap_s"] = g.groupby("icao24")["timestamp_utc"].diff()
    g["novo_voo"] = (g["gap_s"] > cfg.GAP_VOO_MIN_MINUTOS * 60).fillna(True)
    g["voo_id"] = g.groupby("icao24")["novo_voo"].cumsum().astype(int)

    registros = []
    for (icao, vid), sub in g.groupby(["icao24", "voo_id"]):
        if len(sub) < 2:
            continue
        registros.append({
            "icao24": icao,
            "voo_id": int(vid),
            "n_pontos": len(sub),
            "geometry": LineString(sub[["x", "y"]].to_numpy()),
        })
    return gpd.GeoDataFrame(registros, geometry="geometry", crs=cfg.CRS_METRICO)


def main() -> None:
    cfg.garantir_pastas()
    arquivos = sorted(cfg.DIR_RAW.glob("*.json"))
    if not arquivos:
        raise SystemExit("Nenhum JSON em 01_raw_data. Rode 01_coleta.py primeiro.")

    linhas: list[dict] = []
    metadados: list[dict] = []
    contagem: dict[str, int] = {}

    for arquivo in arquivos:
        obj = carregar(arquivo)
        if not isinstance(obj, dict):
            continue
        if "states" in obj:
            novas = extrair_estados(obj, arquivo.name)
        elif "ac" in obj:
            novas = extrair_adsblol(obj, arquivo.name)
        elif "path" in obj:
            novas = extrair_tracks(obj, arquivo.name)
        elif "flights" in obj:
            metadados.extend(extrair_metadados(obj))
            novas = []
        else:
            novas = []
        if novas:
            contagem[arquivo.name] = len(novas)
        linhas.extend(novas)

    if not linhas:
        raise SystemExit("Nenhuma observação de aeronave encontrada nos JSON.")

    df = pd.DataFrame(linhas, columns=COLUNAS)
    print(f"Observações brutas: {len(df)} em {len(contagem)} arquivos")
    df = limpar(df)
    print(f"Observações após limpeza: {len(df)}")

    # GeoDataFrame em coordenadas geográficas, depois em UTM (metros).
    gdf = gpd.GeoDataFrame(
        df.drop(columns=["lon", "lat"]),
        geometry=gpd.points_from_xy(df["lon"], df["lat"]),
        crs=cfg.CRS_GEOGRAFICO,
    ).to_crs(cfg.CRS_METRICO)

    # GPKG não lida bem com colunas datetime com fuso: grava como texto.
    for coluna in ("dt_utc", "dt_local"):
        gdf[coluna] = gdf[coluna].astype(str)

    gdf.to_file(cfg.DIR_PROC / "voos_limpos.gpkg", layer="pontos", driver="GPKG")

    baixa = gdf[
        gdf["altitude_m"].between(cfg.ALTITUDE_MIN_M, cfg.ALTITUDE_MAX_M)
    ].copy()
    baixa.to_file(cfg.DIR_PROC / "voos_baixa_altitude.gpkg", layer="pontos", driver="GPKG")

    trajetorias = construir_trajetorias(gdf)
    trajetorias.to_file(cfg.DIR_PROC / "trajetorias_linhas.gpkg",
                        layer="linhas", driver="GPKG")

    if metadados:
        meta_df = pd.DataFrame(metadados).drop_duplicates(
            subset=["icao24", "first_seen"]
        )
        meta_df.to_csv(cfg.DIR_PROC / "voos_metadados.csv", index=False)

    print(f"  baixa altitude (0-{cfg.ALTITUDE_MAX_M:.0f} m): {len(baixa)} pontos")
    print(f"  trajetórias reconstruídas: {len(trajetorias)}")
    print("  por período:")
    print(baixa.groupby("periodo").size().to_string())
    print("Arquivos salvos em 02_processed_data/")


if __name__ == "__main__":
    main()
