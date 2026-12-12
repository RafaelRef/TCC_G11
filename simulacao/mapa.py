"""Fase 2: rede viária real (OpenStreetMap) da região das bases e tempos de viagem por rota.

Dados: simulacao/mapa/vias_bases.json.gz, recortado do extrato Geofabrik do Sudeste
(sudeste-261211.osm.pbf, dados de 11/12/2026) para a caixa -23,62/-46,73/-23,50/-46,62, só com
vias de carro. Cada via: [id OSM, tags, [[lat, lon], ...]].
Dados © colaboradores do OpenStreetMap, licença ODbL (https://www.openstreetmap.org/copyright).

Modelo de tempo de viagem:
  - grafo dirigido; mão única respeitada (oneway=yes/-1 e rotatórias);
  - velocidade-base por tipo de via (hipótese, tabela VEL_KMH);
  - um fator único k multiplica todos os tempos e é calibrado para que a mediana do tempo de
    rota base -> ocorrência iguale a mediana do deslocamento observado (saída -> cena) da Hatzalá.

O módulo também monta a grade de tempos (células de 250 m) que o simulador usa no modo mapa.
"""
from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from pathlib import Path

import networkx as nx
import numpy as np
from scipy.spatial import cKDTree

AQUI = Path(__file__).resolve().parent
VIAS = AQUI / "mapa" / "vias_bases.json.gz"
CAIXA = (-23.62, -46.73, -23.50, -46.62)            # S, W, N, E
LAT0, LON0 = CAIXA[0], CAIXA[1]
KM_LAT = 111.32
KM_LON = 111.32 * np.cos(np.radians(-23.56))

# bases reais (tabelas/bases_estimadas.csv); a ordem segue o simulador: 0 = central
BASES = {"Higienópolis": (-23.53411, -46.66143),
         "Jardins": (-23.56373, -46.66420),
         "Itaim": (-23.57954, -46.69101)}

VEL_KMH = {"motorway": 50, "motorway_link": 35, "trunk": 45, "trunk_link": 30,
           "primary": 35, "primary_link": 25, "secondary": 30, "secondary_link": 22,
           "tertiary": 27, "tertiary_link": 20, "unclassified": 22, "residential": 22,
           "living_street": 12, "service": 12}


def para_km(lat, lon):
    """Coordenadas planas (km) com origem no canto sudoeste da caixa."""
    return (np.asarray(lon) - LON0) * KM_LON, (np.asarray(lat) - LAT0) * KM_LAT


def _dist_km(a, b):
    return float(np.hypot((b[1] - a[1]) * KM_LON, (b[0] - a[0]) * KM_LAT))


def carregar_grafo(caminho: Path = VIAS) -> nx.DiGraph:
    """Grafo dirigido; peso 'min' = tempo em minutos na velocidade-base (antes de k)."""
    vias = json.load(gzip.open(caminho, "rt"))
    G = nx.DiGraph()
    for _, tags, pts in (v[:3] for v in vias):
        hw = tags.get("highway")
        vel = VEL_KMH.get(hw, 20)
        ow = tags.get("oneway")
        mao = "ida" if (ow in ("yes", "1", "true") or tags.get("junction") == "roundabout") \
            else ("volta" if ow == "-1" else "dupla")
        for a, b in zip(pts[:-1], pts[1:]):
            a, b = tuple(a), tuple(b)
            if a == b:
                continue
            t = _dist_km(a, b) / vel * 60
            if mao in ("ida", "dupla"):
                G.add_edge(a, b, min=t)
            if mao in ("volta", "dupla"):
                G.add_edge(b, a, min=t)
    # fica com a maior componente fortemente conexa (dá para ir e voltar de qualquer nó)
    maior = max(nx.strongly_connected_components(G), key=len)
    return G.subgraph(maior).copy()


@dataclass
class Rede:
    G: nx.DiGraph
    nos: np.ndarray            # (n, 2) lat, lon
    arvore: cKDTree            # em km

    @classmethod
    def criar(cls, G: nx.DiGraph) -> "Rede":
        nos = np.array(list(G.nodes))
        x, y = para_km(nos[:, 0], nos[:, 1])
        return cls(G, nos, cKDTree(np.c_[x, y]))

    def no_mais_proximo(self, lat, lon):
        x, y = para_km(lat, lon)
        d, i = self.arvore.query(np.c_[np.atleast_1d(x), np.atleast_1d(y)])
        return [tuple(self.nos[k]) for k in i], d

    def tempos_de(self, lat, lon, reverso: bool = False) -> dict:
        """Minutos (velocidade-base) da origem até cada nó; reverso = de cada nó até a origem."""
        (no,), _ = self.no_mais_proximo(lat, lon)
        G = self.G.reverse(copy=False) if reverso else self.G
        return nx.single_source_dijkstra_path_length(G, no, weight="min")


def grade(rede: Rede, passo_km: float = 0.25, k: float = 1.0):
    """Tempos de ida (base -> célula) e volta (célula -> base) por célula, em minutos * k.

    Devolve (x_centros, y_centros, ida[b, iy, ix], volta[b, iy, ix]) em km; células sem nó
    da rede a menos de 300 m ficam NaN (fora da malha viária)."""
    xmax = float(para_km(CAIXA[0], CAIXA[3])[0])
    ymax = float(para_km(CAIXA[2], CAIXA[1])[1])
    xs = np.arange(passo_km / 2, xmax, passo_km)
    ys = np.arange(passo_km / 2, ymax, passo_km)
    gx, gy = np.meshgrid(xs, ys)
    d, idx = rede.arvore.query(np.c_[gx.ravel(), gy.ravel()])
    nos_cel = [tuple(rede.nos[i]) for i in idx]
    ida = np.full((len(BASES), len(ys), len(xs)), np.nan)
    volta = np.full_like(ida, np.nan)
    for b, (lat, lon) in enumerate(BASES.values()):
        ti, tv = rede.tempos_de(lat, lon), rede.tempos_de(lat, lon, reverso=True)
        ida[b] = np.array([ti.get(n, np.nan) for n in nos_cel]).reshape(gx.shape) * k
        volta[b] = np.array([tv.get(n, np.nan) for n in nos_cel]).reshape(gx.shape) * k
    longe = (d > 0.3).reshape(gx.shape)
    ida[:, longe] = np.nan
    volta[:, longe] = np.nan
    return xs, ys, ida, volta
