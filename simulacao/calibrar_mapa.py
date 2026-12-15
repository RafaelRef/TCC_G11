"""Calibra o fator k dos tempos de rota com os deslocamentos observados da Hatzalá e monta a
grade de tempos usada pelo simulador no modo mapa.

Precisa da planilha (dados/processados/acionamentos_limpos.pkl, gerado por analise/01_limpeza.py),
que não vai para o repositório. Saídas (agregadas, podem ir para o repositório):
  tabelas/mapa_calibracao.csv     linha reta x rota: k, erro absoluto médio, correlação
  tabelas/mapa_demanda_500m.csv   chamados por célula de 500 m (células com < 3 chamados somadas
                                  numa linha "outras", para não expor endereços)
  simulacao/mapa/grade_tempos.npz grade de 250 m com tempos de ida e volta por base (min)
  figuras/fig_mapa_rotas.png      rede viária, bases e tempo até a base mais rápida
  figuras/fig_mapa_calibracao.png observado x previsto, linha reta e rota

Uso: python simulacao/calibrar_mapa.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.stats import spearmanr

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent / "analise"))
from comum import FIGURAS, TABELAS, AZUL, LARANJA, CINZA, TEXTO_2, estilo, ler_limpa  # noqa: E402
import mapa  # noqa: E402

VEL_RETA = 15.0   # km/h efetivos do modelo em linha reta (Fase 1)


def main():
    rede = mapa.Rede.criar(mapa.carregar_grafo())
    df = ler_limpa()
    d = df[(df["tipo_vtr"] == "USB") & df["ok_deslocamento"] & df["base"].isin(mapa.BASES)
           & df["lat"].notna() & ~df["fora_area"]].copy()

    # tempo de rota (velocidade-base) de cada base até a ocorrência
    rota = np.full(len(d), np.nan)
    for nome, (la, lo) in mapa.BASES.items():
        m = (d["base"] == nome).to_numpy()
        if not m.any():
            continue
        t = rede.tempos_de(la, lo)
        nos, dist = rede.no_mais_proximo(d.loc[m, "lat"].to_numpy(), d.loc[m, "lng"].to_numpy())
        rota[m] = [t.get(n, np.nan) + di / 5 * 60 for n, di in zip(nos, dist)]  # +a pé até a via
    d["rota_base"] = rota
    d["reta"] = d["km_base_ocorr"] / VEL_RETA * 60
    d = d[d["rota_base"].notna()]
    obs = d["min_deslocamento"].to_numpy()
    k = float(np.median(obs) / np.median(d["rota_base"]))
    d["rota"] = d["rota_base"] * k
    k_reta = float(np.median(obs) / np.median(d["reta"]))
    d["reta_cal"] = d["reta"] * k_reta

    linhas = []
    for nome, col, fator in (("linha reta, 15 km/h (Fase 1)", "reta", 1.0),
                             ("linha reta recalibrada pela mediana", "reta_cal", k_reta),
                             ("rota na malha viária (Fase 2)", "rota", k)):
        p = d[col].to_numpy()
        linhas.append({"modelo": nome, "fator": round(fator, 3), "n": len(p),
                       "mediana_prevista_min": round(float(np.median(p)), 2),
                       "mediana_observada_min": round(float(np.median(obs)), 2),
                       "erro_abs_medio_min": round(float(np.mean(np.abs(p - obs))), 2),
                       "erro_abs_mediano_min": round(float(np.median(np.abs(p - obs))), 2),
                       "spearman": round(float(spearmanr(p, obs).statistic), 3)})
    cal = pd.DataFrame(linhas)
    cal.to_csv(TABELAS / "mapa_calibracao.csv", index=False)
    print(cal.to_string(index=False))

    # demanda agregada em 500 m (todas as ocorrências válidas, sem duplicar chamados)
    ch = df[df["lat"].notna() & ~df["fora_area"]].drop_duplicates("chamado")
    x, y = mapa.para_km(ch["lat"].to_numpy(), ch["lng"].to_numpy())
    ok = (x >= 0) & (y >= 0) & (x < 11.25) & (y < 13.36)
    cel = pd.DataFrame({"cx": (x[ok] // 0.5).astype(int), "cy": (y[ok] // 0.5).astype(int),
                        "alta": (ch["gravidade"].to_numpy()[ok] == "Alta")})
    dem = cel.groupby(["cx", "cy"]).agg(chamados=("alta", "size"), alta=("alta", "sum")).reset_index()
    poucas = dem["chamados"] < 3
    outras = pd.DataFrame([{"cx": -1, "cy": -1, "chamados": int(dem.loc[poucas, "chamados"].sum()),
                            "alta": int(dem.loc[poucas, "alta"].sum())}])
    dem = pd.concat([dem[~poucas], outras], ignore_index=True)
    dem.to_csv(TABELAS / "mapa_demanda_500m.csv", index=False)

    # grade de tempos calibrada
    xs, ys, ida, volta = mapa.grade(rede, 0.25, k)
    np.savez_compressed(AQUI / "mapa" / "grade_tempos.npz", xs=xs, ys=ys, ida=ida, volta=volta,
                        k=k, bases=np.array(list(mapa.BASES)))
    figuras(rede, xs, ys, ida, d, obs, k)


def figuras(rede, xs, ys, ida, d, obs, k):
    estilo()
    fig, ax = plt.subplots(figsize=(6.4, 7))
    tmin = np.nanmin(ida, axis=0)
    im = ax.imshow(tmin, origin="lower", extent=[0, xs[-1] + 0.125, 0, ys[-1] + 0.125],
                   cmap="YlOrRd", vmin=0, vmax=15, alpha=0.75)
    G = rede.G
    segs = np.array([[mapa.para_km(*u), mapa.para_km(*v)] for u, v in G.edges()])
    from matplotlib.collections import LineCollection
    ax.add_collection(LineCollection(segs, colors="#555", linewidths=0.15, alpha=0.5))
    for i, (nome, (la, lo)) in enumerate(mapa.BASES.items()):
        x, y = mapa.para_km(la, lo)
        ax.scatter(x, y, s=110, marker="s", color=LARANJA if i == 0 else AZUL,
                   edgecolor="white", zorder=3)
        ax.annotate(nome, (x, y), xytext=(6, 6), textcoords="offset points", fontsize=9,
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
    ax.set_xlabel("km (leste)"), ax.set_ylabel("km (norte)"), ax.grid(False)
    ax.set_title("Tempo de rota até a base mais rápida (min)\nmalha viária OpenStreetMap, k = %s" % f"{k:.2f}".replace(".", ","))
    fig.colorbar(im, ax=ax, shrink=0.7, label="minutos")
    fig.text(0.01, 0.005, "Dados © colaboradores do OpenStreetMap (ODbL)", fontsize=7, color=TEXTO_2)
    fig.savefig(FIGURAS / "fig_mapa_rotas.png")
    plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True)
    for ax, col, nome, cor in ((axs[0], "reta", "Linha reta, 15 km/h (Fase 1)", CINZA),
                               (axs[1], "rota", "Rota na malha viária (Fase 2)", AZUL)):
        ax.scatter(d[col], obs, s=10, alpha=0.5, color=cor)
        lim = [0, 25]
        ax.plot(lim, lim, color=TEXTO_2, lw=0.8)
        ax.set_xlim(lim), ax.set_ylim(lim)
        r = spearmanr(d[col], obs).statistic
        ax.set_title(f"{nome}\nSpearman = {r:.2f}")
        ax.set_xlabel("previsto (min)")
    axs[0].set_ylabel("deslocamento observado, saída → cena (min)")
    fig.tight_layout()
    fig.savefig(FIGURAS / "fig_mapa_calibracao.png")
    plt.close(fig)


if __name__ == "__main__":
    main()
