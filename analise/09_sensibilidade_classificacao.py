"""Sensibilidade dos resultados à classificação de AVC, dor torácica e dispneia.

O professor (email de 19/11/2026) questionou a classificação dessas três queixas como
prioridade média. Este script refaz as análises 07 e 08 e a simulação (plano sintético e
mapa real, sem VIR) em três cenários:

  atual            classificação do grupo (as três como média)
  avc_dor          AVC e dor torácica como alta
  avc_dor_dispneia AVC, dor torácica e dispneia como alta

Saídas:
  tabelas/sensibilidade_classificacao.csv
  figuras/fig_sensibilidade_classificacao.png
  tabelas/sensibilidade/<cenário>/  e  figuras/sensibilidade/<cenário>/  (cópias de 07 e 08)
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parent / "simulacao"))
import matplotlib.pyplot as plt  # noqa: E402
from comum import (FIGURAS, TABELAS, AZUL, LARANJA, CINZA, TEXTO_2,  # noqa: E402
                   estilo, ler_limpa)
from modelo import Cenario, gerar_chamados, simular, indicadores, p_empirico  # noqa: E402

CENARIOS = {
    "atual": [],
    "avc_dor": ["AVC", "DOR TORACICA"],
    "avc_dor_dispneia": ["AVC", "DOR TORACICA", "DISPNEIA"],
}
KDS = [1, 2, 3, 5]
REPS = 5


def rodar_analises(nome, extra):
    if not extra:
        return TABELAS
    env = dict(os.environ, TCC_ALTA_EXTRA=";".join(extra), TCC_CENARIO=nome)
    pasta = TABELAS / "sensibilidade" / nome
    pasta.mkdir(parents=True, exist_ok=True)
    shutil.copy(TABELAS / "bases_estimadas.csv", pasta)  # posição das bases (03_mapa)
    for s in ("07_densidade.py", "08_custo_reserva.py"):
        subprocess.run([sys.executable, str(AQUI / s)], env=env, check=True,
                       stdout=subprocess.DEVNULL)
    return TABELAS / "sensibilidade" / nome


def valor(tab, col_chave, chave, col_valor):
    linha = tab[tab[col_chave] == chave]
    return float(linha[col_valor].iloc[0]) if len(linha) else np.nan


def simulacao(prop_alta):
    """Ganho da reserva no plano sintético e no mapa real (sem VIR), por k_d e peso w."""
    out = {}
    for modo in ("plano", "mapa"):
        base = Cenario(dias=365.0, mapa=(modo == "mapa"))
        nao = base.prop[1] + base.prop[2]
        r = 1 - prop_alta
        for kd in KDS:
            c = base.com(kd=kd, prop=(prop_alta, r * base.prop[1] / nao, r * base.prop[2] / nao))
            custos = {"mais_proxima": [], "reserva": []}
            p = []
            for rep in range(REPS):
                ch = gerar_chamados(c, np.random.default_rng(1000 + rep))
                for pol in custos:
                    df = simular(c, pol, ch)
                    custos[pol].append(indicadores(df, (10, 20)))
                    if pol == "mais_proxima":
                        p.append(p_empirico(c, df, ch)["p_simulado"])
            for w in (10, 20):
                a = np.mean([x[f"custo_w{w}"] for x in custos["mais_proxima"]])
                b = np.mean([x[f"custo_w{w}"] for x in custos["reserva"]])
                out[f"{modo}_ganho_reserva_kd{kd:g}_w{w}_pct"] = 100 * (a - b) / a
            out[f"{modo}_p_kd{kd:g}_pct"] = 100 * np.mean(p)
    return out


NOMES = {"atual": "atual (22,5% alta)", "avc_dor": "+ AVC e dor torácica (26,7%)",
         "avc_dor_dispneia": "+ dispneia (31,9%)"}
CORES = {"atual": CINZA, "avc_dor": AZUL, "avc_dor_dispneia": LARANJA}


def figura(t):
    estilo()
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    for ax, w in zip(axs, (10, 20)):
        for _, r in t.iterrows():
            y = [r[f"mapa_ganho_reserva_kd{k:g}_w{w}_pct"] for k in KDS]
            ax.plot(KDS, y, "o-", color=CORES[r["cenario"]], label=NOMES[r["cenario"]])
        ax.axhline(0, color=TEXTO_2, lw=0.8)
        ax.set_xticks(KDS)
        ax.set_xlabel("fator de volume k_d")
        ax.set_title(f"Peso da prioridade alta w = {w}")
    axs[0].set_ylabel("ganho da reserva no custo (%)")
    axs[0].legend(title="classificação")
    fig.suptitle("Ganho da reserva no mapa real conforme a classificação de AVC, dor torácica "
                 "e dispneia\n(acima de zero: reservar compensa)", fontsize=11,
                 fontweight="bold", y=1.04)
    fig.savefig(FIGURAS / "fig_sensibilidade_classificacao.png")
    plt.close(fig)


def main():
    linhas = []
    for nome, extra in CENARIOS.items():
        print(f"Cenário {nome}...")
        pasta = rodar_analises(nome, extra)
        d = ler_limpa()
        d = d[~d["fora_area"]]
        if extra:
            d.loc[d["queixa"].isin(extra), "gravidade"] = "Alta"
        c = d.drop_duplicates("chamado")
        n_alta = int((c["gravidade"] == "Alta").sum())
        z = pd.read_csv(pasta / "densidade_zonas.csv")
        cr = pd.read_csv(pasta / "custo_reserva.csv")
        rl = pd.read_csv(pasta / "reserva_local.csv")
        hig = z[z["zona"] == "Higienópolis"].iloc[0]
        linha = {
            "cenario": nome,
            "queixas_movidas_para_alta": ", ".join(extra) if extra else "nenhuma",
            "chamados": len(c),
            "alta": n_alta,
            "alta_pct": 100 * n_alta / len(c),
            "alta_higienopolis": int(hig["alta"]),
            "dens_alta_km2_h_higienopolis": hig["dens_alta_km2_h"],
            "p_higienopolis_pct": hig["p_grave_na_ocupacao_pct"],
            "razao_limiar_w10": hig["razao_limiar_w10"],
            "alta_com_vtr01_ocupada": valor(rl, "indicador", "com a VTR 01 ocupada em outro chamado", "valor"),
            "dg_min": valor(cr, "situacao", "Δg pela primeira USB", "mediana_min"),
            "dn_min": valor(cr, "situacao", "Δn", "mediana_min"),
        }
        linha["regra_w10_vale"] = 10 * linha["p_higienopolis_pct"] / 100 * linha["dg_min"] > linha["dn_min"]
        linha.update(simulacao(linha["alta_pct"] / 100))
        linhas.append(linha)
    t = pd.DataFrame(linhas)
    t.round(3).to_csv(TABELAS / "sensibilidade_classificacao.csv", index=False)
    figura(t)
    print(t.T.to_string())


if __name__ == "__main__":
    main()
