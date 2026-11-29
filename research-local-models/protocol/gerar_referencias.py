"""Registra os hashes do adendo e do protocolo congelado (somente leitura).

Uso, a partir de research-local-models/:
    python protocol/gerar_referencias.py            # grava protocol/FREEZE_REFERENCES.json
    python protocol/gerar_referencias.py --conferir # compara com o arquivo gravado
    python protocol/gerar_referencias.py --registrar-congelamento-v2  # adendo v3: acrescenta o congelamento v2
    python protocol/gerar_referencias.py --registrar-atualizacao VERSAO ADENDO ARQUIVO [ARQUIVO ...]
        # acrescenta novos hashes (p. ex. adendo v4); a conferência passa a usar o registro mais recente de cada arquivo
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


BANCO_V2 = RAIZ / "data/experimento_c1_c2_v2/real/experimento.sqlite"
ARQUIVOS_V2 = [
    "protocol/analysis_plan_addendum_v3.md",
    "config/pipeline_v2.yaml",
    "insumos/topicos.yaml",
    "insumos/rubrica.yaml",
    "insumos/manual_avaliacao.md",
    "insumos/c1_c2_graduacao_v1/validacao.json",
    "data/experimento_c1_c2_v2/real/fila.jsonl",
    "data/experimento_c1_c2_v2/real/pares_j2.json",
    "scripts/experimento_c1_c2_v2.py",
    "scripts/preparar_prompts_c1_c2.py",
    *sorted(p.relative_to(RAIZ).as_posix() for p in (RAIZ / "scripts/c1c2_v2").glob("*.py")),
    *sorted(p.relative_to(RAIZ).as_posix() for p in (RAIZ / "insumos/c1_c2_graduacao_v1/prompts").glob("*.txt")),
    *sorted(p.relative_to(RAIZ).as_posix() for p in (RAIZ / "analysis").glob("*.py")),
    "analysis/glmm.R",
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


def estado_piloto():
    banco = RAIZ / "data/piloto_v1/real/experimento.sqlite"
    if not banco.exists():
        return {"caminho": "data/piloto_v1", "existe": False}
    conexao = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)
    try:
        return {"caminho": "data/piloto_v1", "existe": True,
                "contagens": {t: conexao.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("tentativas", "planos", "julgamentos")}}
    finally:
        conexao.close()


def registrar_adendo(caminho, versao):
    """Acrescenta um adendo posterior sem alterar nenhum hash já registrado."""
    gravado = json.loads(SAIDA.read_text(encoding="utf-8"))
    relativo = Path(caminho).resolve().relative_to(RAIZ).as_posix()
    if any(a["versao"] == versao or a["arquivo"] == relativo for a in gravado.get("adendos_posteriores", [])):
        raise SystemExit(f"{versao} já registrado; não sobrescrever.")
    atual = referencias()["banco_oficial"]["contagens_no_registro"]
    from datetime import datetime, timezone
    gravado.setdefault("adendos_posteriores", []).append({
        "versao": versao, "arquivo": relativo, "sha256": sha256((RAIZ / relativo).read_bytes()),
        "registrado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banco_oficial_contagens_no_registro": atual, "piloto_no_registro": estado_piloto(),
    })
    SAIDA.write_text(json.dumps(gravado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return gravado["adendos_posteriores"][-1]


def _estado_banco(banco):
    conexao = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)
    try:
        assinatura = conexao.execute("SELECT valor FROM meta WHERE chave='assinatura'").fetchone()[0]
        criado_em = conexao.execute("SELECT valor FROM meta WHERE chave='criado_em'").fetchone()[0]
        contagens = {t: conexao.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                     for t in ("fila", "tentativas", "planos", "julgamentos", "objetivas", "modelos")}
    finally:
        conexao.close()
    return {"caminho": banco.relative_to(RAIZ).as_posix(), "assinatura_sha256": sha256(assinatura.encode("utf-8")),
            "criado_em": criado_em, "contagens_no_registro": contagens}


def registrar_congelamento_v2():
    """Acrescenta o congelamento v2 (adendo v3) sem alterar nenhum registro anterior."""
    gravado = json.loads(SAIDA.read_text(encoding="utf-8"))
    if any(c["versao"] == "congelamento-v2" for c in gravado.get("congelamentos_posteriores", [])):
        raise SystemExit("congelamento-v2 já registrado; não sobrescrever.")
    banco = _estado_banco(BANCO_V2)
    if banco["contagens_no_registro"]["tentativas"] != 0:
        raise SystemExit("O banco oficial v2 já tem tentativas; o congelamento deve preceder a coleta.")
    pilotos = {}
    for nome in ("piloto_v1", "piloto_v2", "piloto_v3"):
        caminho = RAIZ / f"data/{nome}/real/experimento.sqlite"
        pilotos[nome] = _estado_banco(caminho)["contagens_no_registro"] if caminho.exists() else None
    from datetime import datetime, timezone
    entrada = {
        "versao": "congelamento-v2", "adendo": "protocol/analysis_plan_addendum_v3.md",
        "registrado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banco_oficial": banco, "banco_oficial_v1_contagens": _estado_banco(BANCO)["contagens_no_registro"],
        "pilotos_no_registro": pilotos,
        "arquivos_sha256": {nome: sha256((RAIZ / nome).read_bytes()) for nome in ARQUIVOS_V2},
    }
    gravado.setdefault("congelamentos_posteriores", []).append(entrada)
    SAIDA.write_text(json.dumps(gravado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entrada


def registrar_atualizacao(versao, adendo, arquivos):
    """Acrescenta hashes novos de arquivos alterados por um adendo, sem apagar os registros anteriores."""
    gravado = json.loads(SAIDA.read_text(encoding="utf-8"))
    if any(a["versao"] == versao for a in gravado.get("atualizacoes_posteriores", [])):
        raise SystemExit(f"{versao} já registrado; não sobrescrever.")
    from datetime import datetime, timezone
    nomes = sorted({Path(adendo).as_posix(), *(Path(a).as_posix() for a in arquivos)})
    entrada = {
        "versao": versao, "adendo": Path(adendo).as_posix(),
        "registrado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banco_oficial_v2_contagens": _estado_banco(BANCO_V2)["contagens_no_registro"],
        "arquivos_sha256": {nome: sha256((RAIZ / nome).read_bytes()) for nome in nomes},
    }
    gravado.setdefault("atualizacoes_posteriores", []).append(entrada)
    SAIDA.write_text(json.dumps(gravado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entrada


def hashes_esperados(gravado):
    """Hash esperado de cada arquivo: o do registro mais recente que o menciona."""
    esperado = dict(gravado["arquivos_sha256"])
    for a in gravado.get("adendos_posteriores", []):
        esperado[a["arquivo"]] = a["sha256"]
    for c in gravado.get("congelamentos_posteriores", []):
        esperado.update(c["arquivos_sha256"])
    for u in gravado.get("atualizacoes_posteriores", []):
        esperado.update(u["arquivos_sha256"])
    return esperado


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--conferir", action="store_true")
    parser.add_argument("--registrar-adendo", nargs=2, metavar=("ARQUIVO", "VERSAO"))
    parser.add_argument("--registrar-congelamento-v2", action="store_true")
    parser.add_argument("--registrar-atualizacao", nargs="+", metavar="ARG")
    argumentos = parser.parse_args()
    if argumentos.registrar_atualizacao:
        versao, adendo, *arquivos = argumentos.registrar_atualizacao
        entrada = registrar_atualizacao(versao, adendo, arquivos)
        print(json.dumps(entrada, ensure_ascii=False, indent=2))
        return
    if argumentos.registrar_congelamento_v2:
        entrada = registrar_congelamento_v2()
        print(json.dumps({k: entrada[k] for k in ("versao", "registrado_em", "banco_oficial", "pilotos_no_registro")}
                         | {"arquivos": len(entrada["arquivos_sha256"]),
                            "adendo_v3_sha256": entrada["arquivos_sha256"]["protocol/analysis_plan_addendum_v3.md"]},
                         ensure_ascii=False, indent=2))
        return
    if argumentos.registrar_adendo:
        print(json.dumps(registrar_adendo(*argumentos.registrar_adendo), ensure_ascii=False, indent=2))
        return
    atual = referencias()
    if argumentos.conferir:
        gravado = json.loads(SAIDA.read_text(encoding="utf-8"))
        divergentes = sorted(nome for nome, valor in hashes_esperados(gravado).items()
                             if not (RAIZ / nome).exists() or sha256((RAIZ / nome).read_bytes()) != valor)
        for congelamento in gravado.get("congelamentos_posteriores", []):
            if _estado_banco(RAIZ / congelamento["banco_oficial"]["caminho"])["assinatura_sha256"] != congelamento["banco_oficial"]["assinatura_sha256"]:
                divergentes.append(congelamento["banco_oficial"]["caminho"] + " (assinatura)")
        assinatura_ok = gravado["banco_oficial"]["assinatura_sha256"] == atual["banco_oficial"]["assinatura_sha256"]
        print(json.dumps({"arquivos_divergentes": divergentes, "assinatura_inalterada": assinatura_ok,
                          "adendos_posteriores_conferidos": [a["versao"] for a in gravado.get("adendos_posteriores", [])],
                          "congelamentos_posteriores_conferidos": [c["versao"] for c in gravado.get("congelamentos_posteriores", [])],
                          "atualizacoes_posteriores_conferidas": [u["versao"] for u in gravado.get("atualizacoes_posteriores", [])],
                          "contagens_atuais": atual["banco_oficial"]["contagens_no_registro"]}, ensure_ascii=False, indent=2))
        sys.exit(0 if not divergentes and assinatura_ok else 1)
    if SAIDA.exists() and json.loads(SAIDA.read_text(encoding="utf-8")).get("adendos_posteriores"):
        raise SystemExit("FREEZE_REFERENCES.json já tem adendos posteriores; regenerar apagaria o registro. Use --conferir.")
    SAIDA.write_text(json.dumps(atual, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"adendo sha256: {atual['arquivos_sha256']['protocol/analysis_plan_addendum.md']}")
    print(f"assinatura do protocolo sha256: {atual['banco_oficial']['assinatura_sha256']}")
    print(f"tentativas no banco oficial: {atual['banco_oficial']['contagens_no_registro']['tentativas']}")


if __name__ == "__main__":
    main()
