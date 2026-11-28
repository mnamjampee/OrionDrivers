@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Ищем собранный exe любой версии (OrionDrivers_v1.2.3.exe)
set "EXE="
for %%f in ("%~dp0OrionDrivers_v*.exe") do (
    if exist "%%~ff" set "EXE=%%~ff"
)
if defined EXE (
    start "" "%EXE%"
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
echo Не найден ни OrionDrivers_v*.exe, ни Python.
echo Соберите exe: tools\build_exe.bat  (или запустите app\main.py вручную).
echo.
pause
