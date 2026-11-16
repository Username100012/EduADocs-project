"""Testes locais da equivalência literal e da exportação dos novos prompts."""

import copy
import importlib.util
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "preparar_prompts_c1_c2", ROOT / "scripts" / "preparar_prompts_c1_c2.py"
)
preparacao = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preparacao)


class PreparacaoPromptsTests(unittest.TestCase):
    def setUp(self):
        self.catalogo = preparacao.carregar_catalogo(ROOT / "insumos" / "topicos.yaml")
        self.topico = self.catalogo["topicos"][5]

    def test_doze_pares_equivalentes_com_sete_requisitos(self):
        for topico in self.catalogo["topicos"]:
            with self.subTest(topico=topico["id"]):
                c1, c2 = preparacao.montar_prompts(topico)
                self.assertTrue(preparacao.validar_par(topico, c1, c2)["valido"])
                self.assertEqual(len(c2.splitlines()), 8)
                self.assertEqual(c1.count("\n"), 0)
                self.assertEqual(
                    preparacao.normalizar_quebras(preparacao.remover_rotulos(c2)), c1
                )
                self.assertTrue(c1.endswith(topico["requisitos"]["avaliacao"]))

    def test_left_join_preserva_objetivo_e_avaliacao(self):
        c1, c2 = preparacao.montar_prompts(self.topico)
        self.assertEqual(self.topico["nome"], "LEFT JOIN")
        self.assertIn("preservando clientes sem pedidos", c1)
        self.assertIn("identificando os valores NULL", c2)
        for campo, frase in self.topico["requisitos"].items():
            self.assertIn(frase, c1)
            self.assertIn(frase, c2)

    def test_mutacao_em_c2_e_detectada(self):
        c1, c2 = preparacao.montar_prompts(self.topico)
        c2 = c2.replace("LEFT JOIN", "INNER JOIN")
        self.assertFalse(preparacao.validar_par(self.topico, c1, c2)["valido"])

    def test_mesma_mutacao_nos_dois_prompts_nao_oculta_divergencia_da_ficha(self):
        c1, c2 = preparacao.montar_prompts(self.topico)
        c1 = c1.replace("LEFT JOIN", "INNER JOIN")
        c2 = c2.replace("LEFT JOIN", "INNER JOIN")
        resultado = preparacao.validar_par(self.topico, c1, c2)
        self.assertTrue(resultado["verificacoes"]["equivalencia_literal_sem_rotulos"])
        self.assertFalse(resultado["valido"])

    def test_instrucao_adicional_e_rejeitada(self):
        c1, c2 = preparacao.montar_prompts(self.topico)
        resultado = preparacao.validar_par(self.topico, c1, c2 + " Respeite todos os requisitos.")
        self.assertFalse(resultado["valido"])
        self.assertFalse(resultado["verificacoes"]["terminam_na_avaliacao"])

    def test_ordem_e_rotulos_sao_obrigatorios(self):
        c1, c2 = preparacao.montar_prompts(self.topico)
        linhas = c2.splitlines()
        linhas[1], linhas[2] = linhas[2], linhas[1]
        with self.assertRaises(ValueError):
            preparacao.remover_rotulos("\n".join(linhas))
        self.assertFalse(preparacao.validar_par(self.topico, c1, "\n".join(linhas))["valido"])

    def test_normalizacao_nao_oculta_espacos_internos(self):
        self.assertEqual(preparacao.normalizar_quebras("texto  literal\r\nseguinte"), "texto  literal seguinte")
        c1, c2 = preparacao.montar_prompts(self.topico)
        self.assertEqual(
            preparacao.normalizar_quebras(preparacao.remover_rotulos(c2.replace("\n", "\r\n"))),
            c1,
        )

    def test_metadados_nao_sao_inseridos_nos_prompts(self):
        alterado = copy.deepcopy(self.topico)
        alterado["id"] = "outro-id"
        alterado["disciplina"] = "outra-disciplina"
        alterado["referencias_curriculares"] = []
        self.assertEqual(preparacao.montar_prompts(alterado), preparacao.montar_prompts(self.topico))

    def test_rejeita_catalogo_incompleto_ids_duplicados_e_duracao_invalida(self):
        for mutacao in ("quantidade", "id", "duracao", "referencias", "ordem"):
            with self.subTest(mutacao=mutacao):
                catalogo = copy.deepcopy(self.catalogo)
                if mutacao == "quantidade":
                    catalogo["topicos"].pop()
                elif mutacao == "id":
                    catalogo["topicos"][1]["id"] = catalogo["topicos"][0]["id"]
                elif mutacao == "duracao":
                    catalogo["topicos"][0]["requisitos"]["duracao"] = "A duração da aula é de 60 minutos."
                elif mutacao == "referencias":
                    catalogo["topicos"][0]["referencias_curriculares"] = []
                else:
                    requisitos = catalogo["topicos"][0]["requisitos"]
                    requisitos["topico"] = requisitos.pop("topico")
                with self.assertRaises(ValueError):
                    preparacao.validar_catalogo(catalogo)

    def test_rejeita_chaves_yaml_duplicadas(self):
        with tempfile.TemporaryDirectory() as diretorio:
            caminho = Path(diretorio) / "duplicado.yaml"
            caminho.write_text("versao: primeira\nversao: segunda\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicada"):
                preparacao.carregar_catalogo(caminho)

    def test_exportacao_deterministica_e_verificacao_sem_regravar(self):
        with tempfile.TemporaryDirectory() as diretorio:
            saida = Path(diretorio)
            relatorio = preparacao.preparar(ROOT / "insumos" / "topicos.yaml", saida)
            arquivos = list((saida / "prompts").glob("*.txt"))
            self.assertEqual(len(arquivos), 24)
            self.assertEqual(relatorio["pares_validos"], 12)
            self.assertEqual(relatorio["chamadas_llm"], 0)
            original = {caminho: caminho.read_bytes() for caminho in arquivos}
            self.assertEqual(preparacao.preparar(ROOT / "insumos" / "topicos.yaml", saida, verificar=True), relatorio)
            self.assertEqual(preparacao.preparar(ROOT / "insumos" / "topicos.yaml", saida), relatorio)
            self.assertEqual(original, {caminho: caminho.read_bytes() for caminho in arquivos})
            alterado = saida / "prompts" / "bd-02_C2.txt"
            alterado.write_bytes(alterado.read_bytes() + b" Instrucao adicional.")
            with self.assertRaisesRegex(ValueError, "divergentes"):
                preparacao.preparar(ROOT / "insumos" / "topicos.yaml", saida, verificar=True)
            self.assertTrue(alterado.read_bytes().endswith(b" Instrucao adicional."))


if __name__ == "__main__":
    unittest.main()
