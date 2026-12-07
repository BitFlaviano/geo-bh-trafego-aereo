"""Gera imagens do projeto a partir dos dados reais coletados, para anexar ao e-mail.

Saídas em 04_outputs:
  mapa01_rastros_reais.png
  mapa02_trajetorias_delimitacoes.png
  fig01_distribuicao_horaria.png
  fig02_altitude_distancia.png

Uso: python 03_scripts/07_imagens_email.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import contextily as ctx
import geopandas as gpd
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
from matplotlib.colors import Normalize
from scipy.ndimage import gaussian_filter
from shapely.geometry import Point, box, shape

import config as cfg

AEROPORTOS = {
    "SBCF": ("Confins", -19.635710, -43.966928),
    "SBBH": ("Pampulha", -19.850740, -43.950316),
}
CRS_WEB = "EPSG:3857"


def fundo(ax) -> None:
    ctx.add_basemap(
        ax, source=ctx.providers.Esri.WorldStreetMap, zoom=11,
        attribution="",
        headers={"User-Agent": "GeoBH-Project/1.0 (projeto academico)"},
    )


def norte_escala(ax, gdf) -> None:
    ax.annotate("N", xy=(0.95, 0.88), xycoords="axes fraction", ha="center",
                va="bottom", fontsize=11, fontweight="bold",
                arrowprops={"arrowstyle": "-|>", "color": "black", "lw": 1.2})
    xmin, ymin, xmax, ymax = gdf.total_bounds
    comprimento = 2000 / math.cos(math.radians(-19.9))
    x0, y0 = xmin + 0.05 * (xmax - xmin), ymin + 0.06 * (ymax - ymin)
    tick = 0.012 * (ymax - ymin)
    ax.plot([x0, x0 + comprimento], [y0, y0], color="black", lw=2)
    ax.plot([x0, x0], [y0 - tick, y0 + tick], color="black", lw=2)
    ax.plot([x0 + comprimento, x0 + comprimento], [y0 - tick, y0 + tick],
            color="black", lw=2)
    ax.text(x0, y0 + 2 * tick, "2 km", fontsize=9)


def finalizar(fig, ax, titulo: str, arquivo: str) -> None:
    ax.set_title(titulo, fontsize=13, fontweight="bold", pad=10)
    ax.set_axis_off()
    fig.text(0.01, 0.01,
             "Fonte: OpenSky Network; OurAirports; IBGE/OSM | Fundo: Esri | CRS: EPSG:31983",
             fontsize=7, color="#444")
    fig.savefig(cfg.DIR_OUT / arquivo, dpi=130, bbox_inches="tight")
    plt.close(fig)
    print(f"  salvo: {arquivo}")


def kde_grade(pontos: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    lat, lon = -19.635710, -43.966928
    centro = gpd.GeoDataFrame(geometry=gpd.points_from_xy([lon], [lat]),
                              crs=cfg.CRS_GEOGRAFICO).to_crs(cfg.CRS_METRICO).geometry.iloc[0]
    raio, celula = 60000.0, 1200.0
    xb = np.linspace(centro.x - raio, centro.x + raio, int(2 * raio / celula) + 2)
    yb = np.linspace(centro.y - raio, centro.y + raio, int(2 * raio / celula) + 2)
    hist, _, _ = np.histogram2d(pontos.geometry.x, pontos.geometry.y, bins=[xb, yb])
    suave = gaussian_filter(hist.astype(float), sigma=2500 / celula, mode="constant")
    densidade = suave / ((celula ** 2) / 1e6)
    xc, yc = (xb[:-1] + xb[1:]) / 2, (yb[:-1] + yb[1:]) / 2
    X, Y = np.meshgrid(xc, yc, indexing="ij")
    mascara = (X - centro.x) ** 2 + (Y - centro.y) ** 2 <= raio ** 2
    poligonos, valores = [], []
    for i in range(len(xc)):
        for j in range(len(yc)):
            if mascara[i, j] and densidade[i, j] > 0:
                poligonos.append(box(xb[i], yb[j], xb[i + 1], yb[j + 1]))
                valores.append(float(densidade[i, j]))
    return gpd.GeoDataFrame({"densidade": valores, "geometry": poligonos},
                            crs=cfg.CRS_METRICO)


def main() -> None:
    cfg.garantir_pastas()
    pontos = gpd.read_file(cfg.DIR_PROC / "voos_limpos.gpkg")
    if pontos.empty:
        raise SystemExit("Rode 02_limpeza.py antes de gerar as imagens.")

    # --- mapa de rastros e densidade ---------------------------------------
    kde = kde_grade(pontos).to_crs(CRS_WEB)
    pontos_web = pontos.to_crs(CRS_WEB)
    vmax = float(kde["densidade"].max()) or 1.0
    fig, ax = plt.subplots(figsize=(11, 9))
    kde.plot(column="densidade", ax=ax, cmap="YlOrRd", alpha=0.6,
             norm=Normalize(0, vmax), legend=True,
             legend_kwds={"label": "observações/km²", "shrink": 0.65})
    pontos_web.plot(ax=ax, markersize=3, color="#17365d", alpha=0.5)
    aer = gpd.GeoDataFrame(
        {"codigo": list(AEROPORTOS),
         "geometry": gpd.points_from_xy([v[2] for v in AEROPORTOS.values()],
                                        [v[1] for v in AEROPORTOS.values()])},
        crs=cfg.CRS_GEOGRAFICO).to_crs(CRS_WEB)
    aer.plot(ax=ax, marker="*", color="#08519c", markersize=200,
             edgecolor="white", linewidth=0.7)
    for _, linha in aer.iterrows():
        ax.text(linha.geometry.x + 1200, linha.geometry.y + 1200,
                linha["codigo"], fontsize=9, fontweight="bold", color="#08306b")
    fundo(ax)
    norte_escala(ax, pontos_web)
    finalizar(fig, ax, "Rastros ADS-B reais coletados sobre a RMBH (2026)",
              "mapa01_rastros_reais.png")

    # --- mapa de trajetórias e delimitações --------------------------------
    linhas = gpd.read_file(cfg.DIR_PROC / "trajetorias_linhas.gpkg").to_crs(CRS_WEB)
    limites_json = json.loads(
        (cfg.DIR_PROC / "limites_regiao.json").read_text(encoding="utf-8")
    )
    feicoes = [f for f in limites_json["features"]
               if f["properties"]["id"] in ("bh", "rmbh")]
    limites = gpd.GeoDataFrame(
        {"nome": [f["properties"]["nome"] for f in feicoes],
         "geometry": [shape(f["geometry"]) for f in feicoes]},
        crs=cfg.CRS_GEOGRAFICO).to_crs(CRS_WEB)
    fig, ax = plt.subplots(figsize=(11, 9))
    linhas.plot(ax=ax, color="#c44e52", linewidth=0.8, alpha=0.55)
    limites.plot(ax=ax, facecolor="none", edgecolor="#6a1b9a", linewidth=2)
    aer.plot(ax=ax, marker="*", color="#08519c", markersize=190,
             edgecolor="white", linewidth=0.7)
    fundo(ax)
    norte_escala(ax, pontos_web)
    finalizar(fig, ax, "Trajetórias reconstruídas e delimitações de BH/RMBH",
              "mapa02_trajetorias_delimitacoes.png")

    # --- gráfico horário ----------------------------------------------------
    contagem = pd.Series(pontos["hora"]).value_counts().sort_index()
    fig, ax = plt.subplots(figsize=(10, 4.5))
    cores = ["#4c72b0" if cfg.INICIO_DIA <= h < cfg.INICIO_NOITE else "#c44e52"
             for h in contagem.index]
    ax.bar(contagem.index, contagem.values, color=cores)
    ax.set_xticks(range(0, 24))
    ax.set_xlabel("Hora local (America/Sao_Paulo)")
    ax.set_ylabel("Observações")
    ax.set_title("Distribuição horária dos rastros coletados", fontweight="bold")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(cfg.DIR_OUT / "fig01_distribuicao_horaria.png", dpi=130)
    plt.close(fig)
    print("  salvo: fig01_distribuicao_horaria.png")

    # --- altitude x distância ----------------------------------------------
    aeroporto = gpd.GeoDataFrame(geometry=[Point(-43.966928, -19.635710)],
                                 crs=cfg.CRS_GEOGRAFICO).to_crs(pontos.crs).geometry.iloc[0]
    dist = pontos.distance(aeroporto) / 1000
    alt = pd.to_numeric(pontos["altitude_m"], errors="coerce") / 1000
    mascara = dist.notna() & alt.notna() & (dist <= 250)
    fig, ax = plt.subplots(figsize=(10, 5))
    hb = ax.hexbin(dist[mascara], alt[mascara], gridsize=35,
                   cmap="YlGnBu", mincnt=1, edgecolors="none")
    fig.colorbar(hb, ax=ax, label="observações por célula")
    ax.set_xlabel("Distância a Confins (km)")
    ax.set_ylabel("Altitude barométrica (km)")
    ax.set_title("Perfil de altitude dos voos no entorno de Confins", fontweight="bold")
    fig.tight_layout()
    fig.savefig(cfg.DIR_OUT / "fig02_altitude_distancia.png", dpi=130)
    plt.close(fig)
    print("  salvo: fig02_altitude_distancia.png")


if __name__ == "__main__":
    main()
