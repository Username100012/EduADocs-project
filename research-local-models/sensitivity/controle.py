"""Controle de sensibilidade de J1, J2 e T01 com defeitos inseridos (adendo v1, seção 13; v2, A9; v5).

Fases (banco próprio sensitivity/dados/experimento.sqlite; pilotos e coleta oficial só são lidos):
  preparar   reúne os planos-base dos pilotos (textos únicos, sem o qwen3:4b Thinking) -> grupo "base"
  julgar     J1 ou J2 nos itens pendentes do grupo (base | fase2)
  variantes  após a fase base: para cada base elegível, grava o plano intacto (controle negativo,
             julgado DE NOVO) e as variantes com um defeito -> grupo "fase2"
  relatorio  detecção, falso alarme e mudanças colaterais (recusa-se enquanto houver pendências)
Elegibilidade por defeito (A9): J1 e J2 rotulam `atendido` no critério-alvo; para etapas65, também
T01 `consistente` na base. Julgamento: funções congeladas de scripts/c1c2_v2/pipeline.py, sem alteração.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "scripts"), str(RAIZ / "sensitivity")]

from c1c2_v2.objetiva import verificar_duracao  # noqa: E402
from c1c2_v2.pipeline import (  # noqa: E402
    FALHAS_CONTEUDO, Banco, carregar_config, consolidar_por_criterio, falhas_de_conteudo, insumos, serializar, tentar,
)
from c1c2_v2.provedores import HttpTransporte, SimuladoTransporte  # noqa: E402
from defeitos import DEFEITOS  # noqa: E402

PASTA = RAIZ / "sensitivity/dados"
OFICIAL = RAIZ / "data/experimento_c1_c2_v2/real/experimento.sqlite"
PILOTOS = [RAIZ / f"data/{n}/real/experimento.sqlite" for n in ("piloto_v3", "piloto_v2", "piloto_v1")]
JULGADORAS = ("J1", "J2")


def ler(caminho):
    return sqlite3.connect(f"file:{Path(caminho).as_posix()}?mode=ro", uri=True)


def identificador(*partes):
    return hashlib.sha256(serializar(partes).encode("utf-8")).hexdigest()


def abrir(pasta, config):
    banco = Banco.__new__(Banco)
    banco.pasta, banco.config, banco.fontes, banco.modo = pasta, config, insumos(config), "real"
    banco.conexao = sqlite3.connect(pasta / "experimento.sqlite", timeout=30)
    banco.conexao.row_factory = sqlite3.Row
    banco.conexao.execute("PRAGMA synchronous=FULL")
    return banco


def inserir(con, item, texto):
    posicao = con.execute("SELECT COALESCE(MAX(posicao), -1) + 1 FROM fila").fetchone()[0]
    con.execute("INSERT INTO fila VALUES (?, ?, ?, ?)", (item["slot_id"], posicao, item["id_plano"], serializar(item)))
    con.execute("INSERT INTO planos VALUES (?, ?, ?, ?)", (item["slot_id"], "base:" + item["slot_id"], texto, hashlib.sha256(texto.encode()).hexdigest()))


def novo_item(grupo, defeito, origem, base=None):
    chave = [grupo, defeito, origem["piloto"], origem["slot_origem"]]
    return {**origem, "grupo": grupo, "defeito": defeito, "base": base, "slot_id": identificador("slot", *chave),
            "id_plano": identificador("plano", *chave)[:32], "amostra_j2": True}  # id opaco: não revela grupo nem defeito


def preparar(pasta, pilotos, esquema):
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / "experimento.sqlite"
    if destino.exists():
        raise SystemExit("Banco já preparado.")
    con_esquema = ler(esquema)
    ddl = [s for (s,) in con_esquema.execute("SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL")]
    con_esquema.close()
    con, vistos, contagem = sqlite3.connect(destino), set(), Counter()
    with con:
        for sql in ddl:
            con.execute(sql)
        for caminho in pilotos:
            piloto, origem_con = caminho.parts[-3], ler(caminho)
            for slot, dados, texto, sha in origem_con.execute(
                    "SELECT f.slot_id, f.dados, p.texto, p.sha256 FROM planos p JOIN fila f USING(slot_id) ORDER BY f.posicao"):
                i = json.loads(dados)
                if i["modelo"] == "qwen3:4b":
                    contagem["fora_do_estudo"] += 1
                elif sha in vistos:
                    contagem["texto_repetido"] += 1
                else:
                    vistos.add(sha)
                    contagem["base"] += 1
                    inserir(con, novo_item("base", None, {"piloto": piloto, "slot_origem": slot, **{k: i[k] for k in ("modelo", "topico", "condicao", "repeticao")}}), texto)
            origem_con.close()
        for nome in ("defeitos.py", "controle.py"):
            con.execute("INSERT INTO meta VALUES (?, ?)", (nome + "_sha256", hashlib.sha256((RAIZ / "sensitivity" / nome).read_bytes()).hexdigest()))
    con.close()
    return dict(contagem)


def itens(con, grupo):
    return [i for i in (json.loads(d) for (d,) in con.execute("SELECT dados FROM fila ORDER BY posicao")) if i["grupo"] == grupo]


def rotulos(con, slot):
    return {j: {k: v["rotulo"] for k, v in json.loads(r)["criterios"].items()}
            for j, r in con.execute("SELECT julgadora, resultado FROM julgamentos WHERE slot_id=?", (slot,))}


def pendentes(con, grupo):
    """Itens sem julgamento que ainda podem ser tentados (esgotados não contam)."""
    total = {}
    for j in JULGADORAS:
        total[j] = 0
        for i in itens(con, grupo):
            if con.execute("SELECT 1 FROM julgamentos WHERE slot_id=? AND julgadora=?", (i["slot_id"], j)).fetchone():
                continue
            marcas = ",".join("?" * len(FALHAS_CONTEUDO))
            n = con.execute(f"SELECT COUNT(*) FROM tentativas WHERE slot_id=? AND julgadora=? AND status IN ({marcas})", (i["slot_id"], j, *FALHAS_CONTEUDO)).fetchone()[0]
            total[j] += n < 3
    return total


def texto_de(con, slot):
    return con.execute("SELECT texto FROM planos WHERE slot_id=?", (slot,)).fetchone()[0]


def variantes(con, fichas):
    if any(pendentes(con, "base").values()):
        raise SystemExit(f"Fase base incompleta: {pendentes(con, 'base')}")
    if itens(con, "fase2"):
        raise SystemExit("Variantes já geradas.")
    contagem = defaultdict(Counter)
    with con:
        for base in itens(con, "base"):
            texto, r = texto_de(con, base["slot_id"]), rotulos(con, base["slot_id"])
            origem = {k: base[k] for k in ("piloto", "slot_origem", "modelo", "topico", "condicao", "repeticao")}
            geradas = []
            for nome, (funcao, criterio, _, _) in DEFEITOS.items():
                if not all(r.get(j, {}).get(criterio) == "atendido" for j in JULGADORAS):
                    contagem[nome]["nao_elegivel_rotulo"] += 1
                elif nome == "etapas65" and verificar_duracao(texto)["estado"] != "consistente":
                    contagem[nome]["nao_elegivel_t01"] += 1
                else:
                    variante = funcao(texto, fichas[base["topico"]])
                    contagem[nome]["gerada" if variante else "nao_aplicavel"] += 1
                    if variante:
                        geradas.append((nome, variante))
            if geradas:
                inserir(con, novo_item("fase2", "intacto", origem, base["slot_id"]), texto)
                contagem["intacto"]["gerada"] += 1
            for nome, variante in geradas:
                inserir(con, novo_item("fase2", nome, origem, base["slot_id"]), variante)
    return {k: dict(v) for k, v in contagem.items()}


def julgar(banco, transporte, grupo, julgadora, limite=None):
    banco.recuperar()
    maximo, executadas, estados = banco.config["politica"]["max_falhas_conteudo_julgamento"], 0, Counter()
    # ordem por slot_id (hash): mistura intactos e defeitos, sem blocos por tipo
    for item in sorted(itens(banco.conexao, grupo), key=lambda i: i["slot_id"]):
        plano = banco.conexao.execute("SELECT * FROM planos WHERE slot_id=?", (item["slot_id"],)).fetchone()
        feito = lambda: banco.conexao.execute("SELECT 1 FROM julgamentos WHERE slot_id=? AND julgadora=?", (item["slot_id"], julgadora)).fetchone()
        while not feito() and falhas_de_conteudo(banco, item, julgadora) < maximo:
            if limite is not None and executadas >= limite:
                return {"executadas": executadas, "estados": dict(estados)}
            estado = tentar(banco, "julgamento", transporte, item, plano, julgadora)
            estados[estado] += 1
            executadas += 1
            if estado not in FALHAS_CONTEUDO:
                break
        if not feito() and falhas_de_conteudo(banco, item, julgadora) >= maximo and consolidar_por_criterio(banco, item, plano, julgadora):
            estados["consolidado_por_criterio"] += 1
        # créditos esgotados ou credencial inválida: parar em vez de registrar falhas em série
        if estados["http_401"] + estados["http_402"] + estados["credencial_ausente"] >= 3:
            break
    return {"executadas": executadas, "estados": dict(estados)}


def relatorio(con):
    if not itens(con, "fase2") or any(pendentes(con, "fase2").values()):
        raise SystemExit(f"Fase 2 incompleta: {pendentes(con, 'fase2')}")
    por_base = defaultdict(dict)
    for i in itens(con, "fase2"):
        por_base[i["base"]][i["defeito"]] = i["slot_id"]
    saida = []
    for nome, (_, criterio, esperado, t01) in DEFEITOS.items():
        linha = {"defeito": nome, "criterio": criterio, "esperado": esperado, "pares": sum(nome in v for v in por_base.values())}
        for j in JULGADORAS:
            c = Counter()
            for v in por_base.values():
                if nome not in v:
                    continue
                a, b = rotulos(con, v["intacto"]).get(j, {}), rotulos(con, v[nome]).get(j, {})
                if criterio in a:
                    c["n_intacto"] += 1
                    c["falso_alarme"] += a[criterio] != "atendido"
                if criterio in b:
                    c["n_variante"] += 1
                    c["diferente_de_atendido"] += b[criterio] != "atendido"
                if criterio in a and criterio in b and a[criterio] == "atendido":
                    c["n_pareado"] += 1
                    c["detectado_pareado"] += b[criterio] != "atendido"
                outros = [k for k in a if k in b and k != criterio]
                c["outros_comparados"] += len(outros)
                c["outros_mudaram"] += sum(a[k] != b[k] for k in outros)
            linha[j] = dict(c)
        c = Counter()
        for v in por_base.values():
            if nome in v:
                antes, depois = (verificar_duracao(texto_de(con, v[k]))["estado"] for k in ("intacto", nome))
                c[f"{antes}->{depois}"] += 1
        linha["T01"] = {"esperado": t01, "transicoes": dict(c)}
        saida.append(linha)
    return saida


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("comando", choices=("preparar", "julgar", "variantes", "status", "relatorio"))
    p.add_argument("--grupo", choices=("base", "fase2"))
    p.add_argument("--julgadora", choices=JULGADORAS)
    p.add_argument("--limite", type=int)
    p.add_argument("--autorizar-chamadas-reais", action="store_true")
    p.add_argument("--simulado", action="store_true")
    p.add_argument("--pasta", type=Path, default=PASTA)
    a = p.parse_args()
    config = carregar_config(RAIZ / "config/pipeline_v2.yaml")
    if a.comando == "preparar":
        r = preparar(a.pasta, PILOTOS, OFICIAL)
    else:
        banco = abrir(a.pasta, config)
        try:
            if a.comando == "julgar":
                if not (a.grupo and a.julgadora):
                    p.error("julgar exige --grupo e --julgadora")
                if not a.simulado and not a.autorizar_chamadas_reais:
                    p.error("Chamadas reais bloqueadas; use --autorizar-chamadas-reais (ou --simulado).")
                r = julgar(banco, SimuladoTransporte(config) if a.simulado else HttpTransporte(config), a.grupo, a.julgadora, a.limite)
            elif a.comando == "variantes":
                r = variantes(banco.conexao, {t["id"]: t["requisitos"] for t in banco.fontes["catalogo"]["topicos"]})
            elif a.comando == "relatorio":
                r = relatorio(banco.conexao)
            else:
                r = {g: {"itens": len(itens(banco.conexao, g)), "pendentes": pendentes(banco.conexao, g)} for g in ("base", "fase2")}
        finally:
            banco.close()
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
