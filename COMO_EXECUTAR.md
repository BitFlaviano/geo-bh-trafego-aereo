# Como executar o projeto (guia rápido)

## 1. Instalar dependências

Na raiz da pasta:

```powershell
python -m pip install -r requirements.txt
```

## 2. Baixar as bases de apoio

Coloque os arquivos em `01_raw_data/`:

1. **OurAirports**: `https://ourairports.com/data/` → baixe `airports.csv` (domínio público).
2. **IBGE — setores censitários e população**: `https://www.ibge.gov.br/geociencias/organizacao-do-territorio/malhas-territoriais.html`
   - malha de setores censitários (Censo 2022);
   - tabela de população por setor (código + população).
3. **IBGE — municípios**: mesma página, malha municipal (opcional, para a tabela por município).

Dica: o nome dos arquivos deve conter `setor` (malha), `populacao` (CSV de população) e `municip` (malha municipal). Os scripts procuram por esses padrões — veja `03_scripts/config.py`.

## 3. Coletar os rastros

Teste rápido (sem salvar nada):

```powershell
python 03_scripts/01_coleta.py --modo teste
```

Coleta contínua (72 h, uma amostra a cada 4 min — cabe na cota anônima do OpenSky):

```powershell
python 03_scripts/01_coleta.py --modo sampling --duracao-h 72 --intervalo 240
```

Se vocês criarem conta gratuita no OpenSky, defina as variáveis de ambiente e rode o modo histórico (busca voos de chegada/partida em Confins + trajetórias):

```powershell
$env:OPENSKY_CLIENT_ID = "seu_client_id"
$env:OPENSKY_CLIENT_SECRET = "seu_client_secret"
python 03_scripts/01_coleta.py --modo historico
```

> Autenticação do OpenSky é OAuth2 (`client credentials`). Crie o client em
> https://opensky-network.org/my-opensky/account. A documentação oficial com
> exemplos Python está em https://openskynetwork.github.io/opensky-api/rest.html

Plano B sem conta: `python 03_scripts/01_coleta.py --modo adsblol --intervalo 300`.

## 4. Processar e gerar os produtos

```powershell
python 03_scripts/02_limpeza.py
python 03_scripts/11_calcular_agl.py   # altura sobre o terreno (MDE aberto)
python 03_scripts/03_analise.py
python 03_scripts/04_mapas.py
python 03_scripts/05_limites.py   # só se quiser atualizar os limites do mapa web
python 03_scripts/06_aeroportos.py  # só se quiser atualizar a base de aeroportos
python 03_scripts/07_imagens_email.py  # figuras com os dados coletados
python 03_scripts/08_exportar_qgis.py  # GeoPackages para o QGIS
```

Para abrir tudo no QGIS, siga o guia em `QGIS.md`.

Resultados em `02_processed_data/` (camadas tratadas) e `04_outputs/` (mapas, gráficos e tabelas).

## 5. Ajustes mais comuns

Tudo em `03_scripts/config.py`:

| O que quer mudar | Parâmetro |
|---|---|
| Área de estudo | `BBOX` |
| Altura máxima do filtro de "baixa altitude" | `ALTITUDE_MAX_M` |
| Limites de dia/noite | `INICIO_DIA`, `INICIO_NOITE` |
| Resolução e suavização do KDE | `KDE["celula_m"]`, `KDE["largura_banda_m"]` |
| Distâncias dos buffers | `BUFFERS_M` |
| Calcular hotspots Getis-Ord Gi* | `CALCULAR_HOTSPOTS = True` |

Depois de mudar qualquer parâmetro, reexecute os scripts 02 → 03 → 04.

## 6. Painel web (opcional)

Para acompanhar tudo pelo navegador, sem instalar nada além do Python:

```powershell
python 05_web/server.py
```

Abra `http://localhost:8765` (painel) ou **`http://localhost:8765/realtime`** (mapa de BH com os aviões se movendo).

O painel recarrega sozinho a cada 30 s e mostra:

- número de amostras coletadas e horário da última;
- galeria com os mapas/gráficos de `04_outputs/`;
- prévia das tabelas CSV;
- links para o plano, o guia e os cinco scripts.

No mapa em tempo real, os aviões são atualizados a cada 15 s sem recarregar a
página: cada ícone SVG gira conforme o rumo do voo e a cor indica a altitude
(vermelho = até 1500 m, laranja = até 5000 m, azul = cruzeiro).

Há dois **sliders de altitude** (mínima e máxima, de 0 a 13.000 m), o atalho
"Até 1500 m" e o filtro **"Somente voos internacionais"**. Todos agem na hora,
sem esperar a atualização automática. O botão "Centralizar em Confins" leva o
mapa ao aeroporto.

### Consulta SQL

A caixa **Consulta SQL** executa `SELECT` de verdade sobre os aviões presentes
naquele instante (adsb.lol + amostra do OpenSky). Aceita tanto SQL padrão
quanto a forma curta dos exemplos:

```
SELECT * FROM voos WHERE id = 'TAM8071'
select * from id = 'tam8071'
select * from altitude > 1500
SELECT * FROM voos WHERE internacional = 1
SELECT * FROM voos WHERE dentro LIKE '%mg%'
```

Tabela: `voos`. Colunas: `id`, `icao24`, `callsign`, `altitude` (m),
`velocidade` (m/s), `rumo` (graus), `lat`, `lon`, `fonte`, `companhia`,
`origem`, `destino`, `pais_origem`, `pais_destino`, `internacional` (0/1) e
`dentro` (ids das delimitações). A comparação de textos ignora maiúsculas.
São permitidos apenas `SELECT` (sem INSERT/UPDATE/DELETE/DROP etc.) e no
máximo 500 linhas por consulta. O resultado aparece em tabela e **filtra o
mapa** para mostrar somente os aviões retornados; use **Limpar** para voltar.

A consulta usa **a mesma delimitação selecionada no mapa**. Isso é importante:
na visão "Todas" só entram as aeronaves perto de BH; ao selecionar MG ou
Brasil, a consulta passa a abranger a área ampliada. Por exemplo,
`select * from voos where altitude < 2000` pode retornar 0 em "Todas" e dezenas
de resultados em "Brasil". O rodapé do resultado informa a área consultada.

A caixa **Gráficos sobre o mapa** tem:

- botão **🔥 Calor**: liga um mapa de calor Leaflet com a densidade dos aviões
  visíveis (peso maior para voos de baixa altitude);
- **barras** com a quantidade de aeronaves por faixa de altitude;
- **rosca** com internacionais × domésticos × sem rota (usa o cruzamento com ADSBdb);
- **linha** com o histórico de aviões visíveis nas últimas leituras.

Todos os gráficos são atualizados a cada 15 s com o mesmo conjunto filtrado do
mapa. No celular eles começam ocultos — use **Mostrar/ocultar** para abrir.

A caixa **Delimitações** mostra contagens e permite expandir a visualização para
cada nível: **Belo Horizonte**, **RMBH**, **Minas Gerais**, **Brasil** ou **Todas**.
Ao clicar, o contorno correspondente é desenhado em roxo, o mapa enquadra a área
e apenas os aviões dentro dela permanecem. **Os aeroportos da área também são
mostrados como pontos roxos** (com nome e código no popup) e a quantidade
aparece no painel. O contorno de Belo Horizonte fica sempre visível como
referência.

Quando **Minas Gerais** ou **Brasil** são selecionados, o servidor amplia a
consulta do OpenSky para toda a área (cache de 15/30 min) para trazer os voos
de fato sobre o estado/país — e não apenas os que passam perto de BH. Isso
consome créditos extras da API: evite alternar entre as opções várias vezes
seguidas. Para o Brasil, são exibidos os aeroportos relevantes (grandes,
médios e com serviço regular) para não desenhar milhares de pontos.

Os limites vêm do OpenStreetMap (ODbL) e os aeroportos do OurAirports (domínio
público); os caches ficam em `02_processed_data/limites_regiao.json` e
`02_processed_data/aeroportos_brasil.csv`, gerados por `05_limites.py` e
`06_aeroportos.py`.

Ao clicar num avião, o popup e o painel lateral mostram **de onde vem e para onde
vai** o voo: o servidor cruza o callsign com a API aberta **ADSBdb** e devolve
aeroporto de origem, aeroporto de destino, companhia, modelo e matrícula da
aeronave. O painel deixa explícito que se trata da **rota prevista pelo callsign**,
não do ponto real de partida/chegada. As consultas ficam em cache por 12 h para
não sobrecarregar a API e são feitas em segundo plano com espaçamento mínimo de
1,5 s — por isso o filtro internacional pode levar alguns segundos até mostrar
todos os voos (a classificação usa o país de origem diferente do país de destino).

Os dados do OpenSky vêm da amostra mais recente gravada
pela coleta contínua — o painel não faz chamadas extras à API, para não estourar
a cota diária.

É somente leitura: rodar os scripts 02/03/04 atualiza o painel automaticamente.
Para encerrar o servidor, pressione `Ctrl+C` no terminal onde ele foi iniciado.

### Acesso pela rede local

O servidor escuta em `0.0.0.0:8765`, então outras pessoas na mesma rede podem
abrir o painel pelo IP da máquina que está rodando o servidor:

```
http://192.168.3.89:8765/realtime
```

O IP acima é o da máquina onde este projeto foi montado (rede Wi-Fi). Se mudar
de rede,execute `ipconfig` no Windows e use o IPv4 da interface ativa. O próprio
servidor imprime os IPs disponíveis ao iniciar.

Se o Windows bloquear o acesso, libere a porta uma vez com **PowerShell como
administrador**:

```powershell
netsh advfirewall firewall add rule name="GeoBH Painel 8765" dir=in action=allow protocol=TCP localport=8765
```

A regra já foi criada nesta máquina. Cuidado: o painel é **somente leitura**, mas
qualquer pessoa na rede poderá ver os mapas, consultar os dados e executar as
consultas SQL. Não exponha a porta à internet (roteador/firewall externo).

## Solução de problemas

- **"Nenhum JSON em 01_raw_data"** → rode a coleta primeiro.
- **Poucos pontos de baixa altitude** → aumente `ALTITUDE_MAX_M` para 3000 ou use `--modo historico`.
- **Sem população nos resultados** → confira se o CSV de população tem colunas com código do setor e população; os nomes aceitos estão em `config.py` (`CODIGOS_SETOR`, `NOMES_POPULACAO`).
- **Mapa sem fundo** → o script usa tiles Esri (sem API key). Se a rede bloquear, os mapas ainda saem com fundo branco.
- **Erro de cota / 429** → aumente `--intervalo` ou reduza `--duracao-h`. Cota anônima: 400 chamadas/dia; com conta: 4000/dia.
