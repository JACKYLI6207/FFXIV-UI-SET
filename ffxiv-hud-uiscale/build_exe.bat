@echo off
setlocal
cd /d "%~dp0"
pyinstaller --noconfirm --distpath ".." FFXIV_HUD_UIScale.spec
if errorlevel 1 exit /b 1
if not exist "dist" mkdir dist
copy /Y "..\FFXIV_HUD_UIScale.exe" "dist\FFXIV_HUD_UIScale.exe" >nul
echo OK: ..\FFXIV_HUD_UIScale.exe
dir "..\FFXIV_HUD_UIScale.exe" | findstr FFXIV_HUD_UIScale.exe
endlocal
