"""Parâmetros centrais do projeto.

Toda mudança de bbox, período, limiares ou CRS deve ser feita AQUI e os
scripts reexecutados em ordem. Isso garante a reprodutibilidade do pipeline.
"""
from pathlib import Path

# ---------------------------------------------------------------------------
# Pastas
# ---------------------------------------------------------------------------
RAIZ = Path(__file__).resolve().parents[1]
DIR_RAW = RAIZ / "01_raw_data"
DIR_PROC = RAIZ / "02_processed_data"
DIR_SCRIPTS = RAIZ / "03_scripts"
DIR_OUT = RAIZ / "04_outputs"


def garantir_pastas() -> None:
    """Cria as pastas do projeto se ainda não existirem."""
    for pasta in (DIR_RAW, DIR_PROC, DIR_SCRIPTS, DIR_OUT):
        pasta.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Área de estudo e fuso
# ---------------------------------------------------------------------------
# Ordem: (latitude_mín, longitude_mín, latitude_máx, longitude_máx)
# Área ≈ 1,3° x 1,6° ≈ 2,1 graus² -> /states/all custa 1 crédito por chamada.
BBOX = (-20.60, -44.70, -19.30, -43.10)
FUSO_HORARIO = "America/Sao_Paulo"

# Coordenadas conferidas no dump do OurAirports (domínio público).
AEROPORTOS = {
    "SBCF": {
        "nome": "Aeroporto Internacional Tancredo Neves (Confins)",
        "lat": -19.635710,
        "lon": -43.966928,
    },
    "SBBH": {
        "nome": "Aeroporto Carlos Drummond de Andrade (Pampulha)",
        "lat": -19.850740,
        "lon": -43.950316,
    },
}

# ---------------------------------------------------------------------------
# Sistemas de coordenadas
# ---------------------------------------------------------------------------
CRS_GEOGRAFICO = "EPSG:4326"  # WGS84 - coleta e armazenamento
CRS_METRICO = "EPSG:31983"    # SIRGAS 2000 / UTM zona 23S (meridiano central -45) - buffers, KDE, áreas
CRS_WEB = "EPSG:3857"         # Web Mercator - apenas para fundo de mapa

# ---------------------------------------------------------------------------
# Filtros de voo
# ---------------------------------------------------------------------------
# Altura em metros acima do nível médio do mar. 0–1500 m é o proxy adotado
# para aproximação/decolagem (ruído mais relevante para a população).
ALTITUDE_MIN_M = 0.0
ALTITUDE_MAX_M = 1500.0
LIMIARES_ALTITUDE_TESTE = (1000.0, 1500.0, 3000.0)  # análise de sensibilidade

INICIO_DIA = 7    # 07:00
INICIO_NOITE = 22 # 22:00 (a OMS usa 23:00; registrar a escolha nos slides)

# Intervalo máximo sem observação para considerar que é o mesmo voo.
GAP_VOO_MIN_MINUTOS = 30

# ---------------------------------------------------------------------------
# Coleta
# ---------------------------------------------------------------------------
COLETA = {
    # "sampling": amostra /states/all; "historico": voos+tracks de dias passados;
    # "adsblol": fallback sem conta; "teste": uma chamada de cada, sem salvar.
    "modo": "sampling",
    "intervalo_s": 240,        # 4 min -> 360 chamadas/dia (dentro da cota anônima de 400)
    "duracao_h": 72.0,
    "max_chamadas": None,      # None = respeitar duração/cota
    "historico_inicio": "2026-11-25",
    "historico_fim": "2026-12-02",
    "max_tracks": 150,         # limite para não queimar a cota diária de tracks
    "adsblol_lat": AEROPORTOS["SBCF"]["lat"],
    "adsblol_lon": AEROPORTOS["SBCF"]["lon"],
    "adsblol_raio_nm": 100,    # milhas náuticas
}

# ---------------------------------------------------------------------------
# Análise espacial
# ---------------------------------------------------------------------------
KDE = {
    "celula_m": 800.0,          # tamanho do pixel da grade
    "largura_banda_m": 2000.0,  # sigma do kernel gaussiano, em metros
    "raio_m": 45000.0,          # grade centrada em Confins
}
BUFFERS_M = (1000, 2000, 3000)  # faixas de proximidade

# Getis-Ord Gi* é opcional: desligado por padrão porque pode ser lento com
# milhares de setores censitários. Ative se sobrar tempo.
CALCULAR_HOTSPOTS = False
PERMUTACOES_HOTSPOT = 99

# ---------------------------------------------------------------------------
# Bases de apoio - procuradas nesta ordem
# ---------------------------------------------------------------------------
SETORES_CANDIDATOS = (
    "01_raw_data/*setor*.gpkg",
    "01_raw_data/*setor*.shp",
    "01_raw_data/*setor*.zip",
    "02_processed_data/setores_censitarios_rmbh.gpkg",
)
MUNICIPIOS_CANDIDATOS = (
    "01_raw_data/*municip*.gpkg",
    "01_raw_data/*municip*.shp",
    "01_raw_data/*municip*.zip",
)
POPULACAO_CANDIDATOS = (
    "01_raw_data/*populacao*.csv",
    "01_raw_data/*setor*.csv",
)

CODIGOS_SETOR = ("CD_SETOR", "COD_SETOR", "CODIGO_SETOR", "CDSETOR", "SETOR", "ID_SETOR")
NOMES_POPULACAO = ("POPULACAO", "POP", "POP_2022", "POPULACAO_2022", "POP_TOTAL", "V0001", "V001")
NOMES_MUNICIPIO = ("NM_MUNICIPIO", "NM_MUN", "MUNICIPIO", "NOME_MUNICIPIO", "NAME")
