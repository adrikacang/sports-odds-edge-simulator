@echo off
rem Siapkan lingkungan Python bila belum lengkap. Dipanggil buat_excel.bat dan jalankan_web.bat.
cd /d "%~dp0"
if not exist ".env" copy ".env.example" ".env" >nul
if not exist ".venv\Scripts\python.exe" goto :buat
".venv\Scripts\python.exe" -c "import edge_sim, fastapi, openpyxl, sqlalchemy" >nul 2>nul
if not errorlevel 1 exit /b 0
goto :pasang
:buat
echo Menyiapkan lingkungan Python, sekali saja. Perlu internet.
where py >nul 2>nul && py -3 -m venv .venv || python -m venv .venv
:pasang
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 exit /b 1
exit /b 0
