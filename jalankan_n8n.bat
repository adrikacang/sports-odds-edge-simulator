@echo off
rem Nyalakan n8n dan semua layanan di Docker, lalu pasang workflow. Aman dijalankan berulang.
cd /d "%~dp0"
call siapkan.bat
if errorlevel 1 goto :gagal
".venv\Scripts\python.exe" scripts\start_n8n.py
if errorlevel 1 goto :gagal
echo.
pause
exit /b 0
:gagal
echo.
echo Gagal. Baca pesan di atas.
pause
exit /b 1
