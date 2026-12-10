"""Experimentos da Fase 1: valida a equação da seção 4.7 e monta a tabela-manual.

Saídas:
  tabelas/sim_validacao.csv   p simulado x p da fórmula, Δg, Δn e veredito por k_d
  tabelas/sim_politicas.csv   indicadores das três políticas por k_d
  tabelas/sim_manual.csv      melhor política por k_d x proporção de alta x ocupação x peso w
  figuras/fig_sim_plano.png       o plano simulado (bases, zonas, densidade)
  figuras/fig_sim_validacao.png   p simulado x fórmula e veredito da equação x simulação
  figuras/fig_sim_manual.png      mapas de calor da tabela-manual (w = 10)

Uso: python simulacao/experimentos.py [--rapido]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analise"))
from comum import (FIGURAS, TABELAS, AZUL, LARANJA, AQUA, CINZA, TEXTO_2,  # noqa: E402
                   estilo)
from modelo import (Cenario, gerar_chamados, simular, indicadores, p_empirico,  # noqa: E402
                    deltas, descrever_zonas, amostrar_pontos)

RAPIDO = "--rapido" in sys.argv
REPS = 3 if RAPIDO else 10
DIAS = 120.0 if RAPIDO else 365.0
KDS = [1, 1.5, 2, 3, 5, 7.5, 10]
PESOS = (5, 10, 20)
POLITICAS = ("mais_proxima", "reserva", "reserva_estrita")
INSTAVEL = 120.0   # resposta média acima disso (min) = fila explode, cenário instável

BASE = Cenario(dias=DIAS)


def rodar(c: Cenario, politicas, reps=REPS):
    """Mesmos chamados para todas as políticas (números aleatórios comuns)."""
    linhas, val = [], []
    for r in range(reps):
        ch = gerar_chamados(c, np.random.default_rng(1000 + r))
        for pol in politicas:
            df = simular(c, pol, ch)
            ind = indicadores(df, PESOS)
            ind.update(politica=pol, rep=r)
            linhas.append(ind)
            if pol == "mais_proxima":
                v = p_empirico(c, df, ch)
                v.update(deltas(df), rep=r)
                val.append(v)
    return pd.DataFrame(linhas), pd.DataFrame(val)


# ---------------------------------------------------------------------------
def fig_plano():
    c = BASE
    fig, ax = plt.subplots(figsize=(5.2, 5.2))
    pts = amostrar_pontos(c, 60_000, np.random.default_rng(3))
    h = ax.hist2d(pts[:, 0], pts[:, 1], bins=35, range=[[0, c.lado_km]] * 2,
                  cmap="Blues", cmin=1)
    g = np.linspace(0, c.lado_km, 400)
    gx, gy = np.meshgrid(g, g)
    b = np.asarray(c.bases)
    z = np.linalg.norm(np.stack([gx, gy], -1)[..., None, :] - b, axis=-1).argmin(-1)
    ax.contour(gx, gy, z, levels=[0.5, 1.5], colors=TEXTO_2, linewidths=1, linestyles="--")
    nomes = ["Base central (reservável)", "Base B", "Base C"]
    for (x, y), nome, cor in zip(c.bases, nomes, (LARANJA, AZUL, AZUL)):
        ax.scatter(x, y, s=120, marker="s", color=cor, edgecolor="white", zorder=3)
        ax.annotate(nome, (x, y), xytext=(0, -16), textcoords="offset points",
                    ha="center", va="top", fontsize=8.5, color=TEXTO_2,
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
    ax.set_xlim(0, c.lado_km), ax.set_ylim(0, c.lado_km)
    ax.set_aspect("equal"), ax.grid(False)
    ax.set_xlabel("x (km)"), ax.set_ylabel("y (km)")
    ax.set_title("Plano simulado: densidade de chamados e zonas das bases")
    fig.colorbar(h[3], ax=ax, shrink=0.75, label="chamados simulados por célula")
    fig.savefig(FIGURAS / "fig_sim_plano.png")
    plt.close(fig)


def validacao():
    pol_rows, val_rows = [], []
    for kd in KDS:
        c = BASE.com(kd=kd)
        pol, val = rodar(c, POLITICAS)
        pol["kd"], val["kd"] = kd, kd
        pol_rows.append(pol)
        val_rows.append(val)
        print(f"  k_d = {kd}: ok")
    pol = pd.concat(pol_rows)
    val = pd.concat(val_rows)

    resumo_pol = pol.groupby(["kd", "politica"]).mean(numeric_only=True).drop(columns="rep")
    resumo_pol["instavel"] = resumo_pol[["resp_alta_media", "resp_media_media",
                                         "resp_baixa_media"]].max(axis=1) > INSTAVEL
    resumo_pol.round(2).to_csv(TABELAS / "sim_politicas.csv")

    v = val.groupby("kd").mean(numeric_only=True).drop(columns="rep")
    custo = resumo_pol["custo_w10"].unstack()
    for w in PESOS:
        cw = resumo_pol[f"custo_w{w}"].unstack()
        v[f"equacao_reserva_vale_w{w}"] = w * v["p_simulado"] * v["dg_min"] > v["dn_min"]
        v[f"simulacao_reserva_vale_w{w}"] = cw["reserva"] < cw["mais_proxima"]
        v[f"ganho_reserva_pct_w{w}"] = 100 * (cw["mais_proxima"] - cw["reserva"]) / cw["mais_proxima"]
    v.round(4).to_csv(TABELAS / "sim_validacao.csv")

    # Figura: p simulado x fórmula; ganho da reserva x lado esquerdo - direito da equação
    fig, axs = plt.subplots(1, 3, figsize=(13, 4))
    ax = axs[0]
    ax.plot(v.index, 100 * v["p_formula_S_medio"], "-", color=CINZA, label="fórmula 1 − e^(−λS)")
    ax.plot(v.index, 100 * v["p_simulado"], "o", color=AZUL, label="simulação")
    ax.set_xlabel("fator de volume k_d"), ax.set_ylabel("p (%)")
    ax.set_title("(a) Chance de chegar um chamado grave\nenquanto a viatura central está fora")
    ax.legend()
    for w, cor in zip(PESOS, (AQUA, AZUL, LARANJA)):
        axs[1].plot(v.index, w * v["p_simulado"] * v["dg_min"] - v["dn_min"], "o--",
                    color=cor, label=f"w = {w}")
        axs[2].plot(v.index, v[f"ganho_reserva_pct_w{w}"], "o-", color=cor, label=f"w = {w}")
    for ax in axs[1:]:
        ax.axhline(0, color=TEXTO_2, lw=0.8)
        ax.set_xlabel("fator de volume k_d")
        ax.legend(title="peso da prioridade alta")
    axs[1].set_ylabel("w·p·Δg − Δn (min)")
    axs[1].set_title("(b) O que a equação prevê\n(acima de zero: reservar compensa)")
    axs[2].set_ylabel("ganho no custo ponderado (%)")
    axs[2].set_title("(c) O que a simulação mostra\n(acima de zero: reservar compensa)")
    fig.tight_layout()
    fig.savefig(FIGURAS / "fig_sim_validacao.png")
    plt.close(fig)
    return v, resumo_pol


def manual():
    pa0, oc0 = BASE.prop[0], BASE.ocup_media_min
    props = [0.10, pa0, 0.35, 0.50]
    ocups = [45.0, oc0, 120.0]
    linhas = []
    for kd in KDS:
        for pa in props:
            resto, nao = 1 - pa, BASE.prop[1] + BASE.prop[2]
            prop = (pa, resto * BASE.prop[1] / nao, resto * BASE.prop[2] / nao)
            for oc in ocups:
                if pa != pa0 and oc != oc0:
                    continue  # varia um fator de cada vez
                c = BASE.com(kd=kd, prop=prop, ocup_media_min=oc)
                pol, _ = rodar(c, ("mais_proxima", "reserva"), reps=max(3, REPS // 2))
                m = pol.groupby("politica").mean(numeric_only=True)
                for w in PESOS:
                    a, r = m.loc["mais_proxima", f"custo_w{w}"], m.loc["reserva", f"custo_w{w}"]
                    linhas.append({
                        "kd": kd, "prop_alta": pa, "ocupacao_min": oc, "w": w,
                        "custo_mais_proxima": a, "custo_reserva": r,
                        "ganho_reserva_pct": 100 * (a - r) / a,
                        "melhor_politica": "reserva" if r < a else "mais_proxima",
                        "ns_alta_mais_proxima_pct": m.loc["mais_proxima", "ns_alta_pct"],
                        "ns_alta_reserva_pct": m.loc["reserva", "ns_alta_pct"],
                        "ns_media_mais_proxima_pct": m.loc["mais_proxima", "ns_media_pct"],
                        "ns_media_reserva_pct": m.loc["reserva", "ns_media_pct"],
                        "instavel": max(m["resp_baixa_media"].max(), m["resp_alta_media"].max()) > INSTAVEL,
                    })
        print(f"  manual k_d = {kd}: ok")
    t = pd.DataFrame(linhas)
    t.round(2).to_csv(TABELAS / "sim_manual.csv", index=False)

    fig, axs = plt.subplots(1, 2, figsize=(11, 3.9), gridspec_kw={"wspace": 0.35})
    for ax, (col, rot, filtro) in zip(axs, [
            ("prop_alta", "proporção de chamados de prioridade alta", t["ocupacao_min"] == BASE.ocup_media_min),
            ("ocupacao_min", "ocupação média por atendimento (min)", t["prop_alta"] == BASE.prop[0])]):
        d = t[filtro & (t["w"] == 10)].pivot(index=col, columns="kd", values="ganho_reserva_pct")
        lim = max(abs(np.nanmin(d.values)), abs(np.nanmax(d.values)), 1)
        im = ax.imshow(d.values, cmap="RdBu", norm=TwoSlopeNorm(0, -lim, lim),
                       aspect="auto", origin="lower")
        ax.set_xticks(range(d.shape[1]), [f"{k:g}" for k in d.columns])
        ax.set_yticks(range(d.shape[0]),
                      [f"{x:.1%}".replace(".0%", "%").replace(".", ",") if col == "prop_alta" else f"{x:g}" for x in d.index])
        for i in range(d.shape[0]):
            for j in range(d.shape[1]):
                ax.text(j, i, f"{d.values[i, j]:+.0f}%", ha="center", va="center", fontsize=8,
                        color="white" if abs(d.values[i, j]) > 0.6 * lim else TEXTO_2)
        ax.set_xlabel("fator de volume k_d"), ax.set_ylabel(rot), ax.grid(False)
    axs[0].set_title(f"(a) Variando a proporção de alta\n(ocupação de {BASE.ocup_media_min:g} min)")
    axs[1].set_title(f"(b) Variando a ocupação\n({BASE.prop[0]:.1%} de prioridade alta)".replace(".", ","))
    fig.suptitle("Ganho da reserva sobre a viatura mais próxima (w = 10). "
                 "Azul: reservar compensa; vermelho: não compensa", y=1.04, fontsize=11,
                 fontweight="bold")
    fig.colorbar(im, ax=axs, shrink=0.8, label="ganho no custo ponderado (%)")
    fig.savefig(FIGURAS / "fig_sim_manual.png")
    plt.close(fig)
    return t


if __name__ == "__main__":
    estilo()
    z = descrever_zonas(BASE)
    print("Zonas do plano (área, fração dos chamados):\n", z.round(3).to_string(index=False))
    fig_plano()
    print("Validação da equação...")
    v, pol = validacao()
    print(v[["p_simulado", "p_formula_S_medio", "dg_min", "dn_min",
             "equacao_reserva_vale_w10", "simulacao_reserva_vale_w10",
             "ganho_reserva_pct_w10"]].round(3).to_string())
    print("Tabela-manual...")
    t = manual()
    print(t[t["w"] == 10].pivot_table(index=["prop_alta", "ocupacao_min"], columns="kd",
                                      values="ganho_reserva_pct").round(1).to_string())
