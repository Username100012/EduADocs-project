"""T01 v2: extração temporal conservadora, sem LLM e sem executar o plano.

Mudanças em relação a temporal-conservador-v1, motivadas pelo piloto v1 (19/19 planos
nao_verificavel, embora quase todos declarassem etapas temporizadas):
- normaliza Unicode (NFKC), emojis, símbolos e marcação antes de reconhecer cabeçalhos e tempos;
- ignora blocos de código (``` ou ~~~), cujos comentários "# ..." não são cabeçalhos;
- reconhece etapas como cabeçalhos, itens de lista, linhas em negrito ou linhas de tabela com
  exatamente um tempo, sem exigir um cabeçalho "Cronograma";
- em tabelas, converte faixas contíguas de horário ("0–7 min", "7–20 min") em durações;
- cabeçalhos de cronograma com um tempo ("Estrutura da Aula (50 minutos)") contam como total declarado;
- "Duração: N min" só conta como total se vier antes da primeira etapa ou disser "total";
- subetapas contidas em uma etapa não são somadas; se excederem o tempo da etapa, a estrutura é ambígua;
- etapas numeradas sem tempo entre etapas temporizadas, numeração que reinicia ou outro cabeçalho de
  cronograma no meio da sequência tornam a soma não verificável;
- havendo mais de um cronograma de primeiro nível (ex.: tabela-resumo e etapas detalhadas), a soma
  só é aceita quando todos concordam.
Mantidas do v1: intervalos fora de tabela, multiplicações, tempos negativos, atividades opcionais,
alternativas, simultâneas ou por grupo e etapas com mais de um tempo tornam o cronograma não verificável.
Estados (rubrica T01): consistente, divergente, nao_verificavel.
"""

import re
import unicodedata
from decimal import Decimal


VERSAO = "temporal-conservador-v2"
NUMERO = r"\d+(?:[.,]\d+)?"
UNIDADE = r"(?:minutos?|mins?\b|min\b\.?)"
TEMPO = re.compile(rf"(?<![\d.,:])({NUMERO})\s*{UNIDADE}")
TRACOS = "\\-\u2010\u2011\u2012\u2013\u2014\u2212"
FAIXA = re.compile(rf"(?<![\d.,:])(\d+)\s*(?:[{TRACOS}]|a|ate)\s*(\d+)\s*{UNIDADE}")
CABECALHO_CRONOGRAMA = re.compile(
    r"\b(?:cronograma|estrutura da aula|estrutura e cronograma|roteiro da aula|fluxo da aula|etapas da aula|"
    r"sequencia da aula|sequencia didatica|desenvolvimento da aula|plano de aula detalhado|organizacao da aula|"
    r"divisao do tempo|agenda da aula|planejamento da aula)\b"
)
TOTAL_ROTULO = re.compile(
    rf"^\s*(?:[-+|#>]|\d+[.)])*\s*(?P<rotulo>dura\w*|tempo(?:\s+(?:de\s+)?dura\w*)?|tempo total|total(?:\s+da\s+aula)?)"
    rf"(?P<qualificador>\s+(?:total|da\s+aula|prevista|estimada))?\s*[:|]+[|\s]*(?:de\s+)?(?P<n>{NUMERO})\s*{UNIDADE}"
)
TOTAL_FRASE = re.compile(rf"\baula\b[^\d\n]{{0,70}}(?:dura\w*(?:\s+total)?|tera)[^\d\n]{{0,30}}({NUMERO})\s*{UNIDADE}")
PROBLEMA = re.compile(r"\b(opcional|alternativ\w*|simultane\w*|extraclasse|por grupo|por dupla|cada grupo|cada dupla)\b")
CABECALHO = re.compile(r"^(#{1,6})\s")


def normalizar(texto):
    """NFKC, minúsculas, sem acentos, emojis, símbolos, caracteres de formato e marcação de ênfase."""
    texto = unicodedata.normalize("NFKC", texto).lower()
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) not in ("Mn", "So", "Sk", "Cf") and c not in "*_`~"
    )
    return re.sub(r"[ \t]+", " ", texto).strip()


def numero(valor):
    return float(valor.replace(",", "."))


def assinatura_da_linha(original, normal):
    """Forma estrutural da linha; None se não puder ser uma etapa."""
    recuo = len(original) - len(original.lstrip())
    bruta = original.strip()
    if normal.startswith("|"):
        return ("tabela",)
    cabecalho = CABECALHO.match(normal)
    if cabecalho:
        return ("cabecalho", len(cabecalho.group(1)))
    if re.match(r"^\d+[.)]\s", normal):
        return ("lista_numerada", recuo)
    if re.match(r"^[-+•]\s", normal) or re.match(r"^\*\s", bruta):
        return ("lista_marcada", recuo)
    if bruta.startswith("**"):
        return ("negrito", recuo)
    return None


def verificar_duracao(texto, alvo=50):
    linhas = texto.splitlines()
    normais, em_codigo = [], False
    for linha in linhas:
        if linha.strip().startswith(("```", "~~~")):
            em_codigo = not em_codigo
            normais.append("")
            continue
        normais.append("" if em_codigo else normalizar(linha))
    niveis = {i: len(CABECALHO.match(n).group(1)) for i, n in enumerate(normais) if CABECALHO.match(n)}

    candidatos_total, etapas = [], []
    bloco_tabela, tabelas_em_minutos = 0, set()
    for indice, (linha, normal) in enumerate(zip(linhas, normais)):
        if not normal.startswith("|"):
            bloco_tabela += 1
        assinatura = assinatura_da_linha(linha, normal)
        tempos = list(TEMPO.finditer(normal))
        faixas = list(FAIXA.finditer(normal))
        if assinatura == ("tabela",) and not tempos and not faixas:
            celulas = [c.strip() for c in normal.strip("|").split("|")]
            if any(re.search(r"\b(?:tempo|duracao)\b.*\bmin|\(min\)|\bminutos\b", c) for c in celulas):
                tabelas_em_minutos.add(bloco_tabela)
                continue
            numericas = [c for c in celulas if re.fullmatch(NUMERO, c)]
            if bloco_tabela in tabelas_em_minutos and len(numericas) == 1:
                tempos = [re.match(rf"({NUMERO})", numericas[0])]
        rotulo = TOTAL_ROTULO.search(normal)
        if rotulo and not faixas:
            explicito = "total" in (rotulo.group("rotulo") + (rotulo.group("qualificador") or ""))
            candidatos_total.append({"indice": indice, "minutos": numero(rotulo.group("n")), "trecho": linha, "explicito": explicito})
            continue
        frase = TOTAL_FRASE.search(normal)
        if frase and not assinatura:
            candidatos_total.append({"indice": indice, "minutos": numero(frase.group(1)), "trecho": linha, "explicito": True})
            continue
        if assinatura and assinatura[0] in ("cabecalho", "negrito") and CABECALHO_CRONOGRAMA.search(normal):
            if len(tempos) == 1 and not faixas:
                candidatos_total.append({"indice": indice, "minutos": numero(tempos[0].group(1)), "trecho": linha, "explicito": True})
            continue
        if not assinatura or not (tempos or faixas):
            continue
        if assinatura == ("tabela",):
            assinatura = ("tabela", bloco_tabela)
        etapa = {"indice": indice, "assinatura": assinatura, "minutos": None, "problemas": [], "trecho": linha}
        if assinatura[0] == "tabela" and len(faixas) == 1:
            etapa["faixa"] = (int(faixas[0].group(1)), int(faixas[0].group(2)))
        elif faixas:
            etapa["problemas"].append("Intervalo temporal requer interpretação.")
        elif len(tempos) == 1:
            etapa["minutos"] = numero(tempos[0].group(1))
        else:
            etapa["problemas"].append("Etapa com mais de um tempo.")
        if re.search(r"\d\s*[x×]\s*\d", normal):
            etapa["problemas"].append("Multiplicação requer interpretação.")
        if re.search(rf"(?<!\w)[-−]\s*{NUMERO}\s*min", normal):
            etapa["problemas"].append("Tempo negativo.")
        if PROBLEMA.search(normal):
            etapa["problemas"].append("Alternativa, simultaneidade ou tempo por grupo.")
        etapas.append(etapa)

    primeira_etapa = min((e["indice"] for e in etapas), default=len(linhas))
    totais = [t for t in candidatos_total if t["explicito"] or t["indice"] < primeira_etapa]
    indices_etapas = {e["indice"] for e in etapas}

    def contexto(indice):
        anteriores = [nivel for i, nivel in niveis.items() if i < indice]
        return anteriores[-1] if anteriores else 7

    def limite_de_corte(assinatura, inicio):
        """Nível de cabeçalho que encerra a sequência iniciada em `inicio`."""
        return assinatura[1] - 1 if assinatura[0] == "cabecalho" else contexto(inicio)

    def corte_entre(inicio, fim, nivel_corte):
        return any(inicio < i < fim and nivel <= nivel_corte for i, nivel in niveis.items())

    sequencias = []
    for assinatura in dict.fromkeys(e["assinatura"] for e in etapas):
        membros = [e for e in etapas if e["assinatura"] == assinatura]
        atual = [membros[0]]
        for anterior, etapa in zip(membros, membros[1:]):
            if corte_entre(anterior["indice"], etapa["indice"], limite_de_corte(assinatura, atual[0]["indice"])):
                sequencias.append(atual)
                atual = []
            atual.append(etapa)
        sequencias.append(atual)
    sequencias = [s for s in sequencias if len(s) >= 2]

    def fim_da_sequencia(sequencia):
        nivel_corte = limite_de_corte(sequencia[0]["assinatura"], sequencia[0]["indice"])
        ultimo = sequencia[-1]["indice"]
        return next((i for i in sorted(niveis) if i > ultimo and niveis[i] <= nivel_corte), len(linhas))

    def numero_inicial(texto_normal):
        achado = re.match(r"^(?:#{1,6}\s*)?(?:etapa|fase|parte|passo)?\s*(\d+)[.):]", texto_normal)
        return int(achado.group(1)) if achado else None

    def problemas_estruturais(sequencia):
        problemas = []
        inicio, fim = sequencia[0]["indice"], sequencia[-1]["indice"]
        assinatura = sequencia[0]["assinatura"]
        numeros = [numero_inicial(normais[e["indice"]]) for e in sequencia]
        if all(n is not None for n in numeros) and any(b <= a for a, b in zip(numeros, numeros[1:])):
            problemas.append("Numeração reinicia; mais de um cronograma.")
        for i in range(inicio + 1, fim):
            if i in indices_etapas or not normais[i]:
                continue
            if CABECALHO_CRONOGRAMA.search(normais[i]):
                problemas.append("Mais de um cronograma identificado.")
            irma = assinatura_da_linha(linhas[i], normais[i])
            numerada = assinatura[0] == "lista_numerada" or (assinatura[0] == "cabecalho" and all(n is not None for n in numeros))
            if irma and irma[:1] == assinatura[:1] and irma[1:] == assinatura[1:] and numerada:
                if assinatura[0] == "lista_numerada" or numero_inicial(normais[i]) is not None:
                    problemas.append("Etapa sem tempo explícito.")
            if assinatura[0] == "tabela" and irma == ("tabela",) and not re.fullmatch(r"[|:\-\s]+", normais[i]):
                bloco = sum(1 for j in range(i + 1) if not normais[j].startswith("|"))
                if ("tabela", bloco) == assinatura:
                    problemas.append("Etapa sem tempo explícito.")
        return problemas

    def somar(sequencia):
        problemas = [p for e in sequencia for p in e["problemas"]] + problemas_estruturais(sequencia)
        com_faixa = ["faixa" in e for e in sequencia]
        if any(com_faixa) and not all(com_faixa):
            return None, ["Tabela mistura faixas e durações."]
        if all(com_faixa):
            faixas = [e["faixa"] for e in sequencia]
            if any(fim <= inicio for inicio, fim in faixas) or any(b[0] != a[1] for a, b in zip(faixas, faixas[1:])):
                return None, ["Faixas de horário não contíguas."]
            for e in sequencia:
                e["minutos"] = e["faixa"][1] - e["faixa"][0]
        if problemas:
            return None, problemas
        return float(sum(Decimal(str(e["minutos"])) for e in sequencia)), []

    avaliadas = [(s, *somar(s)) for s in sequencias]

    def etapa_pai(sequencia):
        inicio, fim = sequencia[0]["indice"], sequencia[-1]["indice"]
        for outra, _, _ in avaliadas:
            if outra is sequencia:
                continue
            fronteiras = [e["indice"] for e in outra] + [fim_da_sequencia(outra)]
            for posicao, etapa in enumerate(outra):
                if posicao == len(outra) - 1 and outra[0]["assinatura"][0] != "cabecalho":
                    continue  # a última etapa de lista, negrito ou tabela não tem fim delimitado
                if fronteiras[posicao] < inicio and fim < fronteiras[posicao + 1]:
                    return outra, etapa
        return None

    somas = {id(s): soma for s, soma, _ in avaliadas}
    principais, motivos = [], []
    for sequencia, soma, problemas in avaliadas:
        pai = etapa_pai(sequencia)
        if pai is None:
            principais.append((sequencia, soma, problemas))
        elif soma is not None and soma == somas[id(pai[0])]:
            principais.append((sequencia, soma, problemas))  # resumo concordante do cronograma inteiro
        elif soma is not None and pai[1]["minutos"] is not None and soma > pai[1]["minutos"]:
            motivos.append("Subetapas excedem o tempo da etapa; hierarquia ambígua.")

    soma = None
    if motivos:
        motivo = "; ".join(dict.fromkeys(motivos))
    elif not principais:
        motivo = "Cronograma não identificado de forma inequívoca."
    elif any(s is None for _, s, _ in principais):
        motivo = "; ".join(dict.fromkeys(p for _, s, ps in principais if s is None for p in ps))
    elif len({s for _, s, _ in principais}) > 1:
        motivo = "Cronogramas de primeiro nível com somas diferentes."
    else:
        soma = principais[0][1]
        motivo = "Etapas temporizadas explícitas" + (" (cronogramas concordantes)." if len(principais) > 1 else ".")

    divergencia_total = any(t["minutos"] != alvo for t in totais)
    estado = "nao_verificavel"
    if divergencia_total or (soma is not None and soma != alvo):
        estado = "divergente"
    elif soma is not None:
        estado = "consistente"
    return {
        "versao": VERSAO,
        "alvo_minutos": alvo,
        "totais_declarados_minutos": [t["minutos"] for t in totais],
        "evidencias_totais": [t["trecho"] for t in totais],
        "estado_total_declarado": "divergente" if divergencia_total else "consistente" if totais else "nao_verificavel",
        "blocos_considerados": [{"minutos": e["minutos"], "trecho": e["trecho"]} for e in principais[0][0]] if soma is not None else [],
        "cronogramas_primeiro_nivel": [{"etapas": len(s), "soma_minutos": sm} for s, sm, _ in principais],
        "soma_minutos": soma,
        "estado_soma": "verificavel" if soma is not None else "nao_verificavel",
        "diferenca_alvo_minutos": soma - alvo if soma is not None else None,
        "estado": estado,
        "motivo": motivo,
    }
