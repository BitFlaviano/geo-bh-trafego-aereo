"""Exporta as camadas processadas para GeoPackage, prontas para abrir no QGIS.

Saídas em 04_outputs/qgis/:
  voos_reais.gpkg        - pontos com altitude, velocidade, rumo, horário e fonte
  trajetorias_reais.gpkg - linhas reconstruídas por aeronave/voo
  aeroportos_brasil.gpkg - aeroportos do OurAirports
  delimitacoes.gpkg      - BH, RMBH, Minas Gerais e Brasil
  densidade_voos.gpkg    - grade KDE de densidade dos rastros

Uso: python 03_scripts/08_exportar_qgis.py
"""
from __future__ import annotations

import json

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter
from shapely.geometry import box, shape

import config as cfg

SAIDA = cfg.DIR_OUT / "qgis"


def exportar_voos() -> gpd.GeoDataFrame:
    voos = gpd.read_file(cfg.DIR_PROC / "voos_limpos.gpkg")
    colunas = [
        "icao24", "callsign", "altitude_m", "elevacao_m", "agl_m",
        "velocity_ms", "true_track", "data_local", "hora", "periodo",
        "fonte" if "fonte" in voos else "source", "origem_arquivo", "geometry",
    ]
    colunas = [c for c in dict.fromkeys(colunas) if c in voos.columns]
    voos = voos[colunas].copy()
    if "source" in voos.columns and "fonte" not in voos.columns:
        voos = voos.rename(columns={"source": "fonte"})
    if "velocity_ms" in voos.columns:
        voos["velocidade_kmh"] = pd.to_numeric(
            voos["velocity_ms"], errors="coerce"
        ) * 3.6
    voos.to_file(SAIDA / "voos_reais.gpkg", layer="voos", driver="GPKG")
    print(f"  voos_reais.gpkg: {len(voos)} pontos")
    return voos


def exportar_trajetorias() -> None:
    caminho = cfg.DIR_PROC / "trajetorias_linhas.gpkg"
    if not caminho.exists():
        return
    linhas = gpd.read_file(caminho)
    linhas.to_file(SAIDA / "trajetorias_reais.gpkg", layer="trajetorias", driver="GPKG")
    print(f"  trajetorias_reais.gpkg: {len(linhas)} linhas")


def exportar_aeroportos() -> None:
    caminho = cfg.DIR_PROC / "aeroportos_brasil.csv"
    if not caminho.exists():
        return
    tabela = pd.read_csv(caminho)
    aeroportos = gpd.GeoDataFrame(
        tabela,
        geometry=gpd.points_from_xy(tabela["longitude_deg"], tabela["latitude_deg"]),
        crs=cfg.CRS_GEOGRAFICO,
    ).to_crs(cfg.CRS_METRICO)
    colunas = [
        "ident", "iata_code", "name", "municipality", "type",
        "scheduled_service", "geometry",
    ]
    aeroportos[colunas].to_file(
        SAIDA / "aeroportos_brasil.gpkg", layer="aeroportos", driver="GPKG"
    )
    print(f"  aeroportos_brasil.gpkg: {len(aeroportos)} pontos")


def exportar_delimitacoes() -> None:
    caminho = cfg.DIR_PROC / "limites_regiao.json"
    if not caminho.exists():
        return
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    feicoes = []
    for feicao in dados.get("features", []):
        propriedades = feicao["properties"]
        feicoes.append({
            "id": propriedades.get("id"),
            "nome": propriedades.get("nome"),
            "fonte": propriedades.get("fonte"),
            "geometry": shape(feicao["geometry"]),
        })
    delimitacoes = gpd.GeoDataFrame(feicoes, crs=cfg.CRS_GEOGRAFICO).to_crs(cfg.CRS_METRICO)
    delimitacoes.to_file(SAIDA / "delimitacoes.gpkg", layer="delimitacoes", driver="GPKG")
    print(f"  delimitacoes.gpkg: {len(delimitacoes)} polígonos")


def exportar_densidade(voos: gpd.GeoDataFrame) -> None:
    if voos.empty:
        return
    raio, celula, banda = 60000.0, 1200.0, 2500.0
    centro = gpd.GeoDataFrame(
        geometry=gpd.points_from_xy([-43.966928], [-19.635710]), crs=cfg.CRS_GEOGRAFICO
    ).to_crs(cfg.CRS_METRICO).geometry.iloc[0]
    xb = np.linspace(centro.x - raio, centro.x + raio, int(2 * raio / celula) + 2)
    yb = np.linspace(centro.y - raio, centro.y + raio, int(2 * raio / celula) + 2)
    hist, _, _ = np.histogram2d(
        voos.geometry.x.to_numpy(), voos.geometry.y.to_numpy(), bins=[xb, yb]
    )
    suave = gaussian_filter(hist.astype(float), sigma=banda / celula, mode="constant")
    densidade = suave / ((celula ** 2) / 1e6)
    xc, yc = (xb[:-1] + xb[1:]) / 2, (yb[:-1] + yb[1:]) / 2
    X, Y = np.meshgrid(xc, yc, indexing="ij")
    mascara = (X - centro.x) ** 2 + (Y - centro.y) ** 2 <= raio ** 2
    celulas = []
    for i in range(len(xc)):
        for j in range(len(yc)):
            if mascara[i, j] and densidade[i, j] > 0:
                celulas.append({
                    "densidade": float(densidade[i, j]),
                    "geometry": box(xb[i], yb[j], xb[i + 1], yb[j + 1]),
                })
    grade = gpd.GeoDataFrame(celulas, crs=cfg.CRS_METRICO)
    grade.to_file(SAIDA / "densidade_voos.gpkg", layer="densidade", driver="GPKG")
    print(f"  densidade_voos.gpkg: {len(grade)} células")


def main() -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    print(f"Exportando para {SAIDA} ...")
    voos = exportar_voos()
    exportar_trajetorias()
    exportar_aeroportos()
    exportar_delimitacoes()
    exportar_densidade(voos)
    print("Concluído.")


if __name__ == "__main__":
    main()
