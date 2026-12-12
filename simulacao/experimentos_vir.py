"""Experimentos com a VIR: compara as regras de acionamento da VIR e o efeito na reserva.

Pergunta: quando a VIR entra no modelo, (a) quanto melhora a resposta aos chamados de alta
prioridade em cada regra de acionamento e (b) a reserva da USB central passa a valer mais
ou menos a pena?

Regras da VIR (Cenario.vir_regra): sem_vir, alta, alta_media, todas.
Políticas de despacho das USB: mais_proxima e reserva (ver modelo.py).
Tempo de resposta medido de dois jeitos:
  1o   chamado -> chegada do primeiro recurso (VIR ou USB)
  usb  chamado -> chegada da USB (quem transporta)

Saídas:
  tabelas/sim_vir_validacao.csv   modelo (k_d = 1, regra "alta") x dados da Hatzalá
  tabelas/sim_vir.csv             indicadores por regra x política x k_d (média das réplicas)
  tabelas/sim_vir_ganho.csv       ganho da reserva sobre mais_proxima por regra x k_d x w
  figuras/fig_sim_vir.png         resposta à alta e ganho da reserva por regra

Uso: python simulacao/experimentos_vir.py [--rapido]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analise"))
from comum import FIGURAS, TABELAS, AZUL, LARANJA, AQUA, CINZA, TEXTO_2, estilo  # noqa: E402
from modelo import Cenario, gerar_chamados, simular, indicadores, VIR_REGRAS  # noqa: E402

RAPIDO = "--rapido" in sys.argv
REPS = 3 if RAPIDO else 10
DIAS = 120.0 if RAPIDO else 365.0
KDS = [1, 2, 3, 5, 7.5]
PESOS = (5, 10, 20)
POLITICAS = ("mais_proxima", "reserva")
REGRAS = tuple(VIR_REGRAS)
NOMES = {"sem_vir": "sem VIR", "alta": "VIR só alta", "alta_media": "VIR alta + média",
         "todas": "VIR em todas"}
CORES = {"sem_vir": CINZA, "alta": LARANJA, "alta_media": AZUL, "todas": AQUA}

BASE = Cenario(dias=DIAS)


def extras(df: pd.DataFrame) -> dict:
    a = df[df["pri"] == 0]
    ambas = df[df["vir"]]
    return {"pct_alta_com_vir": 100 * a["vir"].mean(),
            "pct_vir_chega_antes": 100 * (ambas["resposta_vir"] < ambas["resposta"] - 1e-9).mean()
            if len(ambas) else np.nan,
            "dif_mediana_abs_min": (ambas["resposta"] - ambas["resposta_vir"]).abs().median()
            if len(ambas) else np.nan,
            "pct_alta_com_vir_ocupada": 100 * a["vir_ocupada"].mean()}


def rodar():
    linhas = []
    for kd in KDS:
        for r in range(REPS):
            # mesmos chamados para todas as regras e políticas (números aleatórios comuns)
            ch = gerar_chamados(BASE.com(kd=kd), np.random.default_rng(2000 + r))
            for regra in REGRAS:
                c = BASE.com(kd=kd, vir_regra=regra)
                for pol in POLITICAS:
                    df = simular(c, pol, ch)
                    linha = {"kd": kd, "regra": regra, "politica": pol, "rep": r}
                    for med, suf in (("resposta_1o", "1o"), ("resposta", "usb")):
                        ind = indicadores(df, PESOS, medida=med)
                        linha.update({f"{k}_{suf}": v for k, v in ind.items() if k != "chamados"})
                    linha.update(extras(df))
                    linhas.append(linha)
    return pd.DataFrame(linhas)


def validacao(res: pd.DataFrame) -> pd.DataFrame:
    m = res[(res["kd"] == 1) & (res["regra"] == "alta") & (res["politica"] == "mais_proxima")]
    usa = pd.read_csv(TABELAS / "usa_resumo.csv", index_col=0)["valor"]
    conf = pd.read_csv(TABELAS / "usa_conflitos_por_gravidade.csv", index_col=0)
    linhas = [
        ("Chamados de alta com VIR (%)", m["pct_alta_com_vir"].mean(), 58.1,
         "75 de 129 chamados de alta tiveram a VIR (base de 8/12/2026)"),
        ("VIR chega antes da USB, quando as duas vão (%)", m["pct_vir_chega_antes"].mean(),
         float(usa["  USA chegou antes (%)"]), "usa_resumo.csv"),
        ("Diferença mediana entre as chegadas de USB e VIR, em módulo (min)", m["dif_mediana_abs_min"].mean(),
         float(usa["  diferença mediana USA-USB (min)"]),
         "usa_resumo.csv"),
        ("Chamado de alta com a VIR ocupada (%)", m["pct_alta_com_vir_ocupada"].mean(),
         float(conf.loc["Alta", "pct"]), "usa_conflitos_por_gravidade.csv"),
    ]
    return pd.DataFrame(linhas, columns=["indicador", "modelo", "dados", "fonte_dados"])


def ganho(med: pd.DataFrame) -> pd.DataFrame:
    linhas = []
    for (kd, regra), g in med.groupby(["kd", "regra"]):
        g = g.set_index("politica")
        for w in PESOS:
            for suf in ("1o", "usb"):
                mp, rs = g.loc["mais_proxima", f"custo_w{w}_{suf}"], g.loc["reserva", f"custo_w{w}_{suf}"]
                linhas.append({"kd": kd, "regra": regra, "w": w, "medida": suf,
                               "custo_mais_proxima": mp, "custo_reserva": rs,
                               "ganho_reserva_pct": 100 * (mp - rs) / mp})
    return pd.DataFrame(linhas)


def figura(med: pd.DataFrame, gan: pd.DataFrame):
    estilo()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
    mp = med[med["politica"] == "mais_proxima"]
    for regra in REGRAS:
        s = mp[mp["regra"] == regra].sort_values("kd")
        a1.plot(s["kd"], s["resp_alta_media_1o"], marker="o", color=CORES[regra], label=NOMES[regra])
        g = gan[(gan["regra"] == regra) & (gan["w"] == 10) & (gan["medida"] == "1o")].sort_values("kd")
        a2.plot(g["kd"], g["ganho_reserva_pct"], marker="o", color=CORES[regra], label=NOMES[regra])
    a1.set_xlabel("k_d (multiplicador do volume de chamados)")
    a1.set_ylabel("min")
    a1.set_title("Resposta média à prioridade alta\n(primeiro recurso, despacho mais próximo)")
    a2.axhline(0, color=TEXTO_2, lw=0.8)
    a2.set_xlabel("k_d (multiplicador do volume de chamados)")
    a2.set_ylabel("% (positivo = reserva melhor)")
    a2.set_title("Ganho da reserva da USB central\n(custo ponderado, w = 10, primeiro recurso)")
    a1.legend(frameon=False, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(FIGURAS / "fig_sim_vir.png")
    plt.close(fig)


if __name__ == "__main__":
    res = rodar()
    med = res.drop(columns="rep").groupby(["regra", "politica", "kd"], as_index=False).mean()
    gan = ganho(med)
    val = validacao(res)
    med.round(3).to_csv(TABELAS / "sim_vir.csv", index=False)
    gan.round(3).to_csv(TABELAS / "sim_vir_ganho.csv", index=False)
    val.round(2).to_csv(TABELAS / "sim_vir_validacao.csv", index=False)
    figura(med, gan)
    print(val.round(2).to_string(index=False))
    print(gan[(gan["w"] == 10)].pivot_table(index="kd", columns=["medida", "regra"],
                                             values="ganho_reserva_pct").round(2).to_string())
