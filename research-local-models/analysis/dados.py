"""Leitura dos registros do estudo 2 a partir do SQLite (somente leitura)."""

import hashlib
import json
from pathlib import Path
import re
import sqlite3

import pandas as pd

REQUISITOS = ("R01", "R02", "R03", "R04", "R05", "R06", "R07")
COERENCIA = ("C01", "C02")
ROTULOS = ("atendido", "parcialmente_atendido", "nao_atendido")


def _abrir(caminho):
    conexao = sqlite3.connect(f"file:{Path(caminho).resolve().as_posix()}?mode=ro", uri=True)
    conexao.row_factory = sqlite3.Row
    return conexao


def parametros_numericos(texto):
    """Converte '3.2B' ou '494.03M' em número de parâmetros; None se não reconhecer."""
    if not texto:
        return None
    m = re.fullmatch(r"\s*([\d.]+)\s*([KMBT])\s*", str(texto), re.I)
    if not m:
        return None
    return float(m.group(1)) * {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[m.group(2).upper()]


def julgamentos_j2_estendido(caminho_estendido, assinatura_oficial_texto):
    """Adendo v4: julgamentos J2 dos planos fora da amostra, gravados em banco separado."""
    conexao = _abrir(caminho_estendido)
    try:
        meta = dict(conexao.execute("SELECT chave, valor FROM meta"))
        esperado = hashlib.sha256(assinatura_oficial_texto.encode("utf-8")).hexdigest()
        if meta.get("assinatura_oficial_sha256") != esperado:
            raise ValueError("O banco do J2 estendido não pertence a esta coleta oficial.")
        return [dict(l) for l in conexao.execute("SELECT * FROM julgamentos WHERE julgadora='J2'")]
    finally:
        conexao.close()


def carregar(caminho_banco, j2_estendido=None):
    conexao = _abrir(caminho_banco)
    try:
        assinatura_texto = conexao.execute("SELECT valor FROM meta WHERE chave='assinatura'").fetchone()[0]
        assinatura = json.loads(assinatura_texto)
        fila = [json.loads(l["dados"]) for l in conexao.execute("SELECT dados FROM fila ORDER BY posicao")]
        planos = {l["slot_id"]: dict(l) for l in conexao.execute("SELECT * FROM planos")}
        tentativas = [dict(l) for l in conexao.execute("SELECT * FROM tentativas")]
        julgamentos = [dict(l) for l in conexao.execute("SELECT * FROM julgamentos")]
        objetivas = {l["slot_id"]: json.loads(l["resultado"]) for l in conexao.execute("SELECT * FROM objetivas")}
        modelos = {l["tag"]: json.loads(l["dados"]) for l in conexao.execute("SELECT * FROM modelos")}
    finally:
        conexao.close()
    if j2_estendido is not None:
        ja = {(j["slot_id"], j["julgadora"]) for j in julgamentos}
        extras = julgamentos_j2_estendido(j2_estendido, assinatura_texto)
        if any((j["slot_id"], j["julgadora"]) in ja for j in extras):
            raise ValueError("J2 estendido duplica julgamentos do banco oficial.")
        julgamentos = julgamentos + extras

    disciplina = {t["id"]: t["disciplina"] for t in assinatura["insumos"]["catalogo"]["topicos"]}
    por_id = {t["id"]: t for t in tentativas}
    linhas = []
    for item in fila:
        plano = planos.get(item["slot_id"])
        tentativa = por_id.get(plano["tentativa_id"]) if plano else None
        meta = json.loads(tentativa["metadados"] or "{}") if tentativa else {}
        linhas.append({
            "slot_id": item["slot_id"], "id_plano": item["id_plano"], "par_id": item["par_id"],
            "modelo": item["modelo"], "topico": item["topico"], "disciplina": disciplina[item["topico"]],
            "condicao": item["condicao"], "repeticao": item["repeticao"], "seed": item["seed"],
            "amostra_j2": bool(item["amostra_j2"]), "entregue": plano is not None,
            "sha256": plano["sha256"] if plano else None,
            "latencia_s": tentativa["latencia_segundos"] if tentativa else None,
            "done_reason": meta.get("done_reason") if tentativa else None,
            "prompt_eval_count": meta.get("prompt_eval_count"), "eval_count": meta.get("eval_count"),
        })
    df_planos = pd.DataFrame(linhas)

    julg, ausencias = [], []
    for j in julgamentos:
        objeto = json.loads(j["resultado"])
        for criterio in objeto.get("criterios_ausentes_por_citacao", []):  # adendo v3: falha por critério
            ausencias.append({"slot_id": j["slot_id"], "julgadora": j["julgadora"], "criterio": criterio})
        for criterio, resultado in objeto["criterios"].items():
            julg.append({"slot_id": j["slot_id"], "julgadora": j["julgadora"], "criterio": criterio,
                         "rotulo": resultado["rotulo"], "n_evidencias": len(resultado["evidencias"])})
    df_julg = pd.DataFrame(julg, columns=["slot_id", "julgadora", "criterio", "rotulo", "n_evidencias"])
    df_julg["atendido"] = (df_julg["rotulo"] == "atendido").astype(int)
    df_julg = df_julg.merge(df_planos.drop(columns=["sha256"]), on="slot_id", how="left")

    df_obj = pd.DataFrame([{"slot_id": s, **{k: r.get(k) for k in ("estado", "estado_total_declarado", "estado_soma", "soma_minutos", "diferenca_alvo_minutos")}}
                           for s, r in objetivas.items()],
                          columns=["slot_id", "estado", "estado_total_declarado", "estado_soma", "soma_minutos", "diferenca_alvo_minutos"])
    df_obj = df_obj.merge(df_planos[["slot_id", "par_id", "modelo", "topico", "condicao", "repeticao"]], on="slot_id", how="left")

    falhas = []
    por_slot = {item["slot_id"]: item for item in fila}
    for t in tentativas:
        if t["status"] not in ("entregue", "valido"):
            item = por_slot[t["slot_id"]]
            falhas.append({"fase": t["fase"], "julgadora": t["julgadora"] or "-", "modelo": item["modelo"],
                           "condicao": item["condicao"], "status": t["status"]})
    df_falhas = pd.DataFrame(falhas, columns=["fase", "julgadora", "modelo", "condicao", "status"])

    params = []
    for tag in assinatura["config"]["geracao"]["modelos"]:
        dados = modelos.get(tag) or {}
        info = (dados.get("show") or {}).get("model_info") or {}
        detalhes = (dados.get("modelo") or {}).get("details") or (dados.get("show") or {}).get("details") or {}
        contagem = info.get("general.parameter_count")
        fonte = "general.parameter_count"
        if contagem is None:
            contagem, fonte = parametros_numericos(detalhes.get("parameter_size")), "details.parameter_size"
        params.append({"modelo": tag, "parametros": contagem, "fonte_parametros": fonte if contagem else None,
                       "quantizacao": detalhes.get("quantization_level"), "digest": dados.get("digest")})
    df_modelos = pd.DataFrame(params)

    df_ausencias = pd.DataFrame(ausencias, columns=["slot_id", "julgadora", "criterio"]).merge(
        df_planos[["slot_id", "modelo", "condicao"]], on="slot_id", how="left")
    return {"assinatura": assinatura, "planos": df_planos, "julgamentos": df_julg, "objetiva": df_obj,
            "falhas": df_falhas, "modelos": df_modelos, "ausencias_citacao": df_ausencias}
