@echo off
setlocal
cd /d "%~dp0"
python yt_shorts_remover.py %*
if %ERRORLEVEL% neq 0 (
    echo.
    pause
)
