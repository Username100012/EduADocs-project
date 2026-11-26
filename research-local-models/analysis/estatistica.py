"""Funções estatísticas do adendo-analise-v1, implementadas sem dependências extras."""

import math

import numpy as np
from scipy import stats


def _arrays(a, b):
    a, b = np.asarray(a, dtype=object), np.asarray(b, dtype=object)
    if a.shape != b.shape:
        raise ValueError("Avaliações com tamanhos diferentes.")
    return a, b


def acordo_percentual(a, b):
    a, b = _arrays(a, b)
    return float(np.mean(a == b)) if len(a) else math.nan


def kappa_cohen(a, b, categorias):
    a, b = _arrays(a, b)
    n = len(a)
    if n == 0:
        return math.nan
    po = np.mean(a == b)
    pe = sum((np.sum(a == k) / n) * (np.sum(b == k) / n) for k in categorias)
    return math.nan if math.isclose(pe, 1.0) else float((po - pe) / (1 - pe))


def ac1_gwet(a, b, categorias):
    """AC1 de Gwet (2008) para dois avaliadores e q categorias nominais."""
    a, b = _arrays(a, b)
    n, q = len(a), len(categorias)
    if n == 0 or q < 2:
        return math.nan
    po = np.mean(a == b)
    pi = [(np.sum(a == k) + np.sum(b == k)) / (2 * n) for k in categorias]
    pe = sum(p * (1 - p) for p in pi) / (q - 1)
    return math.nan if math.isclose(pe, 1.0) else float((po - pe) / (1 - pe))


def rank_biserial_pareado(diferencas):
    """(soma dos postos positivos − soma dos negativos) / soma de todos, sem zeros."""
    d = np.asarray(diferencas, dtype=float)
    d = d[d != 0]
    if len(d) == 0:
        return math.nan
    postos = stats.rankdata(np.abs(d))
    positivos, negativos = postos[d > 0].sum(), postos[d < 0].sum()
    return float((positivos - negativos) / (positivos + negativos))


def bootstrap_ic(valores, estatistica, n=10000, semente=20261126, nivel=0.95):
    """IC percentil reamostrando as linhas de `valores` (array 1-D ou 2-D)."""
    valores = np.asarray(valores)
    if len(valores) == 0:
        return (math.nan, math.nan)
    rng = np.random.default_rng(semente)
    indices = rng.integers(0, len(valores), size=(n, len(valores)))
    amostras = np.array([estatistica(valores[i]) for i in indices], dtype=float)
    amostras = amostras[~np.isnan(amostras)]
    if len(amostras) == 0:
        return (math.nan, math.nan)
    alfa = (1 - nivel) / 2
    return (float(np.quantile(amostras, alfa)), float(np.quantile(amostras, 1 - alfa)))


def holm(pvalores):
    """p-valores ajustados por Holm, na ordem original; NaN é tratado como 1."""
    p = np.array([1.0 if (v is None or (isinstance(v, float) and math.isnan(v))) else v for v in pvalores], dtype=float)
    ordem = np.argsort(p)
    m = len(p)
    ajustados = np.empty(m)
    acumulado = 0.0
    for posicao, indice in enumerate(ordem):
        acumulado = max(acumulado, (m - posicao) * p[indice])
        ajustados[indice] = min(1.0, acumulado)
    return ajustados.tolist()


def mcnemar_exato(b, c):
    """McNemar exato bilateral a partir dos discordantes b (só C1) e c (só C2)."""
    if b + c == 0:
        return math.nan
    return float(stats.binomtest(int(b), int(b + c), 0.5, alternative="two-sided").pvalue)


def wilcoxon_pareado(diferencas, minimo=6):
    """Wilcoxon bilateral (zero_method='wilcox'); 'não testável' se < `minimo` diferenças não nulas."""
    d = np.asarray(diferencas, dtype=float)
    nao_nulas = int(np.sum(d != 0))
    if nao_nulas < minimo:
        return {"testavel": False, "n": len(d), "n_nao_nulas": nao_nulas, "estatistica": None, "p": None}
    resultado = stats.wilcoxon(d, zero_method="wilcox", alternative="two-sided", method="auto")
    return {"testavel": True, "n": len(d), "n_nao_nulas": nao_nulas,
            "estatistica": float(resultado.statistic), "p": float(resultado.pvalue)}
