@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo [1/3] Ставлю PyInstaller в .build\pyi ...
python -m pip install --target ".build\pyi" --disable-pip-version-check pyinstaller || goto :error

echo [2/3] Собираю exe ...
set PYTHONPATH=%CD%\.build\pyi
python -m PyInstaller --noconfirm --onefile --windowed ^
    --name "OrionDrivers_v1.6.0" ^
    --icon "app\assets\app.ico" ^
    --add-data "app\catalog.json;app" ^
    --add-data "drivers_pack;drivers_pack" ^
    --distpath "dist" --workpath ".build\work" --specpath ".build" ^
    "app\main.py" || goto :error

echo [3/3] Готово: dist\OrionDrivers_v1.6.0.exe
pause
exit /b 0

:error
echo.
echo Сборка не удалась. Проверьте, что установлен Python 3.10+ и есть интернет.
pause
exit /b 1
