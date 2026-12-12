# Amostragem de rastros ADS-B na Região Metropolitana de Belo Horizonte: viabilidade de um pipeline aberto e limites para inferir exposição ao ruído aeronáutico

**Autor:** Flaviano Sousa Porto  
**Instituição:** Puc Minas - Campus Lourdes 
**Orientador(a):** Rafael Mazoni  
**Trabalho Orientado Geo — Análise Geoespacial Aplicada a Problemas Urbanos**  
**Versão revisada:** 06/12/2026

---

## Resumo

Este artigo avalia a viabilidade de um pipeline aberto de geoprocessamento para investigar a exposição ao tráfego aéreo na Região Metropolitana de Belo Horizonte (RMBH). A pergunta original — quais municípios e setores censitários são mais expostos a sobrevoos de baixa altitude nas rotas de Confins (SBCF) e como essa exposição varia entre dia e noite — **não pôde ser respondida com a amostra obtida**, e esse é o principal resultado do estudo. Foram gravados 543 arquivos JSON de vetores de estado do OpenSky até 06/12/2026, dos quais 327 continham estados; após limpeza restaram 432 observações válidas e 106 trajetórias reconstruídas, todas de aeronaves em cruzeiro (altitude barométrica mediana de 11.277,6 m; altura sobre o terreno mediana de 10.308,5 m, calculada com modelo digital de elevação aberto). Nenhuma observação apresentou altura sobre o terreno inferior a 1.500 m ou 450 m. A reprojeção foi corrigida para SIRGAS 2000 / UTM 23S (EPSG:31983). O pipeline inclui uma API HTTP que publica GeoJSON e permite consultas SQL somente leitura, além de um projeto QGIS com camadas de atualização automática. Conclui-se que a infraestrutura é reprodutível e útil para vigilância exploratória, mas que inferir exposição ao ruído exige amostragem de aproximações/decolagens, validação acústica e integração censitária não realizadas nesta versão.

**Palavras-chave:** ADS-B; ruído aeronáutico; RMBH; OpenSky; altura sobre o terreno; geoprocessamento aberto.

---

## Abstract

This paper assesses the feasibility of an open geospatial pipeline to investigate exposure to air traffic in the Belo Horizonte Metropolitan Region (Brazil). The original research question — which municipalities and census tracts are most exposed to low-altitude overflights on Confins Airport (SBCF) approach and departure paths, and how exposure varies between day and night — **could not be answered with the sample obtained**, which is the main finding. By 06 December 2026, 543 JSON files of OpenSky state vectors had been collected, 327 of which contained states; cleaning yielded 432 valid observations and 106 reconstructed trajectories, all of them cruise-phase tracks (median barometric altitude 11,277.6 m; median above-ground level 10,308.5 m, estimated with an open digital elevation model). No observation had an AGL below 1,500 m or 450 m. The projection was corrected to SIRGAS 2000 / UTM zone 23S (EPSG:31983). The pipeline includes an HTTP API serving GeoJSON and read-only SQL queries, plus a QGIS project with auto-refreshing layers. The infrastructure is reproducible and useful for exploratory surveillance, but inferring noise exposure requires approach/departure sampling, acoustic validation and census integration, none of which were accomplished here.

**Keywords:** ADS-B; aircraft noise; Belo Horizonte; OpenSky; above-ground level; open geospatial pipeline.

---

## 1 Introdução

O ruído de aeronaves é um impacto ambiental urbano relevante, associado a distúrbios do sono e a efeitos cardiovasculares (WHO, 2018). Em Belo Horizonte, o Aeroporto Internacional Tancredo Neves (SBCF, Confins) opera a cerca de 40 km do centro, enquanto o Aeroporto Carlos Drummond de Andrade (SBBH, Pampulha) está dentro do município. Debates sobre ampliação e uso do solo no entorno aeroportuário tornam legítimo perguntar onde, quando e a que altura os aviões passam sobre a RMBH.

### 1.1 Pergunta e hipóteses

**Pergunta de pesquisa.** Quais municípios e setores censitários da RMBH são mais expostos a sobrevoos de baixa altitude nas rotas de chegada e partida de SBCF, e como essa exposição se distribui entre dia e noite?

**Hipóteses.** H1: a exposição forma corredor alinhado à pista, alcançando Lagoa Santa, São José da Lapa, Vespasiano e o norte de BH. H2: a intensidade difere entre diurno e noturno. H3: parte da população exposta está em setores de maior vulnerabilidade social.

### 1.2 Objetivos

**Objetivo geral.** Avaliar a viabilidade de um pipeline aberto de coleta, tratamento, análise e publicação de rastros ADS-B na RMBH, identificando seus limites para inferir exposição ao ruído.

**Objetivos específicos.** (i) coletar rastros ADS-B em fontes abertas; (ii) padronizar observações e estimar altura sobre o terreno; (iii) integrar aeroportos, delimitações e rotas; (iv) aplicar densidade kernel e faixas de distância como análise exploratória; (v) publicar os dados em API com consulta SQL; (vi) entregar resultados reprodutíveis em QGIS.

---

## 2 Estado da arte

### 2.1 Saúde, normas e mapeamento de ruído

A WHO (2018) recomenda valores-guia de **Lden 45 dB e Lnight 40 dB** para ruído de aeronaves e associa a exposição crônica a efeitos adversos. A ICAO (2008) recomenda a *Abordagem Equilibrada*: redução na fonte, procedimentos operacionais, planejamento do uso do solo e monitoramento. No Brasil, o RBAC nº 161 (Resolução ANAC nº 281/2013) exige o Plano de Zoneamento de Ruído (PEZR), composto por curvas de 85, 80, 75, 70 e 65 dB(DNL). A concessionária do SBBH publicou PEZR atualizado em 2024 e relatórios de monitoramento — portanto, a afirmação de que "não existe mapa aberto" seria imprecisa para a Pampulha; para SBCF, a existência e o acesso a esses documentos ainda precisam ser verificados. Este trabalho não comparou seus resultados com curvas oficiais, o que é uma limitação.

Estudos empíricos mostram efeitos diversos: Petri *et al.* (2021), com 517 moradores de Pisa, associaram o ruído noturno (incremento de 5 dB(A)) à pressão diastólica, com destaque para o ruído ferroviário, não apenas aeroportuário; Ganić *et al.* (2021) compararam níveis medidos em dois povoados próximos ao aeroporto de Belgrado com limites legais, sem inferência de saúde; Jacuzzi *et al.* (2024) construíram um fluxo de trabalho em SIG com mapa dasimétrico da população exposta a ruído militar — referência metodológica próxima ao overlay censitário previsto aqui.

### 2.2 ADS-B e OpenSky no mapeamento de ruído

Schäfer *et al.* (2014) apresentaram a rede OpenSky e seu potencial de pesquisa. Gagliardi *et al.* (2017) demonstraram que dados ADS-B podem testar e redesenhar estratégias de gestão de ruído no aeroporto de Pisa. Dekoninck (2020), no 8º OpenSky Symposium, correlacionou eventos acústicos com trajetórias OpenSky. Hardell e Polishchuk (2022) usaram trajetórias OpenSky com modelos BADA e IMPACT para estimar benefícios acústicos de aproximações contínuas — **ruído modelado, não medido**. Li *et al.* (2026) estimaram exposição fina em Heathrow; Cebrián Gómez e Banitsas (2026) aplicaram ADS-B a ruído de helicópteros em Zurique e, em trabalho paralelo (2026b), ao caso de Cannes com NORAH2. Rindfleisch *et al.* (2024) validaram modelos de ruído para arribadas no SFO com AEDT. Em conjunto, esses trabalhos mostram que posição, altitude e horário são insumos legítimos, mas que a conversão em decibéis depende de modelos ou medições.

### 2.3 Rastros para risco operacional

Vincent-Boulay e Marsden (2025) propuseram uma abordagem geoespacial para modelar fatores de risco no espaço aéreo com ADS-B; Dong *et al.* (2024/2025) planejaram trajetórias de VANTs usando ADS-B transmitido por essas aeronaves, sem analisar conflito com tráfego tripulado. Esses estudos indicam que o mesmo rastro pode servir a segurança operacional, mas não autorizam inferir risco de colisão a partir da amostra deste artigo.

### 2.4 Experiência brasileira

Carvalho Júnior *et al.* (2012) estudaram incômodo em Brasília (p. 59–81); posteriormente, Carvalho *et al.* (2022) propuseram metodologia de cálculo da população exposta usando setores censitários e QGIS — antecedente direto da hipótese H3. Carvalho *et al.* (2014) propuseram zona de tampão definida por curva de ruído compatível com NBR 10151 (p. 316–328), o que **não equivale** a um buffer geométrico de 1–3 km; aqui os buffers são apenas faixas exploratórias de distância. Barrozo *et al.* (2023) trataram do ruído no SBBH/Pampulha, aeroporto distinto de SBCF. Pereira (2011) analisou a reconfiguração cultural metropolitana BH–Confins, sem discutir ruído. Barbosa (2016) tratou de barreiras acústicas em Congonhas, tema afastado do geoprocessamento de rastros. Vogiatzis e Rémy (2014) mapearam strategicamente o ruído em Herakleion e são aqui citados como exemplo de mapeamento normativo.

### 2.5 Síntese e lacuna

| Trabalho | Dados | Objetivo | Resultado | Relação |
|---|---|---|---|---|
| Gagliardi *et al.* (2017) | ADS-B Pisa | Gestão de ruído | ADS-B útil à estratégia | Antecedente direto |
| Dekoninck (2020) | OpenSky + acústico | Eventos de ruído | Correlação observada | Aqui falta o acústico |
| Hardell & Polishchuk (2022) | OpenSky + BADA/IMPACT | CDO | Ruído **modelado** | Corrige nossa leitura anterior |
| Li *et al.* (2026) | ADS-B + sensores | Exposição em Heathrow | Alta resolução | Referência de resolução |
| Vincent-Boulay & Marsden (2025) | ADS-B | Risco no espaço aéreo | Modelo geoespacial | Outro uso do rastro |
| Carvalho *et al.* (2022) | Setores + QGIS | População exposta | Metodologia | Antecedente de H3 |
| Barrozo *et al.* (2023) | SBBH | Ruído local | PEZR/percepção | Complementar, outro aeroporto |
| **Este artigo** | OpenSky + OurAirports + OSM + ADSBdb | Testar pipeline aberto | Amostra só de cruzeiro | Integração e API |

A contribuição é a integração reprodutível, não uma técnica nova, e o **reconhecimento explícito dos limites da amostra**.

---

## 3 Materiais e métodos

### 3.1 Área e projeção

A área é a RMBH, com recorte aproximado entre 20,6°S–19,3°S e 44,7°W–43,1°W. Confins: −19,635710; −43,966928; elevação de campo **2.721 ft (829 m)** segundo OurAirports. Pampulha: −19,850740; −43,950316. Coleta em EPSG:4326; cálculos métricos em **SIRGAS 2000 / UTM 23S, EPSG:31983** (meridiano central −45°). A versão anterior deste trabalho usou EPSG:31985 (zona 25S, meridiano −33°), que deformava distâncias e áreas; o erro foi corrigido e todos os produtos refeitos.

### 3.2 Fontes e filtros

| Base | Finalidade | Filtro aplicado | Limitação |
|---|---|---|---|
| OpenSky `/states/all` | Posição, altitude barométrica, rumo | bbox da RMBH; 240 s; 400 créditos/dia no modo anônimo | Anônimo vê só estados atuais (10 s); OAuth2 para contas novas |
| adsb.lol | Complemento ao vivo | raio ≤ 250 NM | Nenhuma observação desta fonte entrou na amostra processada |
| OurAirports `airports.csv` | Aeroportos | `iso_country == 'BR'`, tipos large/medium/small; exclui heliportos e aeródromos fechados | 5.753 registros; 394 em MG, 9 na RMBH, 2 em BH |
| Open-Meteo Elevation | MDE para AGL | 80 coordenadas por requisição | AGL aproximada: barométrica menos terreno |
| ADSBdb | Origem/destino previstos | cache 12 h | Rota programada, não trecho real |
| OSM/Nominatim | Delimitações | geometrias simplificadas | Licença ODbL; limite aproximado |
| Esri World Street Map | Fundo dos mapas | atribuição © Esri | Uso gráfico |

O uso não acadêmico/operacional do OpenSky está sujeito aos termos do serviço; esta pesquisa é acadêmica e não operacional.

### 3.3 Coleta e amostra

Foram gravados **543 arquivos JSON** até 06/12/2026; **327** continham vetores de estado, totalizando **497 estados brutos**. Após remoção de nulos, aeronaves em solo e duplicatas, restaram **432 observações válidas** e **106 trajetórias**. A amostra processada é integralmente do OpenSky (`opensky_states`), sem contribuições do adsb.lol. Das 1.080 consultas esperadas em 72 h com intervalo de 240 s, apenas parte foi registrada, em razão de reinícios do coletor, limites de cota e falhas de conexão; o coletor passou a tratar timeouts sem interromper a execução.

### 3.4 Altura sobre o terreno e limiares

A altitude do ADS-B é barométrica, referida ao nível do mar. Como Confins está a 829 m, uma aeronave a 1.500 m de altitude barométrica está a apenas cerca de 670 m do solo. Para aproximar a exposição, calculou-se **AGL = altitude barométrica − elevação do terreno** com MDE aberto. AGL mediana foi 10.308,5 m (mínimo 5.419,5 m); nenhuma observação ficou abaixo de 1.500 m ou de 450 m AGL. Isso era esperado dado o esquema de amostragem: a 120–140 kt, um intervalo de 240 s separa pontos de ~16 km, produzindo no máximo um ou dois pontos por procedimento de pouso. O corte diurno 07:00–22:00 foi adotado como aproximação operacional; a NBR 10151 e o RBAC 161 devem definir os períodos na versão definitiva.

### 3.5 Técnicas

Foram aplicadas estatística descritiva, KDE com kernel gaussiano (Silverman, 1986; banda de 2 km), faixas de distância de 1/2/3 km, `overlay` e classificação por contenção em polígonos. Getis-Ord Gi* (Getis & Ord, 1992) ficou implementado como opção, mas **não foi executado**. A densidade de pontos amostrados depende do esquema de amostragem e não representa diretamente intensidade de tráfego; por isso os mapas são descritos como exploratórios.

### 3.6 API aberta e engenharia de software

O servidor em Python publica `/`, `/realtime`, `/api/status`, `/api/aircraft`, `/api/geojson`, `/geojson/{limite}.geojson`, `/api/boundaries`, `/api/airports`, `/api/route` e `/api/sql`. A consulta SQL roda em SQLite em memória com autorizador somente-leitura e limite de 500 linhas; colunas textuais usam `COLLATE NOCASE`. A coluna `altitude` é barométrica; `agl_m` está disponível apenas no produto processado (a amostra ao vivo não traz MDE). O projeto QGIS tem oito camadas, duas com recarga automática de 15 s e símbolos SVG de avião.Detalhes operacionais de rede (IP, firewall, exposição de porta) foram removidos desta versão por não serem pertinentes ao artigo.

### 3.7 Reprodutibilidade

As pastas `01_raw_data` a `05_web` e os scripts `01` a `11` permitem refazer coleta, limpeza, AGL, aeroportos, figuras, GeoPackages, projeto QGIS e exportação do artigo. O projeto `04_outputs/qgis/projeto_qgis.qgz` usa EPSG:31983.

---

## 4 Resultados

### 4.1 Amostra

O processamento gerou 432 observações válidas e 106 trajetórias entre 02 e 06/12/2026. Altitude barométrica: 6.347,5–13.716,0 m (mediana 11.277,6 m). AGL: 5.419,5–13.040,0 m (mediana 10.308,5 m). **Zero** observações com AGL ≤ 1.500 m ou ≤ 450 m. A tabela a seguir discrimina a origem das observações.

| Fonte | Observações processadas | Percentual |
|---|---|---|
| OpenSky (`opensky_states`) | 432 | 100% |
| adsb.lol | 0 | 0% |

### 4.2 Padrão espacial

A maior densidade amostrada ocorreu a cerca de 45 km a **oeste-sudoeste de Confins** (aproximadamente −19,73; −44,39), não no corredor de aproximação. Esse padrão reflete a amostragem de aeronaves em cruzeiro e não deve ser lido como exposição da população. A Figura 1 mostra os rastros e a densidade; a Figura 2, as trajetórias e delimitações.

**Figura 1.** Rastros ADS-B coletados e densidade kernel sobre a RMBH. Arquivo: `04_outputs/mapa01_rastros_reais.png`. Elaborado pelo autor (2026).

**Figura 2.** Trajetórias reconstruídas e delimitações de BH/RMBH. Arquivo: `04_outputs/mapa02_trajetorias_delimitacoes.png`. Elaborado pelo autor (2026).

### 4.3 Perfil altimétrico

A Figura 3 mostra a distribuição horária e a Figura 4 a relação altitude–distância a Confins. Mesmo próximos ao aeroporto, os pontos permanecem acima de 6 km de altitude barométrica. Não há evidência amostral de fases de subida ou aproximação.

**Figura 3.** Distribuição horária dos rastros coletados. Arquivo: `04_outputs/fig01_distribuicao_horaria.png`. Elaborado pelo autor (2026).

**Figura 4.** Altitude barométrica versus distância a Confins. Arquivo: `04_outputs/fig02_altitude_distancia.png`. Elaborado pelo autor (2026).

### 4.4 Aeroportos e delimitações

Dos 5.753 aeroportos brasileiros do filtro, 394 estão em Minas Gerais, 9 na RMBH e 2 no município de Belo Horizonte. Na API ao vivo, as contagens de aeronaves variam por delimitação; em um teste foram 28 em "Todas", 103 em MG e 197 no Brasil. Aeroportos e aeronaves são conjuntos distintos e não devem ser confundidos.

### 4.5 Rotas

O cruzamento com ADSBdb retornou rotas coerentes: TAM3186 (CGH→FOR), AAL974 (GIG→JFK), GLO7627 (MVD→NAT) e TAM8071 (FRA→GRU). Trata-se da rota programada pelo callsign, não da perna real da aeronave.

### 4.6 Consulta SQL

A API permite, por exemplo, `SELECT * FROM voos WHERE altitude < 2000` e `SELECT * FROM voos WHERE agl_m < 1500`. Na amostra processada, nenhuma linha satisfaz o segundo critério. Comandos de escrita são rejeitados. A coluna `altitude` é barométrica — interpretá-la como altura sobre o solo seria erro.

### 4.7 Painel e QGIS

O painel integra aviões SVG, mapa de calor, barras por altitude, rosca internacional/doméstico e histórico temporal. O projeto QGIS reúne oito camadas e duas camadas ao vivo com atualização automática. Esses produtos são de engenharia de dados e são aqui relatados como infraestrutura de apoio, não como resultado substantivo.

---

## 5 Discussão

A pergunta de pesquisa não foi respondida: não há observações de baixa altitude, logo não é possível indicar municípios/setores mais expostos a aproximações em Confins nem comparar dia e noite. H1, H2 e H3 permanecem **não testadas**. O resultado "nenhuma observação abaixo de 1.500 m" é uma consequência previsível do desenho amostral (240 s, modo "estados atuais", cruzeiro), e **não** uma descoberta sobre cobertura de receptores.

A comparação com a literatura corrigida é esclarecedora. Dekoninck (2020) correlacionou trajetórias com eventos acústicos medidos; Hardell e Polishchuk (2022) **modelaram** o ruído de CDO com BADA/IMPACT, sem medições — portanto a afirmação de que "combinaram OpenSky com medições" estava errada. Gagliardi *et al.* (2017) e Li *et al.* (2026) mostram que ADS-B é insumo legítimo, mas demandam validação. Como não medimos dB, este trabalho permanece no nível do proxy.

No cenário brasileiro, Carvalho *et al.* (2022) oferecem o antecedente metodológico para H3: população exposta por setores censitários em QGIS. Nossa etapa equivalente foi implementada, mas não executada por ausência dos arquivos locais do IBGE. Carvalho *et al.* (2014) definem zona de tampão por curva de ruído, não por buffer geométrico; nossos buffers de 1–3 km são apenas faixas exploratórias. Barrozo *et al.* (2023) tratam do SBBH, a 40 km de Confins, e seus PEZR/relatórios de 2024 deveriam ser confrontados com qualquer mapa de exposição futuro.

Para gestores, o painel responde perguntas operacionais sobre tráfego em tempo real, mas não substitui o PEZR do RBAC 161 nem os limiares Lden 45 / Lnight 40 da WHO. O próximo passo é usar a interface Trino do OpenSky — gratuita para pesquisadores qualificados e adequada a séries históricas longas — em vez de supor que o REST fornece anos de histórico: usuários autenticados têm apenas ~1 h de vetores, `tracks` cobre 30 dias e `/flights` consome muito mais créditos. A autenticação de contas novas é OAuth2.

---

## 6 Limitações e próximos passos

1. **Desenho amostral:** 240 s e modo "estados atuais" não captam aproximações; usar Trino/histórico.
2. **AGL aproximada:** altitude barométrica menos MDE; validar com altura geométrica e estações.
3. **Sem população exposta:** não executamos o overlay censitário; "pipeline completo" não é afirmação sustentável.
4. **Sem ruído medido:** nenhum dB; comparar futuramente com curvas 85/80/75/70/65 dB(DNL) do PEZR e limiares da WHO.
5. **Densidade dependente da amostragem:** não inferir intensidade real de tráfego.
6. **Delimitações simplificadas:** substituir por malhas IBGE definitivas.
7. **Escopo:** PPP e mobilidade aérea são contextos; o tema central é metodológico.

---

## 7 Conclusão

Foi construído e documentado um pipeline aberto e reprodutível para coletar, tratar, analisar e publicar rastros ADS-B na RMBH, com API GeoJSON/SQL, projeto QGIS e figuras derivadas de 432 observações reais. A correção do sistema de coordenadas para EPSG:31983, o cálculo de AGL com MDE e a descrição transparente do esquema de amostragem são partes do resultado. A pergunta sobre exposição a sobrevoos de baixa altitude permanece sem resposta — e o artigo declara isso explicitamente. Avançar exige histórico via Trino, overlay censitário, campanha acústica e confronto com o PEZR/RBAC 161. O valor entregue é a infraestrutura auditável e a delimitação honesta do que ela pode e não pode responder.

---

## Referências

ADSB.LOL. *ADS-B live data API*. Disponível em: https://api.adsb.lol/. Acesso em: 06 dez. 2026.

ADSBDB. *ADSBdb API — callsign and aircraft lookup*. Disponível em: https://api.adsbdb.com/. Acesso em: 06 dez. 2026.

ANAC. *Resolução ANAC nº 281, de 22 de novembro de 2013 — RBAC nº 161*. Brasília: ANAC, 2013.

BARROZO, S. C. P.; ASSIS, E. S.; VALADARES, V. M. Considerações preliminares para a abordagem do ruído aeroportuário do SBBH/PLU em vizinhança lindeira. In: *ENCAC*, 17., 2023.

CARVALHO JÚNIOR, E. B.; GARAVELLI, S. L.; MAROJA, A. M. Análise dos efeitos do ruído aeronáutico em zonas residenciais circunvizinhas ao Aeroporto Internacional de Brasília. *Journal of Transport Literature*, v. 6, n. 4, p. 59–81, 2012. DOI: 10.1590/s2238-10312012000400004.

CARVALHO, E. B.; GARAVELLI, S. L.; BARROS, A. M. *et al.* Methodological proposal for the calculation of population exposed to aeronautical noise. *Journal of Engineering Research*, 2022. DOI: 10.22533/at.ed.3172242226104.

CARVALHO, L. A.; SLAMA, J. G.; NASSI, C. D. A complementary metric to define a buffer zone in brazilian airports. *Journal of Transport Literature*, v. 8, n. 4, p. 316–328, 2014. DOI: 10.1590/2238-1031.jtl.v8n4a12.

CEBRIÁN GÓMEZ, M. G.; BANITSAS, K. A. A methodology for conditioning ADS-B helicopter trajectories for noise and emissions assessment. *Aerospace*, v. 13, n. 7, 567, 2026. DOI: 10.3390/aerospace13070567.

CEBRIÁN GÓMEZ, M. G.; BANITSAS, K. A. *NORAH2 noise mapping with OpenSky data: the case of Cannes*. *Aerospace*, v. 13, n. 1, 37, 2026b.

CONCESSIONÁRIA DO AEROPORTO DE BELO HORIZONTE/PAMPULHA. *Plano de Zoneamento de Ruído — PEZR*, 2024. [Confirmar URL oficial na versão final].

DEKONINCK, L. Detecting and correlating aircraft noise events below ambient noise levels using OpenSky tracking data. In: *8th OpenSky Symposium*, *Proceedings*, v. 59, n. 1, p. 13, 2020. DOI: 10.3390/proceedings2020059013.

DONG, C.; ZHANG, Y.; JIA, Z. *et al.* Three-dimension collision-free trajectory planning of UAVs based on ADS-B information in low-altitude urban airspace. *Chinese Journal of Aeronautics*, v. 38, n. 2, 2025 (publicado online em 2024). DOI: 10.1016/j.cja.2024.08.001.

GAGLIARDI, P.; FREDIANELLI, L.; SIMONETTI, D. *et al.* ADS-B system as a useful tool for testing and redrawing noise management strategies at Pisa Airport. *Acta Acustica united with Acustica*, v. 103, p. 543–551, 2017. DOI: 10.3813/aaa.919083.

GANIĆ, E.; IVOŠEVIĆ, J.; MIRKOVIĆ, B. D. *et al.* Impact of aircraft noise on communities near Belgrade airport. *PROMET — Traffic & Transportation*, v. 33, n. 3, p. 323–335, 2021. DOI: 10.7307/ptt.v33i3.3692.

GETIS, A.; ORD, J. K. The analysis of spatial association by use of distance statistics. *Geographical Analysis*, v. 24, n. 3, p. 189–206, 1992.

HARDELL, H.; POLISHCHUK, T. Evaluation of the noise benefits from performing CDO in TMA using OpenSky data. *OpenSky Symposium*, 2022. DOI: 10.3390/engproc2022028015.

IBGE. *Malhas territoriais*. Rio de Janeiro: IBGE. Disponível em: https://www.ibge.gov.br/geociencias/organizacao-do-territorio/malhas-territoriais.html. Acesso em: 06 dez. 2026.

ICAO. *Guidance on the Balanced Approach to Aircraft Noise Management*. Doc 9829. Montréal: ICAO, 2008. [Conferir edição mais recente].

JACUZZI, G.; KUEHNE, L. M.; HARVEY, A. *et al.* Population health implications of exposure to pervasive military aircraft noise pollution. *Journal of Exposure Science & Environmental Epidemiology*, 2024. DOI: 10.1038/s41370-024-00670-1.

LI, Y.; FU, X.; ZHANG, H. *et al.* A fine-grained aircraft noise exposure estimation method: a case study of London Heathrow Airport. *Environmental Monitoring and Assessment*, v. 198, art. 1309, 16 nov. 2026. DOI: 10.1007/s10661-026-16137-9.

OPEN-METEO. *Elevation API*. Disponível em: https://open-meteo.com/en/docs/elevation-api. Acesso em: 06 dez. 2026.

OPENSKY NETWORK. *REST API documentation*. Disponível em: https://openskynetwork.github.io/opensky-api/rest.html. Acesso em: 06 dez. 2026.

OPENSTREETMAP CONTRIBUTORS. *OpenStreetMap data*. Licença ODbL. Disponível em: https://www.openstreetmap.org/copyright. Acesso em: 06 dez. 2026.

OURAIRPORTS. *Open data downloads*. Domínio público. Disponível em: https://ourairports.com/data/. Acesso em: 06 dez. 2026.

PEREIRA, G. A. S. *De Belo Horizonte a Confins: a reconfiguração espacial metropolitana e a tipicidade do lugar*. Dissertação (Mestrado) — Universidade Federal de Uberlândia, 2011. DOI: 10.14393/ufu.di.2011.104.

PETRI, D.; LICITRA, G.; VIGOTTI, M. A. *et al.* Effects of exposure to road, railway, airport and recreational noise on blood pressure and hypertension. *IJERPH*, v. 18, n. 17, 2021. DOI: 10.3390/ijerph18179145.

QGIS DEVELOPMENT TEAM. *QGIS Desktop User Guide*, versão 4.2.3. Disponível em: https://docs.qgis.org/. Acesso em: 06 dez. 2026.

RINDFLEISCH, T. C.; ALONSO, J. J.; JACKSON, D. C. *et al.* A large-scale validation study of aircraft noise modeling for airport arrivals. *The Journal of the Acoustical Society of America*, v. 155, n. 3, p. 1928–1949, 2024. DOI: 10.1121/10.0025276.

SCHÄFER, M.; STROHMEIER, M.; LENDERS, V.; MARTINOVIC, I.; WILHELM, W. Bringing up OpenSky: a large-scale ADS-B sensor network for research. In: *IPSN*, 2014. p. 83–94.

SILVERMAN, B. W. *Density Estimation for Statistics and Data Analysis*. London: Chapman & Hall, 1986.

VINCENT-BOULAY, N.; MARSDEN, C. C. A geospatial approach to modeling airspace risk factors. *Journal of Open Aviation Science*, v. 3, n. 1, 2025. DOI: 10.59490/joas.2025.7402.

VOGIATZIS, K. E.; RÉMY, N. Strategic noise mapping of Herakleion: the aircraft noise impact as a factor of the International Airport relocation. *Noise Mapping*, v. 1, n. 1, p. 15–31, 2014. DOI: 10.2478/noise-2014-0003.

WORLD HEALTH ORGANIZATION. *Environmental noise guidelines for the European Region*. Copenhagen: WHO Regional Office for Europe, 2018.

---

## Apêndice A — Comandos de reprodução

```powershell
python 03_scripts/01_coleta.py --modo sampling --duracao-h 72 --intervalo 240
python 03_scripts/02_limpeza.py
python 03_scripts/11_calcular_agl.py
python 03_scripts/05_limites.py
python 03_scripts/06_aeroportos.py
python 03_scripts/07_imagens_email.py
python 03_scripts/08_exportar_qgis.py
& "C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" 03_scripts/09_criar_projeto_qgis.py
python 03_scripts/10_exportar_artigo.py
python 05_web/server.py
```

## Apêndice B — Estrutura da pasta de reprodutibilidade

```
01_raw_data/     JSON brutos e airports.csv
02_processed_data/  GPKGs com AGL, limites e aeroportos
03_scripts/      scripts 01 a 11
04_outputs/      figuras, tabelas e subpasta qgis/
05_web/          servidor do painel
```
