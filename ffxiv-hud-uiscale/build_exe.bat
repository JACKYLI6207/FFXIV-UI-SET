@echo off
setlocal
cd /d "%~dp0"
REM 只輸出一個 EXE 到專案根目錄
pyinstaller --noconfirm --clean --distpath ".." FFXIV_HUD_UIScale.spec
if errorlevel 1 exit /b 1
echo OK: ..\FFXIV_HUD_UIScale.exe
dir "..\FFXIV_HUD_UIScale.exe" | findstr FFXIV_HUD_UIScale.exe
endlocal
