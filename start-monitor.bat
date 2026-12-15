@echo off
REM start-monitor.bat — jalankan monitor sekali di jendela ini (untuk uji).
REM Untuk jalan terus di background, pakai setup-laptop.bat.
setlocal
cd /d "%~dp0"
if exist STOP del STOP
python monitor.py --config config.ini
pause
