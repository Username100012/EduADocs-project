"""Adendo v3: corretude executável (sandbox) e estabilidade entre repetições."""

import math
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
if (ROOT / "analysis/.pydeps").exists():
    sys.path.append(str(ROOT / "analysis/.pydeps"))

import corretude_executavel as ce  # noqa: E402
from dados import carregar  # noqa: E402
from estabilidade import estabilidade, fleiss_kappa  # noqa: E402
import estatistica as est  # noqa: E402
from sintetico import construir_banco  # noqa: E402

LINUX = sys.platform == "linux"


@unittest.skipUnless(LINUX, "sandbox requer Linux")
class SandboxTests(unittest.TestCase):
    def test_bloqueios_e_nenhum_efeito_externo(self):
        with tempfile.TemporaryDirectory() as pasta:
            alvo = os.path.join(pasta, "NAO_DEVE_EXISTIR.txt")
            casos = {
                f"open({alvo!r}, 'w').write('x')": "bloqueado",
                f"import os\nos.system('touch {alvo}')": "bloqueado",
                "import subprocess\nsubprocess.run(['true'])": "bloqueado",
                "import socket\nsocket.create_connection(('example.com', 80))": "bloqueado",
                f"import pathlib\npathlib.Path({alvo!r}).write_text('x')": "bloqueado",
                f"import sqlite3\nsqlite3.connect({alvo!r})": "bloqueado",
                f"import shutil\nshutil.rmtree({pasta!r})": "bloqueado",
                "while True:\n    pass": "tempo_esgotado",
                "n = int(input())": "requer_entrada",
                "import modulo_inexistente_xyz": "dependencia_ausente",
                "1/0": "erro_execucao",
                "def f(:\n  pass": "erro_sintaxe",
                "def nome(parametro1, parametro2, ...):\n    return valor": "esquema_sintatico",
                "if <condição>:\n    pass": "esquema_sintatico",
            }
            resultados = ce.executar_python(list(casos), timeout_bloco=2)
            self.assertEqual([r["status"] for r in resultados], list(casos.values()))
            self.assertFalse(os.path.exists(alvo))
            self.assertTrue(os.path.isdir(pasta))

    def test_namespace_compartilhado_e_unittest(self):
        blocos = ["def dobro(x):\n    return 2 * x",
                  "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(dobro(2), 4)\n"
                  "if __name__ == '__main__':\n    unittest.main()",
                  "import unittest\nclass U(unittest.TestCase):\n    def test_b(self):\n        self.assertEqual(dobro(2), 5)\nunittest.main(argv=['x'])"]
        self.assertEqual([r["status"] for r in ce.executar_python(blocos, 2)], ["ok", "ok", "saida_nao_zero"])


class ExtracaoESQLTests(unittest.TestCase):
    def test_extracao_rotulos_recuo_e_erro_declarado(self):
        texto = ("1. Exemplo:\n   ```python\n   def f():\n       return 1\n   ```\n"
                 "Código com erro comum:\n```py\nprint(x\n```\n```\nsem rotulo\n```\n```sql\nSELECT 1;\n```\n```java\nx\n```")
        blocos = ce.extrair_blocos(texto)
        self.assertEqual([b["linguagem"] for b in blocos], ["python", "python", "sem_rotulo", "sql", "outra:java"])
        self.assertEqual(blocos[0]["codigo"], "def f():\n    return 1")
        self.assertEqual([b["erro_declarado"] for b in blocos[:2]], [False, True])

    def test_sql_divisao_e_classificacao(self):
        self.assertEqual(len(ce.comandos_sql("CREATE TABLE t(a INT); INSERT INTO t VALUES (1); SELECT a FROM t; -- c\n")), 3)
        status = [r["status"] for r in ce.executar_sql([
            "CREATE TABLE t(a INT); INSERT INTO t VALUES (1);", "SELECT a FROM t;", "SELEC a FROM t;",
            "SELECT * FROM inexistente;", "SELECT b FROM t;", "ATTACH 'x.db' AS d;",
            "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM c) SELECT count(*) FROM c;"])]
        self.assertEqual(status, ["ok", "ok", "ok", "erro_sintaxe", "esquema_ausente", "erro_execucao", "bloqueado", "tempo_esgotado"])

    def test_indicadores(self):
        self.assertEqual(ce.indicador_python([]), (None, None))
        self.assertEqual(ce.indicador_python([{"status": "ok"}, {"status": "requer_entrada"}]), (1, None))
        self.assertEqual(ce.indicador_python([{"status": "ok"}, {"status": "erro_execucao"}]), (1, 0))
        self.assertEqual(ce.indicador_python([{"status": "erro_sintaxe"}]), (0, 0))
        self.assertEqual(ce.indicador_python([{"status": "esquema_sintatico"}]), (None, None))
        self.assertEqual(ce.indicador_python([{"status": "esquema_sintatico"}, {"status": "ok"}]), (1, 1))
        self.assertIsNone(ce.indicador_sql([{"status": "esquema_ausente"}]))
        self.assertEqual(ce.indicador_sql([{"status": "ok"}, {"status": "esquema_ausente"}]), 1)
        self.assertEqual(ce.indicador_sql([{"status": "ok"}, {"status": "erro_sintaxe"}]), 0)

    @unittest.skipUnless(LINUX, "sandbox requer Linux")
    def test_avaliar_plano_por_topico_e_resumo(self):
        bom = "```python\nprint(sum([1, 2]))\n```"
        ruim = "```python\nprint(\n```"
        sql = "```sql\nCREATE TABLE p(n TEXT, v REAL);\nSELECT n FROM p WHERE v < 10;\n```"
        self.assertIsNone(ce.avaliar_plano(bom, "bd-04")["linguagem_alvo"])
        self.assertEqual(ce.avaliar_plano(sql, "bd-01")["sql_executa"], 1)
        resultados = []
        for par, (c1, c2) in enumerate(((bom, bom), (ruim, bom), (ruim, bom), (bom, ruim))):
            for condicao, texto in (("C1", c1), ("C2", c2)):
                resultados.append({"par_id": par, "modelo": "m", "condicao": condicao, "topico": "ap-01", **ce.avaliar_plano(texto, "ap-01")})
        linhas, testes = ce.resumir(resultados, est.mcnemar_exato)
        self.assertEqual(testes["py_sintaxe_valida"], {"pares": 4, "so_C1_valido": 1, "so_C2_valido": 2, "p_mcnemar_exato": est.mcnemar_exato(1, 2)})
        self.assertEqual({l["condicao"]: l["pct_py_sintaxe_valida"] for l in linhas}, {"C1": 50.0, "C2": 75.0})


class EstabilidadeTests(unittest.TestCase):
    def test_fleiss_valores_conhecidos(self):
        self.assertAlmostEqual(fleiss_kappa([[1, 1, 1], [0, 0, 0], [1, 1, 0], [0, 0, 1]]), 1 / 3)
        self.assertAlmostEqual(fleiss_kappa([[1, 1, 1], [0, 0, 0]]), 1.0)
        self.assertTrue(math.isnan(fleiss_kappa([[1, 1, 1], [1, 1, 1]])))

    def test_estabilidade_no_banco_sintetico(self):
        with tempfile.TemporaryDirectory() as pasta:
            dados = carregar(construir_banco(Path(pasta) / "banco"))
        linhas = estabilidade(dados)
        self.assertEqual(len(linhas), 20)
        for l in linhas:
            self.assertGreater(l["celulas_criterio_completas"], 0)
            self.assertTrue(0 <= l["pct_unanime_binario"] <= 100)
            self.assertLessEqual(l["pct_unanime_3_rotulos"], l["pct_unanime_binario"] + 1e-9)


if __name__ == "__main__":
    unittest.main()
