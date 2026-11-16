"""Integração offline com falhas simuladas; proíbe chamadas reais nos testes."""

from collections import Counter, defaultdict
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from c1c2.objetiva import verificar_duracao
from c1c2.pipeline import Banco, carregar_config, desenhar_fila, executar, insumos, requisicao_julgamento, validar_julgamento, wire_schema
from c1c2.provedores import FalhaChamada, HttpTransporte, Resposta, SimuladoTransporte


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = carregar_config(ROOT / "experiments/c1_c2_pipeline.yaml")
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

    def test_fila_720_mesma_semente_no_par_e_tres_repeticoes(self):
        fila = self.banco.fila()
        self.assertEqual(len(fila), 720)
        self.assertEqual(len({item["id_plano"] for item in fila}), 720)
        pares = defaultdict(list)
        for item in fila:
            pares[item["par_id"]].append(item)
        self.assertEqual(len(pares), 360)
        for par in pares.values():
            self.assertEqual({item["condicao"] for item in par}, {"C1", "C2"})
            self.assertEqual(len({item["seed"] for item in par}), 1)
        self.assertEqual(Counter(item["repeticao"] for item in fila), {1: 240, 2: 240, 3: 240})

    def test_selecao_60_pares_previa_deterministica_balanceada(self):
        fila = self.banco.fila()
        selecao = [item for item in fila if item["amostra_j2"]]
        self.assertEqual(len(selecao), 120)
        self.assertEqual(Counter(item["modelo"] for item in selecao), {modelo: 12 for modelo in self.config["geracao"]["modelos"]})
        self.assertEqual(Counter(item["repeticao"] for item in selecao), {1: 40, 2: 40, 3: 40})
        outras = desenhar_fila(self.config, self.fontes)
        self.assertEqual({item["slot_id"] for item in selecao}, {item["slot_id"] for item in outras if item["amostra_j2"]})
        self.assertEqual(self.banco.status()["planos_entregues"], 0)
        self.banco.exportar()
        self.assertEqual(json.loads((self.pasta / "pares_j2.json").read_text())["total_pares"], 60)

    def test_retomada_timeout_vazia_ausencia_erro_sem_duplicar(self):
        item = self.banco.fila()[0]
        transporte = SimuladoTransporte(self.config, {self.chave(item): ["timeout", "vazia", "sem_plano", "erro", "ok"]})
        for esperado in ("timeout", "resposta_vazia", "ausencia_plano", "erro_execucao", "entregue"):
            resultado = executar(self.banco, "geracao", transporte, limite=1)
            self.assertEqual(resultado["estados_neste_comando"], {esperado: 1})
        tentativas = self.banco.conexao.execute("SELECT * FROM tentativas WHERE slot_id=? ORDER BY numero", (item["slot_id"],)).fetchall()
        self.assertEqual(len(tentativas), 5)
        self.assertEqual(len({linha["requisicao"] for linha in tentativas}), 1)
        self.assertEqual(len({linha["configuracao"] for linha in tentativas}), 1)
        self.assertTrue(all(linha["identificador_modelo"] for linha in tentativas))
        self.assertEqual(self.banco.status()["planos_entregues"], 1)
        self.banco.close()
        self.banco = Banco(self.pasta, self.config, self.fontes, "simulado")
        self.assertEqual(self.banco.fila()[0]["id_plano"], item["id_plano"])
        executar(self.banco, "geracao", transporte, limite=1)
        self.assertEqual(self.banco.conexao.execute("SELECT COUNT(*) FROM tentativas WHERE slot_id=?", (item["slot_id"],)).fetchone()[0], 5)

    def test_primeiro_plano_incompleto_ocupa_vaga(self):
        item = self.banco.fila()[0]
        transporte = SimuladoTransporte(self.config, {self.chave(item): ["plano_incompleto", "ok"]})
        executar(self.banco, "geracao", transporte, limite=1)
        original = self.banco.conexao.execute("SELECT texto FROM planos WHERE slot_id=?", (item["slot_id"],)).fetchone()[0]
        executar(self.banco, "geracao", transporte, limite=1)
        self.assertEqual(original, "O professor explica SQL. Os estudantes resolvem um exercício.")
        self.assertEqual(self.banco.conexao.execute("SELECT COUNT(*) FROM tentativas WHERE slot_id=?", (item["slot_id"],)).fetchone()[0], 1)

    def test_resposta_nula_preserva_bruto_e_fica_pendente(self):
        item = self.banco.fila()[0]
        transporte = SimuladoTransporte(self.config, {self.chave(item): ["nula", "ok"]})
        resultado = executar(self.banco, "geracao", transporte, limite=1)
        self.assertEqual(resultado["estados_neste_comando"], {"resposta_vazia": 1})
        bruto = self.banco.conexao.execute("SELECT resposta_bruta FROM tentativas").fetchone()[0]
        self.assertIsNone(json.loads(bruto)["response"])
        self.assertEqual(executar(self.banco, "geracao", transporte, limite=1)["planos_entregues"], 1)

    def test_interrupcao_preserva_tentativa_e_retoma_pendente(self):
        item = self.banco.fila()[0]
        transporte = SimuladoTransporte(self.config, {self.chave(item): ["interromper", "ok"]})
        with self.assertRaises(KeyboardInterrupt):
            executar(self.banco, "geracao", transporte, limite=1)
        self.assertEqual(self.banco.status()["tentativas_por_status"], {"iniciada": 1})
        executar(self.banco, "geracao", transporte, limite=1)
        self.assertEqual(self.banco.status()["tentativas_por_status"], {"interrompida": 1, "entregue": 1})

    def test_digest_alterado_impede_mistura_de_modelos(self):
        self.banco.fixar_modelo({"tag": "llama3.2:1b", "digest": "primeiro"})
        with self.assertRaises(FalhaChamada) as erro:
            self.banco.fixar_modelo({"tag": "llama3.2:1b", "digest": "segundo"})
        self.assertEqual(erro.exception.codigo, "modelo_alterado")

    def test_mudanca_de_configuracao_bloqueia_retomada(self):
        config = copy.deepcopy(self.config)
        config["geracao"]["options"]["temperature"] = 0.1
        with self.assertRaisesRegex(ValueError, "mudaram"):
            Banco(self.pasta, config, self.fontes, "simulado")

    def test_entrada_julgadoras_cega_e_esquemas_equivalentes(self):
        item = self.primeiro_plano()
        texto = "O professor explica a aula e os estudantes praticam."
        primeiro = requisicao_julgamento(self.banco, item, texto, "J1")
        segundo = requisicao_julgamento(self.banco, item, texto, "J2")
        usuario = json.loads(primeiro["input"][1]["content"])
        self.assertEqual(set(usuario), {"rubrica_versao", "id_plano", "id_topico", "id_julgadora", "ficha", "texto_plano"})
        self.assertEqual(usuario["texto_plano"], texto)
        self.assertEqual(primeiro["text"]["format"]["schema"], segundo["generationConfig"]["responseJsonSchema"])
        self.assertEqual(primeiro["input"][0]["content"], segundo["systemInstruction"]["parts"][0]["text"])
        self.assertNotIn(item["modelo"], serializar_sem_unicode(primeiro))
        self.assertNotIn(item["slot_id"], serializar_sem_unicode(primeiro))

    def test_julgamentos_invalidos_ficam_pendentes_com_historico(self):
        item = self.primeiro_plano()
        transporte = SimuladoTransporte(self.config, {self.chave(item, "julgamento", "J1"): ["json_invalido", "schema_invalido", "evidencia_invalida", "id_invalido", "truncado", "ok"]})
        for esperado in ("json_invalido", "schema_invalido", "evidencia_invalida", "identidade_invalida", "julgamento_incompleto", "valido"):
            resultado = executar(self.banco, "julgamento", transporte, julgadora="J1")
            self.assertEqual(resultado["estados_neste_comando"], {esperado: 1})
        resultado = executar(self.banco, "julgamento", transporte, julgadora="J1")
        self.assertEqual(resultado["executadas_neste_comando"], 0)
        self.assertEqual(resultado["julgamentos_validos"], {"J1": 1, "J2": 0})
        self.assertEqual(self.banco.conexao.execute("SELECT COUNT(*) FROM tentativas WHERE fase='julgamento'").fetchone()[0], 6)

    def test_julgamento_rejeita_json_duplicado_ou_marcado(self):
        item = self.primeiro_plano()
        for texto in ('{"id_plano": "a", "id_plano": "b"}', '```json\n{}\n```', '{"valor": NaN}'):
            with self.subTest(texto=texto):
                with self.assertRaises(FalhaChamada) as erro:
                    validar_julgamento(Resposta(texto, texto, "modelo", {}), self.banco, item, "plano", "J1")
                self.assertEqual(erro.exception.codigo, "json_invalido")

    def test_esquema_transporte_sem_condicionais_local_permanece_estrito(self):
        schema = self.fontes["rubrica"]["saida_julgadoras"]["json_schema"]
        remoto = wire_schema(schema)
        Draft202012Validator.check_schema(remoto)
        self.assertNotIn("allOf", json.dumps(remoto))
        self.assertNotIn("$ref", json.dumps(remoto))
        self.assertIn("allOf", json.dumps(schema))

    def test_julgamento_local_exige_evidencia_para_atendimento(self):
        item = self.primeiro_plano()
        contexto = {"chave_cenario": "teste", "numero_tentativa": 1, "rubrica_versao": self.fontes["rubrica"]["versao"], "id_plano": item["id_plano"], "id_topico": item["topico"], "criterios": [criterio["id"] for criterio in self.fontes["rubrica"]["criterios"]]}
        resposta = self.transporte.julgar("J1", {}, contexto)
        objeto = json.loads(resposta.texto)
        objeto["criterios"]["R01"]["rotulo"] = "atendido"
        resposta.texto = json.dumps(objeto)
        with self.assertRaises(FalhaChamada) as erro:
            validar_julgamento(resposta, self.banco, item, "plano", "J1")
        self.assertEqual(erro.exception.codigo, "schema_invalido")

    def test_fluxo_completo_720_720_120_e_retomada_sem_duplicatas(self):
        gerar = executar(self.banco, "geracao", self.transporte)
        self.assertEqual(gerar["planos_entregues"], 720)
        self.assertEqual(executar(self.banco, "geracao", self.transporte)["executadas_neste_comando"], 0)
        self.assertEqual(executar(self.banco, "objetiva")["verificacoes_objetivas"], 720)
        self.assertEqual(executar(self.banco, "objetiva")["executadas_neste_comando"], 0)
        self.assertEqual(executar(self.banco, "julgamento", self.transporte, julgadora="J1")["julgamentos_validos"]["J1"], 720)
        self.assertEqual(executar(self.banco, "julgamento", self.transporte, julgadora="J2")["julgamentos_validos"]["J2"], 120)
        self.assertEqual(executar(self.banco, "julgamento", self.transporte, julgadora="J2")["executadas_neste_comando"], 0)
        self.assertEqual(self.banco.conexao.execute("SELECT COUNT(*) FROM tentativas").fetchone()[0], 1560)
        self.assertTrue((self.pasta / "julgamentos/J1/resultados.jsonl").exists())
        self.assertTrue((self.pasta / "julgamentos/J2/resultados.jsonl").exists())

    def test_cli_bloqueia_chamadas_reais_sem_autorizacao(self):
        resultado = subprocess.run([sys.executable, str(ROOT / "scripts/experimento_c1_c2.py"), "gerar", "--modo", "real"], capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 2)
        self.assertIn("Chamadas reais bloqueadas", resultado.stderr)


def serializar_sem_unicode(valor):
    return json.dumps(valor, ensure_ascii=False)


class ObjetivaTests(unittest.TestCase):
    def test_total_e_soma_separados(self):
        resultado = verificar_duracao("Duração total: 50 minutos\nCronograma\n1. Exposição: 20 minutos\n2. Exercícios: 30 minutos")
        self.assertEqual(resultado["totais_declarados_minutos"], [50])
        self.assertEqual(resultado["soma_minutos"], 50)
        self.assertEqual(resultado["estado"], "consistente")

    def test_contradicao_numerica_nao_altera_rotulo_llm(self):
        resultado = verificar_duracao("Duração total: 50 minutos\nCronograma\n1. Exposição: 30 minutos\n2. Exercícios: 30 minutos")
        self.assertEqual(resultado["estado_total_declarado"], "consistente")
        self.assertEqual(resultado["soma_minutos"], 60)
        self.assertEqual(resultado["estado"], "divergente")

    def test_apenas_total_nao_inventa_soma(self):
        resultado = verificar_duracao("A aula de LEFT JOIN terá duração total de 50 minutos.")
        self.assertEqual(resultado["totais_declarados_minutos"], [50])
        self.assertIsNone(resultado["soma_minutos"])
        self.assertEqual(resultado["estado_soma"], "nao_verificavel")

    def test_ausencia_intervalo_hierarquia_etapa_sem_tempo_e_opcoes(self):
        casos = (
            "A aula terá exercícios sem indicação de duração.",
            "Cronograma\n1. Exposição: 10 a 15 minutos\n2. Exercícios: 35 minutos",
            "Cronograma\n1. Exposição: 20 minutos\n  - Discussão: 10 minutos\n2. Exercícios: 30 minutos",
            "Cronograma\n1. Exposição: 20 minutos\n2. Exercícios sem tempo",
            "Cronograma\n1. Exposição: 20 minutos\n2. Atividade opcional: 30 minutos",
            "Cronograma\n1. Exposição: 20 minutos\nCronograma alternativo\n1. Exercícios: 50 minutos",
        )
        for texto in casos:
            with self.subTest(texto=texto):
                resultado = verificar_duracao(texto)
                self.assertIsNone(resultado["soma_minutos"])
                self.assertEqual(resultado["estado_soma"], "nao_verificavel")

    def test_tabela_com_unidade_no_cabecalho(self):
        texto = "## Cronograma\n| Etapa | Tempo (min) |\n|---|---|\n| Exposição | 20 |\n| Prática | 30 |\n## Avaliação\nEntregar a consulta."
        self.assertEqual(verificar_duracao(texto)["soma_minutos"], 50)

    def test_duracao_de_etapa_nao_vira_total_da_aula(self):
        texto = "Cronograma\n1. Exposição (duração: 20 minutos)\n2. Exercícios (duração: 30 minutos)"
        resultado = verificar_duracao(texto)
        self.assertEqual(resultado["totais_declarados_minutos"], [])
        self.assertEqual(resultado["soma_minutos"], 50)

    def test_avaliacao_temporizada_faz_parte_do_cronograma(self):
        texto = "Cronograma\n1. Exposição: 10 minutos\n2. Exercícios: 30 minutos\n3. Avaliação: 10 minutos"
        self.assertEqual(verificar_duracao(texto)["soma_minutos"], 50)

    def test_hierarquia_por_marcador_nao_duplica_tempos(self):
        texto = "## Cronograma\n### Exposição: 20 minutos\n- Exemplo: 10 minutos\n### Prática: 30 minutos"
        self.assertIsNone(verificar_duracao(texto)["soma_minutos"])


class ProvedoresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = carregar_config(ROOT / "experiments/c1_c2_pipeline.yaml")

    def http_resposta(self, dados):
        resposta = Mock(ok=True, text=json.dumps(dados))
        resposta.json.return_value = dados
        return resposta

    def test_openai_extrai_output_text_e_registra_snapshot(self):
        dados = {"model": "gpt-5.4-mini-2026-03-17", "status": "completed", "output": [{"content": [{"type": "output_text", "text": "{}"}]}], "usage": {"input_tokens": 10}}
        with patch.dict("os.environ", {"OPENAI_API_KEY": "chave-falsa-somente-teste"}), patch("requests.request", return_value=self.http_resposta(dados)) as requisicao:
            resposta = HttpTransporte(self.config).julgar("J1", {"input": []}, {})
        self.assertEqual(resposta.texto, "{}")
        self.assertTrue(resposta.concluida)
        self.assertEqual(requisicao.call_args.kwargs["json"], {"input": []})

    def test_google_exclui_thought_e_detecta_truncamento(self):
        dados = {"modelVersion": "gemini-3.8-flash", "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"thought": True, "text": "pensamento"}, {"text": "{}"}]}}]}
        with patch.dict("os.environ", {"GEMINI_API_KEY": "chave-falsa-somente-teste"}), patch("requests.request", return_value=self.http_resposta(dados)) as requisicao:
            resposta = HttpTransporte(self.config).julgar("J2", {"contents": []}, {})
        self.assertEqual(resposta.texto, "{}")
        self.assertFalse(resposta.concluida)
        self.assertNotIn("key=", requisicao.call_args.args[1])

    def test_credenciais_redigidas_do_historico(self):
        config = self.config
        with tempfile.TemporaryDirectory() as diretorio, patch.dict("os.environ", {"OPENAI_API_KEY": "segredo-exclusivo-do-teste"}):
            banco = Banco(Path(diretorio), config, insumos(config), "simulado")
            try:
                item = banco.fila()[0]
                tentativa, _ = banco.iniciar(item, "geracao", "", {}, {})
                banco.finalizar(tentativa, item, "geracao", "", None, FalhaChamada("erro", "segredo-exclusivo-do-teste", "segredo-exclusivo-do-teste"), 0)
                linha = banco.conexao.execute("SELECT resposta_bruta,erro FROM tentativas").fetchone()
                self.assertNotIn("segredo-exclusivo-do-teste", str(tuple(linha)))
            finally:
                banco.close()


if __name__ == "__main__":
    unittest.main()
