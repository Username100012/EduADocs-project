"""Estabilidade entre repetições (adendo v3; exploratória, descritiva).

Cada célula modelo × condição × tópico tem até 3 repetições, com sementes distintas.
Para cada critério R01–R07 (J1), os rótulos das repetições de uma mesma célula são comparados:
- unanimidade: proporção de células com as 3 repetições disponíveis e o mesmo rótulo;
- acordo par a par: média, entre células com ≥ 2 repetições, da proporção de pares concordantes;
- κ de Fleiss (repetições como "avaliadores", célula × critério como sujeito; só células completas).
Calculado na codificação binária (atendido × demais) e nos três rótulos. O κ é instável sob
efeito teto e é reportado junto com as proporções brutas. Também se reporta a unanimidade do
estado T01 entre as repetições verificadas. Sem teste de hipótese.
"""

from collections import Counter
from itertools import combinations
import math

REQUISITOS = ("R01", "R02", "R03", "R04", "R05", "R06", "R07")


def fleiss_kappa(sujeitos):
    """`sujeitos`: lista de listas de rótulos, todas com o mesmo número (≥ 2) de avaliações."""
    if not sujeitos:
        return math.nan
    n = len(sujeitos[0])
    categorias = sorted({r for s in sujeitos for r in s})
    contagens = [Counter(s) for s in sujeitos]
    p_i = [(sum(c[k] ** 2 for k in categorias) - n) / (n * (n - 1)) for c in contagens]
    p_barra = sum(p_i) / len(p_i)
    p_j = [sum(c[k] for c in contagens) / (len(sujeitos) * n) for k in categorias]
    p_e = sum(p ** 2 for p in p_j)
    return math.nan if math.isclose(p_e, 1.0) else (p_barra - p_e) / (1 - p_e)


def _resumo(grupos):
    completos = [g for g in grupos if len(g) == 3]
    com_pares = [g for g in grupos if len(g) >= 2]
    pares = [sum(a == b for a, b in combinations(g, 2)) / math.comb(len(g), 2) for g in com_pares]
    return {
        "celulas_completas": len(completos),
        "pct_unanime": 100 * sum(len(set(g)) == 1 for g in completos) / len(completos) if completos else None,
        "acordo_par_a_par": sum(pares) / len(pares) if pares else None,
        "kappa_fleiss": fleiss_kappa(completos) if completos else None,
    }


def estabilidade(dados, julgadora="J1"):
    julg = dados["julgamentos"]
    julg = julg[(julg["julgadora"] == julgadora) & julg["criterio"].isin(REQUISITOS)]
    obj = dados["objetiva"]
    linhas = []
    chaves = sorted(set(zip(dados["planos"]["modelo"], dados["planos"]["condicao"])))
    for modelo, condicao in chaves:
        recorte = julg[(julg["modelo"] == modelo) & (julg["condicao"] == condicao)]
        binarios, tres = [], []
        for _, grupo in recorte.groupby(["topico", "criterio"]):
            grupo = grupo.sort_values("repeticao")
            binarios.append(list(grupo["atendido"]))
            tres.append(list(grupo["rotulo"]))
        temporal = []
        if len(obj):
            o = obj[(obj["modelo"] == modelo) & (obj["condicao"] == condicao) & (obj["estado"] != "nao_verificavel")]
            temporal = [list(g.sort_values("repeticao")["estado"]) for _, g in o.groupby("topico")]
        b, t, e = _resumo(binarios), _resumo(tres), _resumo(temporal)
        linhas.append({
            "modelo": modelo, "condicao": condicao, "celulas_criterio_completas": b["celulas_completas"],
            "pct_unanime_binario": b["pct_unanime"], "acordo_par_a_par_binario": b["acordo_par_a_par"],
            "kappa_fleiss_binario": b["kappa_fleiss"],
            "pct_unanime_3_rotulos": t["pct_unanime"], "acordo_par_a_par_3_rotulos": t["acordo_par_a_par"],
            "kappa_fleiss_3_rotulos": t["kappa_fleiss"],
            "topicos_T01_completos": e["celulas_completas"], "pct_unanime_T01": e["pct_unanime"],
        })
    return linhas
