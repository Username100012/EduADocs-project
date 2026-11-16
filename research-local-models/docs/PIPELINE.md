# Pipeline C1/C2: execução independente e retomável

## Escopo

Implementação nova, separada dos scripts e resultados históricos. Reutiliza
`topicos.yaml`, os 24 TXT validados, `manual_avaliacao.md` e `rubrica.yaml`, sem
alterá-los. Configuração única: `experiments/c1_c2_pipeline.yaml`.

São **720 vagas**: dez tags exatas × 12 tópicos × C1/C2 × três repetições.
Cada repetição tem uma semente distinta; C1/C2 do mesmo modelo/tópico/repetição
recebem a mesma semente. A ordem dos pares é determinística; a condição que vem
primeiro alterna, com 180 pares iniciados por C1 e 180 por C2. As execuções são
sequenciais, agrupadas por modelo para evitar trocas desnecessárias na memória.

As sementes são enviadas em `options.seed`. Isso não comprova determinismo entre
hardware, versões, modelos ou condições. Não há remoção automática de parâmetros,
mudança de modelo ou nova semente quando uma tentativa falha. `think` é omitido:
vale o comportamento padrão do modelo, cuja configuração de `/api/show` é salva.
O piloto ainda deve confirmar compatibilidade, contexto e limite de saída.

## Comandos: Windows/PowerShell ou Linux

Execute na raiz do repositório, com o ambiente Python do projeto ativado. Utiliza
dependências já presentes: PyYAML, requests, filelock e jsonschema. Não precisa
instalar SDK OpenAI adicional; os adaptadores usam HTTP explícito.

### Ensaio inteiramente simulado

```console
python scripts/experimento_c1_c2.py preparar
python scripts/experimento_c1_c2.py gerar --limite 2
python scripts/experimento_c1_c2.py verificar
python scripts/experimento_c1_c2.py julgar --julgadora J1
python scripts/experimento_c1_c2.py julgar --julgadora J2
python scripts/experimento_c1_c2.py status
```

Todos os comandos acima são **simulados** por padrão e não abrem conexões HTTP.
J2 só julga planos disponíveis da amostra fixa; pode executar zero tarefas neste
ensaio de dois planos. Os textos e rótulos simulados não são resultados científicos.
Omitir `--limite` processa todas as pendências elegíveis uma vez naquele comando.

### Simular falha e retomada

```console
python scripts/experimento_c1_c2.py gerar --modelo llama3.2:1b --topico bd-02 --cenarios experiments/c1_c2_cenarios_simulados.json
python scripts/experimento_c1_c2.py gerar --modelo llama3.2:1b --topico bd-02 --cenarios experiments/c1_c2_cenarios_simulados.json
python scripts/experimento_c1_c2.py julgar --julgadora J1 --modelo llama3.2:1b --topico bd-02 --cenarios experiments/c1_c2_cenarios_simulados.json
python scripts/experimento_c1_c2.py julgar --julgadora J1 --modelo llama3.2:1b --topico bd-02 --cenarios experiments/c1_c2_cenarios_simulados.json
```

Em uma pasta de simulação ainda sem essas tarefas, o primeiro comando deixa uma
vaga pendente por timeout; o segundo entrega só a pendente. O primeiro julgamento
do plano-alvo contém citação inválida; o seguinte tenta novamente, sem repetir
os julgamentos já válidos. Os testes usam pastas temporárias e também cobrem
resposta vazia, ausência de plano, erro, interrupção, JSON inválido, IDs incorretos
e truncamento. Usar cenários depois de completar suas vagas não as reabre.

### Preparação do piloto real: sem chamar modelos

```console
python scripts/experimento_c1_c2.py preparar --modo real
```

Esse comando grava a fila e os 60 pares selecionados **antes da coleta**, sem
consultar Ollama ou APIs. Não instala modelos. Não altera nem usa credenciais.

**Somente após confirmar o piloto**, instale as tags desejadas no Ollama e defina
as variáveis de ambiente na sessão do terminal. Não coloque chaves no YAML:

```powershell
$env:OPENAI_API_KEY = "SUA_CHAVE_OPENAI"
$env:GEMINI_API_KEY = "SUA_CHAVE_GOOGLE"
```

Os comandos seguintes **fazem chamadas reais** e não foram executados nesta entrega:

```console
python scripts/experimento_c1_c2.py gerar --modo real --autorizar-chamadas-reais --somente-amostra-j2 --limite 2
python scripts/experimento_c1_c2.py verificar --modo real
python scripts/experimento_c1_c2.py julgar --modo real --autorizar-chamadas-reais --julgadora J1 --limite 2
python scripts/experimento_c1_c2.py julgar --modo real --autorizar-chamadas-reais --julgadora J2 --limite 2
python scripts/experimento_c1_c2.py status --modo real
```

Sem a autorização explícita, `gerar` e `julgar` no modo real falham antes de
acessar serviços. Não há teste de disponibilidade nem chamadas pagas implícitas.
A disponibilidade das tags e dos dois modelos julgadores **não foi confirmada**.
Depois do piloto, ajustes de parâmetros exigem outro `diretorio_dados`; não se
misturam configurações nem resultados de piloto e coleta principal.

## Estados, retentativas e proteção contra duplicatas

- SQLite é a fonte de verdade. Uma vaga recebe no máximo um plano; um plano
  recebe no máximo um julgamento válido por julgadora, por restrição `UNIQUE`.
- Uma tentativa é gravada e confirmada **antes** da chamada. O resultado e a
  ocupação da vaga são confirmados na mesma transação. Todas as tentativas ficam
  preservadas com seu número, configuração, requisição, resposta bruta e erro.
- Timeout, erro de execução, resposta vazia ou ausência operacional de plano
  mantêm a vaga pendente. Cada comando tenta cada pendência elegível no máximo
  uma vez; repetir o comando é a retentativa, com os mesmos parâmetros.
- O primeiro texto reconhecível como plano ocupa a vaga, mesmo incompleto,
  fora dos requisitos ou terminado por limite de tokens. Não se seleciona uma
  versão melhor. O motivo de término permanece nos metadados.
- A detecção de ausência é uma heurística operacional versionada: identifica
  vazios, recusas/pedidos explícitos de informação sem plano, títulos isolados
  e texto sem marcadores de planejamento. Não exige sete seções, tamanho mínimo
  ou atendimento pedagógico. Pode cometer erros, inclusive em outros idiomas;
  precisa ser examinada no piloto e não constitui métrica de qualidade.
- Julgamento inválido não ocupa vaga e pode ser tentado novamente. Não se
  transforma falha de API ou de validação em `nao_atendido` nos nove critérios.
- Uma tentativa interrompida permanece auditável; na próxima execução é marcada
  `interrompida` e continua pendente. Uma chamada remota pode ter terminado sem
  que seu resultado tenha sido salvo: não se promete execução remota exatamente
  uma vez, ausência de cobrança repetida ou recuperação do texto perdido.
- Um lock de arquivo permite só um comando por diretório de execução. O lock é
  liberado pelo sistema ao encerrar o processo; a existência do arquivo não
  significa que haja um trabalhador ativo. Não use o banco em pasta de rede.

O digest do modelo Ollama é consultado antes da geração e fixado no banco. Se a
tag passar a apontar para outro digest, as novas tentativas ficam pendentes com
`modelo_alterado`; não há substituição silenciosa. O registro inclui metadados
de `/api/tags`, `/api/show` e versão do Ollama. Essa consulta prévia não garante
imutabilidade se alguém alterar o servidor durante uma chamada.

Configuração, insumos completos e hashes dos scripts são preservados no banco.
Alterações impedem retomar no mesmo diretório. `--modo simulado` e `--modo real`
usam bancos separados. Não se carregam chaves automaticamente de `.env`.

## Amostra prévia de J2

O par é **modelo × tópico × repetição**, incluindo C1 e C2. São 360 pares na
fila; 60 são selecionados sem observar respostas. Em cada um dos 30 estratos
modelo × disciplina, um ranking SHA-256 com semente fixa seleciona dois tópicos
distintos. As repetições são atribuídas por rotação determinística.

Resultado: seis pares por modelo, 20 por disciplina e 20 por repetição; os dois
planos de cada par somam 120 alvos. A lista concreta está em `pares_j2.json`.
Se uma geração selecionada falhar, seu par não é trocado por outro. A amostra é
uma seleção balanceada autoral, não uma amostra aleatória simples nem evidência
de representatividade de todo o domínio. J1 tem os 720 alvos; J2, esses 120.

## Verificação objetiva: tempo declarado não é soma

O comando `verificar` lê apenas planos já salvos. Registra as declarações de
duração, os trechos, os blocos considerados, a soma ou `null`, a diferença contra
50 minutos e os estados separados. Não consulta nenhuma LLM e não altera R04.

O extrator v1 reconhece totais explícitos em minutos e cronogramas identificados
por cabeçalhos conhecidos, com lista ou tabela de etapas. Só soma quando há um
cronograma único, tempos inequívocos e formato sem hierarquia ambígua. Ausência
de etapas temporizadas, faixas de tempo, subetapas, opcionais, simultaneidade,
tempos por grupo, múltiplos cronogramas ou tempos externos levam a soma
`nao_verificavel`, não zero. Horas e intervalos de relógio não são convertidos
nesta versão. A extração é conservadora e sua cobertura deve ser reportada.

Uma declaração de 50 sem etapas deixa a soma não verificável. Declarar 50 e
listar etapas que somam 60 produz divergência aritmética, preservando ambos os
valores. Consistência numérica não demonstra viabilidade didática.

## Julgamentos e validação

J1 usa exatamente `gpt-5.4-mini-2026-03-17` via Responses; J2 usa exatamente
`gemini-3.8-flash` via `generateContent`. Nenhuma indisponibilidade provoca
fallback. Modelo solicitado e identificador retornado são registrados, assim
como tokens/uso e razão de término quando disponíveis. A latência medida inclui
o fluxo de chamada e, na geração, as consultas de identificação; não isola GPU.

Cada chamada contém **um** plano, sua ficha e as mesmas instruções de avaliação.
O ID do plano é opaco. Não se enviam tag do gerador, condição, semente, ID do par
ou resposta da outra julgadora. O texto integral não é editado para remover
eventuais pistas de origem: o cegamento de metadados não assegura cegamento total.

O contrato remoto usa um subconjunto comum de JSON Schema: objetos fechados,
tipos, campos obrigatórios, enumerações e listas; referências locais são
expandidas. Restrições condicionais e de tamanho permanecem na rubrica original
e são aplicadas **localmente**, junto com a correspondência dos IDs e a checagem
de que cada citação é um trecho literal do plano. Não há reparo silencioso de
JSON, extração de blocos Markdown ou substituição de evidências.

Isso detecta erros de contrato, não comprova o acerto semântico dos rótulos.
Ausência, contradição e alinhamento ainda são interpretações da LLM. Não se
calculam F1, precisão ou recall sem referência independente. O pipeline não
altera os nove critérios nem executa SQL/código produzido nos planos.

## Arquivos de saída

Sob `data/experimento_c1_c2_v1/{simulado,real}/`:

| Arquivo | Conteúdo |
| --- | --- |
| `experimento.sqlite` | Fila, snapshots, modelos, histórico de tentativas e resultados canônicos |
| `fila.jsonl` | 720 vagas com prompts exatos, sementes e IDs |
| `pares_j2.json` | Os 60 pares fixados antes da coleta |
| `geracao/tentativas.jsonl` | Histórico completo de geração, com respostas brutas e erros |
| `geracao/planos.jsonl` e `geracao/planos/*.txt` | Primeiro plano entregue em cada vaga |
| `objetiva/resultados.jsonl` | Extração temporal, evidências e estados separados |
| `julgamentos/J1/` e `julgamentos/J2/` | `tentativas.jsonl` e `resultados.jsonl` separados por julgadora |
| `julgamentos/tentativas.jsonl` | Visão adicional do histórico conjunto, sem misturar os resultados válidos |
| `status.json` | Contagens e pendências, sem notas globais |

JSONL/TXT são exportações reconstruíveis: não os edite como mecanismo de retomada.
O banco mantém o histórico mesmo quando as exportações são regravadas. Cabeçalhos
de autenticação não são registrados; credenciais conhecidas são redigidas se
aparecerem numa mensagem ou resposta, com sinalização nos metadados. Nesse caso,
a cópia exportada deixa de ser uma reprodução byte a byte do retorno sensível.

## Testes e documentação das APIs

```console
python -m unittest discover -s tests -p test_pipeline_c1_c2.py -v
python -m unittest discover -s tests -p test_manual_rubrica.py -v
python -m unittest discover -s tests -p test_preparar_prompts_c1_c2.py -v
```

Os testes de integração percorrem 720 gerações, 720 verificações e 840 julgamentos
**simulados**, em diretórios temporários. Também exercitam respostas HTTP
artificiais; nenhuma requisição é enviada aos fornecedores.

Referências técnicas consultadas em 10/11/2026: [Ollama generate](https://docs.ollama.com/api/generate),
[Ollama tags/digest](https://docs.ollama.com/api/tags),
[OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[Google generateContent](https://ai.google.dev/api/generate-content) e
[Google Structured Outputs](https://ai.google.dev/gemini-api/docs/structured-output).
Esses documentos orientam os adaptadores; não substituem o piloto de disponibilidade
e compatibilidade dos identificadores exatos solicitados.
