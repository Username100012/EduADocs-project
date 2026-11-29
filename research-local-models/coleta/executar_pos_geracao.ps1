# Coleta oficial v2, continuação automática (autorizada pelo pesquisador em 28/11/2026):
#  1. espera a geração terminar (linha "Fim." no log da geração);
#  2. uma nova passada de geração, só para slots pendentes;
#  3. verificação T01 dos planos novos;
#  4. J1 em todos os planos (até 3 falhas de conteúdo por plano; depois, falha por critério);
#  5. até 2 passadas extras do J1, 5 min depois, só para planos pendentes por falha de
#     infraestrutura (retomada prevista no protocolo; julgamentos válidos não são refeitos).
# Mantém o Windows acordado enquanto executa, sem alterar o plano de energia.
$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$python = "C:\Users\Jeffe\.venvs\eduadocs-estudo2\Scripts\python.exe"
$cli = "scripts\experimento_c1_c2_v2.py"
$logs = Join-Path $raiz "data\experimento_c1_c2_v2\real\logs"
$log = Join-Path $logs ("pos_geracao_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")

Add-Type -Namespace Energia -Name Estado2 -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
"@
$CONTINUO = [uint32]"0x80000000"; $SISTEMA = [uint32]"0x00000001"
[Energia.Estado2]::SetThreadExecutionState($CONTINUO -bor $SISTEMA) | Out-Null

function Registrar($texto) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $texto" | Tee-Object -FilePath $log -Append }
function Rodar([string[]]$argumentos) {
    Registrar ("Executando: " + ($argumentos -join " "))
    & $python -B $cli @argumentos 2>&1 | Tee-Object -FilePath $log -Append
    Registrar "Terminou com código $LASTEXITCODE."
}

try {
    Registrar "Aguardando o fim da geração oficial."
    do {
        Start-Sleep -Seconds 60
        $fim = Get-ChildItem $logs -Filter "geracao_*.log" | Where-Object { (Get-Content $_.FullName -Raw) -match "Fim\. Suspens" }
    } until ($fim)
    Registrar "Geração concluída. Iniciando a continuação."
    Rodar @("gerar", "--modo", "real", "--autorizar-chamadas-reais")
    Rodar @("verificar", "--modo", "real")
    Rodar @("julgar", "--julgadora", "J1", "--modo", "real", "--autorizar-chamadas-reais")
    foreach ($passada in 2..3) {
        Start-Sleep -Seconds 300
        Registrar "Passada $passada do J1 (só planos pendentes por falha de infraestrutura)."
        Rodar @("julgar", "--julgadora", "J1", "--modo", "real", "--autorizar-chamadas-reais")
    }
    Rodar @("status", "--modo", "real")
} finally {
    [Energia.Estado2]::SetThreadExecutionState($CONTINUO) | Out-Null
    Registrar "Fim da continuação. Suspensão automática liberada."
}
