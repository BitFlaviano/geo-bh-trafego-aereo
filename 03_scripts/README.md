# 03_scripts — scripts do projeto

Ordem de execução (cada script lê da pasta anterior e escreve na seguinte):

1. `config.py` — parâmetros centrais: bbox, datas, limiares de altitude, bandwidth do KDE, CRS.
2. `01_coleta.py` — consulta a API OpenSky (OAuth2) ou `adsb.lol` e salva JSON cru em `01_raw_data/`.
3. `02_limpeza.py` — padroniza colunas, remove nulos, filtra altitude, converte horário, reprojeta e salva em `02_processed_data/`.
4. `03_analise.py` — KDE, buffers, `sjoin`/`overlay` com setores censitários, indicadores e tabelas.
5. `04_mapas.py` — gera mapas e gráficos em `04_outputs/`.
6. `05_limites.py` — opcional: atualiza os limites (BH, RMBH, MG, Brasil) usados
   pelo mapa em tempo real, via Nominatim/OSM, e salva em `02_processed_data/`.
7. `06_aeroportos.py` — opcional: atualiza a base de aeroportos brasileiros do
   OurAirports usada pelo mapa, em `02_processed_data/aeroportos_brasil.csv`.
8. `07_imagens_email.py` — gera figuras com os dados coletados em `04_outputs/`.
9. `08_exportar_qgis.py` — exporta GeoPackages para `04_outputs/qgis/`.
10. `09_criar_projeto_qgis.py` — executar com o Python do QGIS; monta
    `projeto_qgis.qgz` com estilos. Veja `QGIS.md`.
11. `10_exportar_artigo.py` — converte `ARTIGO_CIENTIFICO.md` em DOCX e PDF.
12. `11_calcular_agl.py` — estima altura sobre o terreno com MDE aberto (Open-Meteo).
    **Executar após 02_limpeza.py e antes de 07/08/09.**
13. `12_botao_atualizar_qgis.py` — copiar para o `startup.py` do perfil do QGIS
    para ter o botão "Atualizar voos" na barra de ferramentas. Veja `QGIS.md`.

Regras:

- Rodar sempre da raiz do projeto: `python 03_scripts/01_coleta.py`.
- Credenciais **nunca** vão para o script: usar variáveis de ambiente `OPENSKY_CLIENT_ID` e `OPENSKY_CLIENT_SECRET`.
- Comentar em português o que cada bloco faz — isso conta pontos na pasta de reprodutibilidade.
- Se usarem QGIS, exportem o modelo (`*.model3`) ou o projeto (`*.qgz`) para cá também.
