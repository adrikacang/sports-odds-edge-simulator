@echo off
rem Pindahkan kunci API, data, dan catatan taruhan ke PC lain.
rem PC lama: dobel-klik berkas ini. PC baru: seret berkas pindahan-edge-sim-*.zip ke berkas ini.
setlocal
set "BERKAS=%~f1"
cd /d "%~dp0"
call siapkan.bat
if errorlevel 1 goto :gagal
if defined BERKAS goto :pasang
".venv\Scripts\python.exe" scripts\move_pc.py
goto :selesai
:pasang
".venv\Scripts\python.exe" scripts\move_pc.py "%BERKAS%"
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
