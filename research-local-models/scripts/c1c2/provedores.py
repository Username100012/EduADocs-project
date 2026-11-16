"""HTTP explícito, sem retentativas ocultas, e transporte simulado para testes."""

from dataclasses import dataclass
import json
import os
import re

import requests


class FalhaChamada(Exception):
    def __init__(self, codigo, mensagem, bruto=None):
        super().__init__(mensagem)
        self.codigo = codigo
        self.bruto = bruto


def redigir_segredos(texto):
    for nome in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        segredo = os.environ.get(nome)
        if segredo:
            texto = texto.replace(segredo, "[CREDENCIAL_REMOVIDA]")
    return re.sub(r"(?:sk-[A-Za-z0-9_-]{16,}|AIza[A-Za-z0-9_-]{20,}|hf_[A-Za-z0-9]{20,})", "[CREDENCIAL_REMOVIDA]", texto)


@dataclass
class Resposta:
    texto: str
    bruto: str
    identificador: str
    metadados: dict
    concluida: bool = True


class HttpTransporte:
    def __init__(self, config):
        self.config = config

    def http(self, metodo, url, timeout, corpo=None, headers=None):
        try:
            resposta = requests.request(metodo, url, json=corpo, headers=headers, timeout=timeout)
        except requests.Timeout as erro:
            raise FalhaChamada("timeout", "Tempo limite da chamada excedido.") from erro
        except requests.RequestException as erro:
            raise FalhaChamada("erro_execucao", redigir_segredos(str(erro))) from erro
        if not resposta.ok:
            raise FalhaChamada(f"http_{resposta.status_code}", "O serviço rejeitou a chamada; consulte a resposta bruta.", resposta.text)
        try:
            dados = resposta.json()
        except ValueError as erro:
            raise FalhaChamada("protocolo_invalido", "Resposta HTTP não é JSON.", resposta.text) from erro
        if not isinstance(dados, dict):
            raise FalhaChamada("protocolo_invalido", "Resposta HTTP deve ser um objeto JSON.", resposta.text)
        return dados, resposta.text

    def identificar(self, tag):
        base = self.config["geracao"]["ollama_url"].rstrip("/")
        modelos, _ = self.http("GET", base + "/api/tags", 30)
        modelo = next((item for item in modelos.get("models", []) if item.get("name") == tag), None)
        if not modelo or not modelo.get("digest"):
            raise FalhaChamada("modelo_indisponivel", f"Tag exata não instalada: {tag}")
        detalhes, _ = self.http("POST", base + "/api/show", 30, {"model": tag})
        versao, _ = self.http("GET", base + "/api/version", 30)
        return {"tag": tag, "digest": modelo["digest"], "modelo": modelo, "show": detalhes, "ollama": versao}

    def gerar(self, payload, contexto):
        config = self.config["geracao"]
        dados, bruto = self.http("POST", config["ollama_url"].rstrip("/") + "/api/generate", config["timeout_segundos"], payload)
        return Resposta(
            dados.get("response", ""), bruto, contexto["digest"],
            {chave: valor for chave, valor in dados.items() if chave not in ("response", "thinking")},
            dados.get("done") is True,
        )

    def julgar(self, julgadora, payload, contexto):
        config = self.config["julgadoras"][julgadora]
        chave = os.environ.get(config["env_chave"], "").strip()
        if not chave:
            raise FalhaChamada("credencial_ausente", f"Defina {config['env_chave']} no ambiente; não coloque a chave no YAML.")
        if config["provedor"] == "openai":
            dados, bruto = self.http("POST", "https://api.openai.com/v1/responses", config["timeout_segundos"], payload, {"Authorization": f"Bearer {chave}"})
            partes = [parte for item in dados.get("output", []) for parte in item.get("content", [])]
            texto = "".join(parte.get("text", "") for parte in partes if parte.get("type") == "output_text")
            return Resposta(texto, bruto, dados.get("model", config["modelo"]), {"usage": dados.get("usage"), "status": dados.get("status"), "response_id": dados.get("id")}, dados.get("status") == "completed" and not any(parte.get("type") == "refusal" for parte in partes))
        dados, bruto = self.http(
            "POST", f"https://generativelanguage.googleapis.com/v1beta/models/{config['modelo']}:generateContent",
            config["timeout_segundos"], payload, {"x-goog-api-key": chave},
        )
        candidatos = dados.get("candidates", [])
        candidato = candidatos[0] if candidatos else {}
        texto = "".join(parte.get("text", "") for parte in candidato.get("content", {}).get("parts", []) if not parte.get("thought"))
        return Resposta(texto, bruto, dados.get("modelVersion", config["modelo"]), {"usage": dados.get("usageMetadata"), "finish_reason": candidato.get("finishReason"), "response_id": dados.get("responseId")}, candidato.get("finishReason") == "STOP")


class SimuladoTransporte:
    def __init__(self, config, cenarios=None):
        self.config = config
        self.cenarios = cenarios or {}

    def identificar(self, tag):
        return {"tag": tag, "digest": "SIMULADO:" + tag, "ollama": {"version": "simulado"}}

    def evento(self, contexto):
        eventos = self.cenarios.get(contexto["chave_cenario"], ["ok"])
        indice = contexto["numero_tentativa"] - 1
        evento = eventos[indice] if indice < len(eventos) else "ok"
        if evento == "timeout":
            raise FalhaChamada("timeout", "Timeout simulado.")
        if evento == "erro":
            raise FalhaChamada("erro_execucao", "Erro simulado.")
        if evento == "interromper":
            raise KeyboardInterrupt("Interrupção simulada.")
        return evento

    def gerar(self, payload, contexto):
        evento = self.evento(contexto)
        texto = (
            "Plano de aula SIMULADO, sem valor experimental.\n"
            "O professor explica o tema e os estudantes resolvem um exercício.\n"
            "Duração total: 50 minutos.\nCronograma\n"
            "1. Apresentação: 10 minutos\n2. Exercícios: 30 minutos\n3. Discussão: 10 minutos"
        )
        if evento == "vazia":
            texto = ""
        elif evento == "nula":
            texto = None
        elif evento == "sem_plano":
            texto = "Para elaborar o plano, preciso de mais informações."
        elif evento == "plano_incompleto":
            texto = "O professor explica SQL. Os estudantes resolvem um exercício."
        dados = {"response": texto, "done": True, "done_reason": "stop", "simulado": True}
        return Resposta(texto, json.dumps(dados, ensure_ascii=False), contexto["digest"], {"simulado": True})

    def julgar(self, julgadora, payload, contexto):
        evento = self.evento(contexto)
        resposta = {
            "rubrica_versao": contexto["rubrica_versao"],
            "id_plano": contexto["id_plano"],
            "id_topico": contexto["id_topico"],
            "id_julgadora": julgadora,
            "criterios": {
                identificador: {"rotulo": "nao_atendido", "justificativa": "SIMULAÇÃO de contrato, sem julgamento semântico.", "evidencias": []}
                for identificador in contexto["criterios"]
            },
        }
        if evento == "schema_invalido":
            resposta["criterios"]["R01"]["rotulo"] = "talvez"
        elif evento == "evidencia_invalida":
            resposta["criterios"]["R01"]["evidencias"] = ["Citação inexistente no plano."]
        elif evento == "id_invalido":
            resposta["id_plano"] = "outro-plano"
        texto = "{JSON inválido" if evento == "json_invalido" else json.dumps(resposta, ensure_ascii=False)
        return Resposta(texto, json.dumps({"texto": texto, "simulado": True}, ensure_ascii=False), self.config["julgadoras"][julgadora]["modelo"], {"simulado": True}, evento != "truncado")
