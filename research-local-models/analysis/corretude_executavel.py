"""Corretude executável do código dos planos (adendo v3; exploratória, sem LLM).

Regra pré-especificada:
- Linguagem-alvo pela ficha: Python 3 em ap-01..ap-04, es-03 e es-04; SQLite em bd-01..bd-03.
  bd-04, es-01 e es-02 não pedem código e ficam fora.
- Blocos considerados: cercas Markdown com rótulo de linguagem (```python, ```py, ```python3;
  ```sql, ```sqlite, ```sqlite3). Blocos sem rótulo são contados, não avaliados.
- Blocos antecedidos (até 3 linhas não vazias) por menção a erro, bug, código incorreto ou
  "antes da refatoração" são marcados como exemplo de erro declarado e ficam fora do indicador
  principal; o indicador bruto inclui todos.
- O recuo comum do bloco (cercas dentro de listas) é removido antes da avaliação.
- Python: sintaxe por `ast.parse`; bloco que não compila e contém marcador de lugar ("...", "…",
  "<nome>") é `esquema_sintatico` (molde didático, não verificável); `ModuleNotFoundError` é `dependencia_ausente` (não verificável);
  execução em processo isolado (sandbox_python.py), blocos em
  sequência no mesmo namespace, 5 s por bloco, stdin vazio.
- SQL: comandos executados em sequência num SQLite em memória, com escrita em disco, ATTACH e
  extensões bloqueados; "no such table" é `esquema_ausente` (não verificável), não erro.

Indicadores por plano (1, 0 ou None = não verificável):
- py_sintaxe_valida: todos os blocos-alvo com sintaxe válida;
- py_executa: nenhum bloco com erro de sintaxe, erro de execução, saída não zero ou tempo
  esgotado; None se algum bloco exigir entrada ou fizer operação bloqueada e nenhum falhar;
- sql_executa: ao menos um comando executado e nenhum com erro de sintaxe ou de execução;
  None se só houver esquema ausente.
"""

import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import textwrap

VERSAO = "corretude-executavel-v1"
TOPICOS_PYTHON = {"ap-01", "ap-02", "ap-03", "ap-04", "es-03", "es-04"}
TOPICOS_SQL = {"bd-01", "bd-02", "bd-03"}
ROTULOS = {"python": "python", "py": "python", "python3": "python", "sql": "sql", "sqlite": "sql", "sqlite3": "sql"}
CERCA = re.compile(r"^\s*(```+|~~~+)\s*([\w+-]*)\s*$")
ERRO_DECLARADO = re.compile(r"(?i)\b(erro|errad|incorret|bug|falh|problema|antes da refatora|n[aã]o funciona|quebrad)")
SANDBOX = Path(__file__).resolve().parent / "sandbox_python.py"
FALHAS_PY = {"erro_sintaxe", "erro_execucao", "saida_nao_zero", "tempo_esgotado"}


def extrair_blocos(texto):
    """Lista de {"linguagem", "codigo", "erro_declarado"} na ordem do plano."""
    linhas = texto.splitlines()
    blocos, i = [], 0
    while i < len(linhas):
        abre = CERCA.match(linhas[i])
        if not abre:
            i += 1
            continue
        cerca, rotulo = abre.group(1), abre.group(2).lower()
        fim = next((j for j in range(i + 1, len(linhas)) if linhas[j].strip().startswith(cerca[:3]) and not linhas[j].strip()[3:].strip()), len(linhas))
        anteriores = [l for l in linhas[max(0, i - 6):i] if l.strip()][-3:]
        blocos.append({"linguagem": ROTULOS.get(rotulo, "sem_rotulo" if not rotulo else "outra:" + rotulo),
                       "codigo": textwrap.dedent("\n".join(linhas[i + 1:fim])),
                       "erro_declarado": bool(ERRO_DECLARADO.search(" ".join(anteriores)))})
        i = fim + 1
    return blocos


def executar_python(blocos, timeout_bloco=5):
    if not blocos:
        return []
    if not hasattr(os, "fork") or sys.platform != "linux":
        return [{"status": "nao_executado", "erro": "sandbox requer Linux"} for _ in blocos]
    with tempfile.TemporaryDirectory() as pasta:
        try:
            processo = subprocess.run(
                [sys.executable, "-I", str(SANDBOX)], input=json.dumps({"blocos": blocos, "timeout_bloco": timeout_bloco}),
                capture_output=True, text=True, cwd=pasta, timeout=timeout_bloco * len(blocos) + 15,
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONHASHSEED": "0", "HOME": pasta},
            )
            resultados = json.loads(processo.stdout) if processo.stdout.strip() else None
        except subprocess.TimeoutExpired:
            resultados = None
        except json.JSONDecodeError:
            resultados = None
    if resultados is None or len(resultados) != len(blocos):
        return [{"status": "nao_executado", "erro": "processo isolado não concluiu"} for _ in blocos]
    return resultados


def _autorizador(acao, *_):
    proibidas = {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH}
    return sqlite3.SQLITE_DENY if acao in proibidas else sqlite3.SQLITE_OK


def comandos_sql(codigo):
    """Divide em comandos completos, inclusive vários comandos numa mesma linha."""
    comandos, atual = [], ""
    for caractere in codigo + "\n":
        atual += caractere
        if caractere in ";\n" and sqlite3.complete_statement(atual):
            if re.sub(r"--[^\n]*", "", atual).strip().strip(";").strip():
                comandos.append(atual.strip())
            atual = ""
    if re.sub(r"--[^\n]*", "", atual).strip():
        comandos.append(atual.strip())
    return comandos


def executar_sql(blocos):
    """Um resultado por comando, todos os blocos do plano no mesmo banco em memória."""
    conexao = sqlite3.connect(":memory:")
    conexao.set_authorizer(_autorizador)
    conexao.set_progress_handler(lambda: 1, 5_000_000)  # interrompe consultas descontroladas
    resultados = []
    try:
        for indice, codigo in enumerate(blocos):
            for comando in comandos_sql(codigo):
                try:
                    conexao.execute(comando).fetchmany(1000)
                    resultados.append({"bloco": indice, "status": "ok"})
                except sqlite3.Error as erro:
                    mensagem = str(erro)
                    if "no such table" in mensagem:
                        status = "esquema_ausente"
                    elif "not authorized" in mensagem:
                        status = "bloqueado"
                    elif "interrupted" in mensagem:
                        status = "tempo_esgotado"
                    elif any(t in mensagem for t in ("syntax error", "incomplete input", "unrecognized token")):
                        status = "erro_sintaxe"
                    else:
                        status = "erro_execucao"
                    resultados.append({"bloco": indice, "status": status, "erro": mensagem[:200]})
    finally:
        conexao.close()
    return resultados


def indicador_python(resultados, campo="status"):
    resultados = [r for r in resultados if r[campo] != "esquema_sintatico"]  # moldes didáticos não contam
    if not resultados:
        return None, None
    sintaxe = 0 if any(r[campo] == "erro_sintaxe" for r in resultados) else 1
    if any(r[campo] in FALHAS_PY for r in resultados):
        return sintaxe, 0
    if any(r[campo] != "ok" for r in resultados):
        return sintaxe, None
    return sintaxe, 1


def indicador_sql(resultados):
    if not resultados:
        return None
    if any(r["status"] in ("erro_sintaxe", "erro_execucao", "tempo_esgotado") for r in resultados):
        return 0
    return 1 if any(r["status"] == "ok" for r in resultados) else None


def avaliar_plano(texto, topico):
    blocos = extrair_blocos(texto)
    contagem = {}
    for b in blocos:
        contagem[b["linguagem"]] = contagem.get(b["linguagem"], 0) + 1
    resultado = {"versao": VERSAO, "topico": topico, "blocos_por_linguagem": contagem,
                 "linguagem_alvo": "python" if topico in TOPICOS_PYTHON else "sql" if topico in TOPICOS_SQL else None}
    if resultado["linguagem_alvo"] == "python":
        alvo = [b for b in blocos if b["linguagem"] == "python"]
        execucao = executar_python([b["codigo"] for b in alvo])
        for b, r in zip(alvo, execucao):
            r["erro_declarado"] = b["erro_declarado"]
        principais = [r for r in execucao if not r["erro_declarado"]]
        resultado.update({
            "py_blocos": len(alvo), "py_blocos_erro_declarado": len(alvo) - len(principais),
            "py_status": [r["status"] for r in execucao],
            "py_erros": [r.get("erro") for r in execucao if r.get("erro")][:5],
        })
        resultado["py_sintaxe_valida"], resultado["py_executa"] = indicador_python(principais)
        resultado["py_sintaxe_valida_bruto"], resultado["py_executa_bruto"] = indicador_python(execucao)
    elif resultado["linguagem_alvo"] == "sql":
        alvo = [b for b in blocos if b["linguagem"] == "sql"]
        principais = [b["codigo"] for b in alvo if not b["erro_declarado"]]
        execucao = executar_sql(principais)
        bruto = executar_sql([b["codigo"] for b in alvo])
        resultado.update({
            "sql_blocos": len(alvo), "sql_blocos_erro_declarado": len(alvo) - len(principais),
            "sql_comandos": len(execucao), "sql_status": [r["status"] for r in execucao],
            "sql_erros": [r.get("erro") for r in execucao if r.get("erro")][:5],
            "sql_executa": indicador_sql(execucao), "sql_executa_bruto": indicador_sql(bruto),
        })
    return resultado


def avaliar_banco(caminho_banco):
    """Avalia todos os planos entregues (somente leitura). Devolve lista de dicionários."""
    conexao = sqlite3.connect(f"file:{Path(caminho_banco).resolve().as_posix()}?mode=ro", uri=True)
    try:
        linhas = conexao.execute("SELECT f.dados, p.texto FROM planos p JOIN fila f USING(slot_id) ORDER BY f.posicao").fetchall()
    finally:
        conexao.close()
    resultados = []
    for dados, texto in linhas:
        item = json.loads(dados)
        resultados.append({"slot_id": item["slot_id"], "par_id": item["par_id"], "modelo": item["modelo"],
                           "topico": item["topico"], "condicao": item["condicao"], "repeticao": item["repeticao"],
                           **avaliar_plano(texto, item["topico"])})
    return resultados


if __name__ == "__main__":
    for linha in avaliar_banco(sys.argv[1]):
        print(json.dumps(linha, ensure_ascii=False))


def _pct(valores):
    definidos = [v for v in valores if v is not None]
    return (100 * sum(definidos) / len(definidos) if definidos else None), len(definidos)


def resumir(resultados, mcnemar):
    """Agrega por modelo × condição e compara C1 × C2 nos pares com o indicador definido nos dois planos.

    `mcnemar(b, c)`: função do teste exato (estatistica.mcnemar_exato). Exploratório, sem correção.
    """
    linhas = []
    for chave in sorted({(r["modelo"], r["condicao"]) for r in resultados}):
        grupo = [r for r in resultados if (r["modelo"], r["condicao"]) == chave]
        py = [r for r in grupo if r["linguagem_alvo"] == "python"]
        sql = [r for r in grupo if r["linguagem_alvo"] == "sql"]
        sintaxe, n_sintaxe = _pct([r["py_sintaxe_valida"] for r in py])
        executa, n_executa = _pct([r["py_executa"] for r in py])
        sql_ok, n_sql = _pct([r["sql_executa"] for r in sql])
        linhas.append({
            "modelo": chave[0], "condicao": chave[1],
            "planos_alvo_python": len(py), "planos_com_codigo_python": sum(r["py_blocos"] > 0 for r in py),
            "pct_py_sintaxe_valida": sintaxe, "n_py_sintaxe": n_sintaxe,
            "pct_py_executa": executa, "n_py_executa_verificavel": n_executa,
            "planos_alvo_sql": len(sql), "planos_com_sql": sum(r["sql_blocos"] > 0 for r in sql),
            "pct_sql_executa": sql_ok, "n_sql_verificavel": n_sql,
        })
    testes = {}
    for indicador in ("py_sintaxe_valida", "py_executa", "sql_executa"):
        pares = {}
        for r in resultados:
            if r.get(indicador) is not None:
                pares.setdefault(r["par_id"], {})[r["condicao"]] = r[indicador]
        completos = [p for p in pares.values() if set(p) == {"C1", "C2"}]
        so_c1 = sum(p["C1"] == 1 and p["C2"] == 0 for p in completos)
        so_c2 = sum(p["C1"] == 0 and p["C2"] == 1 for p in completos)
        testes[indicador] = {"pares": len(completos), "so_C1_valido": so_c1, "so_C2_valido": so_c2,
                             "p_mcnemar_exato": mcnemar(so_c1, so_c2)}
    return linhas, testes
