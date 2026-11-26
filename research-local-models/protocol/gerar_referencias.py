"""Registra os hashes do adendo e do protocolo congelado (somente leitura).

Uso, a partir de research-local-models/:
    python protocol/gerar_referencias.py            # grava protocol/FREEZE_REFERENCES.json
    python protocol/gerar_referencias.py --conferir # compara com o arquivo gravado
"""

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

RAIZ = Path(__file__).resolve().parents[1]
BANCO = RAIZ / "data/experimento_c1_c2_v1/real/experimento.sqlite"
SAIDA = RAIZ / "protocol/FREEZE_REFERENCES.json"
ARQUIVOS = [
    "protocol/analysis_plan_addendum.md",
    "config/pipeline.yaml",
    "insumos/topicos.yaml",
    "insumos/rubrica.yaml",
    "insumos/manual_avaliacao.md",
    "insumos/c1_c2_graduacao_v1/validacao.json",
    "data/experimento_c1_c2_v1/real/fila.jsonl",
    "data/experimento_c1_c2_v1/real/pares_j2.json",
    "scripts/experimento_c1_c2.py",
    "scripts/preparar_prompts_c1_c2.py",
    *sorted(p.relative_to(RAIZ).as_posix() for p in (RAIZ / "scripts/c1c2").glob("*.py")),
    *sorted(p.relative_to(RAIZ).as_posix() for p in (RAIZ / "insumos/c1_c2_graduacao_v1/prompts").glob("*.txt")),
]


def sha256(dados):
    return hashlib.sha256(dados).hexdigest()


def referencias():
    conexao = sqlite3.connect(f"file:{BANCO.as_posix()}?mode=ro", uri=True)
    try:
        assinatura = conexao.execute("SELECT valor FROM meta WHERE chave='assinatura'").fetchone()[0]
        criado_em = conexao.execute("SELECT valor FROM meta WHERE chave='criado_em'").fetchone()[0]
        contagens = {tabela: conexao.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
                     for tabela in ("fila", "tentativas", "planos", "julgamentos", "objetivas", "modelos")}
    finally:
        conexao.close()
    return {
        "versao_adendo": "adendo-analise-v1",
        "commit_protocolo_congelado": "b12d5ed",
        "banco_oficial": {
            "caminho": BANCO.relative_to(RAIZ).as_posix(),
            "assinatura_sha256": sha256(assinatura.encode("utf-8")),
            "criado_em": criado_em,
            "contagens_no_registro": contagens,
        },
        "arquivos_sha256": {nome: sha256((RAIZ / nome).read_bytes()) for nome in ARQUIVOS},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--conferir", action="store_true")
    argumentos = parser.parse_args()
    atual = referencias()
    if argumentos.conferir:
        gravado = json.loads(SAIDA.read_text(encoding="utf-8"))
        divergentes = sorted(nome for nome, valor in gravado["arquivos_sha256"].items() if atual["arquivos_sha256"].get(nome) != valor)
        assinatura_ok = gravado["banco_oficial"]["assinatura_sha256"] == atual["banco_oficial"]["assinatura_sha256"]
        print(json.dumps({"arquivos_divergentes": divergentes, "assinatura_inalterada": assinatura_ok,
                          "contagens_atuais": atual["banco_oficial"]["contagens_no_registro"]}, ensure_ascii=False, indent=2))
        sys.exit(0 if not divergentes and assinatura_ok else 1)
    SAIDA.write_text(json.dumps(atual, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"adendo sha256: {atual['arquivos_sha256']['protocol/analysis_plan_addendum.md']}")
    print(f"assinatura do protocolo sha256: {atual['banco_oficial']['assinatura_sha256']}")
    print(f"tentativas no banco oficial: {atual['banco_oficial']['contagens_no_registro']['tentativas']}")


if __name__ == "__main__":
    main()
