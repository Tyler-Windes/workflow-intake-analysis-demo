@echo off
setlocal
cd /d "%~dp0.."
if errorlevel 1 exit /b 1
if not defined WORKFLOW_INTAKE_PYTHON set "WORKFLOW_INTAKE_PYTHON=python"

"%WORKFLOW_INTAKE_PYTHON%" scripts\check_release_version.py
if errorlevel 1 exit /b 1
if not errorlevel 0 exit /b 1
"%WORKFLOW_INTAKE_PYTHON%" scripts\check_ci_trigger_contract.py
if errorlevel 1 exit /b 1
if not errorlevel 0 exit /b 1
"%WORKFLOW_INTAKE_PYTHON%" scripts\check_generated_artifacts.py
if errorlevel 1 exit /b 1
if not errorlevel 0 exit /b 1
"%WORKFLOW_INTAKE_PYTHON%" -m ruff check .
if errorlevel 1 exit /b 1
if not errorlevel 0 exit /b 1
"%WORKFLOW_INTAKE_PYTHON%" -m ruff format --check .
if errorlevel 1 exit /b 1
if not errorlevel 0 exit /b 1
"%WORKFLOW_INTAKE_PYTHON%" -m mypy src scripts
if errorlevel 1 exit /b 1
if not errorlevel 0 exit /b 1
"%WORKFLOW_INTAKE_PYTHON%" -m pytest
if errorlevel 1 exit /b 1
if not errorlevel 0 exit /b 1

endlocal & exit /b 0
