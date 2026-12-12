"""Experimentos da Fase 2: plano sintético x malha viária real, com e sem VIR.

Pergunta: a conclusão da Fase 1 (reservar a USB central quase nunca compensa) continua valendo
quando as bases ficam nas posições reais, a demanda segue o mapa observado e o tempo de viagem
vem da rota nas ruas?

Saídas:
  tabelas/sim_mapa.csv        indicadores por modo x regra da VIR x política x k_d
  tabelas/sim_mapa_ganho.csv  ganho da reserva sobre mais_proxima (w = 5, 10, 20)
  figuras/fig_sim_mapa.png    ganho da reserva no plano e no mapa

Uso: python simulacao/experimentos_mapa.py [--rapido]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analise"))
from comum import FIGURAS, TABELAS, AZUL, LARANJA, AQUA, CINZA, TEXTO_2, estilo  # noqa: E402
from modelo import Cenario, gerar_chamados, simular, indicadores  # noqa: E402

RAPIDO = "--rapido" in sys.argv
REPS = 3 if RAPIDO else 10
DIAS = 120.0 if RAPIDO else 365.0
KDS = [1, 2, 3, 5]
PESOS = (5, 10, 20)
POLITICAS = ("mais_proxima", "reserva")
REGRAS = ("sem_vir", "alta", "todas")
NOMES = {"sem_vir": "sem VIR", "alta": "VIR só alta", "todas": "VIR em todas"}
CORES = {"sem_vir": CINZA, "alta": LARANJA, "todas": AQUA}


def rodar():
    linhas = []
    for modo in ("plano", "mapa"):
        base = Cenario(dias=DIAS, mapa=(modo == "mapa"))
        for kd in KDS:
            for r in range(REPS):
                ch = gerar_chamados(base.com(kd=kd), np.random.default_rng(3000 + r))
                for regra in REGRAS:
                    for pol in POLITICAS:
                        df = simular(base.com(kd=kd, vir_regra=regra), pol, ch)
                        ind = indicadores(df, PESOS, medida="resposta_1o")
                        ind.update(modo=modo, kd=kd, regra=regra, politica=pol, rep=r,
                                   pct_zona_central=100 * (df["zona"] == 0).mean())
                        linhas.append(ind)
    return pd.DataFrame(linhas)


def ganho(med):
    out = []
    for (modo, kd, regra), g in med.groupby(["modo", "kd", "regra"]):
        g = g.set_index("politica")
        for w in PESOS:
            mp, rs = g.loc["mais_proxima", f"custo_w{w}"], g.loc["reserva", f"custo_w{w}"]
            out.append({"modo": modo, "kd": kd, "regra": regra, "w": w,
                        "ganho_reserva_pct": 100 * (mp - rs) / mp})
    return pd.DataFrame(out)


def figura(gan):
    estilo()
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, modo, tit in ((axs[0], "plano", "Plano sintético (Fase 1)"),
                          (axs[1], "mapa", "Malha viária real (Fase 2)")):
        for regra in REGRAS:
            s = gan[(gan["modo"] == modo) & (gan["regra"] == regra) & (gan["w"] == 10)].sort_values("kd")
            ax.plot(s["kd"], s["ganho_reserva_pct"], marker="o", color=CORES[regra], label=NOMES[regra])
        ax.axhline(0, color=TEXTO_2, lw=0.8)
        ax.set_title(f"{tit}\nganho da reserva, w = 10, primeiro recurso")
        ax.set_xlabel("k_d (multiplicador do volume de chamados)")
    axs[0].set_ylabel("% (positivo = reserva melhor)")
    axs[0].legend(frameon=False, fontsize=8.5)
    fig.text(0.99, 0.005, "Malha: dados © colaboradores do OpenStreetMap (ODbL)", ha="right",
             fontsize=7, color=TEXTO_2)
    fig.tight_layout()
    fig.savefig(FIGURAS / "fig_sim_mapa.png")
    plt.close(fig)


if __name__ == "__main__":
    res = rodar()
    med = res.drop(columns="rep").groupby(["modo", "regra", "politica", "kd"], as_index=False).mean()
    gan = ganho(med)
    med.round(3).to_csv(TABELAS / "sim_mapa.csv", index=False)
    gan.round(3).to_csv(TABELAS / "sim_mapa_ganho.csv", index=False)
    figura(gan)
    print(gan[gan["w"] == 10].pivot_table(index="kd", columns=["modo", "regra"],
                                          values="ganho_reserva_pct").round(2).to_string())
    print(med[(med["politica"] == "mais_proxima")].pivot_table(
        index="kd", columns=["modo", "regra"], values="resp_alta_media").round(2).to_string())
