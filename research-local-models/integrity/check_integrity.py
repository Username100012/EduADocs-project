"""Verificações de integridade da coleta do estudo 2 (somente leitura).

Abre o SQLite em modo leitura e usa o catálogo congelado na assinatura do próprio
banco. Não chama modelos, não altera arquivos do experimento.

Uso, a partir de research-local-models/:
    python integrity/check_integrity.py --banco data/piloto_v1/real/experimento.sqlite \
        --saida integrity/relatorios/piloto --rotulo "PILOTO — não usar no artigo"
"""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

RAIZ = Path(__file__).resolve().parents[1]
BANCO_OFICIAL = RAIZ / "data/experimento_c1_c2_v1/real/experimento.sqlite"
CAMPOS = ("topico", "nivel_ensino", "objetivo_aprendizagem", "duracao", "metodologia", "materiais", "avaliacao")


def abrir(caminho):
    conexao = sqlite3.connect(f"file:{Path(caminho).resolve().as_posix()}?mode=ro", uri=True)
    conexao.row_factory = sqlite3.Row
    return conexao


def carregar(conexao):
    assinatura = conexao.execute("SELECT valor FROM meta WHERE chave='assinatura'").fetchone()[0]
    fila = [json.loads(linha["dados"]) for linha in conexao.execute("SELECT dados FROM fila ORDER BY posicao")]
    planos = {linha["slot_id"]: dict(linha) for linha in conexao.execute("SELECT * FROM planos")}
    tentativas = [dict(linha) for linha in conexao.execute("SELECT * FROM tentativas")]
    modelos = {linha["tag"]: json.loads(linha["dados"]) for linha in conexao.execute("SELECT * FROM modelos")}
    julgamentos = [dict(linha) for linha in conexao.execute("SELECT slot_id, julgadora FROM julgamentos")]
    return assinatura, json.loads(assinatura), fila, planos, tentativas, modelos, julgamentos


def checar_sementes(fila, planos):
    problemas = []
    por_combinacao = defaultdict(dict)
    sementes_par = defaultdict(set)
    for item in fila:
        por_combinacao[(item["modelo"], item["topico"])].setdefault(item["repeticao"], set()).add(item["seed"])
        sementes_par[item["par_id"]].add(item["seed"])
    for (modelo, topico), repeticoes in sorted(por_combinacao.items()):
        if sorted(repeticoes) != [1, 2, 3]:
            problemas.append(f"{modelo}/{topico}: repetições {sorted(repeticoes)}")
        if any(len(s) != 1 for s in repeticoes.values()):
            problemas.append(f"{modelo}/{topico}: semente diferente entre C1 e C2 da mesma repetição")
        if len({next(iter(s)) for s in repeticoes.values()}) != len(repeticoes):
            problemas.append(f"{modelo}/{topico}: repetições com a mesma semente")
    pares_inconsistentes = sorted(par for par, s in sementes_par.items() if len(s) != 1)
    distintos = defaultdict(lambda: {"planos": 0, "textos_distintos": set()})
    for item in fila:
        plano = planos.get(item["slot_id"])
        if plano:
            celula = distintos[(item["modelo"], item["condicao"])]
            celula["planos"] += 1
            celula["textos_distintos"].add(plano["sha256"])
    pares_c1_c2_identicos = 0
    por_par = defaultdict(dict)
    for item in fila:
        if item["slot_id"] in planos:
            por_par[item["par_id"]][item["condicao"]] = planos[item["slot_id"]]["sha256"]
    pares_c1_c2_identicos = sum(1 for d in por_par.values() if len(d) == 2 and d["C1"] == d["C2"])
    return {
        "ok": not problemas and not pares_inconsistentes,
        "sementes_distintas_configuradas": sorted({item["seed"] for item in fila}),
        "problemas": problemas,
        "pares_com_sementes_divergentes": pares_inconsistentes,
        "textos_por_modelo_condicao": [
            {"modelo": m, "condicao": c, "planos": v["planos"], "textos_distintos": len(v["textos_distintos"])}
            for (m, c), v in sorted(distintos.items())
        ],
        "pares_com_c1_c2_identicos": pares_c1_c2_identicos,
    }


def checar_prompts(fila, catalogo):
    fichas = {t["id"]: t["requisitos"] for t in catalogo["topicos"]}
    problemas = []
    introducoes, rotulos = set(), set()
    prompts = {(item["topico"], item["condicao"]): item["prompt"] for item in fila}
    for item in fila:
        if prompts[(item["topico"], item["condicao"])] != item["prompt"]:
            problemas.append(f"{item['topico']}/{item['condicao']}: prompt varia entre vagas")
    for topico_id, ficha in sorted(fichas.items()):
        frases = [ficha[campo] for campo in CAMPOS]
        c1, c2 = prompts.get((topico_id, "C1")), prompts.get((topico_id, "C2"))
        if c1 is None or c2 is None:
            problemas.append(f"{topico_id}: falta prompt C1 ou C2 na fila")
            continue
        linhas = c2.split("\n")
        if len(linhas) != 1 + len(frases):
            problemas.append(f"{topico_id}: C2 tem {len(linhas)} linhas; esperado {1 + len(frases)}")
            continue
        introducao, rotulos_topico = linhas[0], []
        introducoes.add(introducao)
        for linha, frase in zip(linhas[1:], frases):
            rotulo, separador, resto = linha.partition(": ")
            if not separador or resto != frase:
                problemas.append(f"{topico_id}: linha de C2 não é '<rótulo>: <frase da ficha>': {linha[:80]}")
            rotulos_topico.append(rotulo)
        rotulos.add(tuple(rotulos_topico))
        if c1 != introducao + " " + " ".join(frases):
            problemas.append(f"{topico_id}: C1 difere de introdução + sete frases da ficha")
        for frase in frases:
            if c1.count(frase) != 1 or c2.count(frase) != 1:
                problemas.append(f"{topico_id}: frase não aparece exatamente uma vez em C1 e C2: {frase[:60]}")
    if len(introducoes) > 1:
        problemas.append(f"introduções diferentes entre tópicos: {sorted(introducoes)}")
    if len(rotulos) > 1:
        problemas.append("rótulos de C2 diferentes entre tópicos")
    return {
        "ok": not problemas,
        "topicos_conferidos": len(fichas),
        "introducao_comum": sorted(introducoes),
        "rotulos_c2": list(next(iter(rotulos))) if len(rotulos) == 1 else sorted(rotulos),
        "problemas": problemas,
    }


def descrever_modelos(modelos, configurados):
    linhas = []
    for tag in configurados:
        dados = modelos.get(tag)
        if not dados:
            linhas.append({"tag": tag, "fixado": False})
            continue
        detalhes = (dados.get("modelo") or {}).get("details") or (dados.get("show") or {}).get("details") or {}
        info = (dados.get("show") or {}).get("model_info") or {}
        linhas.append({
            "tag": tag, "fixado": True, "digest": dados.get("digest"),
            "versao_ollama": (dados.get("ollama") or {}).get("version"),
            "familia": detalhes.get("family"), "parameter_size": detalhes.get("parameter_size"),
            "parameter_count": info.get("general.parameter_count"),
            "quantizacao": detalhes.get("quantization_level"), "formato": detalhes.get("format"),
        })
    return linhas


def contar(fila, planos, tentativas, julgamentos):
    por_slot = {item["slot_id"]: item for item in fila}
    geracao = defaultdict(Counter)
    termino = defaultdict(Counter)
    for tentativa in tentativas:
        item = por_slot[tentativa["slot_id"]]
        chave = (tentativa["fase"], tentativa["julgadora"] or "-", item["modelo"], item["condicao"])
        geracao[chave][tentativa["status"]] += 1
        if tentativa["fase"] == "geracao" and tentativa["status"] == "entregue":
            metadados = json.loads(tentativa["metadados"] or "{}")
            termino[(item["modelo"], item["condicao"])][metadados.get("done_reason", "nao_informado")] += 1
    julgados = Counter((j["julgadora"], por_slot[j["slot_id"]]["modelo"], por_slot[j["slot_id"]]["condicao"]) for j in julgamentos)
    vagas = Counter((item["modelo"], item["condicao"]) for item in fila)
    entregues = Counter((por_slot[s]["modelo"], por_slot[s]["condicao"]) for s in planos)
    return {
        "tentativas": [
            {"fase": f, "julgadora": j, "modelo": m, "condicao": c, "total": sum(cont.values()), "por_status": dict(sorted(cont.items()))}
            for (f, j, m, c), cont in sorted(geracao.items())
        ],
        "vagas_e_planos": [
            {"modelo": m, "condicao": c, "vagas": vagas[(m, c)], "planos_entregues": entregues[(m, c)],
             "pendentes": vagas[(m, c)] - entregues[(m, c)], "done_reason": dict(termino[(m, c)]),
             "julgados_J1": julgados[("J1", m, c)], "julgados_J2": julgados[("J2", m, c)]}
            for (m, c) in sorted(vagas)
        ],
        "totais": {"vagas": len(fila), "planos": len(planos), "tentativas": len(tentativas), "julgamentos_validos": len(julgamentos)},
    }


def relatorio(caminho_banco, rotulo):
    conexao = abrir(caminho_banco)
    try:
        bruta, assinatura, fila, planos, tentativas, modelos, julgamentos = carregar(conexao)
    finally:
        conexao.close()
    config = assinatura["config"]
    resultado = {
        "rotulo": rotulo,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banco": Path(caminho_banco).resolve().as_posix(),
        "assinatura_sha256": hashlib.sha256(bruta.encode("utf-8")).hexdigest(),
        "modo": assinatura.get("modo"),
        "sementes": checar_sementes(fila, planos),
        "prompts_c1_c2": checar_prompts(fila, assinatura["insumos"]["catalogo"]),
        "modelos": descrever_modelos(modelos, config["geracao"]["modelos"]),
        "contagens": contar(fila, planos, tentativas, julgamentos),
    }
    referencias = RAIZ / "protocol/FREEZE_REFERENCES.json"
    if Path(caminho_banco).resolve() == BANCO_OFICIAL.resolve() and referencias.exists():
        esperado = json.loads(referencias.read_text(encoding="utf-8"))["banco_oficial"]["assinatura_sha256"]
        resultado["assinatura_igual_a_referencia_congelada"] = esperado == resultado["assinatura_sha256"]
    return resultado


def markdown(r):
    linhas = [f"# Relatório de integridade — {r['rotulo']}", "",
              f"Gerado em {r['gerado_em']} a partir de `{r['banco']}` (modo `{r['modo']}`).",
              f"SHA-256 da assinatura: `{r['assinatura_sha256']}`."]
    if "assinatura_igual_a_referencia_congelada" in r:
        linhas.append(f"Assinatura igual à referência congelada: **{r['assinatura_igual_a_referencia_congelada']}**.")
    s, p, c = r["sementes"], r["prompts_c1_c2"], r["contagens"]
    linhas += ["", "## Sementes e textos distintos", "",
               f"Situação: **{'ok' if s['ok'] else 'PROBLEMAS'}**. Sementes configuradas: {s['sementes_distintas_configuradas']}. "
               f"Pares com C1 e C2 idênticos: {s['pares_com_c1_c2_identicos']}.", ""]
    linhas += [f"- {x}" for x in s["problemas"] + s["pares_com_sementes_divergentes"]]
    linhas += ["| Modelo | Condição | Planos | Textos distintos |", "|---|---|---:|---:|"]
    linhas += [f"| {x['modelo']} | {x['condicao']} | {x['planos']} | {x['textos_distintos']} |" for x in s["textos_por_modelo_condicao"]]
    linhas += ["", "## Equivalência dos prompts C1/C2", "",
               f"Situação: **{'ok' if p['ok'] else 'PROBLEMAS'}** em {p['topicos_conferidos']} tópicos. "
               f"Rótulos de C2: {', '.join(p['rotulos_c2']) if p['ok'] else p['rotulos_c2']}.", ""]
    linhas += [f"- {x}" for x in p["problemas"]]
    linhas += ["", "## Modelos", "", "| Tag | Fixado | Ollama | Parâmetros (count) | parameter_size | Quantização | Digest |", "|---|---|---|---:|---|---|---|"]
    for m in r["modelos"]:
        linhas.append(f"| {m['tag']} | {m['fixado']} | {m.get('versao_ollama') or '—'} | {m.get('parameter_count') or '—'} | "
                      f"{m.get('parameter_size') or '—'} | {m.get('quantizacao') or '—'} | {(m.get('digest') or '—')[:19]} |")
    linhas += ["", "## Vagas, planos e julgamentos", "", f"Totais: {c['totais']}.", "",
               "| Modelo | Condição | Vagas | Entregues | Pendentes | done_reason | J1 | J2 |", "|---|---|---:|---:|---:|---|---:|---:|"]
    linhas += [f"| {x['modelo']} | {x['condicao']} | {x['vagas']} | {x['planos_entregues']} | {x['pendentes']} | "
               f"{x['done_reason'] or '—'} | {x['julgados_J1']} | {x['julgados_J2']} |" for x in c["vagas_e_planos"]]
    linhas += ["", "## Tentativas por status", "", "| Fase | Julgadora | Modelo | Condição | Total | Status |", "|---|---|---|---|---:|---|"]
    linhas += [f"| {x['fase']} | {x['julgadora']} | {x['modelo']} | {x['condicao']} | {x['total']} | {x['por_status']} |" for x in c["tentativas"]]
    return "\n".join(linhas) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--banco", type=Path, default=BANCO_OFICIAL)
    parser.add_argument("--saida", type=Path, default=RAIZ / "integrity/relatorios/oficial")
    parser.add_argument("--rotulo", default="COLETA PRINCIPAL")
    argumentos = parser.parse_args()
    r = relatorio(argumentos.banco, argumentos.rotulo)
    argumentos.saida.mkdir(parents=True, exist_ok=True)
    (argumentos.saida / "integridade.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (argumentos.saida / "INTEGRIDADE.md").write_text(markdown(r), encoding="utf-8")
    print(json.dumps({"sementes_ok": r["sementes"]["ok"], "prompts_ok": r["prompts_c1_c2"]["ok"], **r["contagens"]["totais"],
                      **({"assinatura_congelada_ok": r["assinatura_igual_a_referencia_congelada"]} if "assinatura_igual_a_referencia_congelada" in r else {})},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
