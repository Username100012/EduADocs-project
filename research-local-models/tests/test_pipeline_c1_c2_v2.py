"""Pipeline v2 (adendo v3): integração offline com falhas simuladas; proíbe chamadas reais."""

from collections import Counter, defaultdict
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from c1c2_v2.objetiva import verificar_duracao
from c1c2_v2.pipeline import (
    INSTRUCAO_SISTEMA, Banco, carregar_config, executar, insumos, normalizar_citacao,
    requisicao_julgamento, validar_julgamento, wire_schema,
)
from c1c2_v2.provedores import FalhaChamada, Resposta, SimuladoTransporte


class PipelineV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = carregar_config(ROOT / "config/pipeline_v2.yaml")
        cls.fontes = insumos(cls.config)

    def setUp(self):
        self.temporario = tempfile.TemporaryDirectory()
        self.pasta = Path(self.temporario.name)
        self.banco = Banco(self.pasta, self.config, self.fontes, "simulado")
        self.transporte = SimuladoTransporte(self.config)
        self.rede = patch("requests.request", side_effect=AssertionError("Rede proibida nos testes."))
        self.rede.start()

    def tearDown(self):
        self.rede.stop()
        self.banco.close()
        self.temporario.cleanup()

    def chave(self, item, fase="geracao", julgadora=None):
        return f"{fase}:{item['modelo']}:{item['topico']}:{item['condicao']}:{item['repeticao']}" + (f":{julgadora}" if julgadora else "")

    def primeiro_plano(self):
        executar(self.banco, "geracao", self.transporte, limite=1)
        return self.banco.fila()[0]

    def resposta_valida(self, item, evidencias):
        criterios = {c["id"]: {"rotulo": "nao_atendido", "justificativa": "Teste.", "evidencias": []} for c in self.fontes["rubrica"]["criterios"]}
        criterios["R01"] = {"rotulo": "atendido", "justificativa": "Teste.", "evidencias": evidencias}
        objeto = {"rubrica_versao": self.fontes["rubrica"]["versao"], "id_plano": item["id_plano"], "id_topico": item["topico"], "id_julgadora": "J1", "criterios": criterios}
        return Resposta(json.dumps(objeto, ensure_ascii=False), "{}", self.config["julgadoras"]["J1"]["modelo"], {})

    # Desenho preservado ---------------------------------------------------------------
    def test_fila_e_amostra_identicas_ao_v1(self):
        fila = self.banco.fila()
        self.assertEqual(len(fila), 720)
        pares = defaultdict(list)
        for item in fila:
            pares[item["par_id"]].append(item)
        self.assertEqual(len(pares), 360)
        self.assertTrue(all(len({i["seed"] for i in par}) == 1 for par in pares.values()))
        self.assertEqual(Counter(item["repeticao"] for item in fila), {1: 240, 2: 240, 3: 240})
        self.assertEqual(sum(item["amostra_j2"] for item in fila), 120)
        sys.path.insert(0, str(ROOT / "scripts"))
        from c1c2.pipeline import carregar_config as config_v1, desenhar_fila as fila_v1, insumos as insumos_v1
        c1 = config_v1(ROOT / "config/pipeline.yaml")
        antiga = fila_v1(c1, insumos_v1(c1))
        chave = lambda i: (i["modelo"], i["topico"], i["condicao"], i["repeticao"], i["seed"], i["amostra_j2"], i["prompt"])
        mantidos = lambda lista: [chave(i) for i in lista if not i["modelo"].startswith("qwen3:4b")]
        self.assertEqual(mantidos(fila), mantidos(antiga), "ordem, sementes, amostra J2 e prompts iguais ao v1 nos 9 modelos mantidos")
        trocado = [i for i in fila if i["modelo"] == "qwen3:4b-q4_K_M"]
        self.assertEqual((len(trocado), sum(i["amostra_j2"] for i in trocado)), (72, 12))
        self.assertNotIn("qwen3:4b", {i["modelo"] for i in fila})

    def test_config_exige_think_false_e_politica_v2(self):
        for alteracao in (lambda c: c["geracao"].pop("think"), lambda c: c["geracao"].__setitem__("think", True),
                          lambda c: c["politica"].__setitem__("max_falhas_conteudo_julgamento", 5)):
            config = copy.deepcopy(self.config)
            alteracao(config)
            caminho = self.pasta / "c.yaml"
            import yaml
            caminho.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
            with self.assertRaises(ValueError):
                carregar_config(caminho)

    def test_assinatura_inclui_codigo_v2(self):
        codigo = self.fontes["implementacao_sha256"]
        self.assertIn("scripts/experimento_c1_c2_v2.py", codigo)
        self.assertIn("scripts/c1c2_v2/objetiva.py", codigo)
        self.assertFalse(any(nome.startswith("scripts/c1c2/") for nome in codigo))

    # Geração ---------------------------------------------------------------------------
    def test_geracao_envia_think_false_no_nivel_superior(self):
        enviados = []
        original = self.transporte.gerar
        self.transporte.gerar = lambda payload, contexto: enviados.append(payload) or original(payload, contexto)
        executar(self.banco, "geracao", self.transporte, limite=1)
        self.assertIs(enviados[0]["think"], False)
        self.assertNotIn("think", enviados[0]["options"])
        self.assertEqual(enviados[0]["options"]["seed"], self.banco.fila()[0]["seed"])

    def test_versao_do_ollama_fixada_na_coleta(self):
        self.banco.fixar_modelo({"tag": "llama3.2:1b", "digest": "a", "ollama": {"version": "0.40.18"}})
        self.banco.fixar_modelo({"tag": "llama3.2:3b", "digest": "b", "ollama": {"version": "0.40.18"}})
        with self.assertRaises(FalhaChamada) as erro:
            self.banco.fixar_modelo({"tag": "llama3.1:8b", "digest": "c", "ollama": {"version": "0.40.19"}})
        self.assertEqual(erro.exception.codigo, "ollama_alterado")
        with self.assertRaises(FalhaChamada):
            self.banco.fixar_modelo({"tag": "llama3.2:1b", "digest": "a", "ollama": {"version": "0.40.19"}})

    # Julgamento ------------------------------------------------------------------------
    def test_esquema_de_transporte_limita_evidencias(self):
        remoto = wire_schema(self.fontes["rubrica"]["saida_julgadoras"]["json_schema"])
        Draft202012Validator.check_schema(remoto)
        evidencias = remoto["properties"]["criterios"]["properties"]["R01"]["properties"]["evidencias"]
        self.assertEqual(evidencias["maxItems"], 3)
        self.assertNotIn("allOf", json.dumps(remoto))

    def test_instrucao_de_sistema_explicita_citacoes(self):
        item = self.primeiro_plano()
        requisicao = requisicao_julgamento(self.banco, item, "plano", "J1")
        sistema = requisicao["input"][0]["content"]
        self.assertTrue(sistema.startswith(INSTRUCAO_SISTEMA))
        self.assertIn("nunca do campo ficha", sistema)
        self.assertEqual(sistema, requisicao_julgamento(self.banco, item, "plano", "J2")["systemInstruction"]["parts"][0]["text"])

    def test_citacao_normalizada_aceita_formatacao_e_rejeita_texto_ausente(self):
        item = self.primeiro_plano()
        plano = "## Cronograma\n**Duração:** 50 minutos\nOs estudantes   escrevem a consulta\nLEFT JOIN em duplas."
        for evidencia in ('"Duração: 50 minutos"', "“Os estudantes escrevem a consulta LEFT JOIN em duplas.”", "**Duração:** 50 minutos"):
            with self.subTest(evidencia=evidencia):
                self.assertIsNotNone(validar_julgamento(self.resposta_valida(item, [evidencia]), self.banco, item, plano, "J1"))
        for evidencia in ("O nível de ensino é a graduação em Computação.", "Os estudantes escrevem a consulta SQL", '""'):
            with self.subTest(evidencia=evidencia):
                with self.assertRaises(FalhaChamada) as erro:
                    validar_julgamento(self.resposta_valida(item, [evidencia]), self.banco, item, plano, "J1")
                self.assertIn(erro.exception.codigo, ("evidencia_invalida", "schema_invalido"))
        self.assertEqual(normalizar_citacao("  **a**\n\n b  "), "a b")

    def test_tres_falhas_sem_julgamento_aproveitavel_esgotam_o_plano(self):
        item = self.primeiro_plano()
        transporte = SimuladoTransporte(self.config, {self.chave(item, "julgamento", "J1"): ["json_invalido", "schema_invalido", "id_invalido", "ok"]})
        resultado = executar(self.banco, "julgamento", transporte, julgadora="J1")
        self.assertEqual(resultado["estados_neste_comando"], {"json_invalido": 1, "schema_invalido": 1, "identidade_invalida": 1})
        self.assertEqual((resultado["julgamentos_esgotados"]["J1"], resultado["julgamentos_validos"]["J1"]), (1, 0))
        self.assertEqual(executar(self.banco, "julgamento", transporte, julgadora="J1")["executadas_neste_comando"], 0)

    def test_esgotado_com_citacao_invalida_consolida_por_criterio(self):
        item = self.primeiro_plano()
        transporte = SimuladoTransporte(self.config, {self.chave(item, "julgamento", "J1"): ["json_invalido", "evidencia_invalida", "schema_invalido", "ok"]})
        resultado = executar(self.banco, "julgamento", transporte, julgadora="J1")
        self.assertEqual(resultado["estados_neste_comando"], {"json_invalido": 1, "evidencia_invalida": 1, "schema_invalido": 1, "consolidado_por_criterio": 1})
        self.assertEqual((resultado["julgamentos_validos"]["J1"], resultado["julgamentos_parciais"]["J1"], resultado["julgamentos_esgotados"]["J1"]), (1, 1, 0))
        gravado = json.loads(self.banco.conexao.execute("SELECT resultado FROM julgamentos").fetchone()[0])
        self.assertEqual(gravado["criterios_ausentes_por_citacao"], ["R01"])
        self.assertEqual(len(gravado["criterios"]), 8)
        self.assertNotIn("R01", gravado["criterios"])
        self.assertEqual(gravado["consolidacao"], {"regra": "por_criterio", "tentativa_numero": 2, "criterios_validos": 8})
        self.assertEqual(executar(self.banco, "julgamento", transporte, julgadora="J1")["executadas_neste_comando"], 0)

    def test_consolidacao_escolhe_mais_criterios_validos_e_empate_pela_primeira(self):
        item = self.primeiro_plano()
        plano = self.banco.conexao.execute("SELECT texto FROM planos WHERE slot_id=?", (item["slot_id"],)).fetchone()[0]
        trecho = plano.splitlines()[0]
        def resposta(invalidos):
            criterios = {c["id"]: {"rotulo": "atendido", "justificativa": "Teste.", "evidencias": ["inexistente no plano" if c["id"] in invalidos else trecho]}
                         for c in self.fontes["rubrica"]["criterios"]}
            objeto = {"rubrica_versao": self.fontes["rubrica"]["versao"], "id_plano": item["id_plano"], "id_topico": item["topico"], "id_julgadora": "J1", "criterios": criterios}
            return Resposta(json.dumps(objeto, ensure_ascii=False), "{}", self.config["julgadoras"]["J1"]["modelo"], {})
        for sequencia, esperado in ((({"R01", "R02"}, {"R03"}, {"R04", "R05"}), 2), (({"R01"}, {"R02"}, {"R03", "R04"}), 1)):
            with self.subTest(sequencia=sequencia):
                self.banco.conexao.execute("DELETE FROM julgamentos")
                self.banco.conexao.execute("DELETE FROM tentativas WHERE fase='julgamento'")
                self.banco.conexao.commit()
                respostas = iter([resposta(i) for i in sequencia])
                transporte = SimuladoTransporte(self.config)
                transporte.julgar = lambda julgadora, payload, contexto: next(respostas)
                executar(self.banco, "julgamento", transporte, julgadora="J1")
                gravado = json.loads(self.banco.conexao.execute("SELECT resultado FROM julgamentos").fetchone()[0])
                self.assertEqual(gravado["consolidacao"]["tentativa_numero"], esperado)
                self.assertEqual(sorted(gravado["criterios_ausentes_por_citacao"]), sorted(sequencia[esperado - 1]))

    def test_validacao_parcial_retira_so_o_criterio(self):
        item = self.primeiro_plano()
        objeto = validar_julgamento(self.resposta_valida(item, ["não está no plano"]), self.banco, item, "Os estudantes escrevem.", "J1", permitir_parcial=True)
        self.assertEqual(objeto["criterios_ausentes_por_citacao"], ["R01"])
        self.assertEqual(len(objeto["criterios"]), 8)

    def test_falha_de_conteudo_repete_no_mesmo_comando_ate_valido(self):
        item = self.primeiro_plano()
        transporte = SimuladoTransporte(self.config, {self.chave(item, "julgamento", "J1"): ["evidencia_invalida", "ok"]})
        resultado = executar(self.banco, "julgamento", transporte, julgadora="J1")
        self.assertEqual(resultado["estados_neste_comando"], {"evidencia_invalida": 1, "valido": 1})
        self.assertEqual(resultado["julgamentos_validos"]["J1"], 1)

    def test_falha_de_infraestrutura_nao_consome_limite_nem_repete_no_comando(self):
        item = self.primeiro_plano()
        transporte = SimuladoTransporte(self.config, {self.chave(item, "julgamento", "J1"): ["timeout", "erro", "evidencia_invalida", "evidencia_invalida", "ok"]})
        self.assertEqual(executar(self.banco, "julgamento", transporte, julgadora="J1")["estados_neste_comando"], {"timeout": 1})
        self.assertEqual(executar(self.banco, "julgamento", transporte, julgadora="J1")["estados_neste_comando"], {"erro_execucao": 1})
        resultado = executar(self.banco, "julgamento", transporte, julgadora="J1")
        self.assertEqual(resultado["estados_neste_comando"], {"evidencia_invalida": 2, "valido": 1})
        self.assertEqual(resultado["julgamentos_esgotados"]["J1"], 0)

    def test_fluxo_completo_e_retomada_sem_duplicatas(self):
        self.assertEqual(executar(self.banco, "geracao", self.transporte)["planos_entregues"], 720)
        self.assertEqual(executar(self.banco, "objetiva")["verificacoes_objetivas"], 720)
        self.assertEqual(executar(self.banco, "julgamento", self.transporte, julgadora="J1")["julgamentos_validos"]["J1"], 720)
        self.assertEqual(executar(self.banco, "julgamento", self.transporte, julgadora="J2")["julgamentos_validos"]["J2"], 120)
        self.assertEqual(executar(self.banco, "julgamento", self.transporte, julgadora="J2")["executadas_neste_comando"], 0)
        objetiva = json.loads(self.banco.conexao.execute("SELECT resultado FROM objetivas LIMIT 1").fetchone()[0])
        self.assertEqual(objetiva["versao"], "temporal-conservador-v2")

    def test_cli_v2_bloqueia_chamadas_reais_sem_autorizacao(self):
        resultado = subprocess.run([sys.executable, str(ROOT / "scripts/experimento_c1_c2_v2.py"), "gerar", "--modo", "real"], capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 2)
        self.assertIn("Chamadas reais bloqueadas", resultado.stderr)


class ObjetivaV2Tests(unittest.TestCase):
    CASOS = {
        # nome: (texto, soma esperada)
        "total e soma 50": ("Duração total: 50 minutos\nCronograma\n1. Exposição: 20 minutos\n2. Exercícios: 30 minutos", 50),
        "soma 60": ("Duração total: 50 minutos\nCronograma\n1. Exposição: 30 minutos\n2. Exercícios: 30 minutos", 60),
        "só total": ("A aula de LEFT JOIN terá duração total de 50 minutos.", None),
        "sem tempo": ("A aula terá exercícios sem indicação de duração.", None),
        "intervalo em lista": ("Cronograma\n1. Exposição: 10 a 15 minutos\n2. Exercícios: 35 minutos", None),
        "subetapa dentro da etapa": ("Cronograma\n1. Exposição: 20 minutos\n  - Discussão: 10 minutos\n2. Exercícios: 30 minutos", 50),
        "subetapas excedem a etapa": ("Cronograma\n1. Exposição: 10 minutos\n  - A: 10 minutos\n  - B: 10 minutos\n2. Exercícios: 40 minutos", None),
        "única etapa temporizada": ("Cronograma\n1. Exposição: 20 minutos\n2. Exercícios sem tempo", None),
        "etapa sem tempo no meio": ("Cronograma\n1. A: 20 minutos\n2. B\n3. C: 30 minutos", None),
        "cabeçalho sem tempo no meio": ("### 1. A (20 min)\n### 2. B\n### 3. C (30 min)", None),
        "opcional": ("Cronograma\n1. Exposição: 20 minutos\n2. Atividade opcional: 30 minutos", None),
        "cronograma alternativo": ("Cronograma\n1. Exposição: 20 minutos\nCronograma alternativo\n1. Exercícios: 50 minutos", None),
        "tabela com unidade no cabeçalho": ("## Cronograma\n| Etapa | Tempo (min) |\n|---|---|\n| Exposição | 20 |\n| Prática | 30 |\n## Avaliação\nEntregar.", 50),
        "tabela com linha sem tempo": ("| Etapa | Tempo |\n|---|---|\n| A | 20 min |\n| B | |\n| C | 30 min |", None),
        "duração de etapa não é total": ("Cronograma\n1. Exposição (duração: 20 minutos)\n2. Exercícios (duração: 30 minutos)", 50),
        "subitem Duração não é total": ("### 1. A (20 min)\n- Duração: 20 minutos\n### 2. B (30 min)", 50),
        "faixas contíguas com hífens Unicode": ("| 0‑5 min | a |\n| 5–20 min | b |\n| 20-50 min | c |", 50),
        "faixas não contíguas": ("| 0-10 min | a |\n| 15-50 min | b |", None),
        "resumo concordante": ("### 1. A (20 min)\ntexto\n### 2. B (30 min)\n\n| Etapa | Tempo |\n|---|---|\n| A | 20 min |\n| B | 30 min |", 50),
        "resumo discordante": ("### 1. A (20 min)\n### 2. B (30 min)\n\n| Etapa | Tempo |\n|---|---|\n| A | 25 min |\n| B | 30 min |", None),
        "comentário em bloco de código": ("## 1. A (20 min)\n```python\n# comentário\nx = 1\n```\n## 2. B (30 min)", 50),
        "emoji e espaço fino": ("### ⏱️ Fase 1: Intro (10 min)\n### ⏱️ Fase 2: Prática (40 min)", 50),
        "sublistas por fase": ("### Fase 1 (5 min)\n1. a (2 min)\n2. b (3 min)\n### Fase 2 (45 min)\n1. c (40 min)\n2. d (5 min)", 50),
    }

    def test_casos(self):
        for nome, (texto, esperado) in self.CASOS.items():
            with self.subTest(nome):
                resultado = verificar_duracao(texto)
                self.assertEqual(resultado["soma_minutos"], esperado)
                self.assertEqual(resultado["versao"], "temporal-conservador-v2")

    def test_estados(self):
        self.assertEqual(verificar_duracao(self.CASOS["total e soma 50"][0])["estado"], "consistente")
        self.assertEqual(verificar_duracao(self.CASOS["soma 60"][0])["estado"], "divergente")
        self.assertEqual(verificar_duracao(self.CASOS["só total"][0])["estado"], "nao_verificavel")
        self.assertEqual(verificar_duracao("## Estrutura da Aula (60 minutos)\n### 1. A (20 min)\n### 2. B (40 min)")["estado"], "divergente")


if __name__ == "__main__":
    unittest.main()
