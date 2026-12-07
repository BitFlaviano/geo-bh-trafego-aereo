"""Etapa 3 - Análise espacial.

Técnicas aplicadas:
  1. estatística descritiva e contagem de overflights por setor censitário;
  2. Kernel Density Estimation (KDE) sobre grade métrica;
  3. buffers de 1/2/3 km e overlay com setores censitários;
  4. comparação diurno / noturno;
  5. Getis-Ord Gi* (opcional, desligado em config.py).

Saídas em 02_processed_data e tabelas em 04_outputs:
  setores_exposicao.gpkg, kde_grid.gpkg, faixa_*km.gpkg,
  tab01_top_setores.csv, tab02_resumo_parametros.csv, tab03_top_municipios.csv

Uso: python 03_scripts/03_analise.py
"""
from __future__ import annotations

import unicodedata
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter
from shapely.geometry import box

import config as cfg


# ---------------------------------------------------------------------------
# Helpers gerais
# ---------------------------------------------------------------------------
def localizar(candidatos) -> Path | None:
    """Retorna o primeiro arquivo existente dentre os padrões fornecidos."""
    for padrao in candidatos:
        encontrados = sorted(cfg.RAIZ.glob(padrao))
        if encontrados:
            return encontrados[0]
    return None


def normalizar_nome(texto) -> str:
    """Remove acentos, pontuação e caixa para comparar nomes de colunas."""
    return (
        unicodedata.normalize("NFKD", str(texto))
        .encode("ascii", "ignore")
        .decode("ascii")
        .strip()
        .upper()
    )


def detectar_coluna(tabela, nomes) -> str | None:
    alvo = {normalizar_nome(n) for n in nomes}
    for coluna in tabela.columns:
        if normalizar_nome(coluna) in alvo:
            return coluna
    return None


def unir_geometrias(geos):
    """Compatível com GeoPandas antigo e novo."""
    return geos.union_all() if hasattr(geos, "union_all") else geos.unary_union


def sjoin_seguro(pontos: gpd.GeoDataFrame, poligonos: gpd.GeoDataFrame,
                 predicate: str = "within") -> gpd.GeoDataFrame:
    """sjoin com fallback para versões antigas do GeoPandas."""
    try:
        return gpd.sjoin(pontos, poligonos, predicate=predicate, how="inner")
    except TypeError:
        return gpd.sjoin(pontos, poligonos, op=predicate, how="inner")


# ---------------------------------------------------------------------------
# Bases de apoio
# ---------------------------------------------------------------------------
def carregar_setores() -> gpd.GeoDataFrame:
    caminho = localizar(cfg.SETORES_CANDIDATOS)
    if caminho is None:
        raise SystemExit(
            "Não encontrei a malha de setores censitários. Coloque o arquivo em "
            "01_raw_data/ com 'setor' no nome (ex.: ibge_setores_censitarios_rmbh.gpkg)."
        )
    setores = gpd.read_file(caminho)
    print(f"Setores carregados: {caminho.relative_to(cfg.RAIZ)} ({len(setores)} feições)")

    if setores.crs is None:
        print("  AVISO: malha sem CRS; assumindo EPSG:4326. Confira no QGIS!")
        setores = setores.set_crs(cfg.CRS_GEOGRAFICO)
    setores = setores.to_crs(cfg.CRS_METRICO)
    setores = setores[setores.geometry.notna()].copy()
    setores = setores[setores.geometry.is_valid].copy()

    # Recorte pela bbox de estudo.
    lat_min, lon_min, lat_max, lon_max = cfg.BBOX
    bbox = gpd.GeoDataFrame(
        geometry=[box(lon_min, lat_min, lon_max, lat_max)], crs=cfg.CRS_GEOGRAFICO
    ).to_crs(cfg.CRS_METRICO)
    setores = gpd.clip(setores, bbox).reset_index(drop=True)

    coluna_codigo = detectar_coluna(setores, cfg.CODIGOS_SETOR)
    if coluna_codigo is None:
        print("  AVISO: sem coluna de código do setor; criando ID sequencial.")
        setores["CD_SETOR"] = [f"S{i:06d}" for i in range(len(setores))]
    else:
        setores = setores.rename(columns={coluna_codigo: "CD_SETOR"})
    setores["CD_SETOR"] = setores["CD_SETOR"].astype(str).str.strip()

    # População: procuramos uma CSV com código de setor e uma coluna de população.
    caminho_pop = localizar(cfg.POPULACAO_CANDIDATOS)
    encontrou_pop = False
    if caminho_pop is not None:
        try:
            pop = pd.read_csv(caminho_pop, encoding="utf-8-sig", sep=None, engine="python")
        except UnicodeDecodeError:
            pop = pd.read_csv(caminho_pop, encoding="latin-1", sep=None, engine="python")
        col_cod = detectar_coluna(pop, cfg.CODIGOS_SETOR)
        col_pop = detectar_coluna(pop, cfg.NOMES_POPULACAO)
        if col_cod and col_pop:
            pop["CD_SETOR"] = pop[col_cod].astype(str).str.strip()
            pop["populacao"] = pd.to_numeric(pop[col_pop], errors="coerce")
            pop = pop[["CD_SETOR", "populacao"]].drop_duplicates("CD_SETOR")
            setores = setores.merge(pop, on="CD_SETOR", how="left")
            encontrou_pop = True
            print(f"População mesclada a partir de {caminho_pop.name}.")
        else:
            print("  AVISO: CSV de população sem colunas reconhecidas; ignorado.")

    if not encontrou_pop:
        print("  AVISO: sem população por setor; população exposta NÃO será estimada.")
        setores["populacao"] = 1.0
    setores["populacao"] = pd.to_numeric(setores["populacao"], errors="coerce").fillna(0.0)
    setores["area_km2"] = setores.geometry.area / 1e6
    return setores, encontrou_pop


def carregar_municipios(pontos: gpd.GeoDataFrame) -> pd.DataFrame | None:
    caminho = localizar(cfg.MUNICIPIOS_CANDIDATOS)
    if caminho is None:
        return None
    municipios = gpd.read_file(caminho)
    if municipios.crs is None:
        municipios = municipios.set_crs(cfg.CRS_GEOGRAFICO)
    municipios = municipios.to_crs(cfg.CRS_METRICO)
    coluna_nome = detectar_coluna(municipios, cfg.NOMES_MUNICIPIO)
    if coluna_nome is None:
        print("  AVISO: malha municipal sem coluna de nome; ignorando.")
        return None
    municipios = municipios[[coluna_nome, "geometry"]].rename(
        columns={coluna_nome: "municipio"}
    )
    junção = sjoin_seguro(pontos[["geometry"]], municipios, predicate="within")
    tabela = (
        junção.groupby("municipio").size().rename("n_pontos")
        .sort_values(ascending=False).head(15).reset_index()
    )
    return tabela


# ---------------------------------------------------------------------------
# KDE
# ---------------------------------------------------------------------------
def gerar_kde(pontos: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """KDE gaussiana via histograma 2D suavizado, com sigma em metros."""
    lat, lon = cfg.AEROPORTOS["SBCF"]["lat"], cfg.AEROPORTOS["SBCF"]["lon"]
    centro = gpd.GeoDataFrame(
        geometry=gpd.points_from_xy([lon], [lat]), crs=cfg.CRS_GEOGRAFICO
    ).to_crs(cfg.CRS_METRICO).geometry.iloc[0]

    raio = cfg.KDE["raio_m"]
    celula = cfg.KDE["celula_m"]
    x0, y0 = centro.x, centro.y
    xb = np.linspace(x0 - raio, x0 + raio, int(2 * raio / celula) + 2)
    yb = np.linspace(y0 - raio, y0 + raio, int(2 * raio / celula) + 2)

    hist, _, _ = np.histogram2d(
        pontos.geometry.x.to_numpy(), pontos.geometry.y.to_numpy(), bins=[xb, yb]
    )
    sigma_celulas = cfg.KDE["largura_banda_m"] / celula
    suave = gaussian_filter(hist.astype(float), sigma=sigma_celulas, mode="constant")

    area_celula_km2 = (celula ** 2) / 1e6
    densidade = suave / area_celula_km2  # sobrevoos por km²

    xc = (xb[:-1] + xb[1:]) / 2
    yc = (yb[:-1] + yb[1:]) / 2
    X, Y = np.meshgrid(xc, yc, indexing="ij")
    mascara = (X - x0) ** 2 + (Y - y0) ** 2 <= raio ** 2

    geometrias, valores = [], []
    for i in range(len(xc)):
        for j in range(len(yc)):
            if mascara[i, j] and densidade[i, j] > 0:
                geometrias.append(box(xb[i], yb[j], xb[i + 1], yb[j + 1]))
                valores.append(float(densidade[i, j]))

    kde = gpd.GeoDataFrame(
        {"densidade": valores, "geometry": geometrias}, crs=cfg.CRS_METRICO
    )
    kde.to_file(cfg.DIR_PROC / "kde_grid.gpkg", layer="kde", driver="GPKG")
    return kde


# ---------------------------------------------------------------------------
# Hotspots (opcional)
# ---------------------------------------------------------------------------
def adicionar_hotspots(exp: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if not cfg.CALCULAR_HOTSPOTS:
        return exp
    try:
        from esda import GetisOrd
        from libpysal.weights import Queen

        if len(exp) > 2500:
            print("  AVISO: muitos setores para Gi*; pulando (use amostra).")
            return exp
        pesos = Queen.from_dataframe(exp, silence_warnings=True)
        gi = GetisOrd(exp["intensidade"].fillna(0), pesos,
                      permutations=cfg.PERMUTACOES_HOTSPOT)
        exp["gi_z"] = gi.Zs
        exp["gi_p"] = gi.p_values
        print("  Getis-Ord Gi* calculado.")
    except Exception as exc:
        print(f"  AVISO: não foi possível calcular Gi* ({exc}).")
    return exp


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def main() -> None:
    cfg.garantir_pastas()

    caminho_pontos = cfg.DIR_PROC / "voos_baixa_altitude.gpkg"
    if not caminho_pontos.exists():
        raise SystemExit("Rode 02_limpeza.py antes da análise.")
    pontos = gpd.read_file(caminho_pontos).to_crs(cfg.CRS_METRICO)
    if pontos.empty:
        raise SystemExit("Não há pontos de baixa altitude. Aumente ALTITUDE_MAX_M em config.py.")

    setores, tem_populacao = carregar_setores()
    n_dias = int(pd.to_datetime(pontos["data_local"]).nunique()) or 1
    print(f"Período amostrado: {n_dias} dia(s), {len(pontos)} pontos de baixa altitude")

    # --- contagem por setor -------------------------------------------------
    colunas_pontos = [c for c in ["geometry", "periodo"] if c in pontos.columns]
    junção = sjoin_seguro(
        pontos[colunas_pontos], setores[["CD_SETOR", "geometry"]], predicate="within"
    )
    contagens = junção.groupby("CD_SETOR").size().rename("n_pontos")
    por_periodo = pd.crosstab(junção["CD_SETOR"], junção["periodo"])
    for periodo in ("diurno", "noturno"):
        if periodo not in por_periodo.columns:
            por_periodo[periodo] = 0

    exp = setores.copy()
    exp = exp.merge(contagens.rename("n_pontos"), on="CD_SETOR", how="left")
    exp = exp.merge(por_periodo[["diurno", "noturno"]].reset_index(),
                    on="CD_SETOR", how="left")
    for coluna in ("n_pontos", "diurno", "noturno"):
        exp[coluna] = exp[coluna].fillna(0).astype(int)

    exp["n_dias"] = n_dias
    exp["intensidade"] = exp["n_pontos"] / (exp["area_km2"] * n_dias)
    exp["intensidade_diurna"] = exp["diurno"] / (exp["area_km2"] * n_dias)
    exp["intensidade_noturna"] = exp["noturno"] / (exp["area_km2"] * n_dias)
    exp["razao_noturna"] = (
        exp["intensidade_noturna"] / exp["intensidade_diurna"].replace(0, np.nan)
    )

    # --- KDE ---------------------------------------------------------------
    kde = gerar_kde(pontos)
    print(f"Células KDE com densidade: {len(kde)}")

    # --- buffers + overlay --------------------------------------------------
    caminho_linhas = cfg.DIR_PROC / "trajetorias_linhas.gpkg"
    if caminho_linhas.exists():
        linhas = gpd.read_file(caminho_linhas)
    else:
        linhas = gpd.GeoDataFrame(geometry=[], crs=cfg.CRS_METRICO)

    base = linhas.geometry if not linhas.empty else pontos.geometry
    geometria_base = unir_geometrias(base)

    areas_por_setor = setores.set_index("CD_SETOR")["geometry"].area
    for distancia in cfg.BUFFERS_M:
        rotulo = f"{distancia // 1000}km"
        faixa = gpd.GeoDataFrame(
            {"dist_m": [distancia], "geometry": [geometria_base.buffer(distancia)]},
            crs=cfg.CRS_METRICO,
        )
        faixa.to_file(cfg.DIR_PROC / f"faixa_{rotulo}.gpkg", layer="faixa", driver="GPKG")

        intersecao = gpd.overlay(
            faixa, setores[["CD_SETOR", "populacao", "geometry"]], how="intersection"
        )
        if intersecao.empty:
            exp[f"frac_{rotulo}"] = 0.0
            exp[f"pop_exposta_{rotulo}"] = 0.0
            continue
        intersecao["area_setor"] = intersecao["CD_SETOR"].map(areas_por_setor)
        intersecao["frac"] = intersecao.geometry.area / intersecao["area_setor"]
        intersecao["pop_exposta"] = intersecao["populacao"] * intersecao["frac"]
        somas = intersecao.groupby("CD_SETOR").agg(
            frac=("frac", "sum"), pop_exposta=("pop_exposta", "sum")
        )
        exp = exp.join(
            somas.rename(columns={"frac": f"frac_{rotulo}",
                                  "pop_exposta": f"pop_exposta_{rotulo}"}),
            on="CD_SETOR",
        )
        exp[[f"frac_{rotulo}", f"pop_exposta_{rotulo}"]] = exp[
            [f"frac_{rotulo}", f"pop_exposta_{rotulo}"]
        ].fillna(0.0)

    maior = f"{max(cfg.BUFFERS_M) // 1000}km"
    exp["pop_exposta"] = exp.get(f"pop_exposta_{maior}", 0.0)
    exp["tem_populacao"] = tem_populacao
    exp = adicionar_hotspots(exp)

    colunas_finais = [
        "CD_SETOR", "populacao", "area_km2", "n_pontos", "n_dias", "intensidade",
        "diurno", "noturno", "intensidade_diurna", "intensidade_noturna",
        "razao_noturna", "pop_exposta", "tem_populacao", "geometry",
    ]
    colunas_finais += [c for c in exp.columns if c.startswith("frac_")]
    colunas_finais += [c for c in exp.columns if c.startswith("pop_exposta_")]
    colunas_finais += [c for c in ("gi_z", "gi_p") if c in exp.columns]
    exp = exp[[c for c in dict.fromkeys(colunas_finais) if c in exp.columns]]
    exp.to_file(cfg.DIR_PROC / "setores_exposicao.gpkg", layer="exposicao", driver="GPKG")

    # --- tabelas ------------------------------------------------------------
    colunas_tabela = ["CD_SETOR", "populacao", "pop_exposta", "n_pontos", "intensidade"]
    top_pop = exp.nlargest(10, "pop_exposta")[colunas_tabela].copy()
    top_pop.insert(0, "criterio", "maior_populacao_exposta")
    top_int = exp.nlargest(10, "intensidade")[colunas_tabela].copy()
    top_int.insert(0, "criterio", "maior_intensidade")
    pd.concat([top_pop, top_int]).to_csv(
        cfg.DIR_OUT / "tab01_top_setores.csv", index=False
    )

    resumo = pd.DataFrame({
        "parametro": [
            "dias_amostrados", "pontos_baixa_altitude", "altitude_min_m",
            "altitude_max_m", "inicio_dia", "inicio_noite", "crs_geografico",
            "crs_metrico", "kde_celula_m", "kde_banda_m", "buffers_m",
            "populacao_por_setor_disponivel", "getis_ord_gi", "bbox",
        ],
        "valor": [
            n_dias, len(pontos), cfg.ALTITUDE_MIN_M, cfg.ALTITUDE_MAX_M,
            cfg.INICIO_DIA, cfg.INICIO_NOITE, cfg.CRS_GEOGRAFICO, cfg.CRS_METRICO,
            cfg.KDE["celula_m"], cfg.KDE["largura_banda_m"],
            ", ".join(map(str, cfg.BUFFERS_M)), tem_populacao,
            cfg.CALCULAR_HOTSPOTS, str(cfg.BBOX),
        ],
    })
    resumo.to_csv(cfg.DIR_OUT / "tab02_resumo_parametros.csv", index=False)

    tabela_municipios = carregar_municipios(pontos)
    if tabela_municipios is not None:
        tabela_municipios.to_csv(cfg.DIR_OUT / "tab03_top_municipios.csv", index=False)

    print(f"Setores com exposição: {len(exp)}")
    print(f"População exposta (buffer {maior}): "
          f"{exp['pop_exposta'].sum():,.0f}" if tem_populacao else
          "População exposta não estimada (sem dados de população).")
    print("Tabelas salvas em 04_outputs/.")


if __name__ == "__main__":
    main()
