# J2 (gemini-3.8-flash) na coleta oficial v2: os 120 planos da amostra pré-registrada.
# Passada principal + até 2 passadas, 2 min depois, só para planos pendentes por falha de infraestrutura.
# A chave é lida da variável de usuário do Windows, sem ser exibida.
$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$env:GEMINI_API_KEY = [Environment]::GetEnvironmentVariable("GEMINI_API_KEY", "User")
$python = "C:\Users\Jeffe\.venvs\eduadocs-estudo2\Scripts\python.exe"
$log = Join-Path $raiz ("data\experimento_c1_c2_v2\real\logs\j2_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
Add-Type -Namespace Energia -Name Estado4 -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
"@
$CONTINUO = [uint32]"0x80000000"; $SISTEMA = [uint32]"0x00000001"
[Energia.Estado4]::SetThreadExecutionState($CONTINUO -bor $SISTEMA) | Out-Null
function Registrar($texto) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $texto" | Tee-Object -FilePath $log -Append }
try {
    if (-not $env:GEMINI_API_KEY) { Registrar "GEMINI_API_KEY ausente; J2 não executado."; return }
    foreach ($passada in 1..3) {
        Registrar "J2, passada $passada."
        & $python -B scripts\experimento_c1_c2_v2.py julgar --julgadora J2 --modo real --autorizar-chamadas-reais 2>&1 | Tee-Object -FilePath $log -Append
        Registrar "Passada $passada terminou (código $LASTEXITCODE)."
        if ($passada -lt 3) { Start-Sleep -Seconds 120 }
    }
} finally {
    [Energia.Estado4]::SetThreadExecutionState($CONTINUO) | Out-Null
    Registrar "Fim do J2. Suspensão automática liberada."
}
