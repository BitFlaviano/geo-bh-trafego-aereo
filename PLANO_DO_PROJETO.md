# Plano de projeto — Análise geoespacial de tráfego aéreo e exposição ao ruído na RMBH

**Status:** rascunho para validação com o professor (rafaelmazoni13@gmail.com)
**Data:** 02/12/2026 — apresentação em 10/12/2026 (faltam 8 dias)
**Ferramentas:** Python + GeoPandas (QGIS apenas para inspeção/exportação final, se quiserem)

---

## 0. Sobre a ideia do Flightradar24 (leia antes de começar)

A inspiração é ótima — a visualização de rastros é exatamente o tipo de produto que o trabalho pede. Mas há um problema de elegibilidade:

- O Flightradar24 **não disponibiliza os dados abertos**; a API é comercial e o acesso automatizado ao site fere os termos de uso. O enunciado exige **dados geoespaciais abertos**.
- A alternativa correta é o **OpenSky Network** (`https://opensky-network.org/`), uma rede mundial de receptores ADS-B mantida por universidades e voluntários. É a fonte usada em dezenas de artigos científicos, tem API REST documentada e **conta gratuita** com cota diária de créditos.
- Outra opção complementar, **sem necessidade de conta**, é a API comunitária `adsb.lol` (`https://api.adsb.lol/v2/point/{lat}/{lon}/{raio_nm}`), que devolve aeronaves próximas a um ponto em tempo real. Útil como plano B ou para amostragem rápida.

**Decisão sugerida:** usar OpenSky como fonte primária dos rastros e OurAirports + IBGE como bases de apoio. O Flightradar24 pode aparecer na apresentação apenas como *referência visual / estado da arte*, nunca como fonte de dados do pipeline.

> ⚠️ A API do OpenSky mudou recentemente: autenticação é **OAuth2 client credentials** (não aceita mais usuário/senha básico). O tutorial oficial com exemplos em Python está em `https://openskynetwork.github.io/opensky-api/rest.html`.

---

## 1. Problema e motivação

**Título provisório:** *Por onde passam os aviões? Mapeamento da exposição da Região Metropolitana de Belo Horizonte ao tráfego aéreo de baixa altitude do Aeroporto de Confins.*

### Pergunta de pesquisa
> Quais municípios e setores censitários da RMBH são mais expostos a sobrevoos de baixa altitude nas rotas de chegada e partida do Aeroporto Internacional Tancredo Neves (SBCF), e como essa exposição se distribui entre dia e noite?

### Hipóteses
- **H1:** A exposição não se limita a Confins: forma um corredor estreito que alcança Lagoa Santa, São José da Lapa, Vespasiano, Pedro Leopoldo e o norte de Belo Horizonte, seguindo o alinhamento da pista.
- **H2:** A exposição aumenta no período noturno em função da distribuição de horários de voos (a validar — pode ser falsa e isso também é um resultado).
- **H3:** Parte significativa da população exposta reside em setores censitários com maior vulnerabilidade social, o que torna o tema relevante para políticas de saúde e habitação.

### Por que importa para BH
- Confins é o principal aeroporto da RMBH e passa por processos de ampliação e discussões sobre seu papel na mobilidade regional.
- Ruído de aeronaves é um impacto ambiental urbano clássico: afeta saúde, sono, desempenho escolar e valor imobiliário.
- A gestão municipal geralmente não tem um mapa público e atualizado da exposição real — o que este trabalho pode fornecer com dados abertos e método reprodutível.
- O tema conecta **mobilidade, meio ambiente urbano e vulnerabilidade social**, atendendo a vários eixos do enunciado.

> 💡 *Nota:* onde escrevi "geralmente" acima, revisem o texto final para evitar generalizações sem fonte. Na versão final, citem o Plano Diretor de BH (Lei 9.795/2006) e/ou o Plano Diretor da RMBH como referência de política urbana.

---

## 2. Estado da arte (o que já se estudou)

Organizar em 4 blocos no slide correspondente:

1. **Ruído aeronáutico e saúde.** A Organização Mundial da Saúde (WHO, *Environmental Noise Guidelines for the European Region*, 2018) recomenda valores-guia de ruído de aeronaves (Lden e Lnight) e associa exposição crônica a distúrbios do sono, efeitos cardiovasculares e prejuízo cognitivo em crianças. A ICAO (Doc. 9829) recomenda a *Abordagem Equilibrada* para gestão de ruído: redução na fonte, restrições operacionais, planejamento e uso do solo, e monitoramento.
2. **ADS-B como fonte de dados geoespaciais.** Schäfer et al. (2014), *Bringing up OpenSky: a large-scale ADS-B sensor network for research*, apresentam a rede OpenSky e mostram que dados de vigilância cooperativa podem ser usados em pesquisa de tráfego aéreo. Vale citar também a própria documentação da API OpenSky como fonte metodológica.
3. **Mapeamento de exposição ao ruído.** Estudos internacionais combinam trajetórias ADS-B + modelos de propagação sonora ou apenas densidade de sobrevoos como *proxy*, cruzando com dados populacionais para estimar população exposta — exatamente a estratégia deste trabalho, com a ressalva de que **não mediremos decibéis**.
4. **Brasil / Belo Horizonte.** ANAC publica estatísticas de movimentação aeroportuária (sem trajetórias); discussões sobre Confins e sobre helicópteros na cidade aparecem em audiências públicas e pauta de imprensa. **A lacuna que o projeto preenche:** não há, em fonte aberta, um mapa detalhado da exposição da RMBH a sobrevoos de baixa altitude.

> 📌 Os alunos devem conferir e padronizar as referências (ABNT ou APA) antes da entrega. Pelo menos 3–4 fontes no slide de estado da arte.

---

## 3. Dados utilizados

| # | Base | Fonte (link) | O que representa | Escala espacial | Escala temporal | Limitações |
|---|------|--------------|------------------|-----------------|-----------------|------------|
| 1 | Estado dos voos / trajetórias ADS-B | OpenSky Network — `https://opensky-network.org/` e API `https://openskynetwork.github.io/opensky-api/rest.html` | Posição, altitude, velocidade, rumo e horário de aeronaves | Pontos/linhas; WGS84; área de interesse ≈ bbox -20,6 a -19,3 lat / -44,7 a -43,1 lon | Amostragem contínua ou janelas de 2 dias (voos) / até 30 dias (tracks) | Cobertura irregular em baixa altitude; `callsign` pode ser nulo; cota de créditos; dados "de cabeçalho", não medem ruído |
| 2 | Aeroportos e heliportos | OurAirports — `https://ourairports.com/data/` (domínio público) | Coordenadas e metadados de SBCF (Confins, -19,6357 / -43,9669), SBBH (Pampulha) e heliportos de BH | Pontos; precisão variável | Snapshot atualizado diariamente | As coordenadas publicadas não são necessariamente o ponto exato de início da aproximação; conferir com a carta aeronáutica |
| 3 | Malha municipal e setores censitários | IBGE — `https://www.ibge.gov.br/geociencias/organizacao-do-territorio/malhas-territoriais.html` | Limites de municípios e setores censitários da RMBH | Polígonos; escala 1:25000 / 1:5000 | Censo 2022 (setores) | Setores censitários são unidades estatísticas, não bairros oficiais; geometrias grandes em área rural |
| 4 | População por setor censitário | IBGE — Sidra / tabelas do Censo 2022 (mesmo portal acima) | População residente e atributos socioeconômicos (renda, escolaridade) | Setor censitário | Censo 2022 | Desatualização entre censos; alguns atributos têm supressão por sigilo |
| 5 | (Opcional) Malha viária / hidrografia / uso do solo | OpenStreetMap via Geofabrik ou `osmnx`; ou IBGE | Contexto para os mapas | Linhas/polígonos | Snapshot recente | Tempo de download; generalização |

**Escolha de recorte temporal sugerida:** 5 a 7 dias consecutivos, incluindo um fim de semana. Se não der tempo de buscar histórico, usar 72 h de amostragem em tempo real (o script roda sozinho).

---

## 4. Preparação e tratamento dos dados

### (i) Limpeza e padronização
- Abrir o JSON do OpenSky e nomear as colunas do array de estados (`icao24, callsign, origin_country, time_position, last_contact, longitude, latitude, baro_altitude, on_ground, velocity, true_track, vertical_rate, sensors, geo_altitude, squawk, spi, position_source`).
- Remover linhas com latitude/longitude nulas e com `on_ground == True`.
- Filtrar aeronaves em **baixa altitude** (ex.: altitude barométrica entre 0 e 1.500 m ou 3.000 m) — é o recorte que representa aproximação/decolagem. Registrar o limiar escolhido e testar sensibilidade (1.000 / 1.500 / 3.000 m).
- Recortar pela bbox de interesse e deduplicar por `(icao24, time_position)`; padronizar `callsign` com `strip().upper()`.
- Converter epoch → `datetime` UTC e depois para `America/Sao_Paulo` (UTC-3). Classificar `periodo = "diurno"` (07:00–22:00) / `"noturno"` (22:00–07:00) — justificar o corte e citar que a OMS usa 23:00–07:00 como noite.
- Salvar sempre uma cópia cria em `01_raw_data/` e a versão tratada em `02_processed_data/`.

### (ii) Projeções e sistemas de coordenadas
- Coleta/armazenamento: **EPSG:4326** (WGS84, graus).
- Cálculos métricos (buffers, densidade, áreas): **EPSG:31983** (SIRGAS 2000 / UTM zona 23S, meridiano central −45°) — correto para BH (≈ 43,9°W). O uso anterior de EPSG:31985 (zona 25S) foi corrigido.
- Todo mapa final deve declarar o CRS na legenda ou nos metadados. Conferir que todas as camadas foram reprojetadas **antes** de `overlay`/`sjoin`.

### (iii) Geocodificação
- **Não é necessária** para este desenho: aeroportos e heliportos do OurAirports já vêm com latitude/longitude, e as malhas do IBGE já têm geometria.
- Se quiserem adicionar pontos de interesse (hospitais, escolas) com endereço, usar Nominatim (OSM) respeitando a política de uso (máx. 1 requisição/s, User-Agent identificando o projeto) e guardar os resultados em `02_processed_data/`.

### (iv) Integração de bases
- `gpd.sjoin(pontos, setores, predicate="within", how="left")` → contagem de overflights por setor censitário.
- `gpd.sjoin(pontos, municipios, predicate="within")` → agregação por município.
- Buffers (1 km / 2 km / 3 km) em torno dos pontos ou da linha de aproximação → `gpd.overlay(buffer, setores, how="intersection")` → calcular `area_intersecao / area_setor` e estimar população exposta proporcionalmente à área.
- `gpd.sjoin_nearest(pontos, heliportos, distance_col="dist_heliporto")` para o mapa de contexto (heliportos de BH).
- Atenção: `sjoin` exige CRSs iguais; conferir `gdf.crs` antes de cada operação.

---

## 5. Metodologia analítica

Implementar **pelo menos três** das técnicas abaixo (isso deixa o trabalho robusto sem ficar inviável em 8 dias):

1. **Análise exploratória espacial** — mapa de pontos dos rastros, histograma de altitude, distribuição por hora do dia, direção de aproximação (`true_track`).
2. **Densidade (Kernel KDE)** — grade regular sobre a bbox, `scipy.stats.gaussian_kde` (ou `QGIS → Heatmap`) com peso = tempo de permanência; gerar `GeoDataFrame` de contorno ou raster e plotar com `contextily` como fundo. Parâmetros: bandwidth de 1–2 km, célula de 250–500 m. **Testar 2 valores de bandwidth** e mostrar que o padrão é estável.
3. **Buffers / proximidade** — faixas de 1, 2 e 3 km a partir dos pontos de baixa altitude (ou da linha média de aproximação) para delimitar a área de influência.
4. **Overlays espaciais** — interseção das faixas com setores censitários para estimar população exposta (com peso pela fração de área intersectada).
5. **Hotspots (opcional, se sobrar tempo)** — Getis-Ord Gi* com PySAL (`esda.GetisOrd`) sobre a contagem de overflights por setor, para apontar agrupamentos estatisticamente significativos.

**Fórmulas/indicadores sugeridos:**
- `intensidade_setor = n_pontos_setor / area_setor_km2` (overflights por km² por dia).
- `pop_exposta = Σ (pop_setor × frac_area_intersecao)`.
- `razao_noturna = intensidade_noturna / intensidade_diurna` (por setor).
- `indice_vulnerabilidade` (se usar renda/escolaridade): padronizar variáveis 0–1 e tirar média — explicar ao público não técnico em uma frase.

**Validação rápida:** comparar a direção média dos rastros com a orientação da pista de Confins; se bater, é evidência de que a filtragem funcionou.

---

## 6. Resultados (produtos esperados)

- **Mapa 1 — Panorama:** rastros de baixa altitude + KDE + aeroportos (Confins e Pampulha) sobre fundo OSM.
- **Mapa 2 — Exposição populacional:** coropleta dos setores censitários por intensidade, com contorno das faixas de 1/2/3 km.
- **Mapa 3 — Dia × noite:** dois painéis lado a lado ou mapa da razão noturna.
- **Gráfico 1:** nº de overflights por hora do dia (barras, com faixa noturna destacada).
- **Gráfico 2:** altitude vs. distância ao aeroporto (dispersão ou boxplot por faixa de distância).
- **Tabela 1:** top 10 municípios/setores por população exposta e por intensidade.
- **Tabela 2:** resumo dos parâmetros (período, nº de voos, limiar de altitude, bandwidth, CRS).

Salvar tudo em `04_outputs/` com nomes padronizados: `mapa01_panorama.png`, `mapa02_exposicao.png`, `mapa03_dia_noite.png`, `fig01_horario.png`, `tab01_top_setores.csv`, etc. Incluir sempre **título, legenda, escala, norte, fonte e CRS**.

---

## 7. Implicações para políticas públicas

Estruturar o slide em três perguntas explícitas (o enunciado pede isso):

- **O que aprendemos?** A exposição ao tráfego aéreo não é uniforme: concentra-se em um corredor e atinge municípios que talvez não sejam os primeiros na pauta de discussão sobre Confins.
- **Por que isso importa?** Ruído é um determinante de saúde e de qualidade de vida; mapear a população exposta permite priorizar onde medir, onde regular e onde comunicar.
- **O que gestores poderiam fazer?**
  1. Instalar pontos de medição de ruído nos setores do topo da lista para validar o proxy com dB reais.
  2. Incluir o corredor aéreo como zona de atenção no zoneamento e no licenciamento de novos empreendimentos (especialmente habitação e escolas).
  3. Negociar com a concessionária/ANAC ajustes de procedimentos operacionais (trajetórias, horários) e ampliar a transparência com um painel público de voos.
  4. Priorizar ações de mitigação (isolamento acústico, arborização/barreiras, campanhas) combinando exposição **e** vulnerabilidade social.

---

## 8. Limitações e próximos passos

- ADS-B é uma amostra, não um censo: receptores têm cobertura desigual, especialmente em baixa altitude e em terreno acidentado.
- O mapa mostra **proxy de exposição** (presença de aeronave), não ruído medido em dB — falta validação com medições in loco.
- Janela temporal curta (5–7 dias) não captura sazonalidade, feriados ou condições meteorológicas extremas.
- Altitude barométrica ≠ altitude geométrica; ambos têm erro. `callsign` ausente impede separar voos comerciais de aviação geral/helicópteros em alguns casos.
- Dados de população são do Censo 2022; a RMBH cresceu desde então.
- Privacidade: publicar apenas agregados por setor/município, não trajetórias individuais completas associadas a pessoas.
- **Próximos passos:** ampliar a série temporal; cruzar com estações de ruído reais; modelar propagação sonora; integrar heliportos/hospitais; repetir o pipeline para Pampulha (SBBH) e comparar.

---

## 9. Reprodutibilidade

Estrutura criada nesta pasta:

```
Trabalho Orientado Geo/
├── PLANO_DO_PROJETO.md
├── COMO_EXECUTAR.md    # guia rápido de instalação e execução
├── QGIS.md             # como abrir camadas e projeto no QGIS
├── ARTIGO_CIENTIFICO.md / .docx / .pdf  # artigo completo com resultados e referências
├── requirements.txt
├── 01_raw_data/        # JSON/CSV baixados, sem edição
├── 02_processed_data/  # GeoPackages/CSV tratados e derivados
├── 03_scripts/         # config.py, 01_coleta.py, 02_limpeza.py,
│                       # 03_analise.py, 04_mapas.py, 05_limites.py,
│                       # 06_aeroportos.py, 07_imagens_email.py,
│                       # 08_exportar_qgis.py, 09_criar_projeto_qgis.py
├── 04_outputs/         # mapas, gráficos e tabelas finais
└── 05_web/server.py    # painel em :8765 e mapa ao vivo em :8765/realtime
```

Os cinco scripts já estão implementados e foram testados de ponta a ponta com
dados sintéticos (coleta → limpeza → KDE/buffers/joins → mapas). Os mapas usam
fundo Esri, que não exige API key.

Convenções:
- Nada de "salvar como" manual no meio do pipeline: cada etapa lê de uma pasta e escreve na seguinte.
- `requirements.txt` com `geopandas, shapely, pandas, numpy, scipy, requests, matplotlib, contextily, pysal, tqdm, jupyter`.
- `README.md` dentro de cada pasta explicando o que vai ali.
- Guardar um `config.py` com bbox, datas, limiares e CRS — assim mudar um parâmetro reexecuta tudo.
- No slide final de reprodutibilidade, mostrar a árvore de pastas em 1 linha e dizer "basta rodar os scripts em ordem".

---

## 10. Roteiro da apresentação (15 slides, ~20 min)

| # | Slide | Conteúdo | Tempo |
|---|-------|----------|-------|
| 1 | Capa | Título, grupo, curso, data | 0:30 |
| 2 | Problema e motivação | Por que ruído/voos em BH; notícia ou dado de contexto | 1:30 |
| 3 | Pergunta e hipóteses | Pergunta em destaque + H1/H2/H3 | 1:00 |
| 4 | Estado da arte (1) | Ruído e saúde; OMS/ICAO | 1:30 |
| 5 | Estado da arte (2) | ADS-B/OpenSky e lacuna de estudo em BH | 1:30 |
| 6 | Dados | Tabela enxuta: fonte / escala / limitação (5 bases) | 1:30 |
| 7 | Preparação | Limpeza, CRS, geocódigo (não aplicável), joins — 4 quadrantes | 1:30 |
| 8 | Metodologia | Pipeline em setas: coleta → limpeza → KDE → buffers → overlay | 1:30 |
| 9 | parâmetros | limiares, bandwidth, período, CRS (1 slide técnico curto) | 0:45 |
| 10 | Resultado 1 | Mapa panorama + KDE | 2:00 |
| 11 | Resultado 2 | Mapa de exposição + tabela top 10 | 2:00 |
| 12 | Resultado 3 | Dia × noite + gráfico horário | 1:30 |
| 13 | Implicações | O que aprendemos / por que importa / o que fazer | 2:00 |
| 14 | Limitações e próximos passos | 4 balas + seta "e agora?" | 1:00 |
| 15 | Reprodutibilidade e perguntas | Árvore de pastas + contato | 1:00 |

**Dica de narrativa para gestores não técnicos:** em cada slide de resultado, repita a frase "O que isso significa para a cidade?" antes de mostrar o mapa.

---

## 11. Cronograma enxuto (02 → 10/12)

| Data | Ação | Responsável |
|------|------|-------------|
| 02/12 (hoje) | Validar esta pergunta com o professor por e-mail; criar conta OpenSky (client_id/secret) | Grupo todo |
| 02–03/12 | Escrever `01_coleta.py`; baixar OurAirports e malhas IBGE; iniciar amostragem | P1 |
| 03–04/12 | `02_limpeza.py` + `config.py`; conferir CRS e filtros | P1 + P2 |
| 04–06/12 | `03_analise.py` (KDE, buffers, joins) e `04_mapas.py` | P2 |
| 05–06/12 | Estado da arte com referências e redação do texto dos slides | P3 |
| 07/12 | Integrar resultados + montar slides; enviar rascunho ao professor | P3 + P2 |
| 08–09/12 | Ajustes do feedback; checar reprodutibilidade (rerun do zero) | Grupo todo |
| 09/12 | Ensaio com cronômetro (20 min) | Grupo todo |
| 10/12 | Apresentação | Grupo todo |

**Divisão em 2 pessoas:** P1 cuida de dados+scripts e P2 de análise+mapas+slides (o estado da arte entra na carga do P2).

---

## 12. Riscos e mitigação

| Risco | Mitigação |
|-------|-----------|
| Não conseguir conta/OpenSky ou esgotar créditos | Usar `states/all` anônimo (400 créditos/dia, 1 crédito por chamada numa bbox pequena) ou a API `adsb.lol`; reduzir bbox e frequência |
| Poucos pontos em baixa altitude | Ampliar limiar para 3.000 m; usar tracks completos em vez de amostragem pontual; ampliar bbox |
| Dados insuficientes para KDE | Trocar KDE por coropleta de contagem por setor + buffers (ainda atende "overlays/proximidade") |
| Tempo curto | Manter 3 técnicas, não 5; reutilizar este plano como roteiro de slides |
| Mapa feio/sem contexto | Usar `contextily` (fundos OSM/Carto) e tema de cores simples (sequencial para intensidade, divergente para dia/noite) |

---

## 13. Próximos passos imediatos

1. Vocês aprovam (ou ajustam) a pergunta de pesquisa e as hipóteses — posso reescrever em versão final de slide.
2. ✅ Scripts gerados: `config.py`, `01_coleta.py` (OAuth2 + fallback `adsb.lol`), `02_limpeza.py`, `03_analise.py`, `04_mapas.py` e `requirements.txt`.
3. Baixar as malhas e a população do IBGE para `01_raw_data/` e rodar a coleta (guia em `COMO_EXECUTAR.md`).
4. Enviem um e-mail curto ao professor com a pergunta + fontes para validar metodologia (o enunciado incentiva isso).

---

### Fontes verificadas durante a elaboração
- Documentação oficial da API OpenSky (inclui exemplos Python e cotas): https://openskynetwork.github.io/opensky-api/rest.html
- OurAirports — downloads em domínio público: https://ourairports.com/data/
- IBGE — Malhas territoriais (municipal e setores censitários): https://www.ibge.gov.br/geociencias/organizacao-do-territorio/malhas-territoriais.html
- Coordenadas conferidas no OurAirports: Confins/SBCF = -19,635710, -43,966928; Pampulha/SBBH = -19,850740, -43,950316
- Atenção: SBPV é Porto Velho, não Pampulha — o código correto de Pampulha é SBBH.
