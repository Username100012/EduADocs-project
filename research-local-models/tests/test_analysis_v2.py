"""Testes das mudanças do adendo-analise-v2 (A1–A5, A8) com dados SINTÉTICOS."""

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
if (ROOT / "analysis/.pydeps").exists():
    sys.path.append(str(ROOT / "analysis/.pydeps"))

from dados import REQUISITOS, carregar  # noqa: E402
import run_all  # noqa: E402
from sintetico import construir_banco  # noqa: E402

MODELO_TETO = "qwen3:8b"


def rscript_disponivel():
    rscript = os.environ.get("EDUADOCS_RSCRIPT") or shutil.which("Rscript")
    padrao = Path("/mnt/c/Users/Jeffe/AppData/Local/Programs/R/R-4.6.2/bin/Rscript.exe")
    return rscript or (str(padrao) if padrao.exists() else None)


def com_modelo_no_teto(dados, modelo=MODELO_TETO):
    """Cenário (a): `modelo` com 100% de `atendido` em R01–R07 nas duas condições."""
    julg = dados["julgamentos"].copy()
    alvo = (julg["modelo"] == modelo) & julg["criterio"].isin(REQUISITOS)
    julg.loc[alvo, "rotulo"] = "atendido"
    julg.loc[alvo, "atendido"] = 1
    return {**dados, "julgamentos": julg}


class AdendoV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dados = carregar(construir_banco(Path(cls.tmp.name) / "banco"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # A2 -------------------------------------------------------------------------------
    def test_a2_modelo_no_teto_sai_de_m1_e_fica_em_m2(self):
        dados = com_modelo_no_teto(self.dados)
        especificacoes = {i: (m, k) for i, m, k in run_all.especificacoes(dados)}
        df1, criterios1, modelos1 = run_all.dados_modelo(dados, **especificacoes["principal_M1"][1])
        df2, _, modelos2 = run_all.dados_modelo(dados, **especificacoes["principal_M2"][1])
        self.assertEqual(modelos1, [MODELO_TETO])
        self.assertNotIn(MODELO_TETO, set(df1["modelo"]))
        self.assertEqual(modelos2, [])
        self.assertIn(MODELO_TETO, set(df2["modelo"]))
        self.assertEqual(criterios1, [], "a regra por critério do v1 continua independente")

    def test_a2_aplicada_as_sensibilidades_m1_e_nao_a_coerencia(self):
        especificacoes = {i: k for i, _, k in run_all.especificacoes(self.dados)}
        for ident in ("principal_M1", "sens_A_J2", "sens_B_J1_amostra", "sens_C_consenso", "sens_D_sem_truncados"):
            self.assertTrue(especificacoes[ident].get("excluir_modelos_separados"), ident)
        for ident in ("principal_M2", "exploratoria_coerencia"):
            self.assertFalse(especificacoes[ident].get("excluir_modelos_separados", False), ident)

    def test_a2_sem_teto_nenhum_modelo_excluido(self):
        especificacoes = {i: k for i, _, k in run_all.especificacoes(self.dados)}
        _, _, modelos = run_all.dados_modelo(self.dados, **especificacoes["principal_M1"])
        self.assertEqual(modelos, [])

    # A1 (S3) --------------------------------------------------------------------------
    def test_a1_gee_de_m2_agrupa_por_modelo(self):
        try:
            import statsmodels  # noqa: F401
        except ImportError:
            self.skipTest("statsmodels ausente")
        df, _, _ = run_all.dados_modelo(self.dados, "J1", ("R03", "R04", "R05"))
        r2 = run_all.gee(df, "M2")
        self.assertEqual(r2["agrupamento_gee"], "modelo")
        self.assertIn("10 agrupamentos", r2["nota"])
        self.assertTrue(r2["efeitos_marginais"]["status"].startswith("nao_calculado"))
        self.assertEqual(run_all.gee(df, "M1")["agrupamento_gee"], "plano")

    # A1, A2, A4 no R: cenários (a) e (b) ------------------------------------------------
    def test_r_cenarios_a_e_b(self):
        rscript = rscript_disponivel()
        if not rscript:
            self.skipTest("Rscript não encontrado")
        dados = com_modelo_no_teto(self.dados)
        with tempfile.TemporaryDirectory(dir=ROOT / "analysis") as pasta:
            resumo = run_all.modelos_mistos(dados, Path(pasta), rscript, ids={"principal_M1", "principal_M2"},
                                            maxfun_por_nivel={"principal_M2": {"S0": 10}})
        self.assertIn("lme4_versao", resumo, resumo.get("erro_r"))
        m1, m2 = resumo["especificacoes"]["principal_M1"], resumo["especificacoes"]["principal_M2"]
        # (a)
        self.assertEqual(m1["modelos_excluidos_por_separacao"], [MODELO_TETO])
        self.assertNotIn(MODELO_TETO, m1["modelos_incluidos"])
        self.assertIn(MODELO_TETO, m2["modelos_incluidos"])
        # (b)
        self.assertFalse(m2["tentativas_glmer"]["S0"]["convergiu"])
        self.assertTrue(any("converge" in a.lower() for a in m2["tentativas_glmer"]["S0"]["avisos"]))
        self.assertEqual(m2["nivel"], "S1'")
        self.assertIn("(1 | modelo)", m2["tentativas_glmer"]["S1'"]["formula"])
        self.assertNotIn("condicao | modelo", m2["tentativas_glmer"]["S1'"]["formula"])
        self.assertEqual(m1["nivel"], "S0")
        # A4
        self.assertEqual(m1["efeitos_marginais"]["status"], "ok")
        self.assertEqual(len(m1["efeitos_marginais"]["por_modelo"]), 9, "M1 sem o modelo excluído")
        self.assertEqual(m2["efeitos_marginais"]["status"], "ok")
        self.assertEqual(len(m2["efeitos_marginais"]["por_lp"]), 10)
        self.assertTrue(resumo["marginaleffects_versao"])
        saida = {
            "M1": {"nivel": m1["nivel"], "modelos_excluidos": m1["modelos_excluidos_por_separacao"],
                   "n_modelos_incluidos": len(m1["modelos_incluidos"]), "efeito_marginal_global_pp": m1["efeitos_marginais"]["global"][0]},
            "M2": {"nivel": m2["nivel"], "S0": {k: m2["tentativas_glmer"]["S0"][k] for k in ("maxfun", "convergiu", "avisos")},
                   "n_modelos_incluidos": len(m2["modelos_incluidos"]),
                   "efeito_marginal_por_lp_pp": [round(x["estimativa_pp"], 2) for x in m2["efeitos_marginais"]["por_lp"]]},
            "versoes": {k: resumo[k] for k in ("r_versao", "lme4_versao", "marginaleffects_versao")},
        }
        print("\nSAÍDA DOS CENÁRIOS (a) e (b):\n" + json.dumps(saida, ensure_ascii=False, indent=2, default=str))

    # A5 -------------------------------------------------------------------------------
    def test_a5_truncamento(self):
        linhas, mcnemar = run_all.truncamento(self.dados)
        self.assertEqual(len(linhas), 20)
        entregues = self.dados["planos"][self.dados["planos"]["entregue"]]
        self.assertEqual(sum(l["truncados"] for l in linhas), int((entregues["done_reason"] == "length").sum()))
        self.assertEqual(set(mcnemar), {"pares_com_dois_planos", "so_C1_truncado", "so_C2_truncado", "p_mcnemar_exato"})
        self.assertGreater(mcnemar["pares_com_dois_planos"], 0)

    # A8 -------------------------------------------------------------------------------
    def test_a8_topicos_desbalanceados(self):
        contagem = run_all.topicos_desbalanceados(self.dados)
        self.assertEqual(set(contagem), set(self.dados["modelos"]["modelo"]))
        j = self.dados["julgamentos"].query("julgadora == 'J1' and criterio == 'R01'")
        modelo = next(m for m, n in contagem.items() if n > 0) if any(contagem.values()) else self.dados["modelos"]["modelo"][0]
        tabela = j[j["modelo"] == modelo].groupby(["topico", "condicao"])["slot_id"].nunique().unstack(fill_value=0)
        self.assertEqual(contagem[modelo], int((tabela.get("C1", 0) != tabela.get("C2", 0)).sum()))
        self.assertTrue(all("topicos_desbalanceados" in l for l in run_all.wilcoxon_por_modelo(self.dados, list(contagem))))

    # A3 -------------------------------------------------------------------------------
    def test_a3_concordancia_e_sens_a_separadas_para_gemma(self):
        linhas, contingencias, por_grupo = run_all.concordancia(self.dados)
        self.assertEqual({l["grupo"] for l in linhas}, {"todos", "gemma", "outros"})
        for criterio in ("R01", "R04", "C02"):
            n = {l["grupo"]: l["n_planos"] for l in linhas if l["criterio"] == criterio and l["codificacao"] == "binaria"}
            self.assertEqual(n["todos"], n["gemma"] + n["outros"], criterio)
        self.assertEqual(set(por_grupo), {"gemma", "outros"})
        self.assertIn("R03", contingencias, "contingências de 'todos' mantêm o formato do v1")
        grupos = run_all.sens_a_gemma(self.dados)
        self.assertEqual({(g["grupo"], g["condicao"]) for g in grupos}, {("gemma", "C1"), ("gemma", "C2"), ("outros", "C1"), ("outros", "C2")})


if __name__ == "__main__":
    unittest.main()
