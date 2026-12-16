"""Simulação de eventos discretos de ambulâncias num plano quadrado (Fase 1).

Cada ambulância é um agente com estado (livre na base / ocupada) e posição. Os chamados
surgem num quadrado de L x L km, com intensidade maior em torno da base central (a
"área densa", análoga a Higienópolis) e menor nas bordas. Cada chamado tem uma prioridade
(alta, média ou baixa). Uma política de despacho escolhe a viatura; se nenhuma puder ir,
o chamado espera numa fila ordenada por prioridade e hora de chegada.

Políticas:
  mais_proxima     sempre a viatura livre mais próxima (regra atual)
  reserva          a viatura central só atende chamados de prioridade média/baixa se
                   nenhuma outra estiver livre (reserva flexível)
  reserva_estrita  a viatura central só atende prioridade alta; os demais esperam

VIR (viatura de intervenção rápida), opcional, escolhida em Cenario.vir_regra:
  sem_vir      sem VIR (modelo da Fase 1)
  alta         a VIR vai só a chamados de prioridade alta
  alta_media   a VIR vai a chamados de prioridade alta e média
  todas        a VIR vai a qualquer chamado
A VIR chega à cena mas não transporta: a USB é sempre despachada pela política de despacho
(as políticas de reserva valem só para as USB). A VIR só é acionada se estiver livre; fica na
cena pelo seu tempo de atendimento e, no mínimo, até a USB chegar e receber o paciente
(vir_passagem_min); depois volta à base. Ao ser liberada, vai ao chamado mais prioritário da
fila que a regra permita e que ainda não tenha VIR. Como na Hatzalá, por padrão ela fica na
base central (mesma base da USB reservável).

Modo mapa (Fase 2, Cenario.mapa = True): as três bases ficam nas posições reais
(Higienópolis = central, Jardins, Itaim), os chamados são sorteados pela demanda observada em
células de 500 m (tabelas/mapa_demanda_500m.csv) e o tempo de viagem vem da rota na malha viária
do OpenStreetMap, calibrada com os deslocamentos da Hatzalá (simulacao/mapa.py e
calibrar_mapa.py). As coordenadas continuam em km, com origem no canto sudoeste da região.

A parametrização padrão vem dos dados da Hatzalá (base de 8/12/2026, tabelas/ do repositório):
  ~4,12 chamados/dia (577 em 140 dias); 26,7 % alta, 31,9 % média, 41,5 % baixa (AVC, dor torácica e
  dispneia sorteadas com 50 % de casos graves, ver analise/comum.py);
  ocupação média de 73 min (mediana 65, CV 0,50); velocidade efetiva em linha reta ~15 km/h;
  ~76 % dos chamados na zona da base central (439 de 574).
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

PRIORIDADES = ("alta", "media", "baixa")


@dataclass
class Cenario:
    lado_km: float = 7.0
    # base 0 = central (reservável); as outras duas ficam ao sul, como um triângulo
    bases: tuple = ((3.5, 4.2), (1.6, 1.8), (5.4, 1.8))
    centro_demanda: tuple = (3.5, 4.2)
    sigma_km: float = 1.2          # espalhamento da demanda em torno do centro
    frac_uniforme: float = 0.15    # parte da demanda espalhada uniformemente no quadrado
    chamados_dia: float = 577 / 140
    kd: float = 1.0                # fator multiplicador do volume de chamados
    prop: tuple = (0.267, 0.319, 0.414)   # alta, média, baixa
    ocup_media_min: float = 73.4   # ocupação total média de um atendimento local
    ocup_cv: float = 0.50          # coeficiente de variação da ocupação (lognormal)
    vel_kmh: float = 15.0          # velocidade efetiva em linha reta
    preparo_min: float = 1.0       # acionamento -> saída
    dias: float = 365.0
    aquecimento_dias: float = 7.0
    # VIR (ver docstring). Ocupação média de 83 min e preparo mediano de 1,2 min vêm de
    # tabelas/tempos_por_tipo_vtr.csv (n = 29 e 43, amostras pequenas); a passagem de
    # 5 min é hipótese do grupo e deve entrar na análise de sensibilidade.
    vir_regra: str = "sem_vir"
    vir_base: tuple | None = None   # None = base central (bases[0])
    vir_preparo_min: float = 1.0
    vir_ocup_media_min: float = 83.0
    vir_passagem_min: float = 5.0
    mapa: bool = False              # True = malha viária real (ver docstring)

    @property
    def taxa_h(self) -> float:
        return self.chamados_dia * self.kd / 24.0

    def com(self, **kw) -> "Cenario":
        return replace(self, **kw)

    def __post_init__(self):
        if self.mapa:
            g = grade_mapa()
            self.bases = g.bases_km
            self.centro_demanda = g.bases_km[0]


# ---------------------------------------------------------------------------
# Modo mapa
# ---------------------------------------------------------------------------
_AQUI = Path(__file__).resolve().parent


class GradeMapa:
    """Grade de 250 m com tempos de rota (min) de/para cada base e a demanda de 500 m."""

    def __init__(self):
        import sys
        sys.path.insert(0, str(_AQUI))
        import mapa as _m
        z = np.load(_AQUI / "mapa" / "grade_tempos.npz")
        self.xs, self.ys, self.ida, self.volta = z["xs"], z["ys"], z["ida"], z["volta"]
        self.passo = float(self.xs[1] - self.xs[0])
        bx, by = _m.para_km(*np.array(list(_m.BASES.values())).T)
        self.bases_km = tuple((float(x), float(y)) for x, y in zip(bx, by))
        self.idx_base = {b: i for i, b in enumerate(self.bases_km)}
        self.ok = ~np.isnan(self.ida).any(axis=0)
        dem = pd.read_csv(_AQUI.parent / "tabelas" / "mapa_demanda_500m.csv")
        self.outras = int(dem.loc[dem["cx"] < 0, "chamados"].sum())
        self.cel = dem[dem["cx"] >= 0].reset_index(drop=True)
        self.lado = (float(self.xs[-1] + self.passo / 2), float(self.ys[-1] + self.passo / 2))

    def celula(self, x, y):
        ix = np.clip((np.asarray(x) / self.passo).astype(int), 0, len(self.xs) - 1)
        iy = np.clip((np.asarray(y) / self.passo).astype(int), 0, len(self.ys) - 1)
        return iy, ix

    def tempo(self, base, ponto) -> float:
        iy, ix = self.celula(ponto[0], ponto[1])
        return float(self.ida[self.idx_base[tuple(base)], iy, ix])

    def amostrar(self, n: int, rng: np.random.Generator) -> np.ndarray:
        tot = self.cel["chamados"].sum() + self.outras
        pts = np.empty((0, 2))
        while len(pts) < n:
            m = 2 * (n - len(pts)) + 10
            uni = rng.random(m) < self.outras / tot   # chamados de células raras: uniforme
            k = rng.choice(len(self.cel), size=m, p=self.cel["chamados"] / self.cel["chamados"].sum())
            p = np.c_[(self.cel["cx"].to_numpy()[k] + rng.random(m)) * 0.5,
                      (self.cel["cy"].to_numpy()[k] + rng.random(m)) * 0.5]
            p[uni] = rng.random((uni.sum(), 2)) * self.lado
            iy, ix = self.celula(p[:, 0], p[:, 1])
            pts = np.vstack([pts, p[self.ok[iy, ix]]])
        return pts[:n]


@lru_cache(maxsize=1)
def grade_mapa() -> GradeMapa:
    return GradeMapa()


# ---------------------------------------------------------------------------
# Geometria
# ---------------------------------------------------------------------------
def base_mais_proxima(c: Cenario, xy: np.ndarray) -> np.ndarray:
    if c.mapa:   # base mais rápida pela rota
        g = grade_mapa()
        iy, ix = g.celula(xy[:, 0], xy[:, 1])
        return np.nanargmin(np.where(np.isnan(g.ida[:, iy, ix]), np.inf, g.ida[:, iy, ix]), axis=0)
    b = np.asarray(c.bases)
    d = np.linalg.norm(xy[:, None, :] - b[None, :, :], axis=2)
    return d.argmin(axis=1)


def amostrar_pontos(c: Cenario, n: int, rng: np.random.Generator) -> np.ndarray:
    """Pontos no quadrado: mistura de normal em torno do centro e uniforme."""
    if c.mapa:
        return grade_mapa().amostrar(n, rng)
    pts = np.empty((0, 2))
    while len(pts) < n:
        m = 2 * (n - len(pts)) + 10
        uni = rng.random(m) < c.frac_uniforme
        p = np.where(uni[:, None], rng.random((m, 2)) * c.lado_km,
                     rng.normal(c.centro_demanda, c.sigma_km, (m, 2)))
        ok = (p >= 0).all(axis=1) & (p <= c.lado_km).all(axis=1)
        pts = np.vstack([pts, p[ok]])
    return pts[:n]


def descrever_zonas(c: Cenario, n: int = 200_000, seed: int = 1) -> pd.DataFrame:
    """Área e participação de cada zona (Voronoi das bases) por Monte Carlo."""
    rng = np.random.default_rng(seed)
    unif = rng.random((n, 2)) * c.lado_km
    area = np.bincount(base_mais_proxima(c, unif), minlength=len(c.bases)) / n * c.lado_km ** 2
    dem = np.bincount(base_mais_proxima(c, amostrar_pontos(c, n, rng)),
                      minlength=len(c.bases)) / n
    return pd.DataFrame({"zona": range(len(c.bases)), "area_km2": area, "frac_chamados": dem})


def viagem_min(c: Cenario, a, b, preparo: float | None = None) -> float:
    prep = c.preparo_min if preparo is None else preparo
    if c.mapa:
        return prep + grade_mapa().tempo(a, b)
    return prep + float(np.hypot(a[0] - b[0], a[1] - b[1])) / c.vel_kmh * 60.0


VIR_REGRAS = {"sem_vir": (), "alta": (0,), "alta_media": (0, 1), "todas": (0, 1, 2)}


# ---------------------------------------------------------------------------
# Chamados
# ---------------------------------------------------------------------------
def gerar_chamados(c: Cenario, rng: np.random.Generator) -> pd.DataFrame:
    """Processo de Poisson homogêneo no tempo; posição pela mistura espacial."""
    horizonte = (c.dias + c.aquecimento_dias) * 24 * 60
    n = rng.poisson(c.taxa_h / 60 * horizonte)
    t = np.sort(rng.random(n) * horizonte)
    xy = amostrar_pontos(c, n, rng)
    pri = rng.choice(3, size=n, p=np.asarray(c.prop) / np.sum(c.prop))
    # tempo de cena + transporte + liberação (sem as viagens base->cena e cena->base),
    # lognormal com média tal que a ocupação de um atendimento local seja ocup_media_min
    viagem_local = 2 * (c.preparo_min + 1.2 / c.vel_kmh * 60)
    media_x = max(c.ocup_media_min - viagem_local, 5.0)
    s2 = np.log(1 + c.ocup_cv ** 2)
    x = rng.lognormal(np.log(media_x) - s2 / 2, np.sqrt(s2), n)
    # tempo de cena da VIR, sorteado por último para não mudar os números aleatórios das
    # demais colunas (com vir_regra = "sem_vir" os resultados da Fase 1 ficam iguais)
    viagem_local_vir = 2 * c.vir_preparo_min + 2 * 1.2 / c.vel_kmh * 60
    media_v = max(c.vir_ocup_media_min - viagem_local_vir, 5.0)
    xv = rng.lognormal(np.log(media_v) - s2 / 2, np.sqrt(s2), n)
    return pd.DataFrame({"t": t, "x": xy[:, 0], "y": xy[:, 1], "pri": pri,
                         "zona": base_mais_proxima(c, xy), "servico": x, "servico_vir": xv})


# ---------------------------------------------------------------------------
# Simulação
# ---------------------------------------------------------------------------
def _pode(politica: str, amb: int, pri: int, livres_outras: bool) -> bool:
    """A viatura `amb` pode atender um chamado de prioridade `pri`?"""
    if amb != 0 or pri == 0 or politica == "mais_proxima":
        return True
    if politica == "reserva":
        return not livres_outras
    return False  # reserva_estrita


def simular(c: Cenario, politica: str, chamados: pd.DataFrame,
            registrar_trajetos: bool = False) -> pd.DataFrame:
    """Roda a simulação e devolve um registro por chamado.

    Colunas: t, zona, pri, amb, espera (fila), resposta (chamado -> chegada da USB à cena),
    ocupacao (despacho -> volta à base), central_ocupada (a viatura central estava
    ocupada quando o chamado chegou). Com VIR: vir (a VIR foi ao chamado), resposta_vir
    (chamado -> chegada da VIR), resposta_1o (chamado -> chegada do primeiro recurso),
    vir_ocupada (a VIR estava ocupada quando o chamado chegou).
    """
    if c.vir_regra not in VIR_REGRAS:
        raise ValueError(f"vir_regra deve ser uma de {list(VIR_REGRAS)}")
    regra_vir = VIR_REGRAS[c.vir_regra]
    base_vir = tuple(c.vir_base) if c.vir_base is not None else tuple(c.bases[0])
    bases = [tuple(b) for b in c.bases]
    nb = len(bases)
    livre_em = [0.0] * nb
    livre = [True] * nb
    T = chamados["t"].to_numpy()
    X = chamados["x"].to_numpy()
    Y = chamados["y"].to_numpy()
    P = chamados["pri"].to_numpy()
    S = chamados["servico"].to_numpy()
    SV = chamados["servico_vir"].to_numpy()
    n = len(T)
    out_amb = np.full(n, -1)
    out_desp = np.full(n, np.nan)
    out_resp = np.full(n, np.nan)
    out_ocup = np.full(n, np.nan)
    central_ocup = np.zeros(n, dtype=bool)
    out_vir_cheg = np.full(n, np.nan)   # instante de chegada da VIR à cena
    vir_ocup = np.zeros(n, dtype=bool)
    vir = {"livre": True, "idx": -1}

    fila: list = []          # (pri, t, idx)
    eventos: list = []       # (tempo, tipo, idx)  tipo 0 = liberação USB, 1 = chamado,
    #                                              2 = liberação da VIR
    for i, t in enumerate(T):
        eventos.append((t, 1, i))
    heapq.heapify(eventos)

    def despachar(i: int, agora: float) -> bool:
        ponto = (X[i], Y[i])
        cand = [a for a in range(nb) if livre[a]]
        if not cand:
            return False
        outras = any(livre[a] for a in range(1, nb))
        cand = [a for a in cand if _pode(politica, a, P[i], outras)]
        if not cand:
            return False
        tv = [viagem_min(c, bases[a], ponto) for a in cand]
        k = int(np.argmin(tv))
        a, ida = cand[k], tv[k]
        volta = ida - c.preparo_min
        ocup = ida + S[i] + volta
        livre[a] = False
        livre_em[a] = agora + ocup
        heapq.heappush(eventos, (agora + ocup, 0, a))
        out_amb[i], out_desp[i] = a, agora
        out_resp[i] = agora - T[i] + ida
        out_ocup[i] = ocup
        if vir["idx"] == i:
            liberar_vir_depois(i, agora + ida)
        return True

    def acionar_vir(i: int, agora: float) -> None:
        ida = viagem_min(c, base_vir, (X[i], Y[i]), c.vir_preparo_min)
        vir["livre"], vir["idx"] = False, i
        out_vir_cheg[i] = agora + ida

    def liberar_vir_depois(i: int, chegada_usb: float) -> None:
        """Com a chegada da USB conhecida, agenda a volta da VIR à base."""
        cheg = out_vir_cheg[i]
        sai = max(cheg + SV[i], chegada_usb + c.vir_passagem_min)
        volta = viagem_min(c, base_vir, (X[i], Y[i]), 0.0)
        vir["idx"] = -2          # ocupada, mas já sem pendência de USB
        heapq.heappush(eventos, (sai + volta, 2, i))

    while eventos:
        agora, tipo, idx = heapq.heappop(eventos)
        if tipo == 1:
            central_ocup[idx] = not livre[0]
            vir_ocup[idx] = not vir["livre"]
            if vir["livre"] and P[idx] in regra_vir:
                acionar_vir(idx, agora)
            if not despachar(idx, agora):
                heapq.heappush(fila, (P[idx], T[idx], idx))
        elif tipo == 2:
            vir["livre"], vir["idx"] = True, -1
            # vai ao chamado mais prioritário da fila (ainda sem USB) que a regra permita
            for _, _, j in sorted(fila):
                if P[j] in regra_vir and np.isnan(out_vir_cheg[j]):
                    acionar_vir(j, agora)
                    break
        else:
            livre[idx] = True
            # tenta atender a fila em ordem de prioridade
            resto = []
            while fila:
                item = heapq.heappop(fila)
                if not despachar(item[2], agora):
                    resto.append(item)
            for item in resto:
                heapq.heappush(fila, item)

    df = pd.DataFrame({"t": T, "zona": chamados["zona"].to_numpy(), "pri": P,
                       "amb": out_amb, "espera": out_desp - T, "resposta": out_resp,
                       "ocupacao": out_ocup, "central_ocupada": central_ocup,
                       "vir": ~np.isnan(out_vir_cheg), "resposta_vir": out_vir_cheg - T,
                       "resposta_1o": np.fmin(out_resp, out_vir_cheg - T),
                       "vir_ocupada": vir_ocup})
    return df[df["t"] >= c.aquecimento_dias * 24 * 60].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Indicadores
# ---------------------------------------------------------------------------
LIMITES_MIN = {0: 10.0, 1: 15.0, 2: 20.0}   # nível de serviço por prioridade (ajustável)


def indicadores(df: pd.DataFrame, pesos=(5, 10, 20), medida: str = "resposta") -> dict:
    """medida = "resposta" (chegada da USB) ou "resposta_1o" (chegada do primeiro recurso)."""
    r = {"chamados": len(df)}
    for p, nome in enumerate(PRIORIDADES):
        s = df.loc[df["pri"] == p, medida]
        r[f"resp_{nome}_media"] = s.mean()
        r[f"resp_{nome}_p90"] = s.quantile(0.9)
        r[f"ns_{nome}_pct"] = 100 * (s <= LIMITES_MIN[p]).mean()
    alta = df.loc[df["pri"] == 0, medida].mean()
    nao = df.loc[df["pri"] != 0, medida].mean()
    na, nn = (df["pri"] == 0).sum(), (df["pri"] != 0).sum()
    for w in pesos:
        # custo médio ponderado por chamado: w minutos para cada minuto de prioridade alta
        r[f"custo_w{w}"] = (w * alta * na + nao * nn) / (na + nn)
    return r


def p_empirico(c: Cenario, df: pd.DataFrame, chamados: pd.DataFrame) -> dict:
    """Validação da equação p = 1 - exp(-lambda S) (seção 4.7).

    Para cada despacho da viatura central a um chamado de prioridade média/baixa,
    verifica se chegou ao menos um chamado de prioridade alta na zona central durante
    a ocupação. Compara com a fórmula, usando a taxa de alta da zona central.
    """
    t0 = c.aquecimento_dias * 24 * 60
    horas = c.dias * 24
    alta_c = chamados[(chamados["pri"] == 0) & (chamados["zona"] == 0)]["t"].to_numpy()
    lam_h = ((alta_c >= t0).sum()) / horas
    m = (df["amb"] == 0) & (df["pri"] != 0)
    ini = (df.loc[m, "t"] + df.loc[m, "espera"]).to_numpy()
    fim = ini + df.loc[m, "ocupacao"].to_numpy()
    k0 = np.searchsorted(alta_c, ini, side="right")
    k1 = np.searchsorted(alta_c, fim, side="right")
    houve = (k1 - k0) > 0
    s_h = df.loc[m, "ocupacao"].to_numpy() / 60
    return {"lambda_alta_central_h": lam_h, "n_despachos": int(m.sum()),
            "S_media_min": float(s_h.mean() * 60) if m.any() else np.nan,
            "p_simulado": float(houve.mean()) if m.any() else np.nan,
            "p_formula_S_medio": float(1 - np.exp(-lam_h * s_h.mean())) if m.any() else np.nan,
            "p_formula_media": float(np.mean(1 - np.exp(-lam_h * s_h))) if m.any() else np.nan}


def deltas(df: pd.DataFrame) -> dict:
    """Δg e Δn medidos na simulação da política mais_proxima (zona central)."""
    z = df[df["zona"] == 0]
    a = z[z["pri"] == 0]
    n_ = z[z["pri"] != 0]
    return {"dg_min": a.loc[a["central_ocupada"], "resposta"].mean()
            - a.loc[~a["central_ocupada"], "resposta"].mean(),
            "dn_min": n_.loc[n_["amb"] != 0, "resposta"].mean()
            - n_.loc[n_["amb"] == 0, "resposta"].mean(),
            "frac_alta_central_ocupada": a["central_ocupada"].mean()}
