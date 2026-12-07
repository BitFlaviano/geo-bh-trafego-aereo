# Como abrir o projeto no QGIS

## 1. Projeto pronto

Abra o arquivo:

```
04_outputs/qgis/projeto_qgis.qgz
```

Ele foi gerado com o Python do QGIS 4.2.3 e já vem com CRS **EPSG:31983**
(SIRGAS 2000 / UTM 23S), enquadramento inicial sobre a RMBH/Confins, estilos e
as seguintes camadas (de baixo para cima):

| Camada | O que mostra | Estilo |
|---|---|---|
| Delimitações (BH, RMBH, MG, Brasil) | contornos dos 4 níveis | roxo tracejado, sem preenchimento, com rótulo |
| Densidade KDE dos rastros | grade de densidade dos voos coletados | 5 classes de cor |
| Aeroportos brasileiros (OurAirports) | 7.135 aeroportos | pontos roxos pequenos |
| Trajetórias ADS-B reconstruídas | 49 linhas de voo | vermelho translúcido |
| Voos – mapa de calor | mesmos pontos com renderizador Heatmap | azul → vermelho |
| Voos por faixa de altitude | 201 observações reais | 4 classes (vermelho/laranja/ciano/azul), **ícones SVG de avião** girados pelo rumo |

Os GeoPackages de origem estão na mesma pasta (`04_outputs/qgis/`) e usam
caminhos relativos no projeto. Se o QGIS não encontrar uma camada, use
`Layer → Add Layer → Add Vector Layer` e selecione o `.gpkg` correspondente.

## 2. Dados ao vivo dentro do QGIS (caminho recomendado)

O projeto `projeto_qgis.qgz` **já vem com duas camadas ao vivo** configuradas:
**AO VIVO - Brasil (verde, 15 s)** e **AO VIVO - RMBH (verde, 15 s)**. Elas usam
aviões **verdes**, bem visíveis, e estão com **atualização automática a cada
15 s** (`ReloadData`). As camadas antigas de 02–06/12 foram renomeadas como
"Histórico ... (desligado)" e vêm **desligadas por padrão** — se você vir aviões
vermelhos/laranjas/azuis, é a camada histórica, não os dados em tempo real.
Basta abrir o projeto com o servidor rodando — não é preciso adicionar nada.

Enquanto o servidor do painel estiver rodando, ele grava estes arquivos a cada
15 segundos:

```
04_outputs/qgis/voos_ao_vivo_todas.geojson
04_outputs/qgis/voos_ao_vivo_bh.geojson
04_outputs/qgis/voos_ao_vivo_rmbh.geojson
04_outputs/qgis/voos_ao_vivo_mg.geojson
04_outputs/qgis/voos_ao_vivo_brasil.geojson
```

No QGIS:

1. `Layer → Add Layer → Add GeoJSON Layer`.
2. Em **Source → File**, selecione um dos arquivos acima — por exemplo
   `voos_ao_vivo_brasil.geojson` (o que traz mais aviões).
3. Clique em **Add**. O GeoJSON é WGS84; o QGIS reprojeta automaticamente para
   o CRS do projeto (EPSG:31983).
4. Renomeie a camada para "Voos ao vivo".
5. Para atualizar manualmente, use **⟳ Atualizar voos** na barra de ferramentas
   (botão instalado por `03_scripts/12_botao_atualizar_qgis.py`), ou `F5`
   (visualização → Atualizar), ou botão direito na camada → **Reload**. Além
   disso, as duas camadas ao vivo têm recarga automática a cada 15 s.

### Alternativa por URL (sem parâmetro de consulta)

Se preferir carregar por rede, use uma URL limpa (o QGIS 4 às vezes não aceita
`?limite=`):

```
http://localhost:8765/geojson/todas.geojson
http://localhost:8765/geojson/rmbh.geojson
http://localhost:8765/geojson/mg.geojson
http://localhost:8765/geojson/brasil.geojson
```

Em outro computador da rede, troque `localhost` por `192.168.3.89`. Essas URLs
respondem com `application/json`, compatível com o driver GeoJSON do QGIS.

Atenção: se a camada aparecer vazia, recarregue-a. O servidor(cacheia as
consultas e pode devolver zero aviões por alguns segundos enquanto renova os
dados.

Atributos disponíveis: `icao24`, `callsign`, `altitude_m`, `altitude_ft`,
`velocidade_kmh`, `rumo`, `fonte`, `companhia`, `origem`, `destino`,
`internacional` e `dentro`.

Para estilizar, copie o estilo da camada "Voos por faixa de altitude" do
projeto (botão direito → **Copy Style**, depois **Paste Style** na camada ao
vivo) ou aplique **Heatmap** com peso:

```
CASE WHEN "altitude_m" <= 1500 THEN 1 WHEN "altitude_m" <= 5000 THEN 0.7 ELSE 0.4 END
```

Para ter o calor também no QGIS, adicione a mesma URL uma segunda vez, vá em
`Properties → Symbology` e escolha **Heatmap**. Use como peso a expressão:

```
CASE WHEN "altitude_m" <= 1500 THEN 1 WHEN "altitude_m" <= 5000 THEN 0.7 ELSE 0.4 END
```

## 3. Regenerando as camadas após nova coleta

Depois de acumular mais amostras em `01_raw_data/`:

```powershell
python 03_scripts/02_limpeza.py
python 03_scripts/07_imagens_email.py     # opcional: refaz as figuras
python 03_scripts/08_exportar_qgis.py     # refaz os GeoPackages
& "C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" 03_scripts/09_criar_projeto_qgis.py
```

O último comando recria `projeto_qgis.qgz` com todos os estilos.

## 4. Observação importante

A amostragem em tempo real captou apenas voos em cruzeiro (acima de 1500 m).
Se quiser analisar aproximações e decolagens, será necessário usar o modo
histórico do OpenSky com conta gratuita (`01_coleta.py --modo historico`) e
rodar novamente a cadeia acima.
