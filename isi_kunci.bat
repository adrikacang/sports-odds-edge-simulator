@echo off
rem Simpan kunci API ke .env lewat jendela kecil (The Odds API, balldontlie, atau Perplexity).
cd /d "%~dp0"
call siapkan.bat
if errorlevel 1 goto :gagal
".venv\Scripts\python.exe" scripts\set_key.py %1
if errorlevel 1 goto :gagal
echo.
pause
exit /b 0
:gagal
echo.
echo Gagal. Baca pesan di atas.
pause
exit /b 1
