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

def dados_modelo(dados, julgadora, criterios, slots=None, consenso=False, excluir_truncados=False):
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
    excluidos = []
    for k, g in df.groupby("criterio"):
        medias = g.groupby("condicao")["y"].mean()
        if len(medias) < 2 or medias.isin([0.0, 1.0]).any():
            excluidos.append(k)
    return df[~df["criterio"].isin(excluidos)].reset_index(drop=True), sorted(excluidos)


def especificacoes(dados):
    amostra = set(dados["julgamentos"].query("julgadora == 'J2'")["slot_id"])
    return [
        ("principal_M1", "M1", dict(julgadora="J1", criterios=REQUISITOS)),
        ("principal_M2", "M2", dict(julgadora="J1", criterios=REQUISITOS)),
        ("sens_A_J2", "M1", dict(julgadora="J2", criterios=REQUISITOS)),
        ("sens_B_J1_amostra", "M1", dict(julgadora="J1", criterios=REQUISITOS, slots=amostra)),
        ("sens_C_consenso", "M1", dict(julgadora="J1", criterios=REQUISITOS, consenso=True)),
        ("sens_D_sem_truncados", "M1", dict(julgadora="J1", criterios=REQUISITOS, excluir_truncados=True)),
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
    ajuste = GEE.from_formula("y ~ " + fixos, groups="plano", data=df, family=Binomial(),
                              cov_struct=Exchangeable()).fit()
    ic = ajuste.conf_int()
    return {"nivel": "S3", "convergiu": True, "coeficientes": [
        {"termo": t, "estimativa": float(ajuste.params[t]), "erro_padrao": float(ajuste.bse[t]), "z": float(ajuste.tvalues[t]),
         "p": float(ajuste.pvalues[t]), "odds_ratio": float(np.exp(ajuste.params[t])),
         "ic95_inferior": float(np.exp(ic.loc[t, 0])), "ic95_superior": float(np.exp(ic.loc[t, 1]))} for t in ajuste.params.index]}


def _caminho_para_r(rscript, caminho):
    """Converte caminhos do WSL para o Windows quando o Rscript é um .exe do Windows."""
    if rscript and rscript.lower().endswith(".exe") and sys.platform.startswith("linux"):
        return subprocess.run(["wslpath", "-w", str(Path(caminho).resolve())], capture_output=True, text=True, check=True).stdout.strip()
    return str(caminho)


def modelos_mistos(dados, saida, rscript):
    pasta = saida / "glmm"
    pasta.mkdir(parents=True, exist_ok=True)
    specs, preparados = [], {}
    for ident, modelo, kwargs in especificacoes(dados):
        df, excluidos = dados_modelo(dados, **kwargs)
        preparados[ident] = (modelo, df, excluidos)
        if df.empty or df["condicao"].nunique() < 2 or (modelo == "M2" and df["lp"].isna().any()):
            continue
        caminho = pasta / f"{ident}.csv"
        df.to_csv(caminho, index=False, encoding="utf-8")
        specs.append({"id": ident, "modelo": modelo, "dados": _caminho_para_r(rscript, caminho)})
    resumo = {"rscript": rscript, "especificacoes": {}}
    for ident, (modelo, df, excluidos) in preparados.items():
        motivo = None
        if df.empty or df["condicao"].nunique() < 2:
            motivo = "sem dados suficientes nas duas condições"
        elif modelo == "M2" and df["lp"].isna().any():
            motivo = "número de parâmetros indisponível para algum modelo"
        resumo["especificacoes"][ident] = {"modelo": modelo, "n_observacoes": len(df), "criterios_excluidos_por_separacao": excluidos,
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
    resumo.update({"r_versao": saida_r["r_versao"], "lme4_versao": saida_r["lme4_versao"]})
    for r in saida_r["resultados"]:
        alvo = resumo["especificacoes"][r["id"]]
        alvo["tentativas_glmer"] = r["tentativas"]
        if r["convergiu"]:
            alvo.update({"status": "ok", "nivel": r["nivel"], **r["resultado"]})
        else:
            try:
                alvo.update({"status": "ok", **gee(preparados[r["id"]][1], r["modelo"])})
            except Exception as erro:  # registrado, nunca silenciado
                alvo["status"] = f"S0–S2 não convergiram; GEE falhou: {type(erro).__name__}: {erro}"
    return resumo


# 3. Wilcoxon por modelo ----------------------------------------------------------------

def proporcoes_por_topico(dados, julgadora="J1"):
    julg = dados["julgamentos"]
    j = julg[(julg["julgadora"] == julgadora) & julg["criterio"].isin(REQUISITOS)]
    por_plano = j.groupby(["modelo", "topico", "condicao", "slot_id"])["atendido"].mean().reset_index()
    return por_plano.groupby(["modelo", "topico", "condicao"])["atendido"].mean().unstack("condicao")


def wilcoxon_por_modelo(dados, ordem_modelos):
    tabela = proporcoes_por_topico(dados)
    linhas = []
    for modelo in ordem_modelos:
        if modelo not in tabela.index.get_level_values(0):
            linhas.append({"modelo": modelo, "n_topicos": 0, "testavel": False})
            continue
        t = tabela.loc[modelo].dropna()
        if "C1" not in t or "C2" not in t:
            linhas.append({"modelo": modelo, "n_topicos": 0, "testavel": False})
            continue
        d = (t["C2"] - t["C1"]).to_numpy()
        w = est.wilcoxon_pareado(d)
        linhas.append({
            "modelo": modelo, "n_topicos": len(d), "n_nao_nulas": w["n_nao_nulas"], "testavel": w["testavel"],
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

def concordancia(dados):
    julg = dados["julgamentos"]
    j1 = julg[julg["julgadora"] == "J1"][["slot_id", "criterio", "rotulo"]]
    j2 = julg[julg["julgadora"] == "J2"][["slot_id", "criterio", "rotulo"]]
    pares = j1.merge(j2, on=["slot_id", "criterio"], suffixes=("_j1", "_j2"))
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
                "criterio": k, "codificacao": nome, "n_planos": len(g),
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


def executar(banco, saida, rotulo, rscript=None):
    saida.mkdir(parents=True, exist_ok=True)
    dados = carregar(banco)
    ordem = dados["modelos"].sort_values("parametros", na_position="last")["modelo"].tolist()
    resultados = {"rotulo": rotulo, "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "banco": Path(banco).resolve().as_posix(), "plano_de_analise": "adendo-analise-v1",
                  "versoes": {"python": sys.version.split()[0], "pandas": pd.__version__, "numpy": np.__version__}}

    t1 = tabela_rotulos(dados["julgamentos"])
    _grava_csv(t1, saida / "1_rotulos_por_modelo_condicao_criterio.csv", rotulo)
    resultados["modelos_mistos"] = modelos_mistos(dados, saida, rscript)
    resultados["wilcoxon"] = wilcoxon_por_modelo(dados, ordem)
    grafico_efeitos(resultados["wilcoxon"], dados["modelos"], saida / "4_efeito_C2_por_modelo.svg", rotulo)
    resultados["concordancia"], contingencias = concordancia(dados)
    resultados["contingencias_3x3"] = contingencias
    resultados["temporal"], resultados["temporal_mcnemar"] = temporal(dados)
    resultados["operacionais"] = operacionais(dados)
    f = falhas(dados)
    _grava_csv(f, saida / "falhas.csv", rotulo)
    for nome, chave in (("3_wilcoxon_por_modelo.csv", "wilcoxon"), ("5_concordancia.csv", "concordancia"),
                        ("6_temporal.csv", "temporal"), ("7_operacionais.csv", "operacionais")):
        _grava_csv(pd.DataFrame(resultados[chave]), saida / nome, rotulo)
    resultados["cobertura"] = {
        "vagas": len(dados["planos"]), "planos_entregues": int(dados["planos"]["entregue"].sum()),
        "planos_julgados_J1": int(dados["julgamentos"].query("julgadora == 'J1'")["slot_id"].nunique()),
        "planos_julgados_J2": int(dados["julgamentos"].query("julgadora == 'J2'")["slot_id"].nunique()),
        "verificacoes_temporais": len(dados["objetiva"]), "tentativas_com_falha": len(dados["falhas"]),
    }
    (saida / "resultados.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    (saida / "RELATORIO.md").write_text(relatorio_md(resultados), encoding="utf-8")
    return resultados


def relatorio_md(r):
    L = [f"# {r['rotulo']}", "", f"Análises do `{r['plano_de_analise']}` geradas em {r['gerado_em']} a partir de `{r['banco']}`.", "",
         "## Cobertura", "", "| Item | Valor |", "|---|---:|"]
    L += [f"| {k} | {v} |" for k, v in r["cobertura"].items()]
    L += ["", "## 2. Modelos mistos (M1: H1; M2: H2)", ""]
    mm = r["modelos_mistos"]
    if mm.get("r_versao"):
        L.append(f"{mm['r_versao']}; lme4 {mm['lme4_versao']}.")
    L += ["", "| Especificação | Modelo | Observações | Excluídos (separação) | Status | Nível | Termo-chave | OR [IC 95%] | p |", "|---|---|---:|---|---|---|---|---|---:|"]
    for ident, e in mm["especificacoes"].items():
        termo = None
        if e.get("coeficientes"):
            alvo = "condicaoC2:lp" if e["modelo"] == "M2" else "condicaoC2"
            termo = next((c for c in e["coeficientes"] if c["termo"] == alvo or c["termo"].replace("C(condicao, Treatment('C1'))[T.C2]", "condicaoC2") == alvo), None)
        L.append(f"| {ident} | {e['modelo']} | {e['n_observacoes']} | {', '.join(e['criterios_excluidos_por_separacao']) or '—'} | {e['status']} | "
                 f"{e.get('nivel', '—')} | {termo['termo'] if termo else '—'} | "
                 f"{_fmt(termo['odds_ratio']) + ' ' + _fmt([termo['ic95_inferior'], termo['ic95_superior']]) if termo else '—'} | {_fmt(termo['p'], 4) if termo else '—'} |")
    L += ["", "## 3. Wilcoxon pareado por modelo (J1, R01–R07; Holm sobre 10)", "",
          "| Modelo | Tópicos | Não nulas | W | p | p Holm | C2−C1 (pp) [IC 95%] | r rank-biserial [IC 95%] |", "|---|---:|---:|---:|---:|---:|---|---|"]
    for w in r["wilcoxon"]:
        L.append(f"| {w['modelo']} | {w.get('n_topicos', 0)} | {w.get('n_nao_nulas', '—')} | {_fmt(w.get('estatistica_W'), 1)} | {_fmt(w.get('p'), 4)} | "
                 f"{_fmt(w.get('p_holm'), 4)} | {_fmt(w.get('diferenca_media_pp'), 1)} {_fmt(w.get('ic95_diferenca_pp'), 1)} | "
                 f"{_fmt(w.get('rank_biserial'))} {_fmt(w.get('ic95_rank_biserial'))} |")
    L += ["", "Gráfico: `4_efeito_C2_por_modelo.svg`.", "", "## 5. Concordância J1 × J2", "",
          "| Critério | Codificação | Planos | Acordo | κ | AC1 |", "|---|---|---:|---|---|---|"]
    for c in r["concordancia"]:
        L.append(f"| {c['criterio']} | {c['codificacao']} | {c['n_planos']} | {_fmt(c['acordo'])} {_fmt(c['ic95_acordo'])} | "
                 f"{_fmt(c['kappa'])} {_fmt(c['ic95_kappa'])} | {_fmt(c['ac1'])} {_fmt(c['ic95_ac1'])} |")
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
    L += ["", "Tabelas completas: `1_rotulos_por_modelo_condicao_criterio.csv`, `3_wilcoxon_por_modelo.csv`, `5_concordancia.csv`, "
          "`6_temporal.csv`, `7_operacionais.csv`, `falhas.csv`; tudo em `resultados.json`.", ""]
    return "\n".join(L)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--banco", type=Path, required=True)
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--rotulo", required=True, help='Ex.: "PILOTO — não usar no artigo"')
    parser.add_argument("--rscript", default=os.environ.get("EDUADOCS_RSCRIPT") or shutil.which("Rscript"))
    a = parser.parse_args()
    r = executar(a.banco, a.saida, a.rotulo, a.rscript)
    print(json.dumps({"saida": a.saida.resolve().as_posix(), **r["cobertura"],
                      "modelos_mistos": {k: v["status"] for k, v in r["modelos_mistos"]["especificacoes"].items()}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
