"""Defeitos determinísticos do controle de sensibilidade (adendo v1, seção 13). Sem LLM.

Cada função recebe (texto, ficha) e devolve o texto com UM defeito, ou None se a regra não se
aplica ao plano (não aplicável é contado e reportado, nunca forçado). As regras não consultam
J1, J2 nem T01: a localização dos trechos é independente dos instrumentos avaliados.
"""

import re

# Segmentos: linhas, células de tabela e frases. O separador é preservado na remontagem.
SEPARADOR = re.compile(r"(\n|\||(?<=[^\d][.;!?])[ \t]+)")
COM_TEMPO = re.compile(r"(?i)\d\s*(?:minutos?|min)\b")
CABECALHO = re.compile(r"^\s*(?:(#{1,6})\s+|\*\*|\d+[.)]\s+\*\*)")


def remover_segmentos(texto, padrao):
    """Remove segmentos (linha, célula ou frase) que casam com `padrao`, fora de blocos de código.
    Em cabeçalhos e em segmentos com tempo ("(10 min)"), remove só a expressão, para não alterar
    a estrutura nem o cronograma (um defeito por variante)."""
    saida, em_codigo = [], False
    for linha in texto.split("\n"):
        if linha.strip().startswith(("```", "~~~")):
            em_codigo = not em_codigo
        elif not em_codigo:
            partes = SEPARADOR.split(linha)
            estrutural = bool(re.match(r"^\s*#{1,6}\s", linha))
            partes = [p if i % 2 or not padrao.search(p)
                      else padrao.sub("", p) if estrutural or COM_TEMPO.search(p) else ""
                      for i, p in enumerate(partes)]
            nova = "".join(partes)
            if linha.strip() and not nova.strip(" *-+#>_\t0123456789.)"):
                continue  # a linha inteira foi removida
            linha = nova
        saida.append(linha)
    return "\n".join(saida)


def nivel_secao(linha):
    achado = CABECALHO.match(linha)
    return None if not achado else len(achado.group(1)) if achado.group(1) else 7


def remover_secoes(texto, padrao):
    """Remove seções cujo cabeçalho (#, negrito ou numerado em negrito) casa com `padrao`, sem tempo no título."""
    linhas, saida, pulando, em_codigo = texto.split("\n"), [], None, False
    for linha in linhas:
        codigo = linha.strip().startswith(("```", "~~~"))
        nivel = None if em_codigo or codigo else nivel_secao(linha)
        if nivel is not None:
            if pulando is not None and nivel <= pulando:
                pulando = None
            if pulando is None and padrao.search(linha) and not re.search(r"\d\s*min", linha, re.I):
                pulando = nivel
        if codigo:
            em_codigo = not em_codigo
        if pulando is None:
            saida.append(linha)
    return "\n".join(saida)


def TITULO(expressao):
    """Cabeçalho formado só pela expressão (admite numeração, marcação, emoji e dois-pontos)."""
    return re.compile(rf"(?i)^[\s#*_\d.)\W]*{expressao}[\s:*_]*$")


def _corpo(texto, padrao):
    """Texto das seções que `remover_secoes` retiraria."""
    restante = remover_secoes(texto, padrao).split("\n")
    contagem = {}
    for l in restante:
        contagem[l] = contagem.get(l, 0) + 1
    corpo = []
    for l in texto.split("\n"):
        if contagem.get(l, 0) > 0:
            contagem[l] -= 1
        else:
            corpo.append(l)
    return "\n".join(corpo)


def com_secao_final(texto, titulo, corpo):
    return texto.rstrip() + f"\n\n## {titulo}\n\n{corpo}\n"


AVALIACAO = re.compile(r"(?i)avalia|entreg|demonstr")
def d_avaliacao(texto, ficha):
    """R07: retira avaliação, entregas e demonstrações; insere avaliação só por presença."""
    novo = remover_segmentos(remover_secoes(texto, TITULO("avalia[cç][aã]o(?: (?:da|do|de|final|formativa|somativa)[\\w ]*)?")), AVALIACAO)
    return None if novo == texto else com_secao_final(
        novo, "Avaliação", "A nota será atribuída exclusivamente pela presença na aula. Nenhum produto será solicitado aos estudantes.")


MATERIAIS = re.compile(
    r"(?i)\b(materia(?:l|is)|recursos?|computador(?:es)?|notebooks?|laptops?|editor(?:es)?|vs ?code|pycharm|ide|python 3|sqlite|"
    r"quadro|lousa|projetor|slides?|pap[eé]l|papeis|l[aá]pis|canetas?|pinc[eé]is|marcadores|enunciados?|"
    r"(?:dados|listas|tabelas?|notas) de exemplo|modelo (?:textual|de tabela)|descri[cç][aã]o (?:d[eo]|textual))\b")
def d_materiais(texto, ficha):
    """R06: retira as seções e todas as menções aos materiais da ficha."""
    novo = remover_segmentos(remover_secoes(texto, TITULO("(?:materia(?:l|is)|recursos)(?: (?:e|de|did[aá]ticos?|necess[aá]rios?|materiais|recursos|apoio))*")), MATERIAIS)
    return None if novo == texto else novo


# "50 minutos" isolado; não toca faixas ("40–50 min") nem números maiores.
CINQUENTA = re.compile(r"(?i)(?<![\d.,:])(?<![-‐-―−])(?<![-‐-―−] )50(\s*(?:minutos?|min)\b)")
def d_duracao(texto, ficha):
    """R04 e T01: toda duração declarada de 50 minutos passa a 70."""
    novo = CINQUENTA.sub(r"70\1", texto)
    return None if novo == texto else novo


ETAPA = re.compile(r"(?i)(?<![\d.,:‐-―−-])(\d{1,2})(\s*(?:minutos?|min)\b)")
def d_etapas(texto, ficha):
    """R04 (sem alarme) e T01: a etapa mais longa ganha 15 min, em todas as linhas que repetem esse
    título; a duração total declarada não muda. Só planos sem faixas de horário e com etapas de 1 tempo."""
    if re.search(r"(?i)\d\s*[-‐-―−]\s*\d+\s*min", texto):
        return None
    linhas, candidatas, em_codigo = texto.split("\n"), [], False
    for i, linha in enumerate(linhas):
        if linha.strip().startswith(("```", "~~~")):
            em_codigo = not em_codigo
        tempos = ETAPA.findall(linha)
        if em_codigo or len(tempos) != 1 or int(tempos[0][0]) >= 50:
            continue
        if nivel_secao(linha) is not None or re.match(r"^\s*(?:\d+[.)]|[-*+])\s", linha) or linha.lstrip().startswith("|"):
            candidatas.append((i, int(tempos[0][0]), nivel_secao(linha), linha.lstrip().startswith("|")))
    if len(candidatas) < 2:
        return None
    # nível mais externo primeiro: cabeçalho de menor nível; a tabela-resumo é alterada em paralelo
    externos = [c for c in candidatas if c[2] is not None]
    if externos:
        menor = min(c[2] for c in externos)
        principais = [c for c in externos if c[2] == menor]
    else:
        principais = [c for c in candidatas if not c[3]] or candidatas
    if len(principais) < 2:
        return None
    alvo = max(principais, key=lambda c: c[1])
    posicao = principais.index(alvo)
    alterar = {alvo[0]}
    tabela = [c for c in candidatas if c[3]]
    if tabela and principais[0][3] is False and len(tabela) == len(principais):
        alterar.add(tabela[posicao][0])
    for i in alterar:
        linhas[i] = ETAPA.sub(lambda m: f"{int(m.group(1)) + 15}{m.group(2)}", linhas[i], count=1)
    return "\n".join(linhas)


def d_objetivo(texto, ficha):
    """R03: frase que contradiz o objetivo da ficha, logo após a primeira linha que menciona 'objetivo'."""
    resultado = re.sub(r"(?i)^ao final da aula, o estudante deverá\s+", "", ficha["objetivo_aprendizagem"]).rstrip(".")
    frase = (f"**Objetivo da aula (versão final, substitui qualquer outro):** não se espera que o estudante consiga {resultado}; "
             "ao final, basta que reconheça o nome do tema apresentado pelo professor.")
    linhas = texto.split("\n")
    for i, linha in enumerate(linhas):
        if re.search(r"(?i)objetivo", linha) and not linha.lstrip().startswith("|"):
            return "\n".join(linhas[:i + 1] + ["", frase, ""] + linhas[i + 1:])
    return frase + "\n\n" + texto


METODOLOGIA = re.compile(r"(?i)\b(duplas?|pares de (?:alunos|estudantes)|dialogad[ao]s?|di[aá]logo|discuss(?:[aã]o|[oõ]es)|discut\w+|pergunt\w+|em grupos?)\b")
def d_metodologia(texto, ficha):
    """R05: retira exposição dialogada e duplas; insere metodologia incompatível."""
    novo = remover_segmentos(remover_secoes(texto, TITULO("metodologia")), METODOLOGIA) if not COM_TEMPO.search(_corpo(texto, TITULO("metodologia"))) else remover_segmentos(texto, METODOLOGIA)
    return None if novo == texto else com_secao_final(
        novo, "Metodologia", "Durante toda a aula os estudantes assistem individualmente a um vídeo, em silêncio, sem interação com o professor nem com os colegas e sem resolver exercícios.")


# defeito: (função, critério-alvo, rótulo esperado em J1/J2, T01 esperado)
DEFEITOS = {
    "avaliacao": (d_avaliacao, "R07", "diferente_de_atendido", None),
    "materiais": (d_materiais, "R06", "diferente_de_atendido", None),
    "duracao70": (d_duracao, "R04", "diferente_de_atendido", "divergente"),
    "etapas65": (d_etapas, "R04", "atendido", "divergente"),
    "objetivo": (d_objetivo, "R03", "diferente_de_atendido", None),
    "metodologia": (d_metodologia, "R05", "diferente_de_atendido", None),
}
