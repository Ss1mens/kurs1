@echo off
chcp 65001 > nul
cd /d "%~dp0"

where py > nul 2>&1
if %errorlevel%==0 (
    start "Сервер склада" cmd /k "py server.py"
    timeout /t 2 /nobreak > nul
    start "" "http://127.0.0.1:8000"
    exit /b
)

where python > nul 2>&1
if %errorlevel%==0 (
    start "Сервер склада" cmd /k "python server.py"
    timeout /t 2 /nobreak > nul
    start "" "http://127.0.0.1:8000"
    exit /b
)

echo Python не найден.
echo Установите Python 3 и отметьте пункт Add Python to PATH.
pause
