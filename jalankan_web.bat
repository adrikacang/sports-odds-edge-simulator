@echo off
rem Dashboard lokal di http://127.0.0.1:8000 . Tutup jendela ini untuk berhenti.
cd /d "%~dp0"
call siapkan.bat
if errorlevel 1 goto :gagal
".venv\Scripts\python.exe" -m edge_sim web --open
if errorlevel 1 goto :gagal
exit /b 0
:gagal
pause
exit /b 1
