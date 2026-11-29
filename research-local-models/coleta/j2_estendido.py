"""J2 estendido (adendo v4): julga com J2 os planos oficiais FORA da amostra J2.

Reaproveita, sem alterar, as funções congeladas de scripts/c1c2_v2/pipeline.py (requisição,
validação, limite de 3 falhas de conteúdo, consolidação por critério). Grava num banco SEPARADO:
data/experimento_c1_c2_v2/j2_estendido/experimento.sqlite. O banco oficial é aberto só para leitura.

Uso, a partir de research-local-models/, com o Python do Windows e GEMINI_API_KEY no ambiente:
    python coleta/j2_estendido.py preparar
    python coleta/j2_estendido.py julgar --autorizar-chamadas-reais [--limite N]
    python coleta/j2_estendido.py status
Com --simulado, usa o transporte simulado do pipeline (testes; sem rede).
"""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

from c1c2_v2.pipeline import (  # noqa: E402  (funções congeladas, usadas sem alteração)
    FALHAS_CONTEUDO, Banco, carregar_config, consolidar_por_criterio, falhas_de_conteudo, insumos, serializar, tentar,
)
from c1c2_v2.provedores import HttpTransporte, SimuladoTransporte  # noqa: E402

OFICIAL = RAIZ / "data/experimento_c1_c2_v2/real/experimento.sqlite"
PASTA = RAIZ / "data/experimento_c1_c2_v2/j2_estendido"
JULGADORA = "J2"


def sha256_arquivo(caminho):
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def abrir_oficial(oficial):
    return sqlite3.connect(f"file:{Path(oficial).as_posix()}?mode=ro", uri=True)


def preparar(pasta, oficial, config):
    """Cria o banco estendido com o mesmo esquema do oficial e copia fila e planos fora da amostra J2."""
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / "experimento.sqlite"
    origem = abrir_oficial(oficial)
    try:
        ddl = [sql for (sql,) in origem.execute("SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL")]
        assinatura_oficial = origem.execute("SELECT valor FROM meta WHERE chave='assinatura'").fetchone()[0]
        fila = origem.execute("SELECT slot_id, posicao, id_plano, dados FROM fila ORDER BY posicao").fetchall()
        planos = origem.execute("SELECT slot_id, tentativa_id, texto, sha256 FROM planos").fetchall()
    finally:
        origem.close()
    con = sqlite3.connect(destino)
    try:
        if con.execute("SELECT name FROM sqlite_master WHERE name='meta'").fetchone():
            meta = dict(con.execute("SELECT chave, valor FROM meta"))
            if meta.get("assinatura_oficial_sha256") != hashlib.sha256(assinatura_oficial.encode()).hexdigest():
                raise SystemExit("O banco estendido pertence a outra coleta oficial.")
            return status(pasta)
        with con:
            for sql in ddl:
                con.execute(sql.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS", 1))
            fora = {s for s, _, _, d in fila if not json.loads(d)["amostra_j2"]}
            con.executemany("INSERT INTO fila VALUES (?, ?, ?, ?)", [l for l in fila if l[0] in fora])
            con.executemany("INSERT INTO planos VALUES (?, ?, ?, ?)", [p for p in planos if p[0] in fora])
            con.executemany("INSERT INTO meta VALUES (?, ?)", [
                ("versao", "j2-estendido-v1 (adendo v4)"),
                ("assinatura_oficial_sha256", hashlib.sha256(assinatura_oficial.encode()).hexdigest()),
                ("script_sha256", sha256_arquivo(__file__)),
                ("config", serializar(config)),
            ])
    finally:
        con.close()
    return status(pasta)


def abrir_banco(pasta, config):
    """Objeto Banco do pipeline apontando para o banco estendido, sem recriar fila nem assinatura."""
    banco = Banco.__new__(Banco)
    banco.pasta, banco.config, banco.fontes, banco.modo = pasta, config, insumos(config), "real"
    banco.conexao = sqlite3.connect(pasta / "experimento.sqlite", timeout=30)
    banco.conexao.row_factory = sqlite3.Row
    banco.conexao.execute("PRAGMA synchronous=FULL")
    return banco


def julgar(banco, transporte, limite=None):
    """Mesmo laço de julgamento de executar() no pipeline v2, sem o filtro da amostra J2."""
    banco.recuperar()
    maximo = banco.config["politica"]["max_falhas_conteudo_julgamento"]
    executadas, estados = 0, Counter()
    for (dados,) in banco.conexao.execute("SELECT dados FROM fila ORDER BY posicao").fetchall():
        item = json.loads(dados)
        plano = banco.conexao.execute("SELECT * FROM planos WHERE slot_id=?", (item["slot_id"],)).fetchone()
        if not plano:
            continue
        while not banco.conexao.execute("SELECT 1 FROM julgamentos WHERE slot_id=? AND julgadora=?", (item["slot_id"], JULGADORA)).fetchone():
            if falhas_de_conteudo(banco, item, JULGADORA) >= maximo or limite is not None and executadas >= limite:
                break
            estado = tentar(banco, "julgamento", transporte, item, plano, JULGADORA)
            estados[estado] += 1
            executadas += 1
            if estado not in FALHAS_CONTEUDO:
                break
        sem = not banco.conexao.execute("SELECT 1 FROM julgamentos WHERE slot_id=? AND julgadora=?", (item["slot_id"], JULGADORA)).fetchone()
        if sem and falhas_de_conteudo(banco, item, JULGADORA) >= maximo and consolidar_por_criterio(banco, item, plano, JULGADORA):
            estados["consolidado_por_criterio"] += 1
        if limite is not None and executadas >= limite:
            break
    exportar(banco.pasta)
    return {"executadas_neste_comando": executadas, "estados_neste_comando": dict(estados), **status(banco.pasta)}


def status(pasta):
    con = sqlite3.connect(f"file:{(pasta / 'experimento.sqlite').as_posix()}?mode=ro", uri=True)
    try:
        return {
            "planos_alvo": con.execute("SELECT COUNT(*) FROM planos").fetchone()[0],
            "julgamentos": con.execute("SELECT COUNT(*) FROM julgamentos").fetchone()[0],
            "parciais": con.execute("SELECT COUNT(*) FROM julgamentos WHERE resultado LIKE '%criterios_ausentes_por_citacao%'").fetchone()[0],
            "tentativas_por_status": dict(con.execute("SELECT status, COUNT(*) FROM tentativas GROUP BY status")),
        }
    finally:
        con.close()


def exportar(pasta):
    con = sqlite3.connect(f"file:{(pasta / 'experimento.sqlite').as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        resultados = [json.loads(r[0]) for r in con.execute("SELECT resultado FROM julgamentos ORDER BY slot_id")]
        tentativas = []
        for linha in con.execute("SELECT * FROM tentativas ORDER BY inicio, id"):
            t = dict(linha)
            for campo in ("requisicao", "configuracao", "metadados", "erro"):
                t[campo] = json.loads(t[campo]) if t[campo] else None
            tentativas.append(t)
    finally:
        con.close()
    (pasta / "J2").mkdir(exist_ok=True)
    (pasta / "J2/resultados.jsonl").write_text("".join(serializar(r) + "\n" for r in resultados), encoding="utf-8")
    with gzip.GzipFile(pasta / "J2/tentativas.jsonl.gz", "wb", compresslevel=9, mtime=0) as g:
        g.write("".join(serializar(t) + "\n" for t in tentativas).encode("utf-8"))
    (pasta / "status.json").write_text(json.dumps(status(pasta), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("comando", choices=("preparar", "julgar", "status"))
    parser.add_argument("--autorizar-chamadas-reais", action="store_true")
    parser.add_argument("--simulado", action="store_true")
    parser.add_argument("--limite", type=int)
    parser.add_argument("--pasta", type=Path, default=PASTA)
    parser.add_argument("--oficial", type=Path, default=OFICIAL)
    a = parser.parse_args()
    config = carregar_config(RAIZ / "config/pipeline_v2.yaml")
    if a.comando == "preparar":
        resultado = preparar(a.pasta, a.oficial, config)
    elif a.comando == "status":
        resultado = status(a.pasta)
    else:
        if not a.simulado and not a.autorizar_chamadas_reais:
            parser.error("Chamadas reais bloqueadas; use --autorizar-chamadas-reais (ou --simulado).")
        banco = abrir_banco(a.pasta, config)
        try:
            transporte = SimuladoTransporte(config) if a.simulado else HttpTransporte(config)
            resultado = julgar(banco, transporte, a.limite)
        finally:
            banco.close()
    print(json.dumps(resultado, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
