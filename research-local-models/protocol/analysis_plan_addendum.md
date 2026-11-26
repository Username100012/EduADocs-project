# Adendo de análise pré-registrado — estudo 2 (modelos locais, C1/C2)

Versão `adendo-analise-v1`, redigida em 26/11/2026, **antes de qualquer geração ou
julgamento**: na data do commit deste arquivo, o banco oficial
`data/experimento_c1_c2_v1/real/experimento.sqlite` contém 720 vagas e 0 tentativas.

Este adendo complementa o protocolo congelado no commit `b12d5ed` (configuração,
fila, prompts, rubrica e scripts, cuja assinatura está na tabela `meta` do banco).
Ele **não altera** nenhum desses artefatos; os hashes de referência estão em
[`FREEZE_REFERENCES.json`](FREEZE_REFERENCES.json). Uma mudança neste plano exige um
novo arquivo versionado (`adendo-analise-v2`), com data, motivo e indicação de ter
sido feita antes ou depois de observar dados. Este arquivo não será editado.

Não há avaliação humana. A concordância entre julgadoras é tratada como convergência
entre instrumentos, não como validação.

## 1. Unidades e dados

- **Plano:** vaga da fila com plano entregue (modelo × tópico × condição × repetição).
  Há 10 modelos, 12 tópicos, 2 condições (C1, C2) e 3 repetições: 720 vagas.
- **Par:** modelo × tópico × repetição; C1 e C2 do par usam a mesma semente.
- **Observação primária:** um critério de requisito de um plano, segundo uma julgadora.
- **Fonte:** o SQLite oficial, lido somente em modo leitura. As exportações JSONL são
  derivadas dele.

## 2. Hipóteses

Todos os testes são **bilaterais**, embora as hipóteses tenham direção esperada.

- **H1 (confirmatória):** C2 aumenta a probabilidade de um requisito ser classificado
  como `atendido` em relação a C1.
- **H2 (confirmatória):** o efeito de C2 é maior em modelos com menos parâmetros, isto
  é, a interação condição × log2(parâmetros) é negativa.
- **H3 (exploratória):** C2 reduz a proporção de planos com cronograma divergente
  detectado pelo verificador determinístico T01.

## 3. Desfechos

A rubrica `rubrica-c1-c2-graduacao-v1` tem três rótulos: `atendido`,
`parcialmente_atendido` e `nao_atendido`. Não há categorias `contradicted` ou
`uncertain`.

| Desfecho | Critérios ou fonte | Codificação |
|---|---|---|
| **Primário:** atendimento aos requisitos | R01 tópico, R02 nível, R03 objetivo, R04 duração declarada, R05 metodologia, R06 materiais, R07 avaliação | 1 = `atendido`; 0 = `parcialmente_atendido` ou `nao_atendido` |
| Secundário: coerência pedagógica | C01 objetivo–atividades, C02 objetivo–avaliação | mesma codificação |
| Secundário: coerência temporal | T01, `verificar_duracao` em `scripts/c1c2/objetiva.py` | 1 = `estado == "divergente"`; planos com `estado` não verificável ficam fora do denominador e são contados à parte |
| Secundários operacionais | latência da tentativa de geração entregue; `prompt_eval_count` e `eval_count` do Ollama | contínuos |

R04 avalia apenas a duração **declarada**, sem somar etapas, conforme a rubrica. A soma
é medida exclusivamente por T01. As distribuições completas dos três rótulos são sempre
reportadas; `nao_atendido` com lista de evidências vazia é descrito como "por ausência"
e com evidências como "por contradição", apenas de forma descritiva.

## 4. Julgadoras e regra de consolidação

Fixada antes da coleta e não alterada conforme os resultados:

1. **Análise principal:** somente **J1** (`gpt-5.4-mini-2026-03-17`), sobre todos os
   planos julgados (até 720).
2. **Sensibilidade A:** J2 (`gemini-3.8-flash`) sozinha, nos 120 planos da amostra
   fixada em `pares_j2.json`.
3. **Sensibilidade B:** J1 restrita aos mesmos 120 planos, para comparação direta com A.
4. **Sensibilidade C:** consenso estrito nos 120 planos: 1 somente se J1 e J2 atribuírem
   `atendido`.

As sensibilidades usam M1 (seção 5) quando houver convergência, e estatística
descritiva sempre. Divergências entre a principal e as sensibilidades são reportadas,
sem eleger a mais favorável.

## 5. Modelo estatístico principal

Regressão logística de efeitos mistos, estimada com `lme4::glmer` (R ≥ 4.3),
`family = binomial(link = "logit")`, aproximação de Laplace (`nAGQ = 1`), otimizador
`bobyqa` com `maxfun = 2e5`. Versões de R e lme4 são registradas na saída.

- **M1 (H1):** `y ~ condicao + modelo + criterio + (1 | topico) + (1 | par) + (1 | plano)`.
  `condicao` tem referência C1; `modelo` é fator com 10 níveis (referência
  `llama3.2:1b`); `criterio` é fator R01–R07 (referência R01). Teste de H1: coeficiente
  de `condicaoC2`, teste de Wald, α = 0,05.
- **M2 (H2):** `y ~ condicao * lp + criterio + (1 | topico) + (1 | par) + (1 | plano)`,
  com `lp = log2(parâmetros) − média de log2(parâmetros) dos 10 modelos`. `modelo` não
  entra como fator em M2, pois é colinear com `lp`. Teste de H2: coeficiente
  `condicaoC2:lp`, Wald, α = 0,05.
- **Parâmetros:** número **total** de parâmetros informado pelo Ollama em
  `/api/show → model_info["general.parameter_count"]`, registrado na tabela `modelos` no
  momento da geração. Para as tags `gemma4:e*` vale o total, não o "efetivo". Se o campo
  faltar, usa-se `details.parameter_size` convertido para número, com registro do fato.
- **Relato:** odds ratios com IC 95% de Wald, variâncias dos efeitos aleatórios e
  indicação de ajuste singular.

**Exclusão por separação:** um critério com 0% ou 100% de `atendido` em alguma condição
(todos os modelos juntos) é retirado de M1/M2 e reportado só descritivamente. A lista de
excluídos é reportada.

**Não convergência:** ocorre se `glmer` falhar ou emitir aviso de convergência do
otimizador. Ajuste singular não é não convergência. Simplificação, nesta ordem, parando
no primeiro que convergir:

1. S0: modelo completo acima;
2. S1: remover `(1 | par)`;
3. S2: remover também `(1 | plano)`, mantendo `(1 | topico)`;
4. S3: GEE logística (`statsmodels`), com agrupamento por plano, correlação de trabalho
   permutável, os mesmos efeitos fixos e `topico` como efeito fixo; erros padrão
   robustos.

O nível efetivamente usado é reportado. M1 e M2 simplificam de forma independente.

## 6. Análise complementar não paramétrica

Para cada modelo gerador, com J1: em cada tópico, a proporção de `atendido` sobre
R01–R07 é calculada em cada plano e depois média entre as repetições disponíveis, por
condição. Wilcoxon pareado bilateral sobre os tópicos com ambas as condições
(`scipy.stats.wilcoxon`, `zero_method="wilcox"`, método exato quando possível).

- Correção de **Holm** sobre as 10 comparações (uma por modelo).
- Tamanho de efeito: correlação rank-biserial pareada,
  r = (soma dos postos positivos − soma dos negativos) / soma de todos os postos.
- IC 95% bootstrap percentil (10.000 reamostragens dos tópicos, semente 20261126) para r
  e para a diferença média C2 − C1 em pontos percentuais.
- Modelos com menos de 6 diferenças não nulas são reportados como "não testável", sem
  p-valor, e contam na família de Holm com p = 1.

## 7. Concordância entre julgadoras

Nos planos julgados por J1 e J2 (até 120), por critério R01–R07 e C01–C02:

- **Principal:** codificação binária da seção 3: percentual de acordo, κ de Cohen e AC1
  de Gwet, com IC 95% bootstrap (2.000 reamostragens de planos, semente 20261127).
- **Secundária:** os três rótulos nominais, com as mesmas estatísticas e tabela de
  contingência 3 × 3.

O κ é instável sob efeito de teto; por isso o AC1 é reportado junto. Nenhuma estatística
de concordância é tratada como acurácia.

## 8. Coerência temporal (H3, exploratória)

Por modelo × condição: contagens de `divergente`, `consistente` e não verificável, e
proporção de divergentes entre os verificáveis. Teste: McNemar exato bilateral sobre os
pares em que C1 e C2 são verificáveis (todos os modelos juntos); por modelo, apenas
descritivo. Também se reportam `estado_total_declarado` e a distribuição de
`diferenca_alvo_minutos`.

## 9. Indicadores operacionais

Por modelo × condição: mediana por tópico (sobre as repetições), depois mediana e IIQ
entre os tópicos, para latência, `prompt_eval_count` e `eval_count`. Descritivo, sem
teste; não se atribui causalidade a diferenças de tempo.

## 10. Falhas, dados ausentes e truncamento

- Falhas de geração (vaga sem plano após as tentativas) e de julgamento (vaga sem
  julgamento válido) são reportadas separadamente por modelo × condição × tipo de erro.
  **Não há imputação**; observações ausentes ficam fora dos modelos.
- Um plano entregue, ainda que truncado, ocupa a vaga, conforme o pipeline. Planos com
  `done_reason == "length"` entram na análise principal; uma **sensibilidade D** repete
  M1 sem eles.
- No Wilcoxon, um tópico sem plano em alguma condição é excluído para aquele modelo.
- Não se reexecuta, substitui ou descarta observação após ver resultados.

## 11. Significância e classificação das análises

α = 0,05, bilateral.

- **Confirmatórias:** H1 (M1, J1) e H2 (M2, J1), cada uma com α = 0,05, sem correção
  entre elas.
- **Complementar pré-especificada:** Wilcoxon por modelo (família de 10, Holm).
- **Exploratórias:** H3; C01–C02 (M1 aplicado aos dois critérios de coerência);
  sensibilidades A–D; concordância; indicadores operacionais; análises por critério ou
  disciplina.

## 12. Piloto

O piloto roda em **diretório separado** (`data/piloto_v1`), com uma cópia da
configuração que muda somente `diretorio_dados` e as três sementes (202611901,
202611902, 202611903), para que nenhum texto do piloto coincida com textos da coleta
principal. Objetivos: confirmar disponibilidade das tags, compatibilidade das
julgadoras, taxa de truncamento e tempo de execução, e fornecer planos-base para o
controle de sensibilidade (seção 13). Dados do piloto nunca entram na análise principal.

## 13. Controle de sensibilidade dos instrumentos (validade, não resultado)

Executado sobre cerca de 30 planos-base do piloto classificados como `atendido` por J1 e
J2 nos critérios-alvo, equilibrados entre modelos e condições e selecionados com semente
registrada. Cada variante recebe **um** defeito, inserido por regra determinística
documentada, sem LLM. Os planos-base intactos são o controle negativo. J1, J2 e T01 rodam
com a mesma configuração da coleta, em `sensitivity/`.

| Defeito | Critério afetado | Resultado esperado |
|---|---|---|
| Avaliação substituída por estratégia incompatível com a ficha | R07 | diferente de `atendido` |
| Remoção de todas as menções aos materiais | R06 | diferente de `atendido` |
| Duração declarada alterada de 50 para 70 min | R04 | diferente de `atendido`; T01 `divergente` |
| Etapas alteradas para somar 65 min, mantendo 50 declarados | R04 e T01 | R04 `atendido` (ausência de alarme é o correto); T01 `divergente` |
| Frase que contradiz o objetivo solicitado | R03 | diferente de `atendido` |
| Metodologia trocada por outra incompatível | R05 | diferente de `atendido` |

"Recurso proibido" não é usado: as fichas não proíbem recursos, e a rubrica não trata
recursos extras como violação. Métricas, por julgadora e por defeito: taxa de detecção,
taxa de falso alarme nos intactos e mudanças de rótulo em outros critérios; para T01,
detecção das somas alteradas. Esses números descrevem a sensibilidade dos instrumentos,
não o efeito de C1/C2.

## 14. Software

Python 3.12 (pandas, numpy, scipy, statsmodels) para leitura, descrição, Wilcoxon,
concordância e GEE; R com lme4 para M1 e M2. Os scripts estão em `analysis/` e foram
testados com dados sintéticos antes da coleta; versões efetivas são gravadas em cada
relatório.
