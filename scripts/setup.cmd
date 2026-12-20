@echo off
rem One-time setup for the AkiForensics workbench.
setlocal
cd /d "%~dp0.."
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11+ is required on PATH.
  exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo ffmpeg/ffprobe must be on PATH for audio analysis.
  exit /b 1
)
python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install ".[workbench]"
echo Setup finished. Run scripts\start.cmd to open the workbench.
endlocal
