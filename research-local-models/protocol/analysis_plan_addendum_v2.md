# Adendo de análise pré-registrado — estudo 2, versão 2

Versão `adendo-analise-v2`, redigida em 26/11/2026.

- **Relação com o v1:** substitui o [`adendo-analise-v1`](analysis_plan_addendum.md)
  **apenas nos pontos listados abaixo** (A1–A9). Em todo o resto, o v1 permanece válido
  e não foi editado.
- **Estado do banco oficial no momento do commit:**
  `data/experimento_c1_c2_v1/real/experimento.sqlite` tem 720 vagas, **0 tentativas** de
  geração, **0 tentativas** de julgamento e 0 planos, conferido em modo somente leitura.
- **Estado do piloto:** `data/piloto_v1` ainda não existe; o piloto não foi executado e
  não há gerações nem julgamentos dele.
- **Motivo:** revisão metodológica do plano de análise, **sem acesso a resultados**.
  Nenhuma mudança decorre de dados observados: não há dados reais da coleta principal
  nem do piloto. Os scripts foram testados apenas com dados sintéticos.
- **Hashes:** o SHA-256 deste arquivo está registrado em
  [`FREEZE_REFERENCES.json`](FREEZE_REFERENCES.json), em `adendos_posteriores`. Os hashes
  dos artefatos congelados no commit `b12d5ed` e o do v1 não foram alterados.

## Alterações

### A1. Seção 5 — M2 (H2) com efeito aleatório de modelo

- **Antes (v1):** `y ~ condicao * lp + criterio + (1 | topico) + (1 | par) + (1 | plano)`,
  com simplificação S0 → S1 → S2 → S3 (GEE agrupada por plano).
- **Agora:**
  `y ~ condicao * lp + criterio + (1 + condicao | modelo) + (1 | topico) + (1 | par) + (1 | plano)`.
  Simplificação de M2, parando no primeiro nível que convergir:
  - **S0:** o modelo completo acima;
  - **S1′:** trocar `(1 + condicao | modelo)` por `(1 | modelo)`;
  - **S1:** além disso, remover `(1 | par)`;
  - **S2:** além disso, remover `(1 | plano)`, mantendo `(1 | topico)` e `(1 | modelo)`;
  - **S3:** GEE logística agrupada **por modelo** (não por plano), correlação de trabalho
    permutável, os mesmos efeitos fixos e `topico` como efeito fixo, com erros padrão
    robustos. Com apenas 10 agrupamentos, esses erros robustos são imprecisos, e isso é
    declarado junto ao resultado.

  `(1 | modelo)` nunca é removido de M2 nos níveis S0–S2. M1 mantém a simplificação do
  v1. O nível efetivamente usado continua registrado na saída.
- **Justificativa:** em M2, `modelo` não entra como fator fixo; sem um termo aleatório,
  as observações do mesmo modelo seriam tratadas como independentes em relação a `lp`,
  cuja informação vem de só 10 modelos. A inclinação aleatória faz o teste de
  `condicaoC2:lp` respeitar essa estrutura.

### A2. Seção 5 — separação por modelo gerador

- **Antes (v1):** só a regra por critério: um critério com 0% ou 100% de `atendido` em
  alguma condição sai de M1/M2.
- **Agora:** acrescenta-se: "Um modelo gerador com 0% ou 100% de `atendido` em R01–R07 em
  ambas as condições é retirado de M1 e reportado descritivamente; em M2 ele permanece,
  pois `modelo` entra como efeito aleatório." A regra por critério do v1 continua valendo.
  Detalhes de aplicação: a regra por modelo é calculada sobre todas as observações
  R01–R07 do modelo na especificação em questão, independentemente da regra por
  critério; vale para M1 principal e para as sensibilidades A–D, que usam M1 sobre
  R01–R07. A análise exploratória de coerência (C01–C02) não usa essa regra, porque ela
  é definida sobre R01–R07. Os modelos excluídos são listados na saída.
- **Justificativa:** com o modelo como fator fixo, um gerador sem variação no desfecho
  produz separação completa e estimativas infinitas em M1.

### A3. Seções 4 e 7 — linhagem comum entre J2 e os geradores Gemma

- **Antes (v1):** concordância e Sensibilidade A reportadas sobre todos os planos.
- **Agora:** acrescenta-se: "Na concordância (seção 7) e na Sensibilidade A, os planos de
  modelos da família Gemma são também reportados separadamente, dada a linhagem comum com
  J2 (Gemini). Isso é descritivo e não altera a análise principal, que usa J1." Família
  Gemma: as tags `gemma4:e2b` e `gemma4:e4b`. A separação da Sensibilidade A é uma tabela
  descritiva de `atendido` (J2 e J1 nos mesmos planos) por grupo (Gemma × demais) e
  condição; o modelo M1 da Sensibilidade A continua ajustado sobre todos os planos.
- **Justificativa:** a julgadora pode favorecer textos de uma família aparentada, o que
  afetaria a concordância e a Sensibilidade A.

### A4. Seção 5 — efeito na escala de probabilidade

- **Antes (v1):** só odds ratios com IC 95% de Wald.
- **Agora:** acrescenta-se, quando M1 ou M2 convergem em `glmer` (S0–S2):
  - **M1:** efeito marginal médio de C2 − C1 em pontos percentuais, com IC 95% pelo método
    delta, global e por modelo gerador;
  - **M2:** efeito marginal médio de C2 − C1 avaliado em cada um dos 10 valores de `lp`.

  Implementação: R `marginaleffects` (`avg_comparisons`), versão 1.0.0 na instalação de
  referência; a versão efetiva é gravada na saída. As previsões usam apenas os efeitos
  fixos (`re.form = NA`) e a média é tomada sobre as observações analisadas. No nível S3
  (GEE), esses efeitos não são calculados, e isso é registrado. Odds ratios continuam
  reportados.
- **Justificativa:** odds ratios são de difícil leitura perto do teto; a diferença em
  pontos percentuais é a grandeza diretamente interpretável.

### A5. Seção 10 — truncamento por condição

- **Antes (v1):** planos truncados entram na análise principal, com a Sensibilidade D sem
  eles.
- **Agora:** acrescenta-se a taxa de `done_reason == "length"` por modelo × condição, entre
  os planos entregues, e um McNemar exato bilateral sobre os pares com os dois planos
  entregues (todos os modelos juntos), descritivo e exploratório.
- **Justificativa:** se uma condição truncar mais, isso afeta o atendimento e precisa ser
  visível ao lado da Sensibilidade D.

### A6. Seção 2 — interpretação de H2

- **Antes (v1):** H2 testada pela interação, sem ressalva de interpretação.
- **Agora:** acrescenta-se: "Com 10 modelos, H2 tem poder limitado e `lp` é confundido com
  família e dados de treino. Um resultado não significativo em H2 não será interpretado
  como ausência de relação entre tamanho e efeito de C2. O gráfico do efeito marginal de C2
  por modelo, ordenado por `lp`, é sempre apresentado."
- **Justificativa:** evitar ler um teste com 10 agrupamentos como evidência de ausência de
  efeito.

### A7. Seção 1 — sementes

- **Antes (v1):** "C1 e C2 do par usam a mesma semente."
- **Agora:** explicita-se: "As três repetições usam sementes distintas entre si; somente C1
  e C2 de um mesmo par compartilham a semente." Conferido na configuração e na fila
  congeladas: sementes 202611101, 202611102 e 202611103, uma por repetição, com C1 e C2 de
  cada par sempre na mesma semente.
- **Justificativa:** deixar explícita a fonte de variação entre repetições.

### A8. Seção 6 — desbalanceamento no Wilcoxon

- **Antes (v1):** média das repetições disponíveis por tópico e condição, sem relato do
  desbalanceamento.
- **Agora:** acrescenta-se, por modelo, o número de tópicos em que C1 e C2 têm números
  diferentes de repetições disponíveis (planos com julgamento J1).
- **Justificativa:** médias de números distintos de repetições têm precisões diferentes, e
  isso deve ser visível.

### A9. Seção 13 — planos-base insuficientes para o controle de sensibilidade

- **Antes (v1):** cerca de 30 planos-base com `atendido` por J1 e J2 nos critérios-alvo.
- **Agora:** acrescenta-se: "Se o piloto não fornecer 30 planos-base com `atendido` por J1
  e J2 em todos os critérios-alvo, aceita-se como base o plano com `atendido` por J1 e J2
  apenas no critério que receberá o defeito; persistindo a falta, usa-se o número
  disponível, que é reportado."
- **Justificativa:** o piloto pode não ter volume suficiente, e a regra de substituição
  precisa ser fixada antes de vê-lo.
