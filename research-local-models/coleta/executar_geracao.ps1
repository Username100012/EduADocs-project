# Coleta oficial v2: geração (Ollama local) seguida da verificação T01.
# Roda independente do VS Code. Mantém o Windows acordado só enquanto executa
# (SetThreadExecutionState), sem alterar o plano de energia.
# Uso, a partir de research-local-models\:
#   powershell -ExecutionPolicy Bypass -File coleta\executar_geracao.ps1
$ErrorActionPreference = "Continue"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$python = "C:\Users\Jeffe\.venvs\eduadocs-estudo2\Scripts\python.exe"
$logs = Join-Path $raiz "data\experimento_c1_c2_v2\real\logs"
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$carimbo = Get-Date -Format "yyyyMMdd-HHmmss"
$log = Join-Path $logs "geracao_$carimbo.log"

Add-Type -Namespace Energia -Name Estado -MemberDefinition @"
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
"@
$CONTINUO = [uint32]"0x80000000"; $SISTEMA = [uint32]"0x00000001"
[Energia.Estado]::SetThreadExecutionState($CONTINUO -bor $SISTEMA) | Out-Null

function Registrar($texto) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $texto" | Tee-Object -FilePath $log -Append }
try {
    Registrar "Início da geração oficial (pipeline v2, config/pipeline_v2.yaml)."
    & $python -B scripts\experimento_c1_c2_v2.py gerar --modo real --autorizar-chamadas-reais 2>&1 | Tee-Object -FilePath $log -Append
    Registrar "Geração terminou (código $LASTEXITCODE). Iniciando verificação T01."
    & $python -B scripts\experimento_c1_c2_v2.py verificar --modo real 2>&1 | Tee-Object -FilePath $log -Append
    Registrar "Verificação T01 terminou (código $LASTEXITCODE)."
} finally {
    [Energia.Estado]::SetThreadExecutionState($CONTINUO) | Out-Null
    Registrar "Fim. Suspensão automática liberada."
}
