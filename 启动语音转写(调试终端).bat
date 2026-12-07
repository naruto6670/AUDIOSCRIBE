@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONPATH=%~dp0src
set HF_HOME=%~dp0models
set HF_HUB_CACHE=%~dp0models
set HF_XET_CACHE=%~dp0models\xet
set XDG_CACHE_HOME=%~dp0models
"%~dp0.venv\Scripts\python.exe" -m audio_scribe
if errorlevel 1 (
    echo.
    echo [错误] 程序异常退出，请查看上方日志信息。
    pause
)
