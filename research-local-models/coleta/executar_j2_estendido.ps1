# Adendo v4: J2 (gemini-3.8-flash) nos 598 planos fora da amostra, em banco separado.
# Passada principal + até 2 passadas, 2 min depois, para planos pendentes por falha de infraestrutura.
$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$env:GEMINI_API_KEY = [Environment]::GetEnvironmentVariable("GEMINI_API_KEY", "User")
$python = "C:\Users\Jeffe\.venvs\eduadocs-estudo2\Scripts\python.exe"
$pasta = Join-Path $raiz "data\experimento_c1_c2_v2\j2_estendido"
New-Item -ItemType Directory -Force -Path (Join-Path $pasta "logs") | Out-Null
$log = Join-Path $pasta ("logs\j2_estendido_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
Add-Type -Namespace Energia -Name Estado5 -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
"@
$CONTINUO = [uint32]"0x80000000"; $SISTEMA = [uint32]"0x00000001"
[Energia.Estado5]::SetThreadExecutionState($CONTINUO -bor $SISTEMA) | Out-Null
function Registrar($texto) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $texto" | Tee-Object -FilePath $log -Append }
try {
    if (-not $env:GEMINI_API_KEY) { Registrar "GEMINI_API_KEY ausente; nada executado."; return }
    foreach ($passada in 1..3) {
        Registrar "J2 estendido, passada $passada."
        & $python -B coleta\j2_estendido.py julgar --autorizar-chamadas-reais 2>&1 | Tee-Object -FilePath $log -Append
        Registrar "Passada $passada terminou (código $LASTEXITCODE)."
        if ($passada -lt 3) { Start-Sleep -Seconds 120 }
    }
} finally {
    [Energia.Estado5]::SetThreadExecutionState($CONTINUO) | Out-Null
    Registrar "Fim do J2 estendido. Suspensão automática liberada."
}
