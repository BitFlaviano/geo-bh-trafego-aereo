# Tráfego aéreo e RMBH — pipeline aberto de geoprocessamento

Projeto da disciplina **Trabalho Orientado Geo**. Investiga a viabilidade de um pipeline reprodutível para coletar, tratar, analisar e publicar rastros ADS-B sobre a Região Metropolitana de Belo Horizonte (RMBH), com foco em uma pergunta sobre exposição ao ruído aeronáutico.

> **Resultado principal:** a pergunta original não pôde ser respondida com a amostra obtida. Todas as observações processadas são de aeronaves em cruzeiro (AGL mediana ≈ 10,3 km); nenhuma está abaixo de 1.500 m. O artigo declara isso explicitamente e discute os limites do desenho amostral.

## Pergunta de pesquisa

Quais municípios e setores censitários da RMBH são mais expostos a sobrevoos de baixa altitude nas rotas de chegada e partida do Aeroporto de Confins (SBCF), e como essa exposição se distribui entre dia e noite?

## bases utilizadas

- **OpenSky Network** — vetores de estado ADS-B (`/states/all`)
- **adsb.lol** — complemento em tempo real (sem contribuições na amostra processada)
- **OurAirports** — aeroportos brasileiros (domínio público)
- **Open-Meteo Elevation** — modelo digital de elevação para altura sobre o terreno (AGL)
- **ADSBdb** — origem/destino previstos por callsign
- **OSM/Nominatim** — delimitações de BH, RMBH, MG e Brasil
- **IBGE** — setores censitários/população (previsto no pipeline; não executado por falta dos arquivos locais)

Todos os cálculos métricos usam **EPSG:31983** (SIRGAS 2000 / UTM 23S).

## Estrutura

```
01_raw_data/        rastros brutos (não versionados; regerados pelos scripts)
02_processed_data/  GeoPackages processados, limites e aeroportos
03_scripts/          scripts 01 a 12 (coleta → artigo/QGIS)
04_outputs/          figuras, tabelas e subpasta qgis/ (projeto .qgz)
05_web/              servidor do painel em tempo real
```

## Como executar

```powershell
python -m pip install -r requirements.txt
python 03_scripts/02_limpeza.py
python 03_scripts/11_calcular_agl.py
python 03_scripts/05_limites.py
python 03_scripts/06_aeroportos.py
python 03_scripts/07_imagens_email.py
python 03_scripts/08_exportar_qgis.py
& "C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" 03_scripts/09_criar_projeto_qgis.py
python 05_web/server.py
```

Abra `http://localhost:8765/realtime` para o painel interativo e
`04_outputs/qgis/projeto_qgis.qgz` no QGIS. Detalhes em `COMO_EXECUTAR.md` e `QGIS.md`.

## API aberta

O servidor expõe `/api/aircraft`, `/api/geojson`, `/geojson/{limite}.geojson`,
`/api/boundaries`, `/api/airports`, `/api/route` e `/api/sql` (SELECT somente leitura).

## Artigo

Versão completa em `ARTIGO_CIENTIFICO.md`, com PDF e DOCX na raiz. Inclui
estado da arte amarrado a Dekoninck (2020), Hardell & Polishchuk (2022),
Gagliardi et al. (2017), Li et al. (2026), Carvalho et al. (2022), RBAC 161/PEZR,
limiares da OMS e referências verificadas.

## Uso

Trabalho acadêmico. Dados ADS-B estão sujeitos aos termos do OpenSky;
o projeto não é operacional.
