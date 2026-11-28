"""Relatório do piloto v1, lido do SQLite em modo somente leitura.

Uso: python pilot/relatorio_piloto.py [caminho/experimento.sqlite]
"""

from collections import Counter
import json
from pathlib import Path
import sqlite3
import statistics
import sys

RAIZ = Path(__file__).resolve().parents[1]
BANCO = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "data/piloto_v1/real/experimento.sqlite"


def carregar(valor):
    return json.loads(valor) if valor else {}


def main():
    con = sqlite3.connect(f"file:{BANCO.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    fila = {l["slot_id"]: json.loads(l["dados"]) for l in con.execute("SELECT slot_id, dados FROM fila")}
    tentativas = [dict(l) for l in con.execute("SELECT * FROM tentativas ORDER BY inicio")]
    planos = {l["slot_id"]: l["texto"] for l in con.execute("SELECT slot_id, texto FROM planos")}
    objetivas = {l["slot_id"]: carregar(l["resultado"]) for l in con.execute("SELECT * FROM objetivas")}
    julgados = Counter(l["julgadora"] for l in con.execute("SELECT julgadora FROM julgamentos"))
    modelos = {l["tag"]: carregar(l["dados"]) for l in con.execute("SELECT * FROM modelos")}
    con.close()

    print(f"# Relatório do piloto ({BANCO.name})\n")
    geracao = [t for t in tentativas if t["fase"] == "geracao"]
    print("## Geração\n")
    print("| Modelo | Tópico | Cond. | Status | done_reason | eval_count | thinking? | Latência (s) | Caracteres | T01 |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    truncados = 0
    for t in geracao:
        item, meta = fila[t["slot_id"]], carregar(t["metadados"])
        bruto = carregar(t["resposta_bruta"]) if t["resposta_bruta"] and t["resposta_bruta"].startswith("{") else {}
        pensou = "sim" if bruto.get("thinking") else "não"
        truncados += meta.get("done_reason") == "length"
        print(f"| {item['modelo']} | {item['topico']} | {item['condicao']} | {t['status']} | {meta.get('done_reason')} | "
              f"{meta.get('eval_count')} | {pensou} | {t['latencia_segundos'] or 0:.1f} | {len(planos.get(t['slot_id'], ''))} | "
              f"{objetivas.get(t['slot_id'], {}).get('estado', '—')} |")
    latencias = [t["latencia_segundos"] for t in geracao if t["latencia_segundos"]]
    entregues = sum(t["status"] == "entregue" for t in geracao)
    print(f"\n- Tentativas: {len(geracao)}; entregues: {entregues}; por status: {dict(Counter(t['status'] for t in geracao))}")
    print(f"- Truncamento (done_reason = length): {truncados}/{len(geracao)}")
    if latencias:
        print(f"- Latência: média {statistics.mean(latencias):.1f} s; mediana {statistics.median(latencias):.1f} s; máx. {max(latencias):.1f} s")
    print(f"- T01: {dict(Counter(o.get('estado') for o in objetivas.values()))}")

    print("\n## Modelos fixados\n")
    for tag, dados in modelos.items():
        detalhes = dados.get("show", {}).get("details", {})
        print(f"- {tag}: digest {dados.get('digest', '')[:12]}, família {detalhes.get('family')}, "
              f"parâmetros {detalhes.get('parameter_size')}, quantização {detalhes.get('quantization_level')}, "
              f"Ollama {dados.get('ollama', {}).get('version')}")

    print("\n## Julgamento\n")
    for julgadora in ("J1", "J2"):
        ts = [t for t in tentativas if t["fase"] == "julgamento" and t["julgadora"] == julgadora]
        lat = [t["latencia_segundos"] for t in ts if t["latencia_segundos"]]
        uso = [carregar(t["metadados"]).get("usage") or {} for t in ts]
        print(f"- {julgadora}: {len(ts)} tentativas, {julgados[julgadora]} válidas; status {dict(Counter(t['status'] for t in ts))}"
              + (f"; latência média {statistics.mean(lat):.1f} s" if lat else ""))
        for t in ts:
            if t["status"] != "valido":
                print(f"  - {fila[t['slot_id']]['modelo']} {fila[t['slot_id']]['topico']} {fila[t['slot_id']]['condicao']}: "
                      f"{carregar(t['erro']).get('mensagem')}")
        if uso and any(uso):
            print(f"  - uso de tokens (primeira resposta): {uso[0]}")


if __name__ == "__main__":
    main()
