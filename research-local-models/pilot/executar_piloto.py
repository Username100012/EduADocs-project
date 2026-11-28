"""Executa o piloto v1 (data/piloto_v1) com o CLI congelado, sem alterá-lo.

Piloto: 10 pares C1/C2, um por modelo, todos da amostra J2, disciplinas em rodízio.
Faz chamadas REAIS (Ollama local, OpenAI e Google). Os dados do piloto nunca
entram na análise principal (protocol/analysis_plan_addendum.md).

Uso, a partir de research-local-models/, com o Python do Windows:
    python pilot/executar_piloto.py --autorizar-chamadas-reais [--etapa gerar|verificar|J1|J2|todas]
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = RAIZ / "config/piloto_v1.yaml"
CLI = RAIZ / "scripts/experimento_c1_c2.py"

# (modelo, tópico). Para cada modelo, o primeiro tópico da amostra J2 na disciplina do rodízio
# AP, BD, ES; o filtro --somente-amostra-j2 deixa exatamente o par C1/C2 amostrado.
PARES = [
    ("llama3.2:1b", "ap-03"), ("llama3.2:3b", "bd-01"), ("llama3.1:8b", "es-01"),
    ("gemma4:e2b", "ap-01"), ("gemma4:e4b", "bd-04"), ("qwen3:4b", "es-03"),
    ("qwen3:8b", "ap-04"), ("qwen3.5:4b", "bd-04"), ("qwen3.5:9b", "es-04"),
    ("nemotron-3-nano:4b", "ap-03"),
]


def rodar(*argumentos):
    comando = [sys.executable, "-B", str(CLI), *argumentos, "--modo", "real", "--config", str(CONFIG)]
    print(">>", " ".join(argumentos), flush=True)
    return subprocess.run(comando, cwd=RAIZ).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--autorizar-chamadas-reais", action="store_true")
    parser.add_argument("--etapa", choices=("gerar", "verificar", "J1", "J2", "todas"), default="todas")
    argumentos = parser.parse_args()
    if not argumentos.autorizar_chamadas_reais:
        parser.error("O piloto faz chamadas reais; confirme com --autorizar-chamadas-reais")
    etapas = ("gerar", "verificar", "J1", "J2") if argumentos.etapa == "todas" else (argumentos.etapa,)
    faltando = [nome for etapa, nome in (("J1", "OPENAI_API_KEY"), ("J2", "GEMINI_API_KEY"))
                if etapa in etapas and not os.environ.get(nome, "").strip()]
    if faltando:
        parser.error("Variáveis ausentes no ambiente: " + ", ".join(faltando))
    real = "--autorizar-chamadas-reais"
    for etapa in etapas:
        if etapa == "gerar":
            for modelo, topico in PARES:
                rodar("gerar", "--modelo", modelo, "--topico", topico, "--somente-amostra-j2", real)
        elif etapa == "verificar":
            rodar("verificar")
        else:
            rodar("julgar", "--julgadora", etapa, "--somente-amostra-j2", real)


if __name__ == "__main__":
    main()
