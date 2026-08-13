Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot

$PythonExecutable = if ($env:WORKFLOW_INTAKE_PYTHON) { $env:WORKFLOW_INTAKE_PYTHON } else { 'python' }

function Invoke-NativeChecked {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [Parameter(Mandatory = $true)]
        [string[]]$ArgumentList
    )

    & $FilePath @ArgumentList
    $NativeExitCode = $LASTEXITCODE
    if ($NativeExitCode -ne 0) {
        throw "Native command failed with exit code $NativeExitCode`: $FilePath $($ArgumentList -join ' ')"
    }
}

Invoke-NativeChecked -FilePath $PythonExecutable -ArgumentList @('scripts/check_release_version.py')
Invoke-NativeChecked -FilePath $PythonExecutable -ArgumentList @('scripts/check_ci_trigger_contract.py')
Invoke-NativeChecked -FilePath $PythonExecutable -ArgumentList @('scripts/check_generated_artifacts.py')
Invoke-NativeChecked -FilePath $PythonExecutable -ArgumentList @('-m', 'ruff', 'check', '.')
Invoke-NativeChecked -FilePath $PythonExecutable -ArgumentList @('-m', 'ruff', 'format', '--check', '.')
Invoke-NativeChecked -FilePath $PythonExecutable -ArgumentList @('-m', 'mypy', 'src', 'scripts')
Invoke-NativeChecked -FilePath $PythonExecutable -ArgumentList @('-m', 'pytest')
