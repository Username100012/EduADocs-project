# Adendo v4 — J2 estendido a todos os planos (estudo 2, C1/C2)

- **Versão:** `adendo-v4` · **Data:** 29/11/2026
- **Relação com os anteriores:** mantém os adendos v1 (`9652c315…`), v2 (`ecc76600…`) e v3 (`4e363e8b…`).
  Hipóteses, modelos estatísticos, α e a **análise principal (H1 e H2 com J1)** não mudam.
- **Natureza:** extensão da coleta de julgamentos e análise de **sensibilidade adicional**, decidida
  depois da coleta e **antes de qualquer análise de efeito** (C1 × C2, modelos, critérios).

## 1. Motivação

No desenho pré-registrado, J2 (`gemini-3.8-flash`) julga só a amostra de 120 planos, para estimar a
concordância com J1 e para as sensibilidades A–C. Estender J2 aos demais planos permite (a) medir a
concordância J1 × J2 em todos os planos e (b) verificar se as conclusões de H1 dependem da julgadora,
objeção central a estudos com LLM-juíza. O custo adicional é baixo.

## 2. O que já havia sido observado antes deste adendo (transparência)

Somente informação operacional e descritiva agregada, sem qualquer comparação entre condições,
modelos ou critérios:

- geração: 718/720 planos; 2 falhas (gemma4:e2b, condição C2, laço de repetição abortado pelo Ollama);
- T01: totais de estados (357 consistentes, 184 divergentes, 177 não verificáveis), sem desagregação;
- J1: 718/718 julgados (482 completos, 236 consolidados por critério); totais de critérios ausentes
  por citação inválida por critério (303 de 6.462; mais frequentes em R02 e R05);
- J2 (amostra): 120/120 julgados (118 completos, 2 consolidados por critério);
- os rótulos de J1 e J2 de **um único plano** (llama3.2:1b, ap-03, C1, rep. 1), mostrados como exemplo
  do formato do julgamento;
- custo e latência das chamadas.

Nenhum modelo estatístico, teste, proporção de `atendido` por condição ou estatística de concordância
foi calculado sobre os dados oficiais.

## 3. Procedimento

- **Script:** `coleta/j2_estendido.py` (SHA-256 `e26faff6ab1c2836eaab89c6e317af19c64e10f7382fdb3d5a831cfd94d2cc2f`).
  Reutiliza **sem alteração** as funções congeladas de `scripts/c1c2_v2/pipeline.py`: montagem da
  requisição (mesma instrução de sistema, manual e rubrica), validação (esquema, identidade,
  citações normalizadas), limite de 3 falhas de conteúdo e consolidação por critério.
- **Configuração:** a mesma de `config/pipeline_v2.yaml` (J2 = `gemini-3.8-flash`, `maxOutputTokens: 6000`,
  timeout 300 s).
- **Alvo:** os 598 planos entregues fora da amostra J2 (600 slots fora da amostra menos as 2 falhas
  de geração). Cada plano mantém o `id_plano` e o texto do banco oficial.
- **Banco separado:** `data/experimento_c1_c2_v2/j2_estendido/experimento.sqlite`, que registra a
  assinatura do banco oficial (`d161047b…`). O banco oficial é aberto só para leitura e não é alterado.
- **Tentativas:** mesma política do adendo v3 (falha por critério após 3 falhas de conteúdo; falhas
  de infraestrutura retomadas). Todas as tentativas ficam registradas e são exportadas
  (`j2_estendido/J2/tentativas.jsonl.gz`, `J2/resultados.jsonl`).

## 4. Análises

1. **Análise principal e pré-registrada: inalterada.** É executada só sobre o banco oficial
   (`run_all.py` sem `--j2-estendido`), com J2 restrito à amostra, como nos adendos v1–v3.
2. **Análise estendida (sensibilidade; saída separada):** a mesma análise, com J2 cobrindo todos os
   planos (`run_all.py --j2-estendido …`):
   - **concordância J1 × J2** em todos os planos com os dois julgamentos (binária e três rótulos,
     acordo, κ, AC1, com Gemma e demais separados, como no adendo v2, A3); a concordância na amostra
     de 120 continua sendo a pré-registrada;
   - **Sensibilidade E:** M1 com J2 em todos os planos (no relatório estendido, `sens_A_J2`);
   - **Sensibilidade C ampliada:** consenso estrito J1 e J2 em todos os planos (`sens_C_consenso`);
   - `sens_B_J1_amostra` continua restrita à amostra pré-registrada.
3. **Interpretação:** se a Sensibilidade E divergir da análise principal, as duas são reportadas,
   sem eleger a mais favorável. Os modelos Gemma são reportados também separadamente nas análises
   com J2 (mesma família do provedor de J2).

## 5. Alterações de código (sem mudança de método na análise principal)

- `analysis/dados.py`: `carregar(..., j2_estendido=None)` junta os julgamentos J2 do banco estendido,
  conferindo que ele pertence a esta coleta e que não duplica julgamentos.
- `analysis/run_all.py`: opção `--j2-estendido`; nota no relatório estendido; a amostra da
  Sensibilidade B passa a ser "planos julgados por J2 **e** marcados na amostra pré-registrada"
  (idêntica à definição anterior na análise principal, em que J2 só julgou a amostra).
- `protocol/gerar_referencias.py`: registro de atualizações posteriores (`--registrar-atualizacao`); a
  conferência usa o hash mais recente de cada arquivo, sem apagar os registros anteriores.
- Testes: `tests/test_j2_estendido.py`.

## 6. Registro

Este adendo e os arquivos acima são registrados em `protocol/FREEZE_REFERENCES.json` como
`adendo-v4`, e o commit é enviado ao GitHub **antes** da execução do J2 estendido.
