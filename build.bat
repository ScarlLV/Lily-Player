@echo off
setlocal
cd /d "%~dp0"
if not exist .venv-build py -3.15 -m venv .venv-build || goto :fail
.venv-build\Scripts\python -m pip install -r requirements-build.txt || goto :fail
.venv-build\Scripts\python -m PyInstaller --noconfirm --clean --windowed --name "Lily Player" ^
  --icon assets\lily.ico ^
  --add-data "lily\qml;lily\qml" --add-data "lily\fonts;lily\fonts" --add-data "assets;assets" ^
  --hidden-import PySide6.QtQuick --hidden-import PySide6.QtQuickControls2 ^
  main.py || goto :fail
copy /y LICENSE "dist\Lily Player\" >nul
copy /y NOTICE.md "dist\Lily Player\" >nul
echo.
echo Done: dist\Lily Player\Lily Player.exe
pause
exit /b 0
:fail
echo.
echo Build failed, see the messages above.
pause
exit /b 1
