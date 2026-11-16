# Preparação dos prompts C1/C2 — graduação em Computação

Esta etapa contém 12 fichas e 24 prompts, sem gerações, julgamentos ou chamadas
às APIs. É uma preparação nova, separada do protocolo e dos resultados anteriores.
Não altera o catálogo antigo, não inclui C0 e não escolhe modelos geradores.

## Artefatos

- `../../topicos.yaml`: fichas, referências e decisões de elaboração.
- `../../scripts/preparar_prompts_c1_c2.py`: montagem e validação local.
- `prompts/`: arquivos UTF-8, dois por tópico, sem cabeçalhos externos ao prompt.
- `validacao.json`: verificações por par e hashes dos arquivos efetivamente lidos.
- `../../tests/test_preparar_prompts_c1_c2.py`: testes de regressão.

## Referências e decisões

As fontes e seus localizadores estão registrados por tópico no YAML:

| Conteúdos | Referencial SBC (2017) | Ementa verificável |
| --- | --- | --- |
| Condicionais, repetição, listas e funções | C.1.3, p. 18 | UFC, Fundamentos de Programação, PPC 2022, p. 113 |
| SELECT/WHERE, LEFT JOIN, GROUP BY e entidade-relacionamento | C.2.10, p. 22 | USP, SCC0240, versão histórica 3, vigente de 2012 a 2022 |
| Requisitos e casos de uso | C.2.7, p. 22 | UFSC, INE5417-04208A, 2024/1 |
| Testes unitários | C.2.8, p. 22 | PUC-Rio, INF1041 |
| Refatoração | C.2.8, p. 22 | UFSCar, Engenharia de Software 2, PPC com capa de 2024, p. 129 |

As fontes sustentam a pertinência curricular dos conteúdos, não a validade de um
ground truth. A ementa da USP inclui SQL, mas não enumera individualmente os
comandos selecionados: esses recortes são decisões do experimento. A duração de
50 minutos, os objetivos observáveis, os cenários, a metodologia, os materiais e
as evidências de avaliação também são autorais, não prescrições dessas entidades.
A adequação temporal das atividades não foi validada empiricamente.

## Contraste controlado

Ambos os prompts recebem a mesma introdução e as mesmas sete frases, diretamente
da mesma ficha, nesta ordem: tópico, nível de ensino, objetivo de aprendizagem,
duração, metodologia, materiais e avaliação. C1 é um parágrafo único. C2 acrescenta
somente rótulos e quebras de linha, sem instrução adicional de conformidade.
Ambos terminam literalmente na frase da avaliação. Metadados não entram no prompt.

O validador remove os sete rótulos de C2 em posições determinadas e substitui
quebras de linha por espaços, sem alterar palavras ou colapsar espaços internos.
O resultado deve ser idêntico a C1. Também compara cada prompt com a ficha,
impedindo que uma mesma alteração indevida nos dois prompts passe despercebida.
Essa identidade verifica o conteúdo textual compartilhado; não garante que o
modelo atribua a mesma saliência às informações após a alteração da apresentação.

## Reprodução local

Na raiz do projeto, com o ambiente Python já ativado, inclusive no PowerShell:

```console
python scripts/preparar_prompts_c1_c2.py
python scripts/preparar_prompts_c1_c2.py --verificar
python -m unittest discover -s tests -p test_preparar_prompts_c1_c2.py -v
```

Requer apenas a biblioteca padrão e PyYAML, já presente em `requirements.txt`.
Nenhuma chave ou credencial é necessária. A geração regrava os 24 TXT previstos;
`--verificar` apenas lê e confere, sem corrigir arquivos alterados nem regravar o
relatório salvo. O relatório é determinístico e não contém dados do ambiente.
