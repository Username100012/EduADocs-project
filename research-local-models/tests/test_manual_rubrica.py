"""Conferência documental e estrutural, sem geração ou julgamento de planos."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import unittest

from jsonschema import Draft202012Validator
import yaml


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "preparacao_rubrica", ROOT / "scripts" / "preparar_prompts_c1_c2.py"
)
preparacao = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preparacao)


class ManualRubricaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rubrica = yaml.load(
            (ROOT / "insumos" / "rubrica.yaml").read_text(encoding="utf-8"),
            Loader=preparacao.CatalogoLoader,
        )
        cls.manual = (ROOT / "insumos" / "manual_avaliacao.md").read_text(encoding="utf-8")
        cls.catalogo = preparacao.carregar_catalogo(ROOT / "insumos" / "topicos.yaml")
        cls.schema = cls.rubrica["saida_julgadoras"]["json_schema"]

    def test_insumos_revalidados_e_historico_preservado(self):
        insumos = self.rubrica["insumos"]
        self.assertEqual(
            hashlib.sha256((ROOT / insumos["catalogo"]).read_bytes()).hexdigest(),
            insumos["catalogo_sha256"],
        )
        atual = preparacao.preparar(
            ROOT / insumos["catalogo"], (ROOT / insumos["prompts"]).parent, verificar=True
        )
        salvo = json.loads((ROOT / insumos["relatorio_validacao"]).read_text(encoding="utf-8"))
        self.assertEqual(atual, salvo)
        self.assertEqual(len(self.catalogo["topicos"]), insumos["topicos_conferidos"])
        self.assertEqual(atual["total_prompts"], insumos["prompts_conferidos"])
        self.assertEqual(atual["pares_validos"], insumos["pares_validos"])
        self.assertEqual(atual["pares_invalidos"], insumos["pares_invalidos"])

    def test_sete_requisitos_e_duas_relacoes_distintas(self):
        criterios = self.rubrica["criterios"]
        self.assertEqual([item["id"] for item in criterios], [f"R{numero:02}" for numero in range(1, 8)] + ["C01", "C02"])
        self.assertEqual(
            [item["parametro_ficha"] for item in criterios[:7]],
            list(self.catalogo["topicos"][0]["requisitos"]),
        )
        self.assertTrue(all(item["dimensao"] == "atendimento_requisitos" for item in criterios[:7]))
        self.assertTrue(all(item["dimensao"] == "coerencia_pedagogica" for item in criterios[7:]))

    def test_definicoes_perguntas_e_exemplos_identicos_no_manual(self):
        secoes = {
            identificador: corpo
            for identificador, corpo in re.findall(
                r"^### ([RC]\d{2}) — ([\s\S]*?)(?=^### |^## |\Z)",
                self.manual,
                re.MULTILINE,
            )
        }
        self.assertEqual(len(secoes), 9)
        for criterio in self.rubrica["criterios"]:
            with self.subTest(criterio=criterio["id"]):
                secao = secoes[criterio["id"]]
                self.assertTrue(secao.startswith(criterio["nome"] + "\n"))
                self.assertIn(criterio["pergunta"], secao)
                for grupo in ("definicoes", "exemplos_left_join"):
                    self.assertEqual(set(criterio[grupo]), set(self.rubrica["rotulos"]))
                    for rotulo, texto in criterio[grupo].items():
                        self.assertIn(f"**{rotulo}:** {texto}", secao)

    def test_regras_gerais_saida_e_rotulos_consistentes(self):
        for regra in self.rubrica["regras_gerais"] + self.rubrica["saida_julgadoras"]["regras"]:
            self.assertIn(regra, self.manual)
        for texto in self.rubrica["rotulos"].values():
            self.assertIn(texto, self.manual)
        topico = next(item for item in self.catalogo["topicos"] if item["id"] == "bd-02")
        for frase in topico["requisitos"].values():
            self.assertIn(frase, self.manual)

    def test_duracao_aritmetica_fora_dos_julgamentos(self):
        duracao = self.rubrica["duracao_aritmetica"]
        self.assertEqual(duracao["id"], "T01")
        self.assertEqual(duracao["estado"], "especificado_nao_executado")
        for campo in ("regra", "nao_somar", "regra_de_separacao"):
            self.assertIn(duracao[campo], self.manual)
        for texto in duracao["estados"].values():
            self.assertIn(texto, self.manual)
        self.assertNotIn("T01", self.schema["properties"]["criterios"]["properties"])

    def resposta_artificial(self):
        return {
            "rubrica_versao": self.rubrica["versao"],
            "id_plano": "contrato-artificial-nao-e-plano",
            "id_topico": "bd-02",
            "id_julgadora": "J1",
            "criterios": {
                criterio["id"]: {
                    "rotulo": "nao_atendido",
                    "justificativa": "Valor artificial para teste de estrutura, sem julgamento.",
                    "evidencias": [],
                }
                for criterio in self.rubrica["criterios"]
            },
        }

    def test_schema_valido_para_ambas_as_julgadoras(self):
        Draft202012Validator.check_schema(self.schema)
        validator = Draft202012Validator(self.schema)
        for julgadora in ("J1", "J2"):
            resposta = self.resposta_artificial()
            resposta["id_julgadora"] = julgadora
            self.assertFalse(list(validator.iter_errors(resposta)))
        self.assertEqual(
            self.schema["properties"]["id_topico"]["enum"],
            [item["id"] for item in self.catalogo["topicos"]],
        )

    def test_schema_rejeita_criterio_ausente_extra_rotulo_invalido_e_evidencia_faltante(self):
        validator = Draft202012Validator(self.schema)
        for mutacao in ("ausente", "extra", "rotulo", "atendido_sem_evidencia", "parcial_sem_evidencia", "justificativa_vazia"):
            with self.subTest(mutacao=mutacao):
                resposta = copy.deepcopy(self.resposta_artificial())
                if mutacao == "ausente":
                    del resposta["criterios"]["C02"]
                elif mutacao == "extra":
                    resposta["criterios"]["T01"] = {}
                elif mutacao == "rotulo":
                    resposta["criterios"]["R01"]["rotulo"] = "talvez"
                elif mutacao == "atendido_sem_evidencia":
                    resposta["criterios"]["R01"]["rotulo"] = "atendido"
                elif mutacao == "parcial_sem_evidencia":
                    resposta["criterios"]["R01"]["rotulo"] = "parcialmente_atendido"
                else:
                    resposta["criterios"]["R01"]["justificativa"] = "   "
                self.assertTrue(list(validator.iter_errors(resposta)))

    def test_referencias_presentes_e_criterios_rastreados(self):
        fontes = self.rubrica["fundamentacao"]
        for criterio in self.rubrica["criterios"]:
            self.assertTrue(set(criterio["referencias"]).issubset(fontes))
        for identificador in ("sbc2017", "biggs1996", "waterloo_planejamento", "ucsb_planejamento"):
            self.assertIn(fontes[identificador]["url"], self.manual)


if __name__ == "__main__":
    unittest.main()
