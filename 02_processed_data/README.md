# 02_processed_data — dados tratados e derivados

Aqui entram os resultados de cada etapa do pipeline, gerados **por scripts**, não à mão.

Conteúdo previsto:

- `voos_limpos.gpkg` — pontos de aeronave após limpeza, filtro de altitude e reprojeção para EPSG:31983. Inclui `elevacao_m` e `agl_m` ( Script 11).
- `voos_baixa_altitude.gpkg` — apenas os pontos abaixo do limiar de altitude definido em `config.py`.
- `trajetorias_linhas.gpkg` — linhas reconstruídas por `icao24`/voo.
- `setores_censitarios_rmbh.gpkg` — malha do IBGE recortada para a área de estudo, já com população e atributos.
- `setores_exposicao.gpkg` — setores com contagem de overflights, intensidade, população exposta e razão dia/noite.
- `kde_grid.gpkg` / `kde_raster.tif` — superfície de densidade kernel.

Regras:

1. Todo arquivo gerado aqui deve ser reproduzível a partir de `01_raw_data/` + `03_scripts/`.
2. Prefira GeoPackage (`.gpkg`) a shapefile: mantém CRS, nomes de colunas curtos e evita problemas de codificação.
3. Registre em `README_execucao.md` a data/hora em que cada script rodou e os parâmetros usados.
