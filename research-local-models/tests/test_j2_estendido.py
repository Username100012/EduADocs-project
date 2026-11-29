"""Adendo v4: J2 estendido num banco separado, sem tocar o banco oficial (transporte simulado)."""

import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "coleta"))

from c1c2_v2.pipeline import Banco, carregar_config, executar, insumos  # noqa: E402
from c1c2_v2.provedores import SimuladoTransporte  # noqa: E402
import j2_estendido as ext  # noqa: E402


class J2EstendidoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = carregar_config(ROOT / "config/pipeline_v2.yaml")
        cls.fontes = insumos(cls.config)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.rede = patch("requests.request", side_effect=AssertionError("Rede proibida nos testes."))
        self.rede.start()
        oficial = Banco(base / "oficial", self.config, self.fontes, "simulado")
        transporte = SimuladoTransporte(self.config)
        executar(oficial, "geracao", transporte)
        executar(oficial, "julgamento", transporte, julgadora="J2")
        oficial.close()
        self.oficial = base / "oficial/experimento.sqlite"
        self.pasta = base / "estendido"
        self.hash_oficial = hashlib.sha256(self.oficial.read_bytes()).hexdigest()

    def tearDown(self):
        self.rede.stop()
        self.tmp.cleanup()

    def test_preparar_copia_so_fora_da_amostra_e_preserva_identidade(self):
        estado = ext.preparar(self.pasta, self.oficial, self.config)
        self.assertEqual(estado["planos_alvo"], 600)
        con = sqlite3.connect(self.pasta / "experimento.sqlite")
        fila = [json.loads(d) for (d,) in con.execute("SELECT dados FROM fila")]
        self.assertFalse(any(i["amostra_j2"] for i in fila))
        oficial = {json.loads(d)["slot_id"]: json.loads(d)["id_plano"] for (d,) in sqlite3.connect(self.oficial).execute("SELECT dados FROM fila")}
        self.assertTrue(all(oficial[i["slot_id"]] == i["id_plano"] for i in fila))
        self.assertEqual(ext.preparar(self.pasta, self.oficial, self.config)["planos_alvo"], 600, "idempotente")

    def test_julgar_todos_sem_tocar_o_oficial_e_retomar_sem_duplicar(self):
        ext.preparar(self.pasta, self.oficial, self.config)
        banco = ext.abrir_banco(self.pasta, self.config)
        try:
            primeiro = ext.julgar(banco, SimuladoTransporte(self.config), limite=10)
            self.assertEqual(primeiro["julgamentos"], 10)
            final = ext.julgar(banco, SimuladoTransporte(self.config))
            self.assertEqual(final["julgamentos"], 600)
            self.assertEqual(ext.julgar(banco, SimuladoTransporte(self.config))["executadas_neste_comando"], 0)
            julgadoras = {j for (j,) in banco.conexao.execute("SELECT DISTINCT julgadora FROM julgamentos")}
            self.assertEqual(julgadoras, {"J2"})
        finally:
            banco.close()
        self.assertEqual(hashlib.sha256(self.oficial.read_bytes()).hexdigest(), self.hash_oficial, "banco oficial intocado")
        self.assertTrue((self.pasta / "J2/tentativas.jsonl.gz").exists())
        self.assertEqual(len((self.pasta / "J2/resultados.jsonl").read_text(encoding="utf-8").splitlines()), 600)


class AnaliseEstendidaTests(J2EstendidoTests):
    def test_carregar_junta_j2_estendido_e_amostra_b_continua_restrita(self):
        sys.path.insert(0, str(ROOT / "analysis"))
        if (ROOT / "analysis/.pydeps").exists():
            sys.path.append(str(ROOT / "analysis/.pydeps"))
        from dados import carregar
        import run_all
        ext.preparar(self.pasta, self.oficial, self.config)
        banco = ext.abrir_banco(self.pasta, self.config)
        try:
            ext.julgar(banco, SimuladoTransporte(self.config))
        finally:
            banco.close()
        so_oficial = carregar(self.oficial)
        estendido = carregar(self.oficial, self.pasta / "experimento.sqlite")
        j2 = lambda d: d["julgamentos"].query("julgadora == 'J2'")["slot_id"].nunique()
        self.assertEqual((j2(so_oficial), j2(estendido)), (120, 720))
        for dados in (so_oficial, estendido):
            b = {i: k for i, _, k in run_all.especificacoes(dados)}["sens_B_J1_amostra"]["slots"]
            self.assertEqual(len(b), 120)

    def test_j2_estendido_de_outra_coleta_e_recusado(self):
        sys.path.insert(0, str(ROOT / "analysis"))
        from dados import julgamentos_j2_estendido
        ext.preparar(self.pasta, self.oficial, self.config)
        with self.assertRaises(ValueError):
            julgamentos_j2_estendido(self.pasta / "experimento.sqlite", "outra assinatura")


if __name__ == "__main__":
    unittest.main()
