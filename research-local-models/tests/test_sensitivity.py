"""Controle de sensibilidade: defeitos determinísticos e fluxo em duas fases (sem rede)."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "sensitivity")]

import controle  # noqa: E402
from c1c2_v2.objetiva import verificar_duracao  # noqa: E402
from c1c2_v2.pipeline import Banco, carregar_config, executar, insumos  # noqa: E402
from c1c2_v2.provedores import Resposta, SimuladoTransporte  # noqa: E402
import defeitos  # noqa: E402

FICHA = {"objetivo_aprendizagem": "Ao final da aula, o estudante deverá escrever uma consulta LEFT JOIN."}
PLANO = """# Plano
**Duração:** 50 minutos
## Objetivo
Escrever uma consulta LEFT JOIN.
## Materiais Necessários
- Computador com SQLite
- Quadro
## Metodologia
Exposição dialogada e exercícios em duplas.
## Etapas
### 1. Exposição dialogada (20 min)
O professor explica LEFT JOIN. Usa o quadro.
### 2. Exercícios em duplas (20 min)
As duplas escrevem consultas.
### 3. Avaliação (10 min)
Cada estudante entrega a consulta SQL.
"""


class DefeitosTests(unittest.TestCase):
    def test_deterministicos_e_um_defeito_por_vez(self):
        for nome, (funcao, *_) in defeitos.DEFEITOS.items():
            with self.subTest(nome):
                variante = funcao(PLANO, FICHA)
                self.assertNotEqual(variante, PLANO)
                self.assertEqual(variante, funcao(PLANO, FICHA))
        for nome in ("avaliacao", "materiais", "objetivo", "metodologia"):
            self.assertEqual(verificar_duracao(defeitos.DEFEITOS[nome][0](PLANO, FICHA))["soma_minutos"], 50, nome)

    def test_tempos(self):
        self.assertEqual(verificar_duracao(PLANO)["estado"], "consistente")
        etapas = defeitos.d_etapas(PLANO, FICHA)
        self.assertIn("**Duração:** 50 minutos", etapas)
        self.assertEqual(verificar_duracao(etapas)["soma_minutos"], 65)
        self.assertIn("**Duração:** 70 minutos", defeitos.d_duracao(PLANO, FICHA))
        self.assertIsNone(defeitos.d_etapas("| 0–20 min | a |\n| 20–50 min | b |", FICHA))
        self.assertIsNone(defeitos.d_duracao("| 40–50 min | b |\n150 minutos", FICHA))

    def test_remocoes_e_insercoes(self):
        self.assertNotRegex(defeitos.d_materiais(PLANO, FICHA), r"(?i)computador|sqlite|quadro")
        self.assertIn("LEFT JOIN", defeitos.d_materiais(PLANO, FICHA))
        self.assertNotRegex(defeitos.d_avaliacao(PLANO, FICHA), r"(?i)entrega a consulta")
        self.assertNotRegex(defeitos.d_metodologia(PLANO, FICHA), r"(?i)duplas|dialogada")
        self.assertIn("não se espera que o estudante consiga escrever uma consulta LEFT JOIN", defeitos.d_objetivo(PLANO, FICHA))
        codigo = "```python\n# avaliação do quadro\n```\nO quadro fica livre."
        self.assertIn("# avaliação do quadro", defeitos.d_materiais(codigo, FICHA))


class JulgadoraFalsa(SimuladoTransporte):
    """Rotula tudo como atendido, exceto R07 quando a nota é só por presença."""
    def julgar(self, julgadora, payload, contexto):
        usuario = json.loads(payload["input"][1]["content"] if julgadora == "J1" else payload["contents"][0]["parts"][0]["text"])
        texto = usuario["texto_plano"]
        trecho = next(l for l in texto.splitlines() if l.strip())
        criterios = {k: {"rotulo": "nao_atendido" if k == "R07" and "presença na aula" in texto else "atendido",
                         "justificativa": "Teste.", "evidencias": [trecho]} for k in contexto["criterios"]}
        objeto = {"rubrica_versao": contexto["rubrica_versao"], "id_plano": contexto["id_plano"], "id_topico": contexto["id_topico"],
                  "id_julgadora": julgadora, "criterios": criterios}
        return Resposta(json.dumps(objeto, ensure_ascii=False), "{}", self.config["julgadoras"][julgadora]["modelo"], {})


class FluxoTests(unittest.TestCase):
    def test_duas_fases_completas(self):
        config = carregar_config(ROOT / "config/pipeline_v2.yaml")
        with tempfile.TemporaryDirectory() as tmp, patch("requests.request", side_effect=AssertionError("Rede proibida.")):
            base = Path(tmp)
            piloto = Banco(base / "piloto_x/real", config, insumos(config), "simulado")
            executar(piloto, "geracao", SimuladoTransporte(config), limite=3)
            for n, (slot,) in enumerate(piloto.conexao.execute("SELECT slot_id FROM planos").fetchall()):
                texto = PLANO + f"\nVersão {min(n, 1)}.\n"  # dois textos distintos e um repetido
                piloto.conexao.execute("UPDATE planos SET texto=?, sha256=? WHERE slot_id=?", (texto, controle.identificador(texto), slot))
            piloto.conexao.commit()
            caminho = base / "piloto_x/real/experimento.sqlite"
            piloto.close()
            pasta = base / "controle"
            self.assertEqual(controle.preparar(pasta, [caminho], caminho), {"base": 2, "texto_repetido": 1})
            banco = controle.abrir(pasta, config)
            try:
                fichas = {t["id"]: t["requisitos"] for t in banco.fontes["catalogo"]["topicos"]}
                with self.assertRaises(SystemExit):
                    controle.variantes(banco.conexao, fichas)
                transporte = JulgadoraFalsa(config)
                for j in controle.JULGADORAS:
                    self.assertEqual(controle.julgar(banco, transporte, "base", j)["estados"], {"valido": 2})
                geradas = controle.variantes(banco.conexao, fichas)
                self.assertEqual(geradas["intacto"], {"gerada": 2})
                self.assertTrue(all(geradas[n] == {"gerada": 2} for n in defeitos.DEFEITOS), geradas)
                fase2 = controle.itens(banco.conexao, "fase2")
                self.assertEqual(len({i["id_plano"] for i in fase2}), 14)
                with self.assertRaises(SystemExit):
                    controle.relatorio(banco.conexao)
                for j in controle.JULGADORAS:
                    controle.julgar(banco, transporte, "fase2", j)
                linhas = {l["defeito"]: l for l in controle.relatorio(banco.conexao)}
            finally:
                banco.close()
        self.assertEqual(linhas["avaliacao"]["J1"]["detectado_pareado"], 2)
        self.assertEqual(linhas["avaliacao"]["J1"]["falso_alarme"], 0)
        self.assertEqual(linhas["materiais"]["J2"]["detectado_pareado"], 0)
        self.assertEqual(linhas["etapas65"]["T01"]["transicoes"], {"consistente->divergente": 2})


if __name__ == "__main__":
    unittest.main()
