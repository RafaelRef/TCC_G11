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
- Cada chamado tem prioridade alta, média ou baixa (22,5/36,1/41,4 % por padrão).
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
```

Não precisa da planilha da Hatzalá: os parâmetros já estão no código e vêm das tabelas do
repositório.

## Próximas fases

- **Fase 2: mapa da cidade.** Trocar o plano pela malha viária (OpenStreetMap) da região das
  bases e tempos de viagem por rota. Precisa liberar o acesso à rede do ambiente.
- **Fase 3: calibração com a base nova.** A base de 8/12/2026 (577 chamados, 140 dias) já
  calibra os parâmetros acima. Falta usar a distribuição espacial real
  (mapa de calor), taxas por faixa horária e ocupação por tipo de chamado.
