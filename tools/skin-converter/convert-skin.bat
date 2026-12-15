@echo off
rem Drag your Minecraft Java skin PNG onto this file (Windows).
rem It asks for your game folder, converts the skin, and writes a
rem ready-to-use TTMod mod folder named skin-import next to this file.
if "%~1"=="" (
  echo Drag your skin PNG file onto convert-skin.bat
  pause
  exit /b 1
)
set /p GAME=Paste your Minecraft Story Mode game folder (the one with archives\ in it), then Enter:
if "%GAME%"=="" (
  echo No folder given.
  pause
  exit /b 1
)
python "%~dp0convert_java_skin.py" "%~1" "%GAME%" --out "%~dp0skin-import"
echo.
echo Now move the skin-import folder into your game's mods\ folder.
pause
