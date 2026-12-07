r"""Cria um projeto QGIS (.qgz) com as camadas exportadas por 08_exportar_qgis.py.

Executar com o Python do QGIS (não o Python comum):
  "C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" 03_scripts/09_criar_projeto_qgis.py

Saída: 04_outputs/qgis/projeto_qgis.qgz
"""
from __future__ import annotations

from pathlib import Path

from qgis.PyQt.QtGui import QColor
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsFillSymbol,
    QgsGradientColorRamp,
    QgsGraduatedSymbolRenderer,
    QgsHeatmapRenderer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProject,
    QgsProperty,
    QgsRectangle,
    QgsReferencedRectangle,
    QgsRendererRange,
    QgsSingleSymbolRenderer,
    QgsSvgMarkerSymbolLayer,
    QgsSymbol,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsCoordinateReferenceSystem,
)

RAIZ = Path(__file__).resolve().parents[1]
SAIDA = RAIZ / "04_outputs" / "qgis"

app = QgsApplication([], False)
app.initQgis()

projeto = QgsProject.instance()
projeto.clear()
projeto.setCrs(QgsCoordinateReferenceSystem("EPSG:31983"))
try:
    projeto.setFilePathStorage(Qgis.FilePathType.Relative)
except Exception:
    pass  # versões antigas usam caminhos absolutos


def adicionar(arquivo: str, nome: str, subcamada: str | None = None):
    uri = str(SAIDA / arquivo)
    if subcamada:
        uri += "|layername=" + subcamada
    camada = QgsVectorLayer(uri, nome, "ogr")
    if not camada.isValid():
        print(f"FALHA ao carregar {nome}: {uri}")
        return None
    projeto.addMapLayer(camada)
    print(f"  camada: {nome}")
    return camada


def simbolo_aviao(nome_svg: str, tamanho: float = 3.2) -> "QgsMarkerSymbol":
    """Ícone SVG de avião, girado conforme o campo true_track."""
    from qgis.core import QgsMarkerSymbol as _Marker

    simbolo = _Marker()
    caminho = SAIDA / "simbolos" / nome_svg
    camada_svg = QgsSvgMarkerSymbolLayer(str(caminho), tamanho, 0)
    simbolo.changeSymbolLayer(0, camada_svg)
    try:
        simbolo.setDataDefinedAngle(
            QgsProperty.fromExpression('"true_track"')
        )
    except Exception:
        pass
    return simbolo


def rotulo(camada, campo: str, tamanho: int = 10) -> None:
    configuracao = QgsPalLayerSettings()
    configuracao.fieldName = campo
    configuracao.enabled = True
    formato = QgsTextFormat()
    formato.setSize(tamanho)
    configuracao.setFormat(formato)
    camada.setLabeling(QgsVectorLayerSimpleLabeling(configuracao))
    camada.setLabelsEnabled(True)


print("Montando projeto QGIS ...")

delimitacoes = adicionar("delimitacoes.gpkg", "Delimitacoes (BH, RMBH, MG, Brasil)", "delimitacoes")
if delimitacoes:
    simbolo = QgsFillSymbol.createSimple({
        "color": "0,0,0,0",
        "outline_color": "106,27,154,255",
        "outline_width": "0.6",
        "outline_style": "dash",
    })
    delimitacoes.setRenderer(QgsSingleSymbolRenderer(simbolo))
    rotulo(delimitacoes, "nome", 11)

densidade = adicionar("densidade_voos.gpkg", "Densidade KDE dos rastros", "densidade")
if densidade:
    try:
        renderer = QgsGraduatedSymbolRenderer.createRenderer(
            densidade, "densidade", 5, QgsGraduatedSymbolRenderer.Quantile,
            QgsFillSymbol.createSimple({"color": "255,255,255,0", "outline_style": "no"}),
            QgsGradientColorRamp(QColor("#ffeda0"), QColor("#bd0026")),
        )
        densidade.setRenderer(renderer)
    except Exception as exc:
        print("  aviso: nao foi possivel estilizar densidade:", exc)

aeroportos = adicionar("aeroportos_brasil.gpkg", "Aeroportos brasileiros (OurAirports)", "aeroportos")
if aeroportos:
    simbolo = QgsMarkerSymbol.createSimple({
        "name": "circle", "size": "1.5",
        "color": "106,27,154,190", "outline_style": "no",
    })
    aeroportos.setRenderer(QgsSingleSymbolRenderer(simbolo))

trajetorias = adicionar("trajetorias_reais.gpkg", "Trajetorias ADS-B reconstruidas", "trajetorias")
if trajetorias:
    simbolo = QgsLineSymbol.createSimple({
        "color": "196,78,82,170", "width": "0.25",
    })
    trajetorias.setRenderer(QgsSingleSymbolRenderer(simbolo))

# Mapa de calor dos voos (mesma fonte, estilo diferente)
calor = adicionar("voos_reais.gpkg", "Histórico - mapa de calor (desligado)", "voos")
if calor:
    try:
        renderer = QgsHeatmapRenderer()
        renderer.setWeightExpression(
            'CASE WHEN "altitude_m" <= 1500 THEN 1 '
            'WHEN "altitude_m" <= 5000 THEN 0.7 ELSE 0.4 END'
        )
        renderer.setRadius(12)
        renderer.setColorRamp(
            QgsGradientColorRamp(QColor("#2b8cbe"), QColor("#d73027"))
        )
        calor.setRenderer(renderer)
    except Exception as exc:
        print("  aviso: nao foi possivel aplicar calor:", exc)

voos = adicionar("voos_reais.gpkg", "Histórico 02-06/12 - por altitude (desligado)", "voos")
if voos:
    faixas = [
        (0, 1500, "aviao_vermelho.svg", "0-1500 m"),
        (1500, 5000, "aviao_laranja.svg", "1500-5000 m"),
        (5000, 10000, "aviao_ciano.svg", "5000-10000 m"),
        (10000, 30000, "aviao_azul.svg", ">10000 m"),
    ]
    renderer = QgsGraduatedSymbolRenderer("altitude_m", [])
    for inferior, superior, svg, rotulo_faixa in faixas:
        renderer.addClassRange(
            QgsRendererRange(inferior, superior, simbolo_aviao(svg), rotulo_faixa)
        )
    voos.setRenderer(renderer)

# Camadas ao vivo: o servidor web reescreve esses GeoJSON a cada 15 s.
for arquivo_vivo, nome_vivo in (
    ("voos_ao_vivo_brasil.geojson", "AO VIVO - Brasil (verde, 15 s)"),
    ("voos_ao_vivo_rmbh.geojson", "AO VIVO - RMBH (verde, 15 s)"),
):
    caminho_vivo = SAIDA / arquivo_vivo
    if not caminho_vivo.exists():
        continue
    vivo = QgsVectorLayer(str(caminho_vivo), nome_vivo, "ogr")
    if not vivo.isValid():
        print(f"FALHA ao carregar {nome_vivo}")
        continue
    try:
        # Verde = camada viva; as camadas históricas ficam com as outras cores.
        vivo.setRenderer(QgsSingleSymbolRenderer(simbolo_aviao("aviao_verde.svg", 4.5)))
        vivo.setAutoRefreshMode(Qgis.AutoRefreshMode.ReloadData)
        vivo.setAutoRefreshInterval(15000)  # 15 segundos
    except Exception as exc:
        print("  aviso ao estilizar/atualizar camada viva:", exc)
    projeto.addMapLayer(vivo)
    print(f"  camada ao vivo: {nome_vivo} (atualização automática 15 s)")

# Desliga as camadas históricas para não confundir com as camadas ao vivo.
for camada_historica in (voos, calor):
    if camada_historica is None:
        continue
    no = projeto.layerTreeRoot().findLayer(camada_historica.id())
    if no is not None:
        no.setItemVisibilityChecked(False)

# Enquadramento inicial sobre a RMBH/Confins (EPSG:31983).
area_inicial = QgsRectangle(500000, 7700000, 730000, 7890000)
projeto.viewSettings().setDefaultViewExtent(
    QgsReferencedRectangle(area_inicial, projeto.crs())
)

destino = SAIDA / "projeto_qgis.qgz"
projeto.write(str(destino))
print(f"Projeto salvo: {destino}")
app.exitQgis()
