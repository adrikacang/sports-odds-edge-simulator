@echo off
rem Siapkan lingkungan Python (sekali saja). Dipanggil buat_excel.bat dan jalankan_web.bat.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" exit /b 0
echo Menyiapkan lingkungan Python, sekali saja. Perlu internet.
where py >nul 2>nul && py -3 -m venv .venv || python -m venv .venv
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 exit /b 1
if not exist ".env" copy ".env.example" ".env" >nul
exit /b 0
