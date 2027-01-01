@echo off
rem Buat Excel daftar taruhan VIRTUAL (simulasi).
rem Setelah mengisi lembar "Isi Odds", seret berkas Excel itu ke berkas ini.
setlocal
set "BERKAS=%~f1"
cd /d "%~dp0"
call siapkan.bat
if errorlevel 1 goto :gagal
if defined BERKAS goto :impor
".venv\Scripts\python.exe" -m edge_sim picks --open
goto :selesai
:impor
".venv\Scripts\python.exe" -m edge_sim picks --odds-file "%BERKAS%" --open
:selesai
if errorlevel 1 goto :gagal
echo.
pause
exit /b 0
:gagal
echo.
echo Gagal. Baca pesan di atas.
pause
exit /b 1
