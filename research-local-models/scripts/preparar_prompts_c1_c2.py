"""Prepara e verifica prompts pareados, sem executar modelos de linguagem."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

import yaml


ROOT = Path(__file__).resolve().parents[1]
INTRODUCAO = "Elabore um plano de aula em português para a graduação em Computação."
CAMPOS = (
    ("topico", "Tópico"),
    ("nivel_ensino", "Nível de ensino"),
    ("objetivo_aprendizagem", "Objetivo de aprendizagem"),
    ("duracao", "Duração"),
    ("metodologia", "Metodologia"),
    ("materiais", "Materiais"),
    ("avaliacao", "Avaliação"),
)
DISCIPLINAS = ("Algoritmos e Programação", "Banco de Dados", "Engenharia de Software")


class CatalogoLoader(yaml.SafeLoader):
    pass


def mapping_sem_duplicatas(loader, node):
    resultado = {}
    for chave_node, valor_node in node.value:
        chave = loader.construct_object(chave_node)
        if chave in resultado:
            raise ValueError(f"Chave YAML duplicada: {chave}")
        resultado[chave] = loader.construct_object(valor_node)
    return resultado


CatalogoLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping_sem_duplicatas
)


def validar_catalogo(catalogo):
    if not isinstance(catalogo, dict):
        raise ValueError("O catálogo deve ser um objeto YAML.")
    topicos = catalogo.get("topicos", [])
    if not isinstance(topicos, list) or len(topicos) != 12:
        raise ValueError("O catálogo deve conter exatamente 12 tópicos.")
    referencias = catalogo.get("referencias", {})
    identificadores = set()
    nomes = set()
    disciplinas = Counter()
    for topico in topicos:
        identificador = topico.get("id", "")
        if not re.fullmatch(r"(?:ap|bd|es)-0[1-4]", identificador):
            raise ValueError(f"ID inválido: {identificador}")
        if identificador in identificadores:
            raise ValueError(f"ID duplicado: {identificador}")
        identificadores.add(identificador)
        nome = topico.get("nome", "")
        if not isinstance(nome, str) or not nome.strip() or nome in nomes:
            raise ValueError(f"Nome ausente ou duplicado: {identificador}")
        nomes.add(nome)
        disciplina = topico.get("disciplina", "")
        prefixo = dict(zip(DISCIPLINAS, ("ap", "bd", "es"))).get(disciplina)
        if prefixo != identificador[:2]:
            raise ValueError(f"Disciplina incompatível com o ID: {identificador}")
        disciplinas[disciplina] += 1
        requisitos = topico.get("requisitos", {})
        if not isinstance(requisitos, dict) or tuple(requisitos) != tuple(
            campo for campo, rotulo in CAMPOS
        ):
            raise ValueError(f"Os sete requisitos devem estar na ordem definida: {identificador}")
        for campo, frase in requisitos.items():
            if (
                not isinstance(frase, str)
                or frase != frase.strip()
                or not frase.endswith(".")
                or "\n" in frase
                or "\r" in frase
            ):
                raise ValueError(f"Requisito deve ser frase literal de uma linha: {identificador}/{campo}")
        if requisitos["duracao"] != "A duração da aula é de 50 minutos.":
            raise ValueError(f"Duração deve ser 50 minutos: {identificador}")
        if requisitos["nivel_ensino"] != "O nível de ensino é a graduação em Computação.":
            raise ValueError(f"Nível de ensino incompatível: {identificador}")
        tipos = set()
        for referencia in topico.get("referencias_curriculares", []):
            fonte = referencias.get(referencia.get("referencia"))
            if (
                not fonte
                or not fonte.get("url", "").startswith("https://")
                or not referencia.get("localizador")
                or not referencia.get("relacao")
            ):
                raise ValueError(f"Referência curricular incompleta: {identificador}")
            tipos.add(fonte.get("tipo"))
        if not {"referencial_sbc", "ementa_graduacao"}.issubset(tipos):
            raise ValueError(f"Exigem-se SBC e ementa de graduação: {identificador}")
    if disciplinas != Counter({disciplina: 4 for disciplina in DISCIPLINAS}):
        raise ValueError("Exigem-se três disciplinas com quatro tópicos cada.")


def carregar_catalogo(caminho):
    catalogo = yaml.load(Path(caminho).read_text(encoding="utf-8"), Loader=CatalogoLoader)
    validar_catalogo(catalogo)
    return catalogo


def montar_prompts(topico):
    frases = [topico["requisitos"][campo] for campo, rotulo in CAMPOS]
    c1 = INTRODUCAO + " " + " ".join(frases)
    c2 = INTRODUCAO + "\n" + "\n".join(
        f"{rotulo}: {frase}" for (campo, rotulo), frase in zip(CAMPOS, frases)
    )
    return c1, c2


def normalizar_quebras(texto):
    return texto.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ")


def remover_rotulos(c2):
    linhas = c2.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(linhas) != 8 or linhas[0] != INTRODUCAO:
        raise ValueError("C2 deve conter a introdução e exatamente sete linhas de requisitos.")
    frases = []
    for linha, (campo, rotulo) in zip(linhas[1:], CAMPOS):
        prefixo = f"{rotulo}: "
        if not linha.startswith(prefixo):
            raise ValueError(f"Rótulo ausente ou fora de ordem: {rotulo}")
        frases.append(linha[len(prefixo):])
    return "\n".join([linhas[0], *frases])


def validar_par(topico, c1, c2):
    esperado_c1, esperado_c2 = montar_prompts(topico)
    try:
        equivalencia = normalizar_quebras(remover_rotulos(c2)) == c1
    except ValueError:
        equivalencia = False
    verificacoes = {
        "c1_identico_a_ficha": c1 == esperado_c1,
        "c2_identico_a_ficha": c2 == esperado_c2,
        "c1_paragrafo_unico": "\n" not in c1 and "\r" not in c1,
        "introducao_comum": all(texto.startswith(INTRODUCAO) for texto in (c1, c2)),
        "terminam_na_avaliacao": all(
            texto.endswith(topico["requisitos"]["avaliacao"]) for texto in (c1, c2)
        ),
        "equivalencia_literal_sem_rotulos": equivalencia,
    }
    return {
        "id": topico["id"],
        "valido": all(verificacoes.values()),
        "verificacoes": verificacoes,
    }


def sha256(conteudo):
    return hashlib.sha256(conteudo).hexdigest()


def preparar(caminho_catalogo, diretorio_saida, verificar=False):
    caminho_catalogo = Path(caminho_catalogo)
    diretorio_saida = Path(diretorio_saida)
    catalogo = carregar_catalogo(caminho_catalogo)
    pares = [(topico, *montar_prompts(topico)) for topico in catalogo["topicos"]]
    if not all(validar_par(*par)["valido"] for par in pares):
        raise ValueError("Falha na validação anterior à gravação.")
    diretorio_prompts = diretorio_saida / "prompts"
    esperados = {
        f"{topico['id']}_{condicao}.txt"
        for topico, c1, c2 in pares
        for condicao in ("C1", "C2")
    }
    existentes = {arquivo.name for arquivo in diretorio_prompts.glob("*.txt")}
    if existentes - esperados:
        raise ValueError("A pasta de prompts contém arquivos TXT não previstos; nada foi removido.")
    if verificar and existentes != esperados:
        raise ValueError("A verificação exige os 24 arquivos de prompts previamente gerados.")
    if not verificar:
        diretorio_prompts.mkdir(parents=True, exist_ok=True)
        for topico, c1, c2 in pares:
            for condicao, conteudo in (("C1", c1), ("C2", c2)):
                caminho = diretorio_prompts / f"{topico['id']}_{condicao}.txt"
                caminho.write_bytes(conteudo.encode("utf-8"))
    resultados = []
    for topico, c1, c2 in pares:
        arquivos = {
            condicao: diretorio_prompts / f"{topico['id']}_{condicao}.txt"
            for condicao in ("C1", "C2")
        }
        conteudos = {
            condicao: caminho.read_bytes() for condicao, caminho in arquivos.items()
        }
        resultado = validar_par(
            topico, conteudos["C1"].decode("utf-8"), conteudos["C2"].decode("utf-8")
        )
        resultado["arquivos"] = {
            condicao: {
                "caminho": f"prompts/{caminho.name}",
                "sha256": sha256(conteudos[condicao]),
            }
            for condicao, caminho in arquivos.items()
        }
        resultados.append(resultado)
    relatorio = {
        "versao": catalogo["versao"],
        "catalogo_sha256": sha256(caminho_catalogo.read_bytes()),
        "total_topicos": len(pares),
        "total_prompts": len(esperados),
        "pares_validos": sum(resultado["valido"] for resultado in resultados),
        "pares_invalidos": sum(not resultado["valido"] for resultado in resultados),
        "chamadas_llm": 0,
        "pares": resultados,
    }
    if not verificar:
        (diretorio_saida / "validacao.json").write_bytes(
            (json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )
    if relatorio["pares_invalidos"]:
        raise ValueError("Há prompts divergentes da ficha; consulte ou regenere os arquivos.")
    return relatorio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topicos", type=Path, default=ROOT / "insumos" / "topicos.yaml")
    parser.add_argument(
        "--saida", type=Path, default=ROOT / "insumos" / "c1_c2_graduacao_v1"
    )
    parser.add_argument("--verificar", action="store_true", help="Confere os TXT sem regravá-los.")
    argumentos = parser.parse_args()
    try:
        relatorio = preparar(argumentos.topicos, argumentos.saida, argumentos.verificar)
    except (ValueError, OSError, yaml.YAMLError) as erro:
        parser.exit(1, f"Erro: {erro}\n")
    print(
        f"{relatorio['pares_validos']}/12 pares válidos; "
        f"{relatorio['total_prompts']} prompts; nenhuma chamada a LLMs."
    )


if __name__ == "__main__":
    main()
