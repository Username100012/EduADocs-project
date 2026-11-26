"""Testes da integridade e das análises do adendo-analise-v1 (dados SINTÉTICOS)."""

import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "integrity"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
if (ROOT / "analysis/.pydeps").exists():
    sys.path.append(str(ROOT / "analysis/.pydeps"))

import pandas as pd  # noqa: E402

import check_integrity  # noqa: E402
from dados import carregar, parametros_numericos  # noqa: E402
import estatistica as est  # noqa: E402
import run_all  # noqa: E402
from sintetico import construir_banco  # noqa: E402

ROTULO = "SINTÉTICO — teste, não usar no artigo"


class EstatisticaTests(unittest.TestCase):
    def test_kappa_e_ac1_valores_conhecidos(self):
        a, b = [1, 1, 0, 0], [1, 0, 0, 0]
        self.assertAlmostEqual(est.acordo_percentual(a, b), 0.75)
        self.assertAlmostEqual(est.kappa_cohen(a, b, [0, 1]), 0.5)
        self.assertAlmostEqual(est.ac1_gwet(a, b, [0, 1]), (0.75 - 0.46875) / 0.53125)

    def test_kappa_indefinido_e_ac1_definido_no_teto(self):
        a = b = [1] * 10
        self.assertTrue(math.isnan(est.kappa_cohen(a, b, [0, 1])))
        self.assertAlmostEqual(est.ac1_gwet(a, b, [0, 1]), 1.0)

    def test_rank_biserial_e_holm(self):
        self.assertAlmostEqual(est.rank_biserial_pareado([1, 2, -3, 0]), 0.0)
        self.assertAlmostEqual(est.rank_biserial_pareado([0.1, 0.2, 0.3]), 1.0)
        self.assertEqual([round(x, 10) for x in est.holm([0.01, 0.04, 0.03])], [0.03, 0.06, 0.06])
        self.assertEqual(est.holm([None, 0.01])[0], 1.0)

    def test_mcnemar_e_wilcoxon_minimo(self):
        self.assertAlmostEqual(est.mcnemar_exato(0, 6), 0.03125)
        self.assertTrue(math.isnan(est.mcnemar_exato(0, 0)))
        self.assertFalse(est.wilcoxon_pareado([0.1, 0.2, 0, 0, 0.3])["testavel"])
        resultado = est.wilcoxon_pareado([0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
        self.assertTrue(resultado["testavel"])
        self.assertAlmostEqual(resultado["p"], 0.03125)

    def test_bootstrap_reprodutivel(self):
        valores = [0.1, -0.2, 0.3, 0.05, 0.4]
        self.assertEqual(est.bootstrap_ic(valores, lambda v: sum(v) / len(v), n=500),
                         est.bootstrap_ic(valores, lambda v: sum(v) / len(v), n=500))

    def test_parametros_numericos(self):
        self.assertEqual(parametros_numericos("3.2B"), 3.2e9)
        self.assertAlmostEqual(parametros_numericos("494.03M"), 494.03e6)
        self.assertIsNone(parametros_numericos("desconhecido"))


class PontaAPontaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.banco = construir_banco(Path(cls.tmp.name) / "banco")
        cls.hash_antes = hashlib.sha256(cls.banco.read_bytes()).hexdigest()
        cls.saida = Path(cls.tmp.name) / "saida"
        cls.resultados = run_all.executar(cls.banco, cls.saida, ROTULO, rscript=None)
        cls.integridade = check_integrity.relatorio(cls.banco, ROTULO)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_banco_nao_e_alterado_pelas_analises(self):
        self.assertEqual(hashlib.sha256(self.banco.read_bytes()).hexdigest(), self.hash_antes)

    def test_integridade(self):
        r = self.integridade
        self.assertTrue(r["sementes"]["ok"])
        self.assertTrue(r["prompts_c1_c2"]["ok"])
        self.assertEqual(r["contagens"]["totais"]["vagas"], 720)
        self.assertTrue(all(m["fixado"] and m["parameter_count"] for m in r["modelos"]))
        celulas = r["sementes"]["textos_por_modelo_condicao"]
        self.assertEqual(len(celulas), 20)
        self.assertTrue(all(c["textos_distintos"] <= c["planos"] for c in celulas))
        status = {s for t in r["contagens"]["tentativas"] for s in t["por_status"]}
        self.assertIn("timeout", status, "falhas sintéticas devem aparecer nas contagens")

    def test_falhas_nao_sao_imputadas(self):
        dados = carregar(self.banco)
        pendentes = int((~dados["planos"]["entregue"]).sum())
        self.assertGreater(pendentes, 0)
        self.assertEqual(self.resultados["cobertura"]["planos_julgados_J1"], int(dados["planos"]["entregue"].sum()))
        self.assertFalse(set(dados["julgamentos"]["slot_id"]) & set(dados["planos"].loc[~dados["planos"]["entregue"], "slot_id"]))

    def test_saidas_rotuladas(self):
        self.assertTrue((self.saida / "RELATORIO.md").read_text(encoding="utf-8").startswith(f"# {ROTULO}"))
        self.assertIn(ROTULO, (self.saida / "4_efeito_C2_por_modelo.svg").read_text(encoding="utf-8"))
        for nome in ("1_rotulos_por_modelo_condicao_criterio.csv", "3_wilcoxon_por_modelo.csv", "5_concordancia.csv",
                     "6_temporal.csv", "7_operacionais.csv"):
            with open(self.saida / nome, encoding="utf-8") as arquivo:
                primeira = next(csv.DictReader(arquivo))
            self.assertEqual(primeira["rotulo"], ROTULO, nome)

    def test_tabela_rotulos_soma_100(self):
        t = pd.read_csv(self.saida / "1_rotulos_por_modelo_condicao_criterio.csv")
        soma = t[["pct_atendido", "pct_parcialmente_atendido", "pct_nao_atendido"]].sum(axis=1)
        self.assertTrue(((soma - 100).abs() < 1e-9).all())
        self.assertEqual(set(t["criterio"]), {"R01", "R02", "R03", "R04", "R05", "R06", "R07", "C01", "C02"})

    def test_modelo_misto_sem_r_fica_registrado_como_nao_executado(self):
        especificacoes = self.resultados["modelos_mistos"]["especificacoes"]
        self.assertEqual(set(especificacoes), {"principal_M1", "principal_M2", "sens_A_J2", "sens_B_J1_amostra",
                                               "sens_C_consenso", "sens_D_sem_truncados", "exploratoria_coerencia"})
        self.assertTrue(all(e["status"].startswith("nao_executado") for e in especificacoes.values()))
        self.assertTrue((self.saida / "glmm/principal_M1.csv").exists())

    def test_dados_do_modelo(self):
        dados = carregar(self.banco)
        df, _, _ = run_all.dados_modelo(dados, "J1", ("R01", "R02", "R03", "R04", "R05", "R06", "R07"))
        self.assertEqual(set(df["condicao"]), {"C1", "C2"})
        self.assertAlmostEqual(df.drop_duplicates("modelo")["lp"].mean(), 0.0, places=9)
        consenso, _, _ = run_all.dados_modelo(dados, "J1", ("R01",), consenso=True)
        self.assertLessEqual(consenso["plano"].nunique(), 120)
        sem_truncados, _, _ = run_all.dados_modelo(dados, "J1", ("R01",), excluir_truncados=True)
        truncados = set(dados["planos"].query("done_reason == 'length'")["slot_id"])
        self.assertFalse(set(sem_truncados["plano"]) & truncados)

    def test_exclusao_por_separacao(self):
        dados = carregar(self.banco)
        julg = dados["julgamentos"].copy()
        julg.loc[julg["criterio"] == "R01", ["rotulo", "atendido"]] = ["atendido", 1]
        _, excluidos, _ = run_all.dados_modelo({**dados, "julgamentos": julg}, "J1", ("R01", "R02"))
        self.assertEqual(excluidos, ["R01"])

    def test_wilcoxon_e_grafico(self):
        w = self.resultados["wilcoxon"]
        self.assertEqual(len(w), 10)
        self.assertTrue(all(0 <= l["p_holm"] <= 1 for l in w))
        self.assertTrue(all(l["n_topicos"] <= 12 for l in w))
        self.assertGreater(sum(l["diferenca_media_pp"] > 0 for l in w if l.get("diferenca_media_pp") is not None), 5,
                           "o efeito sintético de C2 é positivo e deve aparecer")

    def test_concordancia_e_contingencia(self):
        c = self.resultados["concordancia"]
        self.assertEqual({l["codificacao"] for l in c}, {"binaria", "tres_rotulos"})
        self.assertTrue(all(l["n_planos"] <= 120 for l in c))
        tabela = self.resultados["contingencias_3x3"]["R03"]
        self.assertEqual(sum(sum(col.values()) for col in tabela.values()), next(l["n_planos"] for l in c if l["criterio"] == "R03"))

    def test_temporal_detecta_somas_divergentes(self):
        t = self.resultados["temporal"]
        self.assertGreater(sum(l["divergente"] for l in t), 0)
        self.assertGreater(sum(l["consistente"] for l in t), 0)
        self.assertGreater(self.resultados["temporal_mcnemar"]["pares_verificaveis"], 0)

    def test_operacionais(self):
        o = self.resultados["operacionais"]
        self.assertEqual(len(o), 20)
        self.assertTrue(all(l["eval_count_mediana"] is not None for l in o))

    def test_glmer_em_r_quando_disponivel(self):
        import os
        import shutil
        rscript = os.environ.get("EDUADOCS_RSCRIPT") or shutil.which("Rscript")
        padrao_windows = Path("/mnt/c/Users/Jeffe/AppData/Local/Programs/R/R-4.6.2/bin/Rscript.exe")
        if not rscript and padrao_windows.exists():
            rscript = str(padrao_windows)
        if not rscript:
            self.skipTest("Rscript não encontrado")
        dados = carregar(self.banco)
        with tempfile.TemporaryDirectory(dir=ROOT / "analysis") as pasta:
            resumo = run_all.modelos_mistos(dados, Path(pasta), rscript)
        self.assertIn("lme4_versao", resumo, resumo.get("erro_r"))
        m1 = resumo["especificacoes"]["principal_M1"]
        self.assertEqual(m1["status"], "ok")
        self.assertIn(m1["nivel"], ("S0", "S1", "S2"))
        self.assertEqual(m1["efeitos_marginais"]["status"], "ok")
        c2 = next(c for c in m1["coeficientes"] if c["termo"] == "condicaoC2")
        self.assertGreater(c2["odds_ratio"], 1.0, "o efeito sintético de C2 é positivo")
        m2 = resumo["especificacoes"]["principal_M2"]
        self.assertIn("condicaoC2:lp", {c["termo"] for c in m2["coeficientes"]})

    def test_gee_nivel_s3(self):
        try:
            import statsmodels  # noqa: F401
        except ImportError:
            self.skipTest("statsmodels ausente")
        dados = carregar(self.banco)
        df, _, _ = run_all.dados_modelo(dados, "J1", ("R03", "R04", "R05"))
        r = run_all.gee(df, "M1")
        termos = {c["termo"]: c for c in r["coeficientes"]}
        c2 = termos["C(condicao, Treatment('C1'))[T.C2]"]
        self.assertGreater(c2["odds_ratio"], 1.0, "o efeito sintético de C2 é positivo")
        self.assertLess(c2["ic95_inferior"], c2["odds_ratio"])
        r2 = run_all.gee(df, "M2")
        self.assertIn("C(condicao, Treatment('C1'))[T.C2]:lp", {c["termo"] for c in r2["coeficientes"]})


if __name__ == "__main__":
    unittest.main()
