"""Baixa e simplifica os limites usados no mapa em tempo real.

Fontes: OpenStreetMap via Nominatim (ODbL), uma consulta por nível, com
intervalo de 1,2 s entre requisições conforme a política de uso do serviço.

Saída: 02_processed_data/limites_regiao.json (FeatureCollection simplificada)

Uso: python 03_scripts/05_limites.py
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import quote

import requests
from shapely.geometry import mapping, shape

import config as cfg

NOMES = [
    ("bh", "Belo Horizonte", "Belo Horizonte, Minas Gerais, Brazil", 0.0005),
    ("rmbh", "RMBH", "Região Metropolitana de Belo Horizonte, Minas Gerais, Brazil", 0.002),
    ("mg", "Minas Gerais", "Minas Gerais, Brazil", 0.005),
    ("brasil", "Brasil", "Brazil", 0.02),
]
NOMINATIM = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "GeoBH-Project/1.0 (projeto academico; contato: turma@universidade.edu.br)"}


def buscar(nome_busca: str) -> dict | None:
    params = {
        "q": nome_busca,
        "format": "geojson",
        "polygon_geojson": 1,
        "limit": 1,
    }
    resposta = requests.get(NOMINATIM, params=params, headers=HEADERS, timeout=60)
    resposta.raise_for_status()
    feicoes = resposta.json().get("features") or []
    return feicoes[0] if feicoes else None


def main() -> None:
    cfg.garantir_pastas()
    saida: list[dict] = []

    for indice, (ident, rotulo, consulta, tolerancia) in enumerate(NOMES):
        if indice:
            time.sleep(1.2)  # política do Nominatim: no máximo 1 req/s
        print(f"Buscando {rotulo}...")
        feicao = buscar(consulta)
        if not feicao:
            print(f"  AVISO: sem resultado para {rotulo}")
            continue
        geometria = shape(feicao["geometry"]).simplify(tolerancia, preserve_topology=True)
        minx, miny, maxx, maxy = geometria.bounds
        saida.append({
            "type": "Feature",
            "properties": {
                "id": ident,
                "nome": rotulo,
                "nivel": rotulo,
                "bbox": [minx, miny, maxx, maxy],
                "fonte": "OpenStreetMap/Nominatim (ODbL)",
            },
            "geometry": mapping(geometria),
        })
        print(f"  vértices: {len(geometria.exterior.coords) if geometria.geom_type == 'Polygon' else 'multi'}")

    caminho = cfg.DIR_PROC / "limites_regiao.json"
    caminho.write_text(
        json.dumps({"type": "FeatureCollection", "features": saida}, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Salvo: {caminho} ({len(saida)} limites)")


if __name__ == "__main__":
    main()
