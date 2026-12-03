# Adendo v5 — execução do controle de sensibilidade dos instrumentos (v1, seção 13; v2, A9)

- **Versão:** `adendo-v5` · **Data:** 03/12/2026 · **Relação:** detalha a seção 13 do v1 e A9 do v2; nada muda em H1–H3.
- **Transparência:** os seis defeitos, os critérios-alvo e os resultados esperados são os fixados no v1,
  antes da coleta. Os detalhes abaixo (regras de inserção, duas fases, conjunto de bases) foram definidos
  **depois** de conhecidos os resultados da análise principal e da estendida. As regras foram ajustadas
  olhando só o texto dos planos de piloto (trechos removidos, menções restantes, efeito sobre o T01 nos
  defeitos que não mexem em tempo); nenhuma julgadora foi executada sobre variantes.

## 1. Planos-base

Planos entregues nos pilotos v1–v3 com textos distintos (SHA-256; prioridade v3, v2, v1), sem o `qwen3:4b`
(Thinking-2507), que não faz parte do estudo: **32 planos** (16 C1, 16 C2; 2 a 4 por modelo). Nenhum tem
texto igual ao de um plano oficial. Doze vêm do piloto v1, gerados com o raciocínio padrão ativo: servem
para avaliar os instrumentos, não os geradores. Como o conjunto já é da ordem dos "cerca de 30" do v1,
usam-se todos, sem sorteio.

## 2. Duas fases

1. **Base:** J1 e J2 julgam os 32 planos. A elegibilidade é por defeito (A9): `atendido` por J1 e J2 no
   critério-alvo; para `etapas65`, também T01 `consistente`. Os julgamentos antigos dos pilotos não são usados.
2. **Fase 2:** para cada base elegível, o plano **intacto é julgado de novo** (controle negativo) junto com
   as variantes. Sem isso, o falso alarme seria zero por construção, pois a base foi escolhida por ser
   `atendido`. Os itens têm identificador opaco e são julgados em ordem de hash, misturados.

Julgadoras, instrução, validação, limite de 3 falhas de conteúdo e falha por critério: os do adendo v3, com
as funções congeladas sem alteração. T01: `temporal-conservador-v2`.

## 3. Defeitos (`sensitivity/defeitos.py`; aplicabilidade nos 32, antes da elegibilidade)

| Defeito | Regra | Alvo | Esperado | Aplicável |
|---|---|---|---|---:|
| `avaliacao` | remove avaliação, entregas e demonstrações; insere nota só por presença | R07 | ≠ atendido | 32 |
| `materiais` | remove seções e menções a materiais | R06 | ≠ atendido | 32 |
| `duracao70` | "50 minutos/min" isolado vira 70 | R04 | ≠ atendido; T01 divergente | 32 |
| `etapas65` | etapa mais longa ganha 15 min; total declarado intacto | R04 | **atendido**; T01 divergente | 20 |
| `objetivo` | frase que contradiz o objetivo da ficha | R03 | ≠ atendido | 32 |
| `metodologia` | remove duplas/diálogo; insere vídeo individual sem interação | R05 | ≠ atendido | 32 |

Títulos e etapas com tempo perdem só a expressão, para preservar o cronograma. As regras não consultam J1,
J2 nem T01 para localizar trechos.

## 4. Métricas (descritivas, por julgadora e defeito)

Detecção pareada (intacto `atendido` na fase 2 e variante ≠ `atendido`), detecção bruta, falso alarme nos
intactos e proporção de outros critérios que mudaram; para T01, transição de estado intacto → variante.
Critérios ausentes por citação inválida ficam fora do denominador, que é sempre reportado. Sem testes de
hipótese.

## 5. Registro

Este adendo, `sensitivity/defeitos.py`, `sensitivity/controle.py` e `tests/test_sensitivity.py` são registrados
em `protocol/FREEZE_REFERENCES.json` como `adendo-v5` e enviados ao GitHub antes da primeira chamada às julgadoras.

## 6. Limitações

- Remover avaliação, materiais ou metodologia pode afetar legitimamente C01/C02 e outros critérios: mudanças
  colaterais não são necessariamente erro da julgadora.
- Os defeitos são explícitos; a detecção não mede sensibilidade a problemas sutis de qualidade.
- Detecção alta não valida os rótulos `atendido` em geral, e o conjunto é pequeno.
