"""Etapa 4 - Mapas e gráficos finais.

Gera em 04_outputs:
  mapa01_panorama.png    - rastros + KDE + aeroportos
  mapa02_exposicao.png   - intensidade por setor + faixas de 1/2/3 km
  mapa03_dia_noite.png   - painéis diurno/noturno
  fig01_distribuicao_horaria.png
  fig02_altitude_distancia.png

Uso: python 03_scripts/04_mapas.py
"""
from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import Normalize
from shapely.geometry import Point

import config as cfg

try:
    import contextily as ctx
except ImportError:  # mapas ainda funcionam, só sem fundo
    ctx = None


# ---------------------------------------------------------------------------
# Helpers cartográficos
# ---------------------------------------------------------------------------
def carregar(caminho: Path) -> gpd.GeoDataFrame:
    if not caminho.exists():
        raise SystemExit(f"Arquivo não encontrado: {caminho}. Rode os scripts anteriores.")
    return gpd.read_file(caminho)


def limite_superior(serie: pd.Series) -> float:
    """P95 para não deixar outliers dominarem; garante limite maior que zero."""
    quantil = float(pd.Series(serie).quantile(0.95))
    if quantil > 0:
        return quantil
    maximo = float(pd.Series(serie).max())
    return maximo if maximo > 0 else 1.0


def web(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Reprojetado para Web Mercator, exigido pelo contextily."""
    return gdf.to_crs(cfg.CRS_WEB)


def basemap(ax, zoom: int = 11) -> None:
    if ctx is not None:
        try:
            # Esri não exige API key e aceita uso acadêmico. CartoDB/Stamen
            # passaram a exigir chave e OSM bloqueia buscas em lote.
            ctx.add_basemap(
                ax,
                source=ctx.providers.Esri.WorldStreetMap,
                zoom=zoom,
                attribution="",  # a fonte aparece na rodapé de cada figura
                headers={"User-Agent": "GeoBH-Project/1.0 (projeto academico)"},
            )
        except Exception as exc:
            print(f"  AVISO: fundo de mapa indisponível ({exc}).")


def norte(ax) -> None:
    ax.annotate(
        "N", xy=(0.95, 0.88), xycoords="axes fraction",
        ha="center", va="bottom", fontsize=12, fontweight="bold",
        arrowprops={"arrowstyle": "-|>", "color": "black", "lw": 1.3},
    )


def escala(ax, gdf: gpd.GeoDataFrame, km: int = 2) -> None:
    """Barra de escala simples em Web Mercator, corrigida pela latitude de BH."""
    xmin, ymin, xmax, ymax = gdf.total_bounds
    fator = 1 / math.cos(math.radians(-19.9))  # distorção meridional em 3857
    comprimento = km * 1000 * fator
    tick = 0.012 * (ymax - ymin)
    x0 = xmin + 0.05 * (xmax - xmin)
    y0 = ymin + 0.06 * (ymax - ymin)
    ax.plot([x0, x0 + comprimento], [y0, y0], color="black", lw=2)
    ax.plot([x0, x0], [y0 - tick, y0 + tick], color="black", lw=2)
    ax.plot([x0 + comprimento, x0 + comprimento], [y0 - tick, y0 + tick],
            color="black", lw=2)
    ax.text(x0, y0 + 2 * tick, f"{km} km", fontsize=9)


def finalizar(fig, ax, titulo: str, fonte: str, arquivo: str) -> None:
    ax.set_title(titulo, fontsize=13, fontweight="bold", pad=10)
    ax.set_axis_off()
    fig.text(0.01, 0.01,
             f"Fonte: {fonte} | Fundo: Esri | CRS: {cfg.CRS_METRICO} (exibição: EPSG:3857)",
             fontsize=7, color="#444444")
    fig.savefig(cfg.DIR_OUT / arquivo, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"  salvo: {arquivo}")


def aeroportos_web() -> gpd.GeoDataFrame:
    codigos = list(cfg.AEROPORTOS)
    return gpd.GeoDataFrame(
        {
            "codigo": codigos,
            "nome": [cfg.AEROPORTOS[c]["nome"] for c in codigos],
            "geometry": gpd.points_from_xy(
                [cfg.AEROPORTOS[c]["lon"] for c in codigos],
                [cfg.AEROPORTOS[c]["lat"] for c in codigos],
            ),
        },
        crs=cfg.CRS_GEOGRAFICO,
    ).to_crs(cfg.CRS_WEB)


# ---------------------------------------------------------------------------
# Mapas
# ---------------------------------------------------------------------------
def mapa_panorama() -> None:
    pontos = web(carregar(cfg.DIR_PROC / "voos_baixa_altitude.gpkg"))
    kde = web(carregar(cfg.DIR_PROC / "kde_grid.gpkg"))
    aer = aeroportos_web()

    fig, ax = plt.subplots(figsize=(11, 9))
    vmax = limite_superior(kde["densidade"])
    kde.plot(
        column="densidade", ax=ax, cmap="YlOrRd", alpha=0.6,
        norm=Normalize(0, vmax),
        legend=True, legend_kwds={"label": "sobrevoos/km²/dia", "shrink": 0.65},
    )
    pontos.plot(ax=ax, markersize=1.5, color="#222222", alpha=0.12)
    aer.plot(ax=ax, marker="*", color="#08519c", markersize=170,
             edgecolor="white", linewidth=0.7)
    for _, linha in aer.iterrows():
        ax.text(linha.geometry.x + 1200, linha.geometry.y + 1200,
                linha["codigo"], fontsize=9, fontweight="bold", color="#08306b")
    basemap(ax, zoom=11)
    escala(ax, pontos)
    norte(ax)
    finalizar(fig, ax,
              "Rastros de baixa altitude e densidade de sobrevoos - RMBH",
              "OpenSky Network; OurAirports (IBGE para limite municipal)",
              "mapa01_panorama.png")


def mapa_exposicao() -> None:
    exp = web(carregar(cfg.DIR_PROC / "setores_exposicao.gpkg"))
    faixas = sorted(cfg.DIR_PROC.glob("faixa_*km.gpkg"))
    cores = ["#2b8cbe", "#41b6c4", "#a1d99b"]

    fig, ax = plt.subplots(figsize=(11, 9))
    vmax = limite_superior(exp["intensidade"])
    exp.plot(
        column="intensidade", ax=ax, cmap="YlOrRd",
        norm=Normalize(0, vmax), legend=True,
        legend_kwds={"label": "sobrevoos/km²/dia", "shrink": 0.65},
        missing_kwds={"color": "#dddddd"},
    )
    for arquivo, cor in zip(faixas, cores):
        faixa = web(gpd.read_file(arquivo))
        distancia = arquivo.stem.split("_")[-1]
        faixa.boundary.plot(ax=ax, color=cor, linewidth=1.3, label=distancia)
    if faixas:
        ax.legend(title="faixa de proximidade", fontsize=8, title_fontsize=8,
                  loc="lower right", frameon=True)
    basemap(ax, zoom=11)
    escala(ax, exp)
    norte(ax)
    finalizar(fig, ax,
              "Intensidade de sobrevoos e população exposta por setor censitário",
              "OpenSky Network; IBGE (malha e população, Censo 2022)",
              "mapa02_exposicao.png")


def mapa_dia_noite() -> None:
    exp = web(carregar(cfg.DIR_PROC / "setores_exposicao.gpkg"))
    vmax = limite_superior(exp[["intensidade_diurna", "intensidade_noturna"]].stack())
    fig, eixos = plt.subplots(1, 2, figsize=(17, 8), sharex=True, sharey=True)

    for ax, periodo, titulo in zip(
        eixos, ("diurna", "noturna"), ("Diurno (07:00-22:00)", "Noturno (22:00-07:00)")
    ):
        coluna = f"intensidade_{periodo}"
        exp.plot(column=coluna, ax=ax, cmap="YlOrRd",
                 norm=Normalize(0, vmax), legend=True,
                 legend_kwds={"label": "sobrevoos/km²/dia", "shrink": 0.7},
                 missing_kwds={"color": "#dddddd"})
        basemap(ax, zoom=11)
        escala(ax, exp, km=2)
        norte(ax)
        ax.set_axis_off()  # o contextily pode reativar os eixos
        ax.set_title(titulo, fontsize=11, fontweight="bold")

    fig.suptitle("Distribuição da exposição a sobrevoos: dia versus noite",
                 fontsize=14, fontweight="bold")
    fig.text(0.01, 0.01, "Fonte: OpenSky Network; IBGE | Fundo: Esri | CRS: EPSG:31983",
             fontsize=7, color="#444444")
    fig.savefig(cfg.DIR_OUT / "mapa03_dia_noite.png", dpi=300, bbox_inches="tight")
    plt.close(fig)
    print("  salvo: mapa03_dia_noite.png")


# ---------------------------------------------------------------------------
# Gráficos
# ---------------------------------------------------------------------------
def grafico_horario() -> None:
    pontos = carregar(cfg.DIR_PROC / "voos_baixa_altitude.gpkg")
    if "hora" not in pontos.columns:
        print("  pulando fig01: coluna 'hora' ausente.")
        return
    contagem = pd.Series(pontos["hora"]).value_counts().sort_index()
    fig, ax = plt.subplots(figsize=(10, 4.5))
    cores = ["#4c72b0" if cfg.INICIO_DIA <= h < cfg.INICIO_NOITE else "#c44e52"
             for h in contagem.index]
    ax.bar(contagem.index, contagem.values, color=cores, edgecolor="white")
    ax.set_xticks(range(0, 24))
    ax.set_ylim(0, float(contagem.max()) * 1.25)
    ax.set_xlabel("Hora local (America/Sao_Paulo)")
    ax.set_ylabel("Observações de aeronaves")
    ax.set_title("Distribuição horária dos sobrevoos de baixa altitude",
                 fontweight="bold")
    ax.grid(axis="y", alpha=0.3)
    ax.text(0.99, 0.97, "vermelho = período noturno", transform=ax.transAxes,
            ha="right", va="top", fontsize=9, color="#c44e52",
            bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": "none", "pad": 3})
    fig.tight_layout()
    fig.savefig(cfg.DIR_OUT / "fig01_distribuicao_horaria.png", dpi=300)
    plt.close(fig)
    print("  salvo: fig01_distribuicao_horaria.png")


def grafico_altitude() -> None:
    voos = carregar(cfg.DIR_PROC / "voos_limpos.gpkg")
    lat, lon = cfg.AEROPORTOS["SBCF"]["lat"], cfg.AEROPORTOS["SBCF"]["lon"]
    aeroporto = gpd.GeoDataFrame(
        geometry=[Point(lon, lat)], crs=cfg.CRS_GEOGRAFICO
    ).to_crs(voos.crs).geometry.iloc[0]
    distancia_km = voos.distance(aeroporto) / 1000
    altitude_km = pd.to_numeric(voos["altitude_m"], errors="coerce") / 1000

    mascara = distancia_km.notna() & altitude_km.notna() & (distancia_km <= 120)
    fig, ax = plt.subplots(figsize=(10, 5))
    hexbin = ax.hexbin(distancia_km[mascara], altitude_km[mascara], gridsize=35,
                       cmap="YlGnBu", mincnt=1, edgecolors="none")
    fig.colorbar(hexbin, ax=ax, label="observações por célula")
    ax.set_xlabel("Distância ao Aeroporto de Confins (km)")
    ax.set_ylabel("Altitude barométrica (km)")
    ax.set_title("Perfil de altitude dos voos no entorno de Confins",
                 fontweight="bold")
    ax.set_ylim(0, max(3.0, float(altitude_km[mascara].quantile(0.95))))
    fig.tight_layout()
    fig.savefig(cfg.DIR_OUT / "fig02_altitude_distancia.png", dpi=300)
    plt.close(fig)
    print("  salvo: fig02_altitude_distancia.png")


def main() -> None:
    cfg.garantir_pastas()
    print("Gerando mapas e gráficos em 04_outputs/ ...")
    mapa_panorama()
    mapa_exposicao()
    mapa_dia_noite()
    grafico_horario()
    grafico_altitude()
    print("Concluído.")


if __name__ == "__main__":
    main()
