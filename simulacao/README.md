# Simulação (Fase 1: plano quadrado com dados sintéticos)

Responde à reunião de 2/12/2026: ir além da equação da seção 4.7 e testar a decisão de reservar
a viatura da área densa num modelo de simulação com agentes, começando num plano simples e
depois passando para o mapa da cidade.

## O modelo

- Plano de 7 × 7 km com três bases. A base central (análoga a Higienópolis) fica no centro da
  demanda; as outras duas ficam ao sul, a cerca de 3 km dela.
- Os chamados surgem como um processo de Poisson. A posição sorteada mistura uma normal em
  torno do centro (σ = 1,2 km) e uma parte uniforme (15 %), de modo que ~77 % caiam na zona
  da base central (nos dados reais, 439 de 574, ou 76 %).
- Cada chamado tem prioridade alta, média ou baixa (26,7/31,9/41,5 % por padrão; em AVC, dor torácica e dispneia, metade dos
  chamados é sorteada como alta).
- Cada ambulância é um agente: sai da base (1 min de preparo), viaja em linha reta a 15 km/h
  efetivos, fica na cena/transporte por um tempo lognormal e volta à base. A ocupação média de
  um atendimento local fica em 73 min, como nos dados. Uma viatura despachada de longe fica
  ocupada por mais tempo (ida e volta maiores).
- Sem viatura disponível, o chamado espera numa fila por prioridade e ordem de chegada.

Políticas comparadas:

| política | regra |
|---|---|
| `mais_proxima` | sempre a viatura livre mais próxima (regra atual) |
| `reserva` | a viatura central só vai a chamados de prioridade média/baixa se nenhuma outra estiver livre |
| `reserva_estrita` | a viatura central só atende prioridade alta; os demais esperam |

### VIR (viatura de intervenção rápida)

A VIR é um quarto agente, por padrão na base central (como na Hatzalá). Ela chega à cena mas
não transporta: a USB é sempre despachada. Fica na cena pelo próprio tempo de atendimento e, no
mínimo, até a USB chegar e receber o paciente (5 min de passagem, hipótese). Quando acionar a
VIR é escolhido em `Cenario.vir_regra`:

| regra | a VIR vai a |
|---|---|
| `sem_vir` | nenhum chamado (modelo original; resultados idênticos aos da Fase 1) |
| `alta` | chamados de prioridade alta |
| `alta_media` | chamados de prioridade alta e média |
| `todas` | qualquer chamado |

O tempo de resposta é medido de dois jeitos: até o primeiro recurso (`resposta_1o`) e até a
USB (`resposta`). Experimentos em `experimentos_vir.py`.

Indicadores: tempo de resposta (média e p90) por prioridade, nível de serviço (alta ≤ 10 min,
média ≤ 15, baixa ≤ 20; ajustável em `LIMITES_MIN`) e custo ponderado com w = 5, 10 e 20.

## Arquivos

```
modelo.py          simulador de eventos discretos e indicadores
experimentos.py    validação da equação e tabela-manual (≈ 5 min; --rapido para ≈ 1 min)
experimentos_vir.py  regras da VIR x políticas x k_d (≈ 30 s)
visualizacao.html  animação no navegador, com controles; abrir direto no navegador
```

Saídas de `experimentos.py`:

```
tabelas/sim_validacao.csv  p simulado x fórmula, Δg, Δn, veredito da equação x simulação
tabelas/sim_politicas.csv  indicadores das três políticas por k_d
tabelas/sim_manual.csv     melhor política por k_d x proporção de alta x ocupação x w
figuras/fig_sim_plano.png, fig_sim_validacao.png, fig_sim_manual.png
```

Saídas de `experimentos_vir.py`:

```
tabelas/sim_vir_validacao.csv  modelo (k_d = 1, regra "alta") x dados da Hatzalá
tabelas/sim_vir.csv            indicadores por regra x política x k_d
tabelas/sim_vir_ganho.csv      ganho da reserva sobre mais_proxima por regra x k_d x w
figuras/fig_sim_vir.png
```

## Como rodar

```bash
python simulacao/experimentos.py
python simulacao/experimentos_vir.py
python simulacao/experimentos_mapa.py
```

Não precisa da planilha da Hatzalá: os parâmetros já estão no código e vêm das tabelas do
repositório.

## Fase 2: malha viária real (OpenStreetMap)

`Cenario(mapa=True)` troca o plano pela região real das bases (caixa -23,62/-46,73 a
-23,50/-46,62, cerca de 11 × 13 km):

- **Bases** nas posições reais: Higienópolis (central, reservável), Jardins e Itaim.
- **Chamados** sorteados pela demanda observada em células de 500 m
  (`tabelas/mapa_demanda_500m.csv`; células com menos de 3 chamados entram somadas numa linha
  "outras" e são sorteadas uniformemente, para não expor endereços).
- **Tempo de viagem** pela rota mais rápida na malha viária (grafo dirigido, mão única
  respeitada), com velocidade-base por tipo de via (hipótese, `VEL_KMH` em `mapa.py`) e um fator
  único k = 1,06, calibrado para que a mediana do tempo de rota iguale a mediana do deslocamento
  observado (saída → cena, 470 deslocamentos de USB).
- **Zona** de cada chamado = base mais rápida pela rota.

Calibração (`tabelas/mapa_calibracao.csv`): a rota reduz o erro absoluto médio de 4,5 para
3,3 min em relação à linha reta, mas a correlação de postos com o observado não muda
(Spearman 0,49 nos dois). A posição da viatura no acionamento nem sempre é a base, o que limita
qualquer modelo base → ocorrência.

Resultado (`experimentos_mapa.py`): a conclusão da Fase 1 se mantém no mapa. A reserva da USB
central piora o custo ponderado sem VIR e com VIR só para alta; com VIR em todos os chamados o
ganho fica em torno de +1 %.

Arquivos:

```
mapa.py                  rede viária, rotas e grade de tempos
calibrar_mapa.py         calibra k com a planilha (não versionada) e gera a grade e a demanda
experimentos_mapa.py     plano x mapa, regras da VIR x políticas x k_d (≈ 1 min)
visualizacao_mapa.html   animação no navegador sobre o mapa real (tempo pela rota; trajeto desenhado em linha reta)
mapa/vias_bases.json.gz  vias de carro da região (recorte do extrato Geofabrik de 11/12/2026)
mapa/grade_tempos.npz    tempos de ida e volta por base em células de 250 m (já calibrados)
```

Dados da malha © colaboradores do OpenStreetMap, licença ODbL
(https://www.openstreetmap.org/copyright).

Limitações: velocidades-base são hipótese (sem dados de tráfego por horário); pontos sobre vias
expressas (marginais) podem ter rotas longas por causa dos acessos; volta à base suposta com o
mesmo tempo da ida.

## Próximas fases
- **Fase 3: calibração com a base nova.** A base de 8/12/2026 (577 chamados, 140 dias) já
  calibra os parâmetros acima. Falta usar a distribuição espacial real
  (mapa de calor), taxas por faixa horária e ocupação por tipo de chamado.
