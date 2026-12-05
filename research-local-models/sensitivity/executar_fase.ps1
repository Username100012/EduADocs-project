# Controle de sensibilidade (adendo v5): julga um grupo (base | fase2) com J1 e depois J2.
# Uso: powershell -ExecutionPolicy Bypass -File sensitivity\executar_fase.ps1 -Grupo base
param([Parameter(Mandatory = $true)][ValidateSet("base", "fase2")][string]$Grupo)
$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$env:GEMINI_API_KEY = [Environment]::GetEnvironmentVariable("GEMINI_API_KEY", "User")
$python = "C:\Users\Jeffe\.venvs\eduadocs-estudo2\Scripts\python.exe"
New-Item -ItemType Directory -Force -Path "sensitivity\logs" | Out-Null
$log = Join-Path $raiz ("sensitivity\logs\" + $Grupo + "_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")
Add-Type -Namespace Energia -Name Estado6 -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
"@
$CONTINUO = [uint32]"0x80000000"; $SISTEMA = [uint32]"0x00000001"
[Energia.Estado6]::SetThreadExecutionState($CONTINUO -bor $SISTEMA) | Out-Null
function Registrar($texto) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $texto" | Tee-Object -FilePath $log -Append }
try {
    foreach ($j in "J1", "J2") {
        foreach ($passada in 1..2) {
            Registrar "Grupo $Grupo, $j, passada $passada."
            & $python -B sensitivity\controle.py julgar --grupo $Grupo --julgadora $j --autorizar-chamadas-reais 2>&1 | Tee-Object -FilePath $log -Append
            Registrar "$j passada $passada terminou (código $LASTEXITCODE)."
            if ($passada -eq 1) { Start-Sleep -Seconds 60 }
        }
    }
    & $python -B sensitivity\controle.py status 2>&1 | Tee-Object -FilePath $log -Append
} finally {
    [Energia.Estado6]::SetThreadExecutionState($CONTINUO) | Out-Null
    Registrar "Fim do grupo $Grupo. Suspensão automática liberada."
}
