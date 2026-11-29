"""Executa as análises do adendo-analise-v1 a partir do SQLite (somente leitura).

Uso, a partir de research-local-models/:
    python analysis/run_all.py --banco data/piloto_v1/real/experimento.sqlite \
        --saida analysis/saidas/piloto --rotulo "PILOTO — não usar no artigo"

O modelo misto (M1/M2) usa R + lme4 via Rscript: informe o executável com
--rscript ou a variável EDUADOCS_RSCRIPT. Sem R, essa etapa é registrada como
não executada; a GEE (nível S3) só roda quando S0–S2 não convergem.
"""

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(AQUI))
if (AQUI / ".pydeps").exists():
    sys.path.append(str(AQUI / ".pydeps"))

import numpy as np
import pandas as pd

from dados import COERENCIA, REQUISITOS, ROTULOS, carregar
import corretude_executavel as corretude
from estabilidade import estabilidade
import estatistica as est
from grafico import grafico_efeitos


def _com_rotulo(df, rotulo):
    df = df.copy()
    df.insert(0, "rotulo", rotulo)
    return df


def _grava_csv(df, caminho, rotulo):
    _com_rotulo(df, rotulo).to_csv(caminho, index=False, encoding="utf-8")


# 1. Distribuição dos rótulos ---------------------------------------------------------

def tabela_rotulos(julg):
    linhas = []
    for (j, m, c, k), g in julg.groupby(["julgadora", "modelo", "condicao", "criterio"], sort=True):
        n = len(g)
        nao = g[g["rotulo"] == "nao_atendido"]
        linhas.append({
            "julgadora": j, "modelo": m, "condicao": c, "criterio": k, "n": n,
            **{f"pct_{r}": 100 * float((g["rotulo"] == r).mean()) for r in ROTULOS},
            "pct_nao_atendido_por_ausencia": 100 * float((nao["n_evidencias"] == 0).sum()) / n,
            "pct_nao_atendido_por_contradicao": 100 * float((nao["n_evidencias"] > 0).sum()) / n,
        })
    return pd.DataFrame(linhas)


# 2. Modelo misto ----------------------------------------------------------------------

def dados_modelo(dados, julgadora, criterios, slots=None, consenso=False, excluir_truncados=False, excluir_modelos_separados=False):
    """Prepara os dados de M1/M2. Devolve (df, criterios_excluidos, modelos_excluidos).

    Regra por critério: v1, seção 5. Regra por modelo (`excluir_modelos_separados`):
    v2, A2 — só para M1 sobre R01–R07; calculada antes e independentemente da regra
    por critério."""
    julg = dados["julgamentos"]
    base = julg[julg["criterio"].isin(criterios)]
    if consenso:
        j1 = base[base["julgadora"] == "J1"]
        j2 = base[base["julgadora"] == "J2"][["slot_id", "criterio", "atendido"]].rename(columns={"atendido": "atendido_j2"})
        base = j1.merge(j2, on=["slot_id", "criterio"], how="inner")
        base["atendido"] = (base["atendido"] & base["atendido_j2"]).astype(int)
    else:
        base = base[base["julgadora"] == julgadora]
    if slots is not None:
        base = base[base["slot_id"].isin(slots)]
    if excluir_truncados:
        base = base[base["done_reason"] != "length"]
    params = dados["modelos"].set_index("modelo")["parametros"]
    lp = np.log2(params.astype(float))
    df = pd.DataFrame({
        "y": base["atendido"].astype(int), "condicao": base["condicao"], "modelo": base["modelo"],
        "criterio": base["criterio"], "topico": base["topico"], "par": base["par_id"], "plano": base["slot_id"],
        "lp": base["modelo"].map(lp - lp.mean()) if lp.notna().all() else np.nan,
    })
    modelos_excluidos = []
    if excluir_modelos_separados:
        for m, g in df.groupby("modelo"):
            medias = g.groupby("condicao")["y"].mean()
            if len(medias) == 2 and medias.isin([0.0, 1.0]).all():
                modelos_excluidos.append(m)
    excluidos = []
    for k, g in df.groupby("criterio"):
        medias = g.groupby("condicao")["y"].mean()
        if len(medias) < 2 or medias.isin([0.0, 1.0]).any():
            excluidos.append(k)
    df = df[~df["criterio"].isin(excluidos) & ~df["modelo"].isin(modelos_excluidos)].reset_index(drop=True)
    return df, sorted(excluidos), sorted(modelos_excluidos)


def especificacoes(dados):
    # amostra pré-registrada efetivamente julgada por J2 (com o J2 estendido, J2 cobre também os demais planos)
    marcados = set(dados["planos"].loc[dados["planos"]["amostra_j2"], "slot_id"])
    amostra = set(dados["julgamentos"].query("julgadora == 'J2'")["slot_id"]) & marcados
    m1 = dict(criterios=REQUISITOS, excluir_modelos_separados=True)  # v2, A2
    return [
        ("principal_M1", "M1", dict(julgadora="J1", **m1)),
        ("principal_M2", "M2", dict(julgadora="J1", criterios=REQUISITOS)),
        ("sens_A_J2", "M1", dict(julgadora="J2", **m1)),
        ("sens_B_J1_amostra", "M1", dict(julgadora="J1", slots=amostra, **m1)),
        ("sens_C_consenso", "M1", dict(julgadora="J1", consenso=True, **m1)),
        ("sens_D_sem_truncados", "M1", dict(julgadora="J1", excluir_truncados=True, **m1)),
        ("exploratoria_coerencia", "M1", dict(julgadora="J1", criterios=COERENCIA)),
    ]


def gee(df, modelo):
    # Importação direta do módulo GEE: statsmodels.api carrega módulos gráficos
    # incompatíveis com pandas 3 e não é necessário aqui.
    from statsmodels.genmod.cov_struct import Exchangeable
    from statsmodels.genmod.families import Binomial
    from statsmodels.genmod.generalized_estimating_equations import GEE
    fixos = ("C(condicao, Treatment('C1')) + C(modelo, Treatment('llama3.2:1b'))" if modelo == "M1"
             else "C(condicao, Treatment('C1')) * lp") + " + C(criterio) + C(topico)"
    df = df.copy()
    for coluna in ("condicao", "modelo", "criterio", "topico", "par", "plano"):
        df[coluna] = df[coluna].astype(object)  # patsy não reconhece o dtype de texto do pandas 3
    # M1: agrupamento por plano (v1). M2: agrupamento por modelo (v2, A1).
    grupos = "plano" if modelo == "M1" else "modelo"
    ajuste = GEE.from_formula("y ~ " + fixos, groups=grupos, data=df, family=Binomial(),
                              cov_struct=Exchangeable()).fit()
    ic = ajuste.conf_int()
    nota = None if modelo == "M1" else f"GEE agrupada por modelo ({df['modelo'].nunique()} agrupamentos): erros robustos imprecisos."
    return {"nivel": "S3", "convergiu": True, "agrupamento_gee": grupos, "nota": nota,
            "efeitos_marginais": {"status": "nao_calculado: nível S3 (GEE)"}, "coeficientes": [
        {"termo": t, "estimativa": float(ajuste.params[t]), "erro_padrao": float(ajuste.bse[t]), "z": float(ajuste.tvalues[t]),
         "p": float(ajuste.pvalues[t]), "odds_ratio": float(np.exp(ajuste.params[t])),
         "ic95_inferior": float(np.exp(ic.loc[t, 0])), "ic95_superior": float(np.exp(ic.loc[t, 1]))} for t in ajuste.params.index]}


def _caminho_para_r(rscript, caminho):
    """Converte caminhos do WSL para o Windows quando o Rscript é um .exe do Windows."""
    if rscript and rscript.lower().endswith(".exe") and sys.platform.startswith("linux"):
        return subprocess.run(["wslpath", "-w", str(Path(caminho).resolve())], capture_output=True, text=True, check=True).stdout.strip()
    return str(caminho)


def modelos_mistos(dados, saida, rscript, ids=None, maxfun_por_nivel=None):
    """`ids` e `maxfun_por_nivel` existem só para testes (subconjunto de especificações e
    limite do otimizador para provocar não convergência); a análise usa os padrões."""
    pasta = saida / "glmm"
    pasta.mkdir(parents=True, exist_ok=True)
    specs, preparados = [], {}
    for ident, modelo, kwargs in especificacoes(dados):
        if ids is not None and ident not in ids:
            continue
        df, excluidos, modelos_excluidos = dados_modelo(dados, **kwargs)
        preparados[ident] = (modelo, df, excluidos, modelos_excluidos)
        if df.empty or df["condicao"].nunique() < 2 or (modelo == "M2" and df["lp"].isna().any()):
            continue
        caminho = pasta / f"{ident}.csv"
        df.to_csv(caminho, index=False, encoding="utf-8")
        spec = {"id": ident, "modelo": modelo, "dados": _caminho_para_r(rscript, caminho)}
        if maxfun_por_nivel and ident in maxfun_por_nivel:
            spec["maxfun_por_nivel"] = maxfun_por_nivel[ident]
        specs.append(spec)
    resumo = {"rscript": rscript, "especificacoes": {}}
    for ident, (modelo, df, excluidos, modelos_excluidos) in preparados.items():
        motivo = None
        if df.empty or df["condicao"].nunique() < 2:
            motivo = "sem dados suficientes nas duas condições"
        elif modelo == "M2" and df["lp"].isna().any():
            motivo = "número de parâmetros indisponível para algum modelo"
        resumo["especificacoes"][ident] = {"modelo": modelo, "n_observacoes": len(df), "criterios_excluidos_por_separacao": excluidos,
                                           "modelos_excluidos_por_separacao": modelos_excluidos,
                                           "modelos_incluidos": sorted(df["modelo"].unique().tolist()) if len(df) else [],
                                           "status": motivo or "pendente"}
    if not rscript:
        for r in resumo["especificacoes"].values():
            if r["status"] == "pendente":
                r["status"] = "nao_executado: Rscript não encontrado (instale R + lme4 e use --rscript)"
        return resumo
    (pasta / "especificacoes.json").write_text(json.dumps(specs, ensure_ascii=False, indent=2), encoding="utf-8")
    processo = subprocess.run([rscript, *(_caminho_para_r(rscript, p) for p in (AQUI / "glmm.R", pasta / "especificacoes.json", pasta / "resultado_r.json"))],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
    if processo.returncode != 0:
        resumo["erro_r"] = processo.stderr[-2000:]
        for r in resumo["especificacoes"].values():
            if r["status"] == "pendente":
                r["status"] = "erro na execução do R"
        return resumo
    saida_r = json.loads((pasta / "resultado_r.json").read_text(encoding="utf-8"))
    resumo.update({"r_versao": saida_r["r_versao"], "lme4_versao": saida_r["lme4_versao"],
                   "marginaleffects_versao": saida_r.get("marginaleffects_versao")})
    for r in saida_r["resultados"]:
        alvo = resumo["especificacoes"][r["id"]]
        alvo["tentativas_glmer"] = r["tentativas"]
        if r["convergiu"]:
            alvo.update({"status": "ok", "nivel": r["nivel"], **r["resultado"], "efeitos_marginais": r.get("efeitos_marginais")})
        else:
            try:
                alvo.update({"status": "ok", **gee(preparados[r["id"]][1], r["modelo"])})
            except Exception as erro:  # registrado, nunca silenciado
                alvo["status"] = f"nenhum nível glmer convergiu; GEE falhou: {type(erro).__name__}: {erro}"
    return resumo


# 3. Wilcoxon por modelo ----------------------------------------------------------------

def proporcoes_por_topico(dados, julgadora="J1"):
    julg = dados["julgamentos"]
    j = julg[(julg["julgadora"] == julgadora) & julg["criterio"].isin(REQUISITOS)]
    por_plano = j.groupby(["modelo", "topico", "condicao", "slot_id"])["atendido"].mean().reset_index()
    return por_plano.groupby(["modelo", "topico", "condicao"])["atendido"].mean().unstack("condicao")


def topicos_desbalanceados(dados, julgadora="J1"):
    """v2, A8: por modelo, tópicos em que C1 e C2 têm números diferentes de repetições
    disponíveis (planos com julgamento da julgadora)."""
    julg = dados["julgamentos"]
    j = julg[(julg["julgadora"] == julgadora) & julg["criterio"].isin(REQUISITOS)]
    contagem = j.groupby(["modelo", "topico", "condicao"])["slot_id"].nunique().unstack("condicao")
    for c in ("C1", "C2"):
        if c not in contagem:
            contagem[c] = 0
    contagem = contagem.fillna(0)
    diferentes = contagem[contagem["C1"] != contagem["C2"]]
    return {m: int((diferentes.index.get_level_values(0) == m).sum()) for m in dados["modelos"]["modelo"]}


def wilcoxon_por_modelo(dados, ordem_modelos):
    tabela = proporcoes_por_topico(dados)
    desbalanceados = topicos_desbalanceados(dados)
    linhas = []
    for modelo in ordem_modelos:
        if modelo not in tabela.index.get_level_values(0):
            linhas.append({"modelo": modelo, "n_topicos": 0, "testavel": False, "topicos_desbalanceados": desbalanceados.get(modelo, 0)})
            continue
        t = tabela.loc[modelo].dropna()
        if "C1" not in t or "C2" not in t:
            linhas.append({"modelo": modelo, "n_topicos": 0, "testavel": False, "topicos_desbalanceados": desbalanceados.get(modelo, 0)})
            continue
        d = (t["C2"] - t["C1"]).to_numpy()
        w = est.wilcoxon_pareado(d)
        linhas.append({
            "modelo": modelo, "n_topicos": len(d), "topicos_desbalanceados": desbalanceados.get(modelo, 0),
            "n_nao_nulas": w["n_nao_nulas"], "testavel": w["testavel"],
            "estatistica_W": w["estatistica"], "p": w["p"],
            "diferenca_media_pp": 100 * float(np.mean(d)),
            "ic95_diferenca_pp": [100 * x for x in est.bootstrap_ic(d, np.mean, semente=20261126)],
            "rank_biserial": est.rank_biserial_pareado(d),
            "ic95_rank_biserial": list(est.bootstrap_ic(d, est.rank_biserial_pareado, semente=20261126)),
        })
    ajustados = est.holm([l.get("p") if l.get("testavel") else None for l in linhas])
    for linha, p in zip(linhas, ajustados):
        linha["p_holm"] = p
    return linhas


# 5. Concordância -----------------------------------------------------------------------

def eh_gemma(modelo):
    """v2, A3: família Gemma (linhagem comum com J2)."""
    return str(modelo).startswith("gemma")


def concordancia(dados):
    """Concordância sobre todos os planos (v1) e, separadamente, Gemma e demais (v2, A3).
    As contingências 3 × 3 de `todos` mantêm o formato do v1; as dos grupos ficam à parte."""
    julg = dados["julgamentos"]
    j1 = julg[julg["julgadora"] == "J1"][["slot_id", "criterio", "rotulo", "modelo"]]
    j2 = julg[julg["julgadora"] == "J2"][["slot_id", "criterio", "rotulo"]]
    todos = j1.merge(j2, on=["slot_id", "criterio"], suffixes=("_j1", "_j2"))
    gemma = todos["modelo"].map(eh_gemma).astype(bool)  # booleano explícito: série vazia de object seria lida como seleção de colunas
    grupos = {"todos": todos, "gemma": todos[gemma], "outros": todos[~gemma]}
    linhas, contingencias, contingencias_grupos = [], {}, {}
    for grupo, pares in grupos.items():
        l, c = _concordancia_grupo(pares, grupo)
        linhas += l
        if grupo == "todos":
            contingencias = c
        else:
            contingencias_grupos[grupo] = c
    return linhas, contingencias, contingencias_grupos


def _concordancia_grupo(pares, grupo):
    linhas, contingencias = [], {}
    for k in REQUISITOS + COERENCIA:
        g = pares[pares["criterio"] == k]
        if g.empty:
            continue
        a3, b3 = g["rotulo_j1"].to_numpy(), g["rotulo_j2"].to_numpy()
        a2, b2 = (a3 == "atendido"), (b3 == "atendido")
        par2, par3 = np.column_stack([a2, b2]), np.column_stack([a3, b3])
        for nome, (a, b, cats, matriz) in {"binaria": (a2, b2, [True, False], par2), "tres_rotulos": (a3, b3, list(ROTULOS), par3)}.items():
            linhas.append({
                "grupo": grupo, "criterio": k, "codificacao": nome, "n_planos": len(g),
                "acordo": est.acordo_percentual(a, b),
                "ic95_acordo": list(est.bootstrap_ic(matriz, lambda m: est.acordo_percentual(m[:, 0], m[:, 1]), n=2000, semente=20261127)),
                "kappa": est.kappa_cohen(a, b, cats),
                "ic95_kappa": list(est.bootstrap_ic(matriz, lambda m, c=cats: est.kappa_cohen(m[:, 0], m[:, 1], c), n=2000, semente=20261127)),
                "ac1": est.ac1_gwet(a, b, cats),
                "ic95_ac1": list(est.bootstrap_ic(matriz, lambda m, c=cats: est.ac1_gwet(m[:, 0], m[:, 1], c), n=2000, semente=20261127)),
            })
        contingencias[k] = pd.crosstab(pd.Categorical(a3, categories=ROTULOS), pd.Categorical(b3, categories=ROTULOS),
                                       rownames=["J1"], colnames=["J2"], dropna=False).to_dict()
    return linhas, contingencias


def sens_a_gemma(dados):
    """v2, A3: Sensibilidade A descrita separadamente para Gemma e demais.
    `atendido` em R01–R07 por J2 e por J1 nos mesmos planos (julgados por ambas)."""
    julg = dados["julgamentos"]
    j = julg[julg["criterio"].isin(REQUISITOS)]
    j2 = j[j["julgadora"] == "J2"][["slot_id", "criterio", "atendido", "modelo", "condicao"]]
    j1 = j[j["julgadora"] == "J1"][["slot_id", "criterio", "atendido"]].rename(columns={"atendido": "atendido_j1"})
    pares = j2.merge(j1, on=["slot_id", "criterio"], how="inner")
    pares["grupo"] = np.where(pares["modelo"].map(eh_gemma), "gemma", "outros")
    linhas = []
    for (grupo, condicao), g in pares.groupby(["grupo", "condicao"], sort=True):
        linhas.append({"grupo": grupo, "condicao": condicao, "planos": int(g["slot_id"].nunique()), "observacoes": len(g),
                       "pct_atendido_J2": 100 * float(g["atendido"].mean()), "pct_atendido_J1_mesmos_planos": 100 * float(g["atendido_j1"].mean())})
    return linhas


# Truncamento (v2, A5) ------------------------------------------------------------------

def truncamento(dados):
    p = dados["planos"][dados["planos"]["entregue"]]
    linhas = []
    for (m, c), g in p.groupby(["modelo", "condicao"], sort=True):
        truncados = int((g["done_reason"] == "length").sum())
        linhas.append({"modelo": m, "condicao": c, "planos_entregues": len(g), "truncados": truncados,
                       "pct_truncados": 100 * truncados / len(g)})
    pivo = p.assign(t=(p["done_reason"] == "length")).pivot_table(index="par_id", columns="condicao", values="t", aggfunc="first").dropna()
    b = int((pivo["C1"].astype(bool) & ~pivo["C2"].astype(bool)).sum()) if len(pivo) else 0
    c = int((pivo["C2"].astype(bool) & ~pivo["C1"].astype(bool)).sum()) if len(pivo) else 0
    return linhas, {"pares_com_dois_planos": len(pivo), "so_C1_truncado": b, "so_C2_truncado": c, "p_mcnemar_exato": est.mcnemar_exato(b, c)}


# 6. Coerência temporal -----------------------------------------------------------------

def temporal(dados):
    obj = dados["objetiva"]
    linhas = []
    for (m, c), g in obj.groupby(["modelo", "condicao"], sort=True):
        verificaveis = g[g["estado"].isin(["divergente", "consistente"])]
        linhas.append({
            "modelo": m, "condicao": c, "planos": len(g),
            "divergente": int((g["estado"] == "divergente").sum()), "consistente": int((g["estado"] == "consistente").sum()),
            "nao_verificavel": int((g["estado"] == "nao_verificavel").sum()),
            "pct_divergente_entre_verificaveis": 100 * float((verificaveis["estado"] == "divergente").mean()) if len(verificaveis) else None,
            "total_declarado_divergente": int((g["estado_total_declarado"] == "divergente").sum()),
            "diferenca_alvo_mediana": float(g["diferenca_alvo_minutos"].median()) if g["diferenca_alvo_minutos"].notna().any() else None,
        })
    pivo = obj[obj["estado"].isin(["divergente", "consistente"])].pivot_table(index="par_id", columns="condicao", values="estado", aggfunc="first").dropna()
    b = int(((pivo.get("C1") == "divergente") & (pivo.get("C2") == "consistente")).sum()) if len(pivo) else 0
    c = int(((pivo.get("C2") == "divergente") & (pivo.get("C1") == "consistente")).sum()) if len(pivo) else 0
    return linhas, {"pares_verificaveis": len(pivo), "so_C1_divergente": b, "so_C2_divergente": c, "p_mcnemar_exato": est.mcnemar_exato(b, c)}


# 7. Indicadores operacionais -----------------------------------------------------------

def operacionais(dados):
    p = dados["planos"][dados["planos"]["entregue"]]
    linhas = []
    for (m, c), g in p.groupby(["modelo", "condicao"], sort=True):
        linha = {"modelo": m, "condicao": c, "planos": len(g)}
        for coluna in ("latencia_s", "prompt_eval_count", "eval_count"):
            por_topico = g.groupby("topico")[coluna].median().dropna()
            linha[f"{coluna}_mediana"] = float(por_topico.median()) if len(por_topico) else None
            linha[f"{coluna}_iiq"] = [float(por_topico.quantile(0.25)), float(por_topico.quantile(0.75))] if len(por_topico) else None
        linhas.append(linha)
    return linhas


def ausencias_por_criterio(dados):
    """Adendo v3: critérios sem rótulo por citação inválida (falha por critério), por julgadora × modelo × condição × critério."""
    a = dados.get("ausencias_citacao")
    if a is None or a.empty:
        return []
    return (a.groupby(["julgadora", "modelo", "condicao", "criterio"]).size().rename("ausentes").reset_index()
             .to_dict(orient="records"))


def falhas(dados):
    f = dados["falhas"]
    return f.groupby(["fase", "julgadora", "modelo", "condicao", "status"]).size().reset_index(name="tentativas_falhas") if len(f) else f


# Relatório -----------------------------------------------------------------------------

def _fmt(v, casas=2):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_fmt(x, casas) for x in v) + "]"
    return f"{v:.{casas}f}" if isinstance(v, float) else str(v)


def grafico_marginal_m2(mm, dados, ordem, saida, rotulo):
    """v2, A6: efeito marginal de C2 por modelo (M2 avaliado em cada lp), ordenado por lp."""
    e = mm["especificacoes"].get("principal_M2", {})
    me = e.get("efeitos_marginais") or {}
    if me.get("status") != "ok":
        return {"status": "nao_gerado: " + (me.get("status") or e.get("status", "M2 indisponível"))}
    params = dados["modelos"].set_index("modelo")["parametros"].astype(float)
    lp = np.log2(params) - np.log2(params).mean()
    por_lp = me["por_lp"]
    linhas = []
    for modelo in ordem:
        alvo = next((x for x in por_lp if math.isclose(x["lp"], lp[modelo], abs_tol=1e-9)), None)
        linhas.append({"modelo": modelo, "diferenca_media_pp": alvo["estimativa_pp"] if alvo else None,
                       "ic95_diferenca_pp": [alvo["ic95_inferior_pp"], alvo["ic95_superior_pp"]] if alvo else [None, None]})
    grafico_efeitos(linhas, dados["modelos"], saida / "4b_efeito_marginal_C2_M2_por_lp.svg", rotulo,
                    subtitulo="Efeito marginal de C2 − C1 pelo M2 em cada lp (pontos percentuais), IC 95% delta")
    return {"status": "ok", "arquivo": "4b_efeito_marginal_C2_M2_por_lp.svg", "valores": linhas}


def executar(banco, saida, rotulo, rscript=None, j2_estendido=None):
    saida.mkdir(parents=True, exist_ok=True)
    dados = carregar(banco, j2_estendido)
    ordem = dados["modelos"].sort_values("parametros", na_position="last")["modelo"].tolist()
    resultados = {"rotulo": rotulo, "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "banco": Path(banco).resolve().as_posix(), "plano_de_analise": "adendo-analise-v1 com adendo-analise-v2 (A1–A9) e adendo-v3 (corretude executável e estabilidade)"
                  + (" + adendo-v4 (J2 estendido: concordância e sensibilidades A e C sobre todos os planos)" if j2_estendido else ""),
                  "j2_estendido": Path(j2_estendido).resolve().as_posix() if j2_estendido else None,
                  "versoes": {"python": sys.version.split()[0], "pandas": pd.__version__, "numpy": np.__version__}}

    t1 = tabela_rotulos(dados["julgamentos"])
    _grava_csv(t1, saida / "1_rotulos_por_modelo_condicao_criterio.csv", rotulo)
    resultados["modelos_mistos"] = modelos_mistos(dados, saida, rscript)
    resultados["wilcoxon"] = wilcoxon_por_modelo(dados, ordem)
    grafico_efeitos(resultados["wilcoxon"], dados["modelos"], saida / "4_efeito_C2_por_modelo.svg", rotulo)
    resultados["grafico_efeito_marginal_M2"] = grafico_marginal_m2(resultados["modelos_mistos"], dados, ordem, saida, rotulo)
    resultados["concordancia"], contingencias, contingencias_grupos = concordancia(dados)
    resultados["contingencias_3x3"] = contingencias
    resultados["contingencias_3x3_por_grupo"] = contingencias_grupos
    resultados["sens_A_por_grupo"] = sens_a_gemma(dados)
    resultados["temporal"], resultados["temporal_mcnemar"] = temporal(dados)
    resultados["operacionais"] = operacionais(dados)
    resultados["truncamento"], resultados["truncamento_mcnemar"] = truncamento(dados)
    por_plano = corretude.avaliar_banco(banco)
    resultados["corretude"], resultados["corretude_mcnemar"] = corretude.resumir(por_plano, est.mcnemar_exato)
    resultados["corretude_versao"] = corretude.VERSAO
    _grava_csv(pd.DataFrame([{k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v) for k, v in r.items()}
                             for r in por_plano]), saida / "9b_corretude_por_plano.csv", rotulo)
    resultados["estabilidade"] = estabilidade(dados)
    resultados["ausencias_por_citacao"] = ausencias_por_criterio(dados)
    f = falhas(dados)
    _grava_csv(f, saida / "falhas.csv", rotulo)
    for nome, chave in (("3_wilcoxon_por_modelo.csv", "wilcoxon"), ("5_concordancia.csv", "concordancia"),
                        ("5b_sens_A_gemma_e_demais.csv", "sens_A_por_grupo"), ("6_temporal.csv", "temporal"),
                        ("7_operacionais.csv", "operacionais"), ("8_truncamento.csv", "truncamento"),
                        ("9_corretude_executavel.csv", "corretude"), ("10_estabilidade.csv", "estabilidade"),
                        ("11_ausencias_por_citacao.csv", "ausencias_por_citacao")):
        _grava_csv(pd.DataFrame(resultados[chave]), saida / nome, rotulo)
    resultados["cobertura"] = {
        "vagas": len(dados["planos"]), "planos_entregues": int(dados["planos"]["entregue"].sum()),
        "planos_julgados_J1": int(dados["julgamentos"].query("julgadora == 'J1'")["slot_id"].nunique()),
        "planos_julgados_J2": int(dados["julgamentos"].query("julgadora == 'J2'")["slot_id"].nunique()),
        "verificacoes_temporais": len(dados["objetiva"]), "tentativas_com_falha": len(dados["falhas"]),
        "criterios_ausentes_por_citacao": len(dados["ausencias_citacao"]),
    }
    (saida / "resultados.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    (saida / "RELATORIO.md").write_text(relatorio_md(resultados), encoding="utf-8")
    return resultados


def relatorio_md(r):
    L = [f"# {r['rotulo']}", "", f"Análises do `{r['plano_de_analise']}` geradas em {r['gerado_em']} a partir de `{r['banco']}`.", "",
         "## Cobertura", "", "| Item | Valor |", "|---|---:|"]
    L += [f"| {k} | {v} |" for k, v in r["cobertura"].items()]
    if r.get("j2_estendido"):
        L += ["", "> **Análise estendida (adendo v4, sensibilidade).** J2 cobre todos os planos (amostra + `j2_estendido`). "
              "Nesta saída, `sens_A_J2` é a Sensibilidade E (M1 com J2 em todos os planos), `sens_C_consenso` usa todos os "
              "planos com J1 e J2, e a concordância J1 × J2 é calculada sobre todos eles. `sens_B_J1_amostra` continua restrita "
              "à amostra pré-registrada. A análise principal (H1, H2) é a da saída sem `--j2-estendido`."]
    L += ["", "## 2. Modelos mistos (M1: H1; M2: H2)", ""]
    mm = r["modelos_mistos"]
    if mm.get("r_versao"):
        L.append(f"{mm['r_versao']}; lme4 {mm['lme4_versao']}; marginaleffects {mm.get('marginaleffects_versao') or 'ausente'}.")
    L += ["", "| Especificação | Modelo | Observações | Critérios excluídos | Modelos excluídos | Status | Nível | Termo-chave | OR [IC 95%] | p | C2−C1 marginal (pp) [IC 95%] |",
          "|---|---|---:|---|---|---|---|---|---|---:|---|"]
    for ident, e in mm["especificacoes"].items():
        termo = None
        if e.get("coeficientes"):
            alvo = "condicaoC2:lp" if e["modelo"] == "M2" else "condicaoC2"
            termo = next((c for c in e["coeficientes"] if c["termo"].replace("C(condicao, Treatment('C1'))[T.C2]", "condicaoC2") == alvo), None)
        me = e.get("efeitos_marginais") or {}
        global_ = (me.get("global") or [None])[0] if me.get("status") == "ok" else None
        L.append(f"| {ident} | {e['modelo']} | {e['n_observacoes']} | {', '.join(e['criterios_excluidos_por_separacao']) or '—'} | "
                 f"{', '.join(e.get('modelos_excluidos_por_separacao') or []) or '—'} | {e['status']} | "
                 f"{e.get('nivel', '—')} | {termo['termo'] if termo else '—'} | "
                 f"{_fmt(termo['odds_ratio']) + ' ' + _fmt([termo['ic95_inferior'], termo['ic95_superior']]) if termo else '—'} | {_fmt(termo['p'], 4) if termo else '—'} | "
                 f"{_fmt(global_['estimativa_pp'], 1) + ' ' + _fmt([global_['ic95_inferior_pp'], global_['ic95_superior_pp']], 1) if global_ else (me.get('status') or '—')} |")
        if e.get("nota"):
            L.append(f"| ↳ {ident} | | | | | {e['nota']} | | | | | |")
    g = r.get("grafico_efeito_marginal_M2", {})
    L += ["", f"Efeito marginal por modelo (M2 em cada lp, v2 A4/A6): "
          f"{'`' + g['arquivo'] + '`' if g.get('status') == 'ok' else g.get('status', '—')}. Por modelo em M1: `resultados.json`."]
    L += ["", "## 3. Wilcoxon pareado por modelo (J1, R01–R07; Holm sobre 10)", "",
          "| Modelo | Tópicos | Desbalanceados (v2 A8) | Não nulas | W | p | p Holm | C2−C1 (pp) [IC 95%] | r rank-biserial [IC 95%] |", "|---|---:|---:|---:|---:|---:|---:|---|---|"]
    for w in r["wilcoxon"]:
        L.append(f"| {w['modelo']} | {w.get('n_topicos', 0)} | {w.get('topicos_desbalanceados', '—')} | {w.get('n_nao_nulas', '—')} | {_fmt(w.get('estatistica_W'), 1)} | {_fmt(w.get('p'), 4)} | "
                 f"{_fmt(w.get('p_holm'), 4)} | {_fmt(w.get('diferenca_media_pp'), 1)} {_fmt(w.get('ic95_diferenca_pp'), 1)} | "
                 f"{_fmt(w.get('rank_biserial'))} {_fmt(w.get('ic95_rank_biserial'))} |")
    L += ["", "Gráfico: `4_efeito_C2_por_modelo.svg`.", "", "## 5. Concordância J1 × J2", "",
          "Grupos: `todos` (v1); `gemma` e `outros` (v2, A3: linhagem comum de Gemma com J2).", "",
          "| Grupo | Critério | Codificação | Planos | Acordo | κ | AC1 |", "|---|---|---|---:|---|---|---|"]
    for c in r["concordancia"]:
        L.append(f"| {c['grupo']} | {c['criterio']} | {c['codificacao']} | {c['n_planos']} | {_fmt(c['acordo'])} {_fmt(c['ic95_acordo'])} | "
                 f"{_fmt(c['kappa'])} {_fmt(c['ic95_kappa'])} | {_fmt(c['ac1'])} {_fmt(c['ic95_ac1'])} |")
    L += ["", "### Sensibilidade A por grupo (v2, A3; descritivo, R01–R07)", "",
          "| Grupo | Condição | Planos | Observações | % atendido J2 | % atendido J1 (mesmos planos) |", "|---|---|---:|---:|---:|---:|"]
    L += [f"| {s['grupo']} | {s['condicao']} | {s['planos']} | {s['observacoes']} | {_fmt(s['pct_atendido_J2'], 1)} | {_fmt(s['pct_atendido_J1_mesmos_planos'], 1)} |"
          for s in r["sens_A_por_grupo"]]
    m = r["temporal_mcnemar"]
    L += ["", "## 6. Coerência temporal (T01; H3 exploratória)", "",
          f"McNemar exato: {m['pares_verificaveis']} pares verificáveis; só C1 divergente = {m['so_C1_divergente']}; "
          f"só C2 divergente = {m['so_C2_divergente']}; p = {_fmt(m['p_mcnemar_exato'], 4)}.", "",
          "| Modelo | Condição | Planos | Divergente | Consistente | Não verificável | % div. (verificáveis) |", "|---|---|---:|---:|---:|---:|---:|"]
    L += [f"| {t['modelo']} | {t['condicao']} | {t['planos']} | {t['divergente']} | {t['consistente']} | {t['nao_verificavel']} | "
          f"{_fmt(t['pct_divergente_entre_verificaveis'], 1)} |" for t in r["temporal"]]
    L += ["", "## 7. Indicadores operacionais (mediana entre tópicos [IIQ])", "",
          "| Modelo | Condição | Planos | Latência (s) | prompt_eval_count | eval_count |", "|---|---|---:|---|---|---|"]
    L += [f"| {o['modelo']} | {o['condicao']} | {o['planos']} | {_fmt(o['latencia_s_mediana'], 1)} {_fmt(o['latencia_s_iiq'], 1)} | "
          f"{_fmt(o['prompt_eval_count_mediana'], 0)} {_fmt(o['prompt_eval_count_iiq'], 0)} | {_fmt(o['eval_count_mediana'], 0)} {_fmt(o['eval_count_iiq'], 0)} |"
          for o in r["operacionais"]]
    t = r["truncamento_mcnemar"]
    L += ["", "## 8. Truncamento por condição (v2, A5; exploratório)", "",
          f"McNemar exato: {t['pares_com_dois_planos']} pares com os dois planos; só C1 truncado = {t['so_C1_truncado']}; "
          f"só C2 truncado = {t['so_C2_truncado']}; p = {_fmt(t['p_mcnemar_exato'], 4)}.", "",
          "| Modelo | Condição | Entregues | Truncados | % truncados |", "|---|---|---:|---:|---:|"]
    L += [f"| {x['modelo']} | {x['condicao']} | {x['planos_entregues']} | {x['truncados']} | {_fmt(x['pct_truncados'], 1)} |" for x in r["truncamento"]]
    L += ["", "## 9. Corretude executável do código (adendo v3; exploratória)", "",
          "Python: ap-01..04, es-03, es-04 (sintaxe por `ast`, execução isolada). SQL: bd-01..03 (SQLite em memória). "
          "Percentuais sobre os planos com o indicador verificável (n).", ""]
    for nome, t in r["corretude_mcnemar"].items():
        L.append(f"- McNemar exato, {nome}: {t['pares']} pares; só C1 válido = {t['so_C1_valido']}; só C2 válido = {t['so_C2_valido']}; "
                 f"p = {_fmt(t['p_mcnemar_exato'], 4)}.")
    L += ["", "| Modelo | Condição | Py com código | % sintaxe válida (n) | % executa (n) | SQL com código | % SQL executa (n) |",
          "|---|---|---:|---|---|---:|---|"]
    L += [f"| {c['modelo']} | {c['condicao']} | {c['planos_com_codigo_python']}/{c['planos_alvo_python']} | "
          f"{_fmt(c['pct_py_sintaxe_valida'], 1)} ({c['n_py_sintaxe']}) | {_fmt(c['pct_py_executa'], 1)} ({c['n_py_executa_verificavel']}) | "
          f"{c['planos_com_sql']}/{c['planos_alvo_sql']} | {_fmt(c['pct_sql_executa'], 1)} ({c['n_sql_verificavel']}) |" for c in r["corretude"]]
    L += ["", "## 10. Estabilidade entre repetições (J1, R01–R07; adendo v3; descritiva)", "",
          "| Modelo | Condição | Células completas | % unânime (bin.) | Acordo par a par (bin.) | κ Fleiss (bin.) | % unânime (3 rót.) | κ Fleiss (3 rót.) | % unânime T01 (n) |",
          "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    L += [f"| {e['modelo']} | {e['condicao']} | {e['celulas_criterio_completas']} | {_fmt(e['pct_unanime_binario'], 1)} | "
          f"{_fmt(e['acordo_par_a_par_binario'])} | {_fmt(e['kappa_fleiss_binario'])} | {_fmt(e['pct_unanime_3_rotulos'], 1)} | "
          f"{_fmt(e['kappa_fleiss_3_rotulos'])} | {_fmt(e['pct_unanime_T01'], 1)} ({e['topicos_T01_completos']}) |" for e in r["estabilidade"]]
    L += ["", "## 11. Critérios ausentes por citação inválida (adendo v3; falha por critério)", ""]
    if r["ausencias_por_citacao"]:
        L += ["| Julgadora | Modelo | Condição | Critério | Ausentes |", "|---|---|---|---|---:|"]
        L += [f"| {x['julgadora']} | {x['modelo']} | {x['condicao']} | {x['criterio']} | {x['ausentes']} |" for x in r["ausencias_por_citacao"]]
    else:
        L.append("Nenhum critério ausente por citação inválida.")
    L += ["", "Tabelas completas: `1_rotulos_por_modelo_condicao_criterio.csv`, `3_wilcoxon_por_modelo.csv`, `5_concordancia.csv`, "
          "`5b_sens_A_gemma_e_demais.csv`, `6_temporal.csv`, `7_operacionais.csv`, `8_truncamento.csv`, `9_corretude_executavel.csv`, `9b_corretude_por_plano.csv`, `10_estabilidade.csv`, `11_ausencias_por_citacao.csv`, `falhas.csv`; tudo em `resultados.json`.", ""]
    return "\n".join(L)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--banco", type=Path, required=True)
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--rotulo", required=True, help='Ex.: "PILOTO — não usar no artigo"')
    parser.add_argument("--rscript", default=os.environ.get("EDUADOCS_RSCRIPT") or shutil.which("Rscript"))
    parser.add_argument("--j2-estendido", type=Path, help="Adendo v4: banco do J2 estendido (análise estendida, saída separada)")
    a = parser.parse_args()
    r = executar(a.banco, a.saida, a.rotulo, a.rscript, a.j2_estendido)
    print(json.dumps({"saida": a.saida.resolve().as_posix(), **r["cobertura"],
                      "modelos_mistos": {k: v["status"] for k, v in r["modelos_mistos"]["especificacoes"].items()}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
