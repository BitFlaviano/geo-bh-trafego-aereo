# 01_raw_data — dados originais

Aqui entram **apenas arquivos baixados, sem qualquer edição manual**.

Conteúdo previsto:

- `opensky_states_YYYYMMDD_HHMM.json` — respostas cruas do endpoint `/states/all` (uma amostra por arquivo, com carimbo de data/hora).
- `opensky_flights_*.json` e `opensky_tracks_*.json` — saídas dos endpoints de voos/trajetórias (se usarem conta OpenSky).
- `ourairports_airports.csv` — dump do OurAirports (domínio público).
- `ibge_municipios_rmbh.zip/.shp` e `ibge_setores_censitarios_*.zip` — malhas do IBGE.
- `ibge_populacao_setores.csv` — atributos do Censo 2022.

Regras:

1. Nomeie com data/hora no formato `YYYYMMDD_HHMM` para manter a ordem temporal.
2. Nunca sobrescreva um arquivo original: se repetir a coleta, crie outro arquivo.
3. Guarde aqui também um `fontes.md` com URL exata e data de download de cada base.
