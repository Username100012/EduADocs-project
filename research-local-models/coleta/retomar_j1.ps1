# Retomada do J1 (coleta oficial v2): só planos pendentes por falha de infraestrutura.
# Até 5 passadas, 2 min entre elas; julgamentos válidos e planos esgotados não são refeitos.
$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$python = "C:\Users\Jeffe\.venvs\eduadocs-estudo2\Scripts\python.exe"
$log = Join-Path $raiz ("data\experimento_c1_c2_v2\real\logs\retomada_j1_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
Add-Type -Namespace Energia -Name Estado3 -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
"@
$CONTINUO = [uint32]"0x80000000"; $SISTEMA = [uint32]"0x00000001"
[Energia.Estado3]::SetThreadExecutionState($CONTINUO -bor $SISTEMA) | Out-Null
function Registrar($texto) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $texto" | Tee-Object -FilePath $log -Append }
try {
    foreach ($passada in 1..5) {
        Registrar "Retomada do J1, passada $passada."
        & $python -B scripts\experimento_c1_c2_v2.py julgar --julgadora J1 --modo real --autorizar-chamadas-reais 2>&1 | Tee-Object -FilePath $log -Append
        Registrar "Passada $passada terminou (código $LASTEXITCODE)."
        if ($passada -lt 5) { Start-Sleep -Seconds 120 }
    }
} finally {
    [Energia.Estado3]::SetThreadExecutionState($CONTINUO) | Out-Null
    Registrar "Fim da retomada do J1. Suspensão automática liberada."
}
