# Estudo 2 (EduADocs) — resultados completos: C1 × C2 em modelos locais

Documento de trabalho gerado em 05/12/2026 a partir dos dados da coleta oficial v2, das análises pré-registradas e do controle de sensibilidade. Todas as tabelas foram geradas automaticamente a partir dos arquivos de resultado; os parágrafos marcados como **Leitura** são interpretação.

**Fontes (branch `estudo2/modelos-locais`, pasta `research-local-models/`):** `analysis/saidas/principal_v2/` (análise principal, pré-registrada), `analysis/saidas/estendida_v2/` (sensibilidade com J2 em todos os planos, adendo v4), `sensitivity/resultados/` (controle com defeitos inseridos, adendo v5), banco oficial `data/experimento_c1_c2_v2/real/experimento.sqlite`.

## 1. Desenho em uma página

- **Pergunta:** o formato do prompt muda o quanto planos de aula gerados por LLMs locais atendem aos requisitos pedidos? **C1** = os sete requisitos num parágrafo corrido; **C2** = as mesmas sete frases com rótulos e quebras de linha (mesmo conteúdo, sem instrução adicional).
- **Geradores:** 10 modelos abertos via Ollama (tabela 2.1), `think: false`, temperature 0.7, top_p 0.9, num_ctx 8192, num_predict 4096.
- **Desenho:** 10 modelos × 12 tópicos (3 disciplinas da graduação em Computação) × 2 condições × 3 repetições = **720 slots**; C1 e C2 do mesmo modelo × tópico × repetição compartilham a semente (202611101–3).
- **Desfecho primário:** R01–R07 (tópico, nível, objetivo, duração declarada, metodologia, materiais, avaliação), 1 = `atendido`, 0 = `parcialmente_atendido` ou `nao_atendido`. Secundários: C01–C02 (coerência pedagógica), T01 (soma do cronograma, verificador determinístico), corretude executável do código, estabilidade entre repetições.
- **Julgadoras (LLM-as-judge):** J1 = `gpt-5.4-mini-2026-03-17` (principal, todos os planos); J2 = `gemini-3.8-flash` (amostra pré-registrada de 120 planos; estendida a todos no adendo v4). Cada rótulo exige evidência literal do plano; citação inválida invalida só o critério (adendo v3).
- **Hipóteses:** H1 (confirmatória) C2 aumenta `atendido`; H2 (confirmatória) o efeito de C2 é maior em modelos menores (interação condição × log2(parâmetros) negativa); H3 (exploratória) C2 reduz cronogramas divergentes (T01). α = 0,05 bilateral.
- **Modelos estatísticos:** M1 `y ~ condicao + modelo + criterio + (1|topico) + (1|par) + (1|plano)`; M2 `y ~ condicao * lp + criterio + (1 + condicao|modelo) + (1|topico) + (1|par) + (1|plano)` (lme4, logit). Efeitos marginais em pontos percentuais (marginaleffects, efeitos fixos).

## 2. Coleta

### 2.1 Modelos geradores (registro `/api/show`, Ollama 0.40.19)

| Modelo | Parâmetros | Quantização | Digest (12) | lp (log2 centrado) |
|---|---|---|---|---|
| llama3.2:1b | 1.24 B | Q8_0 | baf6a787fdff | -1.93 |
| llama3.2:3b | 3.21 B | Q4_K_M | a80c4f17acd5 | -0.56 |
| nemotron-3-nano:4b | 3.97 B | Q4_K_M | 6cc467f05439 | -0.25 |
| qwen3:4b-q4_K_M | 4.02 B | Q4_K_M | 2bfd38a7daaf | -0.23 |
| qwen3.5:4b | 4.21 B | Q4_K_M | d8b0f5e9760c | -0.17 |
| gemma4:e2b | 4.65 B | Q4_K_M | b37049369adf | -0.02 |
| gemma4:e4b | 7.52 B | Q4_K_M | dc35e8d9c606 | 0.67 |
| llama3.1:8b | 8.03 B | Q4_K_M | 46e0c10c039e | 0.77 |
| qwen3:8b | 8.19 B | Q4_K_M | 500a1f067a9f | 0.80 |
| qwen3.5:9b | 8.95 B | Q4_K_M | 56671c2ab938 | 0.92 |

### 2.2 Execução

| Etapa | Período (UTC) | Resultado |
|---|---|---|
| Geração (Ollama local) | 28/11 13:54 – 29/11 02:34 | **718/720 planos**; 2 falhas definitivas (gemma4:e2b, C2, laço de repetição abortado pelo Ollama: `token repeat limit reached`, 2 tentativas cada); 1 truncado (nemotron-3-nano:4b, bd-01, C2, rep. 1); nenhum com raciocínio |
| T01 (verificador temporal) | 29/11 | 718/718 planos verificados |
| J1, todos os planos | 29/11 02:34 – 15:33 | 718/718 julgados (482 completos, 236 consolidados por critério); 824 falhas de rede (quedas de DNS), 968 tentativas com citação inválida, 1 timeout |
| J2, amostra pré-registrada | 29/11 19:51 – 20:16 | 120/120 julgados (118 completos, 2 por critério) |
| J2 estendido (adendo v4) | 29/11 20:27 – 02/12 21:09 | 598/598 julgados (593 completos, 5 por critério); 1.017 recusas `402` por créditos esgotados, retomado em 02/12 |
| Controle de sensibilidade (adendo v5) | 03/12 13:24 – 04/12 22:23 | 32 bases + 184 itens da fase 2, todos julgados por J1 e J2 |

### 2.3 Consumo de tokens (registrado em cada chamada)

| Fase | Julgadora | Chamadas com uso | Entrada | Entrada em cache | Saída | Raciocínio (incluso na saída) |
|---|---|---|---|---|---|---|
| Coleta oficial | J1 | 1450 | 15.943.082 | 13.919.232 | 1.581.515 | 195.328 |
| Coleta oficial | J2 | 125 | 1.377.524 | 48.050 | 143.728 | 1.284 |
| J2 estendido | J2 | 637 | 6.998.529 | 608.287 | 731.872 | 11.109 |
| Controle de sensibilidade | J1 | 448 | 5.021.111 | 4.426.112 | 531.878 | 83.208 |
| Controle de sensibilidade | J2 | 232 | 2.601.720 | 219.613 | 271.792 | 3.593 |

Custo estimado do J1 (preços de agregadores para gpt-5.4-mini: US$ 0,75/M entrada, 0,075/M em cache, 4,50/M saída): coleta oficial ≈ US$ 9,7; controle ≈ US$ 3,2; pilotos ≈ US$ 0,5. O valor exato está no painel da OpenAI. O custo do J2 depende da tabela do Gemini (não estimado).

## 3. Descritivo: proporção de `atendido`

### 3.1 Geral (R01–R07; J2 = todos os planos, adendo v4)

| Julgadora | C1 | C2 | C2 − C1 (pp) | Observações C1 / C2 |
|---|---|---|---|---|
| J1 | 93.7 | 97.6 | +3.9 | 2379 / 2390 |
| J2 | 88.5 | 93.7 | +5.2 | 2518 / 2504 |

### 3.2 Por modelo (R01–R07, % atendido)

| Modelo | J1 C1 | J1 C2 | J1 Δ | J2 C1 | J2 C2 | J2 Δ |
|---|---|---|---|---|---|---|
| llama3.2:1b | 66.5 | 87.2 | +20.6 | 48.8 | 71.8 | +23.0 |
| llama3.2:3b | 88.9 | 97.6 | +8.7 | 75.8 | 94.0 | +18.3 |
| nemotron-3-nano:4b | 98.3 | 98.7 | +0.4 | 97.2 | 92.9 | -4.4 |
| qwen3:4b-q4_K_M | 97.5 | 99.6 | +2.1 | 94.0 | 96.4 | +2.4 |
| qwen3.5:4b | 95.5 | 97.1 | +1.6 | 95.6 | 96.0 | +0.4 |
| gemma4:e2b | 97.9 | 99.6 | +1.7 | 97.6 | 99.2 | +1.6 |
| gemma4:e4b | 99.1 | 99.6 | +0.4 | 99.6 | 99.6 | -0.0 |
| llama3.1:8b | 95.1 | 98.3 | +3.1 | 82.5 | 88.9 | +6.3 |
| qwen3:8b | 99.6 | 99.6 | +0.0 | 95.6 | 100.0 | +4.4 |
| qwen3.5:9b | 97.9 | 98.0 | +0.1 | 98.0 | 98.0 | +0.0 |

### 3.3 Por critério (% atendido)

| Critério | J1 C1 | J1 C2 | J2 C1 | J2 C2 |
|---|---|---|---|---|
| R01 | 100.0 | 100.0 | 99.2 | 98.6 |
| R02 | 94.2 | 96.5 | 78.9 | 82.4 |
| R03 | 92.5 | 99.1 | 77.5 | 94.1 |
| R04 | 98.9 | 97.8 | 97.5 | 98.3 |
| R05 | 95.1 | 99.4 | 92.5 | 98.0 |
| R06 | 85.9 | 96.8 | 86.1 | 94.1 |
| R07 | 89.7 | 93.4 | 87.7 | 89.9 |
| C01 | 94.7 | 97.4 | 93.6 | 96.6 |
| C02 | 90.8 | 94.3 | 95.3 | 98.0 |

## 4. Modelos mistos (H1, H2) e sensibilidades

### 4.1 Análise principal (pré-registrada: J1 em todos; J2 só na amostra)

| Especificação | Modelo | Obs. | Critérios excluídos (separação) | Modelos excluídos (A2) | Nível | Singular | Termo | OR [IC 95%] | p | C2−C1 marginal pp [IC 95%] |
|---|---|---|---|---|---|---|---|---|---|---|
| principal_M1 | M1 | 4090 | R01 | — | S0 | não | condicaoC2 | 3.30 [2.23; 4.89] | 0.0000 | 3.7 [2.4; 5.0] |
| principal_M2 | M2 | 4090 | R01 | — | S0 | sim | condicaoC2:lp | 0.70 [0.49; 1.00] | 0.0474 | 3.5 [1.5; 5.5] |
| sens_A_J2 | M1 | 575 | R04 | gemma4:e2b, qwen3.5:9b | S0 | sim | condicaoC2 | 5.11 [2.55; 10.26] | 0.0000 | 11.1 [6.7; 15.5] |
| sens_B_J1_amostra | M1 | 268 | R01, R03, R04, R05 | nemotron-3-nano:4b, qwen3.5:9b | S0 | sim | condicaoC2 | 14.09 [3.35; 59.34] | 0.0003 | 12.9 [7.4; 18.4] |
| sens_C_consenso | M1 | 605 | R04 | qwen3.5:9b | S0 | sim | condicaoC2 | 6.75 [2.87; 15.86] | 0.0000 | 10.8 [6.4; 15.2] |
| sens_D_sem_truncados | M1 | 4084 | R01 | — | S0 | não | condicaoC2 | 3.30 [2.22; 4.89] | 0.0000 | 3.7 [2.4; 5.0] |
| exploratoria_coerencia | M1 | 1390 | — | — | S0 | sim | condicaoC2 | 2.75 [0.09; 81.00] | 0.5575 | 0.1 [-0.3; 0.4] |

### 4.2 Análise estendida (adendo v4: J2 em todos os planos; `sens_A_J2` = Sensibilidade E)

| Especificação | Modelo | Obs. | Critérios excluídos (separação) | Modelos excluídos (A2) | Nível | Singular | Termo | OR [IC 95%] | p | C2−C1 marginal pp [IC 95%] |
|---|---|---|---|---|---|---|---|---|---|---|
| principal_M1 | M1 | 4090 | R01 | — | S0 | não | condicaoC2 | 3.30 [2.23; 4.89] | 0.0000 | 3.7 [2.4; 5.0] |
| principal_M2 | M2 | 4090 | R01 | — | S0 | sim | condicaoC2:lp | 0.70 [0.49; 1.00] | 0.0474 | 3.5 [1.5; 5.5] |
| sens_A_J2 | M1 | 5022 | — | — | S0 | sim | condicaoC2 | 2.47 [1.95; 3.14] | 0.0000 | 5.2 [3.8; 6.6] |
| sens_B_J1_amostra | M1 | 268 | R01, R03, R04, R05 | nemotron-3-nano:4b, qwen3.5:9b | S0 | sim | condicaoC2 | 14.09 [3.35; 59.34] | 0.0003 | 12.9 [7.4; 18.4] |
| sens_C_consenso | M1 | 4765 | — | — | S0 | sim | condicaoC2 | 3.00 [2.30; 3.92] | 0.0000 | 6.1 [4.5; 7.7] |
| sens_D_sem_truncados | M1 | 4084 | R01 | — | S0 | não | condicaoC2 | 3.30 [2.22; 4.89] | 0.0000 | 3.7 [2.4; 5.0] |
| exploratoria_coerencia | M1 | 1390 | — | — | S0 | sim | condicaoC2 | 2.75 [0.09; 81.00] | 0.5575 | 0.1 [-0.3; 0.4] |

Notas: R01 foi excluído de M1/M2 principais por separação (quase 100% `atendido`), conforme regra pré-registrada. O nível S0 é o modelo completo; "singular" indica variância de efeito aleatório no limite (aceito como convergido pela regra pré-registrada).

### 4.3 Efeito marginal de C2 por modelo (M1 principal, J1)

| Modelo | C2 − C1 (pp) | IC 95% | p |
|---|---|---|---|
| llama3.2:1b | 19.4 | [12.7; 26.1] | 0.0000 |
| llama3.2:3b | 5.9 | [2.7; 9.1] | 0.0003 |
| nemotron-3-nano:4b | 1.3 | [0.2; 2.4] | 0.0247 |
| qwen3:4b-q4_K_M | 1.2 | [0.1; 2.3] | 0.0290 |
| qwen3.5:4b | 3.3 | [1.2; 5.4] | 0.0022 |
| gemma4:e2b | 1.1 | [0.1; 2.1] | 0.0348 |
| gemma4:e4b | 0.6 | [-0.1; 1.2] | 0.1096 |
| llama3.1:8b | 2.9 | [0.9; 4.9] | 0.0037 |
| qwen3:8b | 0.4 | [-0.2; 0.9] | 0.1797 |
| qwen3.5:9b | 1.8 | [0.4; 3.3] | 0.0112 |

### 4.4 Efeito marginal de C2 previsto pelo M2 em cada tamanho de modelo (J1)

| Modelo (lp) | C2 − C1 previsto (pp) | IC 95% |
|---|---|---|
| llama3.2:1b (-1.93) | 20.1 | [5.4; 34.8] |
| llama3.2:3b (-0.56) | 4.0 | [1.6; 6.5] |
| nemotron-3-nano:4b (-0.25) | 2.6 | [1.0; 4.2] |
| qwen3:4b-q4_K_M (-0.23) | 2.5 | [1.0; 4.1] |
| qwen3.5:4b (-0.17) | 2.3 | [0.9; 3.7] |
| gemma4:e2b (-0.02) | 1.8 | [0.6; 3.1] |
| gemma4:e4b (0.67) | 0.6 | [-0.1; 1.3] |
| llama3.1:8b (0.77) | 0.5 | [-0.1; 1.1] |
| qwen3:8b (0.80) | 0.5 | [-0.1; 1.1] |
| qwen3.5:9b (0.92) | 0.4 | [-0.1; 0.9] |

Coeficientes do M2 principal: condicaoC2 = 0.901 (p = 0.0001); lp = 1.382 (p = 0.0000); condicaoC2:lp = -0.360 (p = 0.0474). Variâncias aleatórias: plano:(Intercept) = 0.316; par:(Intercept) = 0.273; topico:(Intercept) = 0.069; modelo:(Intercept) = 0.463; modelo:condicaoC2 = 0.004; modelo:(Intercept)×condicaoC2 = -0.041.

## 5. Wilcoxon pareado por modelo (J1, R01–R07; Holm sobre 10)

| Modelo | Tópicos | Diferenças não nulas | W | p | p Holm | C2−C1 pp [IC 95%] | r rank-biserial [IC 95%] |
|---|---|---|---|---|---|---|---|
| llama3.2:1b | 12 | 12 | 1.5 | 0.0015 | 0.0146 | 21.2 [13.0; 29.6] | 0.96 [0.81; 1.00] |
| llama3.2:3b | 12 | 10 | 0.0 | 0.0020 | 0.0176 | 8.6 [4.8; 13.0] | 1.00 [1.00; 1.00] |
| nemotron-3-nano:4b | 12 | 5 | — | — | 1.0000 | 0.4 [-1.4; 2.2] | 0.07 [-1.00; 1.00] |
| qwen3:4b-q4_K_M | 12 | 3 | — | — | 1.0000 | 2.1 [0.0; 4.5] | 1.00 [1.00; 1.00] |
| qwen3.5:4b | 12 | 9 | 15.5 | 0.4375 | 1.0000 | 1.6 [-1.8; 4.7] | 0.31 [-0.44; 1.00] |
| gemma4:e2b | 12 | 4 | — | — | 1.0000 | 1.7 [0.1; 3.8] | 1.00 [1.00; 1.00] |
| gemma4:e4b | 12 | 3 | — | — | 1.0000 | 0.2 [-1.3; 1.6] | 0.00 [-1.00; 1.00] |
| llama3.1:8b | 12 | 9 | 11.0 | 0.1953 | 1.0000 | 3.5 [-0.0; 7.4] | 0.51 [-0.20; 1.00] |
| qwen3:8b | 12 | 2 | — | — | 1.0000 | 0.0 [-1.2; 1.2] | 0.00 [-1.00; 1.00] |
| qwen3.5:9b | 12 | 7 | 12.0 | 0.8438 | 1.0000 | 0.3 [-1.8; 2.3] | 0.14 [-0.71; 1.00] |

Modelos com menos de 6 diferenças não nulas são "não testáveis" (p Holm = 1), por regra pré-registrada.

## 6. Concordância J1 × J2 (binária: atendido × demais)

### 6.1 Amostra pré-registrada (120 planos)

| Critério | Planos | Acordo [IC] | κ [IC] | AC1 [IC] |
|---|---|---|---|---|
| R01 | 116 | 0.97 [0.94; 1.00] | 0.00 [0.00; 0.00] | 0.97 [0.94; 1.00] |
| R02 | 104 | 0.93 [0.88; 0.98] | 0.44 [0.00; 0.75] | 0.92 [0.86; 0.98] |
| R03 | 115 | 0.93 [0.88; 0.97] | 0.60 [0.30; 0.83] | 0.92 [0.85; 0.97] |
| R04 | 117 | 1.00 [1.00; 1.00] | — [—; —] | 1.00 [1.00; 1.00] |
| R05 | 106 | 0.96 [0.92; 0.99] | 0.49 [0.00; 0.88] | 0.96 [0.91; 0.99] |
| R06 | 117 | 0.97 [0.93; 0.99] | 0.78 [0.48; 0.95] | 0.96 [0.91; 0.99] |
| R07 | 115 | 0.95 [0.90; 0.98] | 0.70 [0.43; 0.90] | 0.94 [0.88; 0.98] |
| C01 | 114 | 0.96 [0.92; 0.99] | 0.68 [0.36; 0.93] | 0.95 [0.90; 0.99] |
| C02 | 118 | 0.94 [0.90; 0.97] | 0.51 [0.13; 0.79] | 0.93 [0.87; 0.97] |

### 6.2 Todos os planos (adendo v4)

| Critério | Planos | Acordo [IC] | κ [IC] | AC1 [IC] |
|---|---|---|---|---|
| R01 | 679 | 0.99 [0.98; 1.00] | 0.00 [0.00; 0.00] | 0.99 [0.98; 1.00] |
| R02 | 641 | 0.92 [0.90; 0.94] | 0.50 [0.38; 0.61] | 0.90 [0.88; 0.93] |
| R03 | 679 | 0.90 [0.87; 0.92] | 0.38 [0.27; 0.48] | 0.88 [0.85; 0.90] |
| R04 | 711 | 0.99 [0.98; 1.00] | 0.74 [0.51; 0.91] | 0.99 [0.98; 1.00] |
| R05 | 664 | 0.97 [0.95; 0.98] | 0.54 [0.34; 0.70] | 0.97 [0.95; 0.98] |
| R06 | 699 | 0.94 [0.92; 0.96] | 0.64 [0.53; 0.74] | 0.93 [0.91; 0.95] |
| R07 | 692 | 0.93 [0.91; 0.95] | 0.63 [0.52; 0.72] | 0.92 [0.90; 0.94] |
| C01 | 682 | 0.95 [0.94; 0.97] | 0.47 [0.29; 0.62] | 0.95 [0.93; 0.97] |
| C02 | 705 | 0.94 [0.93; 0.96] | 0.47 [0.33; 0.61] | 0.94 [0.92; 0.96] |

Tabelas por grupo (Gemma × demais, A3) e com três rótulos: `5_concordancia.csv` das duas saídas. O κ é baixo ou indefinido quando quase tudo é `atendido` (paradoxo do κ); o AC1 é a estatística de referência nesse caso.

### 6.3 Literalidade das citações (mesmos 120 planos da amostra)

|  | J1 | J2 |
|---|---|---|
| Julgamento aceito na 1ª tentativa | 41% | 98% |
| Citações literais | 94,5% | 99,6% |
| Citações por julgamento (média) | 24,6 | 16,8 |

## 7. Coerência temporal — T01 (H3, exploratória)

McNemar exato sobre 213 pares verificáveis: só C1 divergente = 40; só C2 divergente = 37; p = 0.8199.

| Modelo | Condição | Planos | Divergente | Consistente | Não verificável | % divergente (verificáveis) |
|---|---|---|---|---|---|---|
| gemma4:e2b | C1 | 36 | 1 | 20 | 15 | 4.8 |
| gemma4:e2b | C2 | 34 | 2 | 24 | 8 | 7.7 |
| gemma4:e4b | C1 | 36 | 1 | 15 | 20 | 6.2 |
| gemma4:e4b | C2 | 36 | 0 | 9 | 27 | 0.0 |
| llama3.1:8b | C1 | 36 | 15 | 16 | 5 | 48.4 |
| llama3.1:8b | C2 | 36 | 7 | 22 | 7 | 24.1 |
| llama3.2:1b | C1 | 36 | 19 | 2 | 15 | 90.5 |
| llama3.2:1b | C2 | 36 | 15 | 7 | 14 | 68.2 |
| llama3.2:3b | C1 | 36 | 15 | 12 | 9 | 55.6 |
| llama3.2:3b | C2 | 36 | 11 | 19 | 6 | 36.7 |
| nemotron-3-nano:4b | C1 | 36 | 10 | 16 | 10 | 38.5 |
| nemotron-3-nano:4b | C2 | 36 | 17 | 14 | 5 | 54.8 |
| qwen3.5:4b | C1 | 36 | 0 | 28 | 8 | 0.0 |
| qwen3.5:4b | C2 | 36 | 3 | 25 | 8 | 10.7 |
| qwen3.5:9b | C1 | 36 | 0 | 31 | 5 | 0.0 |
| qwen3.5:9b | C2 | 36 | 3 | 30 | 3 | 9.1 |
| qwen3:4b-q4_K_M | C1 | 36 | 9 | 26 | 1 | 25.7 |
| qwen3:4b-q4_K_M | C2 | 36 | 18 | 17 | 1 | 51.4 |
| qwen3:8b | C1 | 36 | 21 | 14 | 1 | 60.0 |
| qwen3:8b | C2 | 36 | 17 | 10 | 9 | 63.0 |

## 8. Indicadores operacionais (mediana entre tópicos [IIQ])

| Modelo | Condição | Planos | Latência (s) | Tokens do prompt | Tokens gerados |
|---|---|---|---|---|---|
| gemma4:e2b | C1 | 36 | 32.6 [31.770807600001717, 33.838642724993406] | 152 | 1514 [1468.75, 1579.75] |
| gemma4:e2b | C2 | 34 | 29.6 [27.859196149995114, 30.076862699999765] | 187 | 1347 [1261.25, 1396.0] |
| gemma4:e4b | C1 | 36 | 52.9 [50.311362825003016, 55.083986400004505] | 152 | 1733 [1700.75, 1823.5] |
| gemma4:e4b | C2 | 36 | 47.5 [46.33069847500519, 48.36138024999309] | 187 | 1514 [1480.5, 1551.0] |
| llama3.1:8b | C1 | 36 | 58.4 [54.87887232499634, 61.08950090000144] | 190 | 701 [650.0, 743.0] |
| llama3.1:8b | C2 | 36 | 52.6 [50.8977312499992, 55.37337332500101] | 224 | 615 [603.75, 656.75] |
| llama3.2:1b | C1 | 36 | 14.8 [14.675659249998716, 14.924697825004841] | 204 | 739 [729.0, 779.5] |
| llama3.2:1b | C2 | 36 | 13.4 [12.757641599990166, 13.68312184999013] | 240 | 562 [518.75, 621.5] |
| llama3.2:3b | C1 | 36 | 19.7 [18.28306424999755, 19.990461700006563] | 204 | 790 [699.25, 812.75] |
| llama3.2:3b | C2 | 36 | 17.2 [16.810162250003486, 18.383727474996704] | 240 | 626 [600.75, 715.5] |
| nemotron-3-nano:4b | C1 | 36 | 32.3 [30.97065902499162, 35.30251237500488] | 182 | 1223 [1145.5, 1291.5] |
| nemotron-3-nano:4b | C2 | 36 | 31.7 [29.891619375004666, 33.432488100002956] | 220 | 1206 [1115.0, 1307.75] |
| qwen3.5:4b | C1 | 36 | 45.2 [43.91919252499429, 49.581216424998274] | 158 | 1728 [1677.0, 1912.0] |
| qwen3.5:4b | C2 | 36 | 41.9 [40.529612875005114, 43.7190101749984] | 194 | 1578 [1517.5, 1650.75] |
| qwen3.5:9b | C1 | 36 | 213.5 [196.10334362499998, 229.59643504999258] | 158 | 1678 [1587.25, 1803.25] |
| qwen3.5:9b | C2 | 36 | 189.8 [184.61538984999788, 199.03497920000154] | 194 | 1540 [1471.0, 1619.0] |
| qwen3:4b-q4_K_M | C1 | 36 | 31.4 [30.457623725000303, 32.10032377499374] | 195 | 1270 [1196.25, 1304.75] |
| qwen3:4b-q4_K_M | C2 | 36 | 30.1 [29.324738499992236, 31.899610125001345] | 230 | 1207 [1155.5, 1251.75] |
| qwen3:8b | C1 | 36 | 149.0 [142.63477150000472, 159.18850409999868] | 195 | 1431 [1377.5, 1512.5] |
| qwen3:8b | C2 | 36 | 141.5 [137.54827549999754, 147.31671457499033] | 230 | 1352 [1307.75, 1409.75] |

Truncamento (`done_reason = length`): 1 plano em 718 (nemotron-3-nano:4b, C2). McNemar: 358 pares; só C1 = 0; só C2 = 1; p = 1.0000.

## 9. Corretude executável do código (exploratória)

Python em ap-01..04, es-03, es-04 (sintaxe por `ast`; execução isolada); SQL em bd-01..03 (SQLite em memória). Percentuais sobre os planos com o indicador verificável (n).

- McNemar exato, py_sintaxe_valida: 83 pares; só C1 válido = 5; só C2 válido = 5; p = 1.0000.
- McNemar exato, py_executa: 58 pares; só C1 válido = 3; só C2 válido = 8; p = 0.2266.
- McNemar exato, sql_executa: 10 pares; só C1 válido = 1; só C2 válido = 0; p = 1.0000.

| Modelo | Condição | Py com código | % sintaxe válida (n) | % executa (n) | SQL com código | % SQL executa (n) |
|---|---|---|---|---|---|---|
| gemma4:e2b | C1 | 9/18 | 100.0 (9) | 71.4 (7) | 4/9 | 100.0 (1) |
| gemma4:e2b | C2 | 8/17 | 100.0 (8) | 75.0 (8) | 1/8 | — (0) |
| gemma4:e4b | C1 | 13/18 | 100.0 (13) | 77.8 (9) | 5/9 | 100.0 (1) |
| gemma4:e4b | C2 | 11/18 | 100.0 (11) | 85.7 (7) | 4/9 | — (0) |
| llama3.1:8b | C1 | 4/18 | 100.0 (4) | 100.0 (3) | 1/9 | — (0) |
| llama3.1:8b | C2 | 2/18 | 100.0 (2) | 100.0 (1) | 1/9 | — (0) |
| llama3.2:1b | C1 | 4/18 | 100.0 (4) | 100.0 (3) | 4/9 | 0.0 (1) |
| llama3.2:1b | C2 | 2/18 | 100.0 (1) | 100.0 (1) | 3/9 | — (0) |
| llama3.2:3b | C1 | 9/18 | 100.0 (9) | 100.0 (7) | 5/9 | — (0) |
| llama3.2:3b | C2 | 3/18 | 66.7 (3) | 66.7 (3) | 3/9 | — (0) |
| nemotron-3-nano:4b | C1 | 14/18 | 100.0 (14) | 81.8 (11) | 9/9 | 100.0 (4) |
| nemotron-3-nano:4b | C2 | 16/18 | 100.0 (16) | 86.7 (15) | 5/9 | 100.0 (3) |
| qwen3.5:4b | C1 | 15/18 | 91.7 (12) | 55.6 (9) | 8/9 | 50.0 (6) |
| qwen3.5:4b | C2 | 13/18 | 100.0 (13) | 80.0 (10) | 7/9 | 25.0 (4) |
| qwen3.5:9b | C1 | 18/18 | 83.3 (18) | 70.0 (10) | 8/9 | 100.0 (7) |
| qwen3.5:9b | C2 | 17/18 | 76.9 (13) | 72.7 (11) | 8/9 | 100.0 (5) |
| qwen3:4b-q4_K_M | C1 | 18/18 | 88.9 (18) | 84.6 (13) | 9/9 | 100.0 (1) |
| qwen3:4b-q4_K_M | C2 | 17/18 | 81.2 (16) | 71.4 (14) | 9/9 | — (0) |
| qwen3:8b | C1 | 18/18 | 83.3 (18) | 71.4 (14) | 9/9 | 100.0 (2) |
| qwen3:8b | C2 | 17/18 | 82.4 (17) | 78.6 (14) | 6/9 | — (0) |

## 10. Estabilidade entre repetições (J1, R01–R07; descritiva)

| Modelo | Condição | Células completas | % unânime (bin.) | Acordo par a par | κ Fleiss (bin.) | % unânime T01 (n) |
|---|---|---|---|---|---|---|
| gemma4:e2b | C1 | 72 | 94.4 | 0.97 | 0.18 | 100.0 (4) |
| gemma4:e2b | C2 | 63 | 98.4 | 0.99 | -0.01 | 60.0 (5) |
| gemma4:e4b | C1 | 67 | 98.5 | 0.98 | -0.01 | 100.0 (2) |
| gemma4:e4b | C2 | 73 | 98.6 | 0.99 | -0.00 | — (0) |
| llama3.1:8b | C1 | 60 | 90.0 | 0.90 | -0.03 | 37.5 (8) |
| llama3.1:8b | C2 | 68 | 95.6 | 0.97 | -0.01 | 25.0 (8) |
| llama3.2:1b | C1 | 68 | 47.1 | 0.65 | 0.22 | — (0) |
| llama3.2:1b | C2 | 64 | 75.0 | 0.79 | 0.21 | 25.0 (4) |
| llama3.2:3b | C1 | 76 | 75.0 | 0.81 | 0.04 | 16.7 (6) |
| llama3.2:3b | C2 | 81 | 92.6 | 0.95 | -0.03 | 28.6 (7) |
| nemotron-3-nano:4b | C1 | 75 | 94.7 | 0.97 | -0.02 | 0.0 (3) |
| nemotron-3-nano:4b | C2 | 71 | 97.2 | 0.98 | 0.32 | 14.3 (7) |
| qwen3.5:4b | C1 | 75 | 88.0 | 0.92 | 0.06 | 100.0 (7) |
| qwen3.5:4b | C2 | 75 | 94.7 | 0.96 | -0.02 | 60.0 (5) |
| qwen3.5:9b | C1 | 69 | 92.8 | 0.96 | -0.02 | 100.0 (7) |
| qwen3.5:9b | C2 | 79 | 96.2 | 0.96 | 0.24 | 77.8 (9) |
| qwen3:4b-q4_K_M | C1 | 75 | 93.3 | 0.96 | 0.14 | 54.5 (11) |
| qwen3:4b-q4_K_M | C2 | 74 | 98.6 | 0.99 | -0.00 | 27.3 (11) |
| qwen3:8b | C1 | 72 | 98.6 | 0.99 | -0.00 | 27.3 (11) |
| qwen3:8b | C2 | 82 | 98.8 | 0.99 | -0.00 | 40.0 (5) |

## 11. Critérios sem rótulo por citação inválida (falha por critério)

| Julgadora | Critério | C1 | C2 |
|---|---|---|---|
| J1 | C01 | 18 | 16 |
| J1 | C02 | 3 | 9 |
| J1 | R01 | 24 | 15 |
| J1 | R02 | 34 | 43 |
| J1 | R03 | 25 | 14 |
| J1 | R04 | 6 | 1 |
| J1 | R05 | 36 | 18 |
| J1 | R06 | 6 | 13 |
| J1 | R07 | 10 | 12 |
| J2 | C01 | 2 | 0 |
| J2 | C02 | 1 | 0 |
| J2 | R07 | 2 | 2 |

Totais: J1 C1 = 162, J1 C2 = 141 (de 6.462 critérios do J1); J2 C1 = 5, J2 C2 = 2. Detalhe por modelo: `11_ausencias_por_citacao.csv`.

## 12. Controle de sensibilidade dos instrumentos (adendo v5)

32 planos-base dos pilotos (textos únicos; nenhum igual a plano oficial). Fase base: J1 e J2 julgam as bases; elegível por defeito quem recebe `atendido` das duas no critério-alvo (para `etapas65`, também T01 consistente). Fase 2: os 32 intactos são julgados de novo (controle negativo) junto com as 152 variantes, em ordem de hash e com identificadores opacos. Cada variante tem um defeito inserido por regra determinística, sem LLM.

**Detecção pareada:** intacto `atendido` na fase 2 e variante ≠ `atendido`. **Falso alarme:** intacto ≠ `atendido`. Denominadores excluem critérios sem rótulo por citação inválida.

| Defeito | Alvo | Esperado | Pares | J1 detecção | J1 falso alarme | J1 outros critérios mudaram | J2 detecção | J2 falso alarme | J2 outros mudaram | T01 (intacto→variante) |
|---|---|---|---|---|---|---|---|---|---|---|
| avaliacao | R07 | diferente_de_atendido | 26 | 26/26 | 0/26 | 31/195 | 26/26 | 0/26 | 33/208 | divergente->divergente: 6, consistente->consistente: 19, nao_verificavel->nao_verificavel: 1 |
| materiais | R06 | diferente_de_atendido | 28 | 16/20 | 1/27 | 8/203 | 28/28 | 0/28 | 6/223 | divergente->divergente: 8, consistente->consistente: 18, nao_verificavel->nao_verificavel: 2 |
| duracao70 | R04 | diferente_de_atendido | 30 | 30/30 | 0/30 | 10/217 | 30/30 | 0/30 | 8/239 | divergente->divergente: 7, consistente->divergente: 21, nao_verificavel->divergente: 2 |
| etapas65 | R04 | atendido | 14 | 14/14 atendido | 0/14 | 3/104 | 14/14 atendido | 0/14 | 3/112 | consistente->divergente: 14 |
| objetivo | R03 | diferente_de_atendido | 28 | 23/26 | 0/26 | 6/203 | 28/28 | 0/28 | 2/223 | divergente->divergente: 7, consistente->consistente: 19, nao_verificavel->nao_verificavel: 2 |
| metodologia | R05 | diferente_de_atendido | 26 | 16/16 | 1/24 | 33/193 | 26/26 | 0/26 | 22/208 | divergente->divergente: 8, nao_verificavel->nao_verificavel: 2, consistente->consistente: 16 |

Elegibilidade (de 32 bases): avaliacao 26, materiais 28, duracao70 30, etapas65 14 (9 com T01 não consistente, 7 sem regra aplicável, 2 por rótulo), objetivo 28, metodologia 26. Variantes de J1 sem rótulo no critério-alvo: materiais 7 de 28, metodologia 8 de 26, objetivo 3 de 28 (ver seção 13).

## 13. Leitura dos resultados

**Leitura — H1 (confirmada).** C2 aumenta a chance de `atendido` (M1: OR 3,30 [2,23; 4,89], p ≈ 3·10⁻⁹), mas o ganho médio é pequeno em pontos percentuais (+3,7 pp [2,4; 5,0]) porque a maioria dos planos já atende aos requisitos em C1 (J1: 93,7% em C1 × 97,6% em C2). O efeito se mantém com a outra julgadora (Sensibilidade E: OR 2,47, +5,2 pp), no consenso J1 e J2 (OR 3,00, +6,1 pp) e sem o plano truncado.

**Leitura — H2 (apoio fraco).** A interação condição × tamanho tem a direção esperada (OR 0,70 [0,49; 1,00], p = 0,047), com ajuste singular (variância da inclinação aleatória ≈ 0). O padrão vem dos dois Llama menores: no Wilcoxon só llama3.2:1b (+21,2 pp) e llama3.2:3b (+8,6 pp) passam por Holm; o nemotron (4 B) não tem efeito. Tamanho e família se confundem, e o teto em modelos maiores limita o espaço para ganho (A6). Deve ser apresentado como indicativo, não conclusivo.

**Leitura — H3 (sem apoio).** A proporção de cronogramas divergentes não difere entre C1 e C2 (40 × 37 pares discordantes, p = 0,82). O descompasso entre a duração declarada e a soma das etapas depende sobretudo do modelo (llama3.2:1b 90,5% em C1; família qwen3.5 0% a 11%).

**Leitura — validade dos instrumentos.** As julgadoras não são lenientes: J2 detectou todos os defeitos aplicados (138/138 pareados) e J1 111/118 (94%; de 80% a 100% conforme o defeito), com falso alarme de 2/147 (J1) e 0/152 (J2), contados por intacto × critério-alvo. R04 e T01 se complementam como previsto: a duração declarada alterada é flagrada por R04, enquanto a soma alterada com total intacto passa em R04 (correto) e é detectada pelo T01 em 14/14. O teto observado é, portanto, majoritariamente real e não artefato de julgamento.

**Leitura — ausências não aleatórias no J1.** Quando o defeito remove conteúdo (materiais, metodologia), J1 tende a citar o texto da ficha, a citação falha e o critério fica sem rótulo; ou seja, as ausências do J1 tendem a ocultar `nao_atendido`. Na coleta, J1 perdeu 4,7% dos rótulos (162 em C1, 141 em C2), concentrados em R02 e R05. A Sensibilidade E com J2 (quase sem ausências) chega à mesma conclusão para H1, o que reduz a preocupação para H1, mas a limitação deve ser declarada.

## 14. Limitações e desvios declarados

- **Adendos e momentos:** v1 (26/11) e v2 (26/11) antes da coleta; v3 (28/11) após pilotos, antes da coleta oficial (think: false, troca do `qwen3:4b` Thinking-2507 por `qwen3:4b-q4_K_M`, T01 v2, falha por critério, corretude executável, estabilidade); v4 (29/11) após a coleta e antes de qualquer análise de efeito (J2 estendido como sensibilidade); v5 (03/12) após as análises principais (detalhes de execução do controle de sensibilidade; defeitos fixados desde o v1). Todos registrados com hash em `protocol/FREEZE_REFERENCES.json` e enviados ao GitHub antes das execuções correspondentes.
- Modelos avaliados **sem raciocínio explícito**; o comportamento padrão dos modelos com raciocínio não é representado.
- **LLM-as-judge sem gabarito humano** (restrição de prazo do comitê de ética): concordância entre julgadoras não é acurácia; o controle com defeitos inseridos mede detecção de defeitos explícitos, não qualidade pedagógica sutil.
- J2 (Google) e os modelos Gemma compartilham provedor; resultados com J2 são reportados também separadamente para Gemma (A3).
- Configurações das julgadoras não são idênticas (J1 com `reasoning.effort: low`; J2 sem raciocínio; temperatura padrão de cada API).
- Execução do J2 estendido interrompida por créditos esgotados (29/11–02/12) e do J1 por quedas de DNS (29/11); todas as tentativas estão registradas; nenhuma falha de infraestrutura consumiu o limite de tentativas.
- 2 slots sem plano (gemma4:e2b, C2) e 1 plano truncado; sem imputação.
- Corretude executável mede se o código roda, não se ensina corretamente; SQL com poucos pares verificáveis (10).
- Hardware não registrado pelo pipeline (observado na sessão: GPU com 6 GB de VRAM e 31 GB de RAM; os modelos de 8–9 B rodaram parcialmente na CPU).

## 15. Arquivos para consulta

- Tabelas completas da análise principal: `analysis/saidas/principal_v2/*.csv` e `resultados.json` (inclui contingências 3 × 3, versões, todas as tentativas do glmer).
- Análise estendida: `analysis/saidas/estendida_v2/`.
- Controle de sensibilidade: `sensitivity/resultados/relatorio.json`, `julgamentos.jsonl`, `planos.jsonl` (bases e variantes), `tentativas.jsonl.gz`.
- Planos gerados: `data/experimento_c1_c2_v2/real/geracao/planos/*.txt`; julgamentos: `julgamentos/J1|J2/resultados.jsonl` e `data/experimento_c1_c2_v2/j2_estendido/J2/resultados.jsonl`.
- Protocolo: `protocol/analysis_plan_addendum*.md` (v1–v5), `protocol/FREEZE_REFERENCES.json`; ficha de método: `docs/ficha_metodo.md`.
