"""Prepara a base de aeroportos brasileiros a partir do OurAirports (domínio público).

Entrada: 01_raw_data/airports.csv (baixado se não existir)
Saída:   02_processed_data/aeroportos_brasil.csv

Uso: python 03_scripts/06_aeroportos.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests

import config as cfg

URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
TIPOS = ("large_airport", "medium_airport", "small_airport")
COLUNAS = ["ident", "iata_code", "name", "municipality", "latitude_deg",
           "longitude_deg", "type", "scheduled_service", "iso_country"]


def main() -> None:
    cfg.garantir_pastas()
    origem = cfg.DIR_RAW / "airports.csv"
    if not origem.exists():
        print(f"Baixando {URL} ...")
        resposta = requests.get(URL, timeout=120)
        resposta.raise_for_status()
        origem.write_bytes(resposta.content)

    aeroportos = pd.read_csv(origem, usecols=COLUNAS, encoding="utf-8-sig")
    brasil = aeroportos[
        (aeroportos["iso_country"] == "BR")
        & (aeroportos["type"].isin(TIPOS))
        & (aeroportos["latitude_deg"].between(-34, 6))
        & (aeroportos["longitude_deg"].between(-74, -28))
    ].copy()
    brasil = brasil.dropna(subset=["latitude_deg", "longitude_deg"])
    brasil = brasil.sort_values(["type", "name"])
    brasil.to_csv(cfg.DIR_PROC / "aeroportos_brasil.csv", index=False)

    print(f"Aeroportos brasileiros salvos: {len(brasil)}")
    print(brasil["type"].value_counts().to_string())


if __name__ == "__main__":
    main()
