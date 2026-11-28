@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if exist "OrionDrivers_v1.0.0.exe" (
    start "" "OrionDrivers_v1.0.0.exe"
    exit /b 0
)

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0app\main.py"
    exit /b 0
)

where python >nul 2>&1
if %errorlevel%==0 (
    start "" python "%~dp0app\main.py"
    exit /b 0
)

echo.
echo Не найден ни OrionDrivers_v1.0.0.exe, ни Python.
echo Соберите exe: tools\build_exe.bat  (или запустите app\main.py вручную).
echo.
pause
