@echo off
REM stop-monitor.bat — hentikan Monitor Binance Futures DEMO dengan rapi.
REM Membuat file STOP; monitor berhenti sendiri di tick berikutnya (<= 60 dtk)
REM dan menghapus task dari Task Scheduler.
setlocal
cd /d "%~dp0"
echo. > STOP
schtasks /delete /tn "BinanceDemoMonitor" /f >nul 2>&1
echo Monitor akan berhenti di tick berikutnya (maks ~60 detik).
echo Untuk jalan lagi: hapus file STOP, lalu jalankan start-monitor.bat
echo atau setup-laptop.bat lagi.
pause
