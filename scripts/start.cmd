@echo off
rem Start the local AkiForensics workbench (loopback only).
setlocal
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
  set PY=.venv\Scripts\python.exe
) else (
  set PY=python
)
"%PY%" -m akiforensics workbench %*
endlocal
