"""CLI do experimento C1/C2, versão 2 (adendo v3); simulação por padrão, sem acesso automático a APIs."""

import argparse
import json
from pathlib import Path

from filelock import FileLock, Timeout

from c1c2_v2.pipeline import Banco, ROOT, carregar_config, executar, insumos
from c1c2_v2.provedores import HttpTransporte, SimuladoTransporte


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comando", choices=("preparar", "gerar", "verificar", "julgar", "status"))
    parser.add_argument("--config", type=Path, default=ROOT / "config/pipeline_v2.yaml")
    parser.add_argument("--modo", choices=("simulado", "real"), default="simulado")
    parser.add_argument("--autorizar-chamadas-reais", action="store_true")
    parser.add_argument("--julgadora", choices=("J1", "J2"))
    parser.add_argument("--limite", type=int)
    parser.add_argument("--modelo")
    parser.add_argument("--topico")
    parser.add_argument("--somente-amostra-j2", action="store_true")
    parser.add_argument("--cenarios", type=Path, help="JSON de falhas/respostas exclusivamente simuladas.")
    argumentos = parser.parse_args()
    if argumentos.comando == "julgar" and not argumentos.julgadora:
        parser.error("julgar exige --julgadora J1 ou J2")
    if argumentos.limite is not None and argumentos.limite < 1:
        parser.error("--limite deve ser positivo")
    if argumentos.modo == "real" and argumentos.cenarios:
        parser.error("Cenários simulados não podem entrar em uma execução real")
    if argumentos.modo == "real" and argumentos.comando in ("gerar", "julgar") and not argumentos.autorizar_chamadas_reais:
        parser.error("Chamadas reais bloqueadas; confirme o piloto antes de usar --autorizar-chamadas-reais")
    try:
        config = carregar_config(argumentos.config)
        if argumentos.modelo and argumentos.modelo not in config["geracao"]["modelos"]:
            parser.error("--modelo deve ser uma das tags exatas configuradas")
        fontes = insumos(config)
        if argumentos.topico and argumentos.topico not in {item["id"] for item in fontes["catalogo"]["topicos"]}:
            parser.error("--topico não consta do catálogo")
        pasta = ROOT / config["diretorio_dados"] / argumentos.modo
        pasta.mkdir(parents=True, exist_ok=True)
        with FileLock(str(pasta / "execucao.lock"), timeout=0):
            banco = Banco(pasta, config, fontes, argumentos.modo)
            try:
                banco.exportar()
                if argumentos.comando in ("preparar", "status"):
                    resultado = banco.status()
                else:
                    cenarios = json.loads(argumentos.cenarios.read_text(encoding="utf-8")) if argumentos.cenarios else None
                    transporte = HttpTransporte(config) if argumentos.modo == "real" else SimuladoTransporte(config, cenarios)
                    fase = {"gerar": "geracao", "verificar": "objetiva", "julgar": "julgamento"}[argumentos.comando]
                    resultado = executar(banco, fase, transporte, argumentos.julgadora, argumentos.limite, argumentos.modelo, argumentos.topico, argumentos.somente_amostra_j2)
                print(json.dumps({"diretorio": str(pasta), **resultado}, ensure_ascii=False, indent=2))
            finally:
                banco.close()
    except (ValueError, OSError, Timeout) as erro:
        parser.exit(1, f"Erro: {erro}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Execução interrompida; tente novamente para retomar as pendências.\n")


if __name__ == "__main__":
    main()
