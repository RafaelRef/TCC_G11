"""Sensibilidade dos resultados à fração de casos graves das queixas mistas.

AVC, dor torácica e dispneia são queixas genéricas: só parte dos casos é grave. A classificação
do grupo (analise/comum.py, FRACAO_GRAVE) sorteia 50 % desses chamados como prioridade alta.
Este script mostra quanto os resultados dependem dessa fração e do sorteio:

  1. fração de 0 %, 25 %, 50 %, 75 % e 100 % (sorteio fixo): refaz 07 e 08 e a simulação
     (plano sintético e mapa real, sem VIR);
  2. fração de 50 % com 20 sorteios diferentes: variação de p, Δg e Δn só por causa do sorteio.

Saídas:
  tabelas/sensibilidade_classificacao.csv   item 1
  tabelas/sensibilidade_sorteio.csv         item 2 (um sorteio por linha)
  tabelas/sensibilidade/<cenário>/          tabelas de 07 e 08 de cada cenário
  figuras/fig_sensibilidade_classificacao.png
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
from comum import (FIGURAS, FRACAO_GRAVE, TABELAS, AZUL, LARANJA, CINZA, TEXTO_2,  # noqa: E402
                   estilo, ler_limpa)
from modelo import Cenario, gerar_chamados, simular, indicadores, p_empirico  # noqa: E402

FRACOES = [0.0, 0.25, 0.5, 0.75, 1.0]
SORTEIOS = 20
KDS = [1, 2, 3, 5]
REPS = 5
MISTAS = list(FRACAO_GRAVE)


def rodar_analises(nome, fracao=None, semente=None):
    """Roda 07 e 08 num cenário e devolve a pasta das tabelas."""
    pasta = TABELAS / "sensibilidade" / nome
    pasta.mkdir(parents=True, exist_ok=True)
    shutil.copy(TABELAS / "bases_estimadas.csv", pasta)  # posição das bases (03_mapa)
    env = dict(os.environ, TCC_CENARIO=nome)
    if fracao is not None:
        env["TCC_FRACAO_GRAVE"] = str(fracao)
    if semente is not None:
        env["TCC_SEMENTE"] = str(semente)
    for s in ("07_densidade.py", "08_custo_reserva.py"):
        subprocess.run([sys.executable, str(AQUI / s)], env=env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return pasta


def valor(tab, col_chave, chave, col_valor):
    linha = tab[tab[col_chave] == chave]
    return float(linha[col_valor].iloc[0]) if len(linha) else np.nan


def indicadores_reais(pasta):
    z = pd.read_csv(pasta / "densidade_zonas.csv")
    cr = pd.read_csv(pasta / "custo_reserva.csv")
    rl = pd.read_csv(pasta / "reserva_local.csv")
    hig = z[z["zona"] == "Higienópolis"].iloc[0]
    r = {
        "alta_higienopolis": int(hig["alta"]),
        "dens_alta_km2_h_higienopolis": hig["dens_alta_km2_h"],
        "p_higienopolis_pct": hig["p_grave_na_ocupacao_pct"],
        "alta_com_vtr01_ocupada": valor(rl, "indicador", "com a VTR 01 ocupada em outro chamado", "valor"),
        "dg_min": valor(cr, "situacao", "Δg pela primeira USB", "mediana_min"),
        "dn_min": valor(cr, "situacao", "Δn", "mediana_min"),
    }
    r["regra_w10_vale"] = 10 * r["p_higienopolis_pct"] / 100 * r["dg_min"] > r["dn_min"]
    return r


def simulacao(prop):
    """Ganho da reserva no plano sintético e no mapa real (sem VIR), por k_d e peso w."""
    out = {}
    for modo in ("plano", "mapa"):
        base = Cenario(dias=365.0, mapa=(modo == "mapa"), prop=prop)
        for kd in KDS:
            c = base.com(kd=kd)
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


def figura(t):
    estilo()
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    cores = dict(zip(FRACOES, [CINZA, "#9cc3ee", AZUL, "#f2a27f", LARANJA]))
    for ax, w in zip(axs, (10, 20)):
        for _, r in t.iterrows():
            y = [r[f"mapa_ganho_reserva_kd{k:g}_w{w}_pct"] for k in KDS]
            f = r["fracao_grave_mistas"]
            ax.plot(KDS, y, "o-", color=cores[f], lw=2.5 if f == 0.5 else 1.5,
                    label=f"{f:.0%}" + (" (adotada)" if f == 0.5 else ""))
        ax.axhline(0, color=TEXTO_2, lw=0.8)
        ax.set_xticks(KDS)
        ax.set_xlabel("fator de volume k_d")
        ax.set_title(f"Peso da prioridade alta w = {w}")
    axs[0].set_ylabel("ganho da reserva no custo (%)")
    axs[0].legend(title="casos graves em AVC,\ndor torácica e dispneia", fontsize=8.5)
    fig.suptitle("Ganho da reserva no mapa real conforme a fração de casos graves das queixas "
                 "mistas\n(acima de zero: reservar compensa)", fontsize=11, fontweight="bold",
                 y=1.04)
    fig.savefig(FIGURAS / "fig_sensibilidade_classificacao.png")
    plt.close(fig)


def main():
    base = ler_limpa()
    base = base[~base["fora_area"]].drop_duplicates("chamado")
    n = len(base)
    mista = base["queixa"].isin(MISTAS)
    alta_fixa = ((base["gravidade"] == "Alta") & ~mista).sum() / n
    baixa = (base["gravidade"] == "Baixa").sum() / n
    frac_mista = mista.sum() / n

    linhas = []
    for f in FRACOES:
        nome = f"fracao_{int(round(100 * f)):03d}"
        print(f"Fração {f:.0%}...")
        pasta = rodar_analises(nome, fracao=f)
        prop_alta = alta_fixa + f * frac_mista
        linha = {"fracao_grave_mistas": f, "chamados": n,
                 "chamados_mistos": int(mista.sum()),
                 "alta_pct_esperada": 100 * prop_alta}
        linha.update(indicadores_reais(pasta))
        linha.update(simulacao((prop_alta, 1 - prop_alta - baixa, baixa)))
        linhas.append(linha)
    t = pd.DataFrame(linhas)
    t.round(3).to_csv(TABELAS / "sensibilidade_classificacao.csv", index=False)
    figura(t)

    print(f"Sorteios com fração de 50 % ({SORTEIOS})...")
    sort = []
    for s in range(1, SORTEIOS + 1):
        pasta = rodar_analises("sorteio", fracao=0.5, semente=s)
        r = indicadores_reais(pasta)
        r["semente"] = s
        sort.append(r)
    shutil.rmtree(TABELAS / "sensibilidade" / "sorteio", ignore_errors=True)
    shutil.rmtree(FIGURAS / "sensibilidade" / "sorteio", ignore_errors=True)
    s = pd.DataFrame(sort)
    s.to_csv(TABELAS / "sensibilidade_sorteio.csv", index=False)

    print(t.T.to_string())
    print("\nSorteios (fração 50 %):")
    print(s.drop(columns="semente").describe().loc[["mean", "min", "max"]].round(2).to_string())


if __name__ == "__main__":
    main()
