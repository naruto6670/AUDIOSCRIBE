@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONPATH=%~dp0src
set HF_HOME=%~dp0models
set HF_HUB_CACHE=%~dp0models
set HF_XET_CACHE=%~dp0models\xet
set XDG_CACHE_HOME=%~dp0models
start "" "%~dp0.venv\Scripts\pythonw.exe" -m audio_scribe
