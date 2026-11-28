"""Executa o piloto v2 (data/piloto_v2) com o pipeline v2 (think: false, T01 v2, julgamento revisado).

Mesmos 10 pares C1/C2 e mesmas sementes do piloto v1, para comparar os dois. Faz chamadas
REAIS (Ollama local, OpenAI e Google). Dados de piloto nunca entram na análise principal.

Uso, a partir de research-local-models/, com o Python do Windows:
    python pilot/executar_piloto_v2.py --autorizar-chamadas-reais [--etapa gerar|verificar|J1|J2|todas]
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from executar_piloto import PARES  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = RAIZ / "config/piloto_v2.yaml"
CLI = RAIZ / "scripts/experimento_c1_c2_v2.py"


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
