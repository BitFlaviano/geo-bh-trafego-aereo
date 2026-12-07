"""Calcula a altura sobre o terreno (AGL) dos rastros com MDE aberto.

A altitude reportada pelo ADS-B é barométrica (relativa ao nível do mar).
Para análise de ruído é necessária a altura sobre o solo: AGL = altitude - MDE.

Fonte do MDE: Open-Meteo Elevation API (https://open-meteo.com/en/docs/elevation-api),
que serve dados Copernicus/DEM; sem chave para uso acadêmico.

Saída: atualiza 02_processed_data/voos_limpos.gpkg com `elevacao_m` e `agl_m`.

Uso: python 03_scripts/11_calcular_agl.py
"""
from __future__ import annotations

import math

import geopandas as gpd
import requests

import config as cfg

URL = "https://api.open-meteo.com/v1/elevation"
LOTE = 80


def consultar_elevacao(lats: list[float], lons: list[float]) -> list[float]:
    resposta = requests.get(
        URL,
        params={
            "latitude": ",".join(f"{v:.6f}" for v in lats),
            "longitude": ",".join(f"{v:.6f}" for v in lons),
        },
        timeout=60,
    )
    resposta.raise_for_status()
    dados = resposta.json().get("elevation") or []
    if len(dados) != len(lats):
        raise RuntimeError(f"API devolveu {len(dados)} elevacoes para {len(lats)} pontos")
    return [float(v) for v in dados]


def main() -> None:
    voos = gpd.read_file(cfg.DIR_PROC / "voos_limpos.gpkg")
    if voos.empty:
        raise SystemExit("Rode 02_limpeza.py antes de calcular a AGL.")

    geografico = voos.to_crs(cfg.CRS_GEOGRAFICO)
    lats = [p.y for p in geografico.geometry]
    lons = [p.x for p in geografico.geometry]
    elevacoes: list[float] = []
    for inicio in range(0, len(lats), LOTE):
        elevacoes.extend(
            consultar_elevacao(lats[inicio:inicio + LOTE], lons[inicio:inicio + LOTE])
        )
        print(f"  {min(inicio + LOTE, len(lats))}/{len(lats)} pontos")

    voos["elevacao_m"] = elevacoes
    voos["agl_m"] = voos["altitude_m"] - voos["elevacao_m"]
    voos["agl_m"] = voos["agl_m"].round(1)
    voos.to_file(cfg.DIR_PROC / "voos_limpos.gpkg", layer="pontos", driver="GPKG")

    validas = voos["agl_m"].dropna()
    print(f"AGL minima: {validas.min():.1f} m | mediana: {validas.median():.1f} m")
    print(f"Observacoes com AGL <= 1500 m: {int((validas <= 1500).sum())}")
    print(f"Observacoes com AGL <= 450 m: {int((validas <= 450).sum())}")


if __name__ == "__main__":
    main()
