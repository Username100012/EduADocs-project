# Estudo 2 — Modelos locais e formato do prompt (C1/C2)

Pipeline autocontido para gerar planos de aula com dez modelos abertos via Ollama,
sob duas formas de instrução com a mesma informação (C1: texto corrido; C2:
campos rotulados), e julgá-los com duas LLMs de famílias distintas (J1 e J2).
O estudo 1, já publicado e congelado, está em [`../research/`](../research/README.md)
e na tag `estudo1-congelado`. Os dois estudos não compartilham código, rubrica
nem dados, e seus resultados não devem ser somados.

**Estado:** fila preparada antes da coleta (720 vagas, 60 pares de J2 fixados);
nenhuma geração ou julgamento real executado.

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `insumos/` | `topicos.yaml` (12 fichas), `rubrica.yaml` e `manual_avaliacao.md` (instrumento das julgadoras), `c1_c2_graduacao_v1/` (24 prompts validados e relatório de validação) |
| `config/` | `pipeline.yaml` (modelos, sementes, julgadoras, política) e `cenarios_simulados.json` (falhas simuladas para testes) |
| `scripts/` | `experimento_c1_c2.py` (CLI), `preparar_prompts_c1_c2.py` (gera/verifica os prompts) e o pacote `c1c2/` |
| `tests/` | 45 testes offline: pipeline completo simulado, rubrica e preparação dos prompts |
| `docs/PIPELINE.md` | Estados, retentativas, amostra de J2, verificação objetiva do tempo e contrato das julgadoras |
| `data/experimento_c1_c2_v1/real/` | Fila pré-coleta (`fila.jsonl`, `pares_j2.json`, `status.json`) versionada; banco SQLite e simulações ficam fora do git |

## Uso

Todos os comandos rodam **a partir desta pasta** (`research-local-models/`). Os
caminhos da configuração são relativos a ela.

```console
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p "test_*.py"
python scripts/preparar_prompts_c1_c2.py --verificar
python scripts/experimento_c1_c2.py status --modo real
```

Os comandos de geração e julgamento reais, que exigem `--autorizar-chamadas-reais`,
estão em [`docs/PIPELINE.md`](docs/PIPELINE.md). O SQLite é a fonte de verdade e
grava os hashes dos scripts e da configuração; **não mova nem edite esses arquivos
depois de iniciar a coleta**, pois o pipeline recusará a retomada.

## Análise pré-registrada

O plano de análise está em [`protocol/analysis_plan_addendum.md`](protocol/analysis_plan_addendum.md),
registrado antes da coleta, com hashes em `protocol/FREEZE_REFERENCES.json`. Os scripts de
integridade e de análise, somente leitura, estão em `integrity/` e `analysis/`
(ver [`analysis/README.md`](analysis/README.md)).

## Proveniência

Migrado em 16/11/2026 da pasta de trabalho local, sem alterar o conteúdo do
catálogo, da rubrica ou dos prompts; apenas os caminhos foram ajustados ao novo
layout (ver histórico do git). A fila foi recriada com `preparar --modo real`:
pares, sementes, ordem e prompts são idênticos à preparação anterior; só os
identificadores opacos `id_plano` (UUID aleatório) foram renovados.
