# Análise e integridade — estudo 2

Implementação das análises do [adendo pré-registrado](../protocol/analysis_plan_addendum.md)
(`adendo-analise-v1`). Tudo lê o SQLite em **modo somente leitura**; nada aqui altera a
fila, os registros ou os arquivos congelados. Execute a partir de `research-local-models/`.

## Ambiente

- Python 3.12 com `pandas`, `numpy`, `scipy` (já presentes) e `statsmodels` + `patsy`,
  usados só no nível S3 (GEE). Instalação isolada, sem tocar no Python do sistema:
  `python -m pip install --target analysis/.pydeps --no-deps -r analysis/requirements.txt`.
- **R ≥ 4.3 com `lme4` e `jsonlite`**, para M1/M2 (`glmm.R`). No Windows, instale o R
  pelo CRAN, rode `install.packages(c("lme4", "jsonlite"))` e informe o executável com
  `--rscript "C:\Program Files\R\R-4.x.x\bin\Rscript.exe"` ou com a variável
  `EDUADOCS_RSCRIPT`. Sem R, a etapa é registrada como `nao_executado` e **não** é
  substituída automaticamente pela GEE.
- Instalação de referência (26/11/2026): R 4.6.2 via `winget`, só para o usuário, em
  `C:\Users\Jeffe\AppData\Local\Programs\R\R-4.6.2`, com lme4 2.1.0 e jsonlite 2.0.0 na
  biblioteca do usuário. No WSL, use
  `--rscript /mnt/c/Users/Jeffe/AppData/Local/Programs/R/R-4.6.2/bin/Rscript.exe`; os
  caminhos são convertidos para o Windows automaticamente.

## Comandos

```console
# Integridade (sementes, equivalência C1/C2, modelos, contagens)
python integrity/check_integrity.py                       # banco oficial
python integrity/check_integrity.py --banco data/piloto_v1/real/experimento.sqlite \
    --saida integrity/relatorios/piloto --rotulo "PILOTO — não usar no artigo"

# Análises 1–7 do adendo
python analysis/run_all.py --banco data/piloto_v1/real/experimento.sqlite \
    --saida analysis/saidas/piloto --rotulo "PILOTO — não usar no artigo"

# Hashes do adendo e do protocolo congelado
python protocol/gerar_referencias.py --conferir
```

## Saídas de `run_all.py`

| Arquivo | Análise do adendo |
|---|---|
| `1_rotulos_por_modelo_condicao_criterio.csv` | Distribuição dos três rótulos por julgadora × modelo × condição × critério, separando `nao_atendido` por ausência e por contradição |
| `glmm/` e seção 2 do relatório | M1 (H1) e M2 (H2), sensibilidades A–D e coerência; nível de simplificação usado |
| `3_wilcoxon_por_modelo.csv` | Wilcoxon pareado por modelo, Holm, rank-biserial e IC bootstrap |
| `4_efeito_C2_por_modelo.svg` | Efeito C2 − C1 (pp) com IC, modelos ordenados por parâmetros |
| `5_concordancia.csv` e `resultados.json` | Acordo, κ e AC1 (binário e três rótulos), contingências 3 × 3 |
| `6_temporal.csv` | T01 por modelo × condição e McNemar exato (H3) |
| `7_operacionais.csv` | Latência e tokens: mediana por tópico, depois mediana e IIQ |
| `falhas.csv` | Falhas de geração e julgamento por tipo, sem imputação |

Toda saída leva o rótulo informado em `--rotulo` (título do relatório, primeira coluna
dos CSVs e título do gráfico).

## Testes

`tests/test_analysis.py` usa dados **sintéticos** (`tests/sintetico.py`) que passam pelo
mesmo `Banco`, validação de contrato e verificador temporal do pipeline. O teste do
`glmm.R` roda quando há um Rscript disponível e é pulado caso contrário.
