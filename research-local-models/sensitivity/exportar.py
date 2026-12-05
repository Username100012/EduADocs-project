"""Exporta o controle de sensibilidade (somente leitura do banco) para sensitivity/resultados/."""
import gzip, json, sqlite3, sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "scripts"), str(RAIZ / "sensitivity")]
import controle  # noqa: E402
from c1c2_v2.pipeline import serializar  # noqa: E402

def main():
    con = sqlite3.connect(f"file:{(controle.PASTA / 'experimento.sqlite').as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    saida = RAIZ / "sensitivity/resultados"
    saida.mkdir(exist_ok=True)
    itens = {i["slot_id"]: i for i in (json.loads(r[0]) for r in con.execute("SELECT dados FROM fila ORDER BY posicao"))}
    planos = [{**itens[r["slot_id"]], "texto": r["texto"], "sha256": r["sha256"]} for r in con.execute("SELECT * FROM planos")]
    julg = [{**itens[r["slot_id"]], "julgadora": r["julgadora"], "resultado": json.loads(r["resultado"])} for r in con.execute("SELECT * FROM julgamentos")]
    tent = []
    for r in con.execute("SELECT * FROM tentativas ORDER BY inicio, id"):
        t = dict(r)
        for c in ("requisicao", "configuracao", "metadados", "erro"):
            t[c] = json.loads(t[c]) if t[c] else None
        tent.append(t)
    (saida / "planos.jsonl").write_text("".join(serializar(p) + "\n" for p in planos), encoding="utf-8")
    (saida / "julgamentos.jsonl").write_text("".join(serializar(j) + "\n" for j in julg), encoding="utf-8")
    with gzip.GzipFile(saida / "tentativas.jsonl.gz", "wb", compresslevel=9, mtime=0) as g:
        g.write("".join(serializar(t) + "\n" for t in tent).encode("utf-8"))
    (saida / "relatorio.json").write_text(json.dumps(controle.relatorio(con), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    con.close()
    print({"planos": len(planos), "julgamentos": len(julg), "tentativas": len(tent)})

if __name__ == "__main__":
    main()
