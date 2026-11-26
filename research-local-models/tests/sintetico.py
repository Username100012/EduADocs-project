"""Dados SINTÉTICOS para testar integridade e análise de ponta a ponta.

Imita as respostas do Ollama e das julgadoras e passa pelo mesmo Banco, fila,
validação de contrato e verificador temporal do pipeline. Nenhum valor aqui tem
significado experimental.
"""

import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from c1c2.pipeline import Banco, carregar_config, executar, insumos  # noqa: E402
from c1c2.provedores import FalhaChamada, Resposta  # noqa: E402

PARAMETROS = {
    "llama3.2:1b": 1.24e9, "llama3.2:3b": 3.21e9, "llama3.1:8b": 8.03e9, "gemma4:e2b": 5.1e9, "gemma4:e4b": 8.0e9,
    "qwen3:4b": 4.02e9, "qwen3:8b": 8.19e9, "qwen3.5:4b": 4.5e9, "qwen3.5:9b": 9.0e9, "nemotron-3-nano:4b": 3.97e9,
}


def _rng(*partes):
    return random.Random(int(hashlib.sha256("|".join(map(str, partes)).encode()).hexdigest()[:12], 16))


class SinteticoTransporte:
    def __init__(self, config):
        self.config = config

    def identificar(self, tag):
        return {"tag": tag, "digest": "SINTETICO:" + tag,
                "modelo": {"name": tag, "details": {"family": tag.split(":")[0], "parameter_size": f"{PARAMETROS[tag] / 1e9:.1f}B",
                                                    "quantization_level": "Q4_K_M", "format": "gguf"}},
                "show": {"model_info": {"general.parameter_count": int(PARAMETROS[tag])}}, "ollama": {"version": "sintetico"}}

    def gerar(self, payload, contexto):
        # chave: "geracao:<familia>:<tamanho>:<topico>:<condicao>:<repeticao>"
        partes = contexto["chave_cenario"].split(":")
        modelo, topico, condicao = f"{partes[1]}:{partes[2]}", partes[3], partes[4]
        r = _rng("gerar", contexto["chave_cenario"], contexto["numero_tentativa"])
        if r.random() < 0.02:
            raise FalhaChamada("timeout", "Timeout SINTÉTICO.")
        erro_tempo = r.random() < (0.35 if PARAMETROS[modelo] < 4e9 else 0.15) * (0.6 if condicao == "C2" else 1.0)
        etapas = [10, 30, 15 if erro_tempo else 10]
        variante = r.randint(0, 2)
        texto = (f"# Plano de aula SINTÉTICO {topico} variante {variante}\n"
                 "O professor explica o tema e os estudantes resolvem exercícios em duplas.\n"
                 "Duração total: 50 minutos.\nCronograma\n"
                 + "\n".join(f"{i}. Etapa {i}: {m} minutos" for i, m in enumerate(etapas, 1)))
        meta = {"done_reason": "length" if r.random() < 0.05 else "stop", "eval_count": r.randint(600, 1600),
                "prompt_eval_count": 140 if condicao == "C2" else 120, "sintetico": True}
        return Resposta(texto, json.dumps({"response": texto, **meta}, ensure_ascii=False), contexto["digest"], meta)

    def julgar(self, julgadora, payload, contexto):
        if "input" in payload:
            usuario = json.loads(payload["input"][1]["content"])
        else:
            usuario = json.loads(payload["contents"][0]["parts"][0]["text"])
        texto = usuario["texto_plano"]
        partes = contexto["chave_cenario"].split(":")
        modelo, condicao = f"{partes[1]}:{partes[2]}", partes[4]
        r = _rng("julgar", contexto["chave_cenario"], contexto["numero_tentativa"])
        base = 0.55 + 0.04 * (PARAMETROS[modelo] / 1e9) + (0.10 if condicao == "C2" else 0.0) - (0.05 if julgadora == "J2" else 0.0)
        evidencia = texto.splitlines()[1]
        criterios = {}
        for k in contexto["criterios"]:
            p = min(0.97, base + (0.2 if k in ("R01", "R02") else 0.0))
            sorteio = r.random()
            rotulo = "atendido" if sorteio < p else "parcialmente_atendido" if sorteio < p + (1 - p) / 2 else "nao_atendido"
            evidencias = [evidencia] if rotulo != "nao_atendido" or r.random() < 0.5 else []
            criterios[k] = {"rotulo": rotulo, "justificativa": "Julgamento SINTÉTICO.", "evidencias": evidencias}
        resposta = {"rubrica_versao": contexto["rubrica_versao"], "id_plano": contexto["id_plano"],
                    "id_topico": contexto["id_topico"], "id_julgadora": julgadora, "criterios": criterios}
        texto_json = json.dumps(resposta, ensure_ascii=False)
        return Resposta(texto_json, json.dumps({"texto": texto_json}), self.config["julgadoras"][julgadora]["modelo"], {"sintetico": True})


def construir_banco(pasta):
    """Cria em `pasta` um banco completo: geração (uma passada), T01, J1 e J2."""
    config = carregar_config(ROOT / "config/pipeline.yaml")
    banco = Banco(Path(pasta), config, insumos(config), "sintetico")
    transporte = SinteticoTransporte(config)
    try:
        executar(banco, "geracao", transporte)
        executar(banco, "objetiva")
        executar(banco, "julgamento", transporte, julgadora="J1")
        executar(banco, "julgamento", transporte, julgadora="J2")
    finally:
        banco.close()
    return Path(pasta) / "experimento.sqlite"
