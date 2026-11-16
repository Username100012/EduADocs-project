"""Extração temporal conservadora, sem usar LLM ou executar conteúdo do plano."""

import re
import unicodedata
from decimal import Decimal


VERSAO = "temporal-conservador-v1"
NUMERO = r"\d+(?:[.,]\d+)?"
TEMPO = re.compile(rf"(?<![\d.,])({NUMERO})\s*(?:minutos?|mins?\b)", re.I)
TOTAL = re.compile(
    rf"(?:^\s*(?:[|#*]\s*)*(?:dura[çc][ãa]o(?:\s+(?:total|da\s+aula))?|tempo\s+total|total(?:\s+da\s+aula)?)"
    rf"|\baula\b[^\d\n]{{0,70}}(?:dura[çc][ãa]o(?:\s+total)?|ter[aá]))"
    rf"[^\d\n]{{0,30}}({NUMERO})\s*(?:minutos?|mins?\b)", re.I
)


def normalizar(texto):
    return "".join(
        letra for letra in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(letra) != "Mn"
    )


def verificar_duracao(texto, alvo=50):
    linhas = texto.splitlines()
    totais = [
        {"minutos": float(item.group(1).replace(",", ".")), "trecho": linha}
        for linha in linhas for item in TOTAL.finditer(linha)
    ]
    cabecalhos = [
        indice for indice, linha in enumerate(linhas)
        if re.match(
            r"^(?:#{1,6}\s*)?(?:\*\*)?(?:\d+[.)]\s*)?"
            r"(?:cronograma|fluxo da aula|etapas da aula|sequencia didatica|"
            r"desenvolvimento da aula|roteiro da aula)\b", normalizar(linha.strip())
        )
    ]
    motivo = "Cronograma não identificado de forma inequívoca."
    blocos = []
    soma = None
    if len(cabecalhos) == 1:
        inicio = cabecalhos[0]
        fim = len(linhas)
        nivel = len(re.match(r"^\s*(#*)", linhas[inicio]).group(1))
        for indice in range(inicio + 1, len(linhas)):
            linha = linhas[indice].strip()
            heading = re.match(r"^(#{1,6})\s+", linha)
            secao = re.match(
                r"^(?:\*\*)?(?:\d+[.)]\s*)?(?:avaliacao|materiais|recursos|"
                r"referencias|objetivos|adaptacoes|extensao|atividade de extensao)\b",
                normalizar(linha),
            )
            secao_sem_tempo = secao and not TEMPO.search(linha) and not re.match(r"^(?:\d+[.)]\s+|[-*+]\s+)", linha)
            if (heading and nivel and len(heading.group(1)) <= nivel) or secao_sem_tempo:
                fim = indice
                break
        candidatas = linhas[inicio + 1:fim]
        problemas = []
        formato = None
        recuo = None
        tabela_minutos = any(re.search(r"\|.*(?:tempo|duracao).*min", normalizar(linha)) for linha in candidatas)
        for linha in candidatas:
            limpa = linha.strip()
            if not limpa:
                continue
            normal = normalizar(limpa)
            if re.fullmatch(r"[|:\-\s]+", limpa):
                continue
            if "|" in limpa and re.search(r"\b(etapa|tempo|duracao|atividade)\b", normal) and not TEMPO.search(limpa):
                continue
            if TOTAL.search(limpa):
                continue
            if re.search(r"\b(opcional|alternativa|simultane\w*|extraclasse|por grupo|por dupla|cada grupo|cada dupla)\b", normal):
                problemas.append("Há alternativa, simultaneidade ou tempo por grupo no cronograma.")
            if re.search(rf"{NUMERO}\s*(?:[-–—]|a|ate)\s*{NUMERO}\s*(?:min|h\b)", normal) or re.search(r"\d\s*[x×]\s*\d", normal):
                problemas.append("Intervalo temporal ou multiplicação requer interpretação.")
            if re.search(rf"(?<!\w)[-−]\s*{NUMERO}\s*min", normal):
                problemas.append("Tempo negativo ou marcador temporal sem atividade inequívoca.")
            tabela = limpa.startswith("|")
            lista = re.match(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)", linha)
            tempos = list(TEMPO.finditer(limpa))
            valor = None
            if tabela and tabela_minutos and not tempos:
                celulas = [celula.strip() for celula in limpa.strip("|").split("|")]
                numericas = [celula for celula in celulas if re.fullmatch(NUMERO, celula)]
                if len(numericas) == 1:
                    valor = float(numericas[0].replace(",", "."))
            elif len(tempos) == 1:
                valor = float(tempos[0].group(1).replace(",", "."))
            if valor is None:
                problemas.append("Etapa sem tempo explícito ou com mais de um tempo.")
                continue
            if not tabela and not lista:
                problemas.append("Etapa fora de lista ou tabela inequívoca.")
            marcador = "cabecalho" + str(len(re.match(r"^#+", limpa).group(0))) if limpa.startswith("#") else "numerada" if re.match(r"^\d+[.)]", limpa) else "marcada"
            atual = "tabela" if tabela else "lista_" + marcador
            indentacao = len(linha) - len(linha.lstrip())
            if formato is not None and formato != atual:
                problemas.append("Mistura de formatos no cronograma.")
            if recuo is not None and not tabela and indentacao != recuo:
                problemas.append("Hierarquia de etapas ambígua; não somar pais e filhos.")
            formato, recuo = atual, indentacao
            blocos.append({"minutos": valor, "trecho": linha})
        fora = "\n".join(linhas[:inicio] + linhas[fim:])
        fora_sem_total = "\n".join(TOTAL.sub("", linha) for linha in fora.splitlines())
        if TEMPO.search(fora_sem_total):
            problemas.append("Há outros tempos fora do cronograma selecionado.")
        if blocos and not problemas:
            soma = float(sum(Decimal(str(bloco["minutos"])) for bloco in blocos))
            motivo = "Blocos explícitos em lista ou tabela, sem hierarquia ou ambiguidade detectada."
        else:
            motivo = "; ".join(dict.fromkeys(problemas)) or "Não há blocos temporizados."
    elif len(cabecalhos) > 1:
        motivo = "Mais de um cronograma identificado."
    divergencia_total = any(item["minutos"] != alvo for item in totais)
    estado = "nao_verificavel"
    if divergencia_total or (soma is not None and soma != alvo):
        estado = "divergente"
    elif soma is not None:
        estado = "consistente"
    return {
        "versao": VERSAO,
        "alvo_minutos": alvo,
        "totais_declarados_minutos": [item["minutos"] for item in totais],
        "evidencias_totais": [item["trecho"] for item in totais],
        "estado_total_declarado": "divergente" if divergencia_total else "consistente" if totais else "nao_verificavel",
        "blocos_considerados": blocos,
        "soma_minutos": soma,
        "estado_soma": "verificavel" if soma is not None else "nao_verificavel",
        "diferenca_alvo_minutos": soma - alvo if soma is not None else None,
        "estado": estado,
        "motivo": motivo,
    }
