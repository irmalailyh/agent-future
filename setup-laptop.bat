@echo off
REM =====================================================================
REM setup-laptop.bat — pasang Monitor Binance Futures DEMO di laptop Windows
REM Jalankan SEKALI sebagai Administrator (klik kanan -> Run as administrator).
REM - Cek Python terpasang
REM - Buat folder logs
REM - Salin config.example.ini -> config.ini (kalau belum ada)
REM - Daftarkan Scheduled Task "BinanceDemoMonitor": jalan saat logon,
REM   restart otomatis bila mati/crash, tanpa batas waktu jalan.
REM Untuk berhenti: jalankan stop-monitor.bat (membuat file STOP).
REM Untuk jalan lagi: hapus file STOP lalu jalankan start-monitor.bat.
REM =====================================================================
setlocal
cd /d "%~dp0"

echo [1/4] Cek Python...
python --version >nul 2>&1
if errorlevel 1 (
  echo.
  echo  Python tidak ditemukan. Instal dulu Python 3.11+ dari python.org
  echo  (centang "Add Python to PATH" saat instal), lalu jalankan lagi.
  echo.
  pause
  exit /b 1
)
python --version

echo [2/4] Buat folder logs...
if not exist logs mkdir logs

echo [3/4] Cek config.ini...
if not exist config.ini (
  copy config.example.ini config.ini >nul
  echo  config.ini dibuat dari contoh. ISI DULU API_KEY dan API_SECRET
  echo  di config.ini sebelum menjalankan monitor!
) else (
  echo  config.ini sudah ada, tidak ditimpa.
)

echo [4/4] Daftarkan Scheduled Task "BinanceDemoMonitor"...
schtasks /delete /tn "BinanceDemoMonitor" /f >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$py = (Get-Command python).Source; " ^
  "$action = New-ScheduledTaskAction -Execute $py -Argument ('\"%~dp0monitor.py\" --config \"%~dp0config.ini\"') -WorkingDirectory '%~dp0'; " ^
  "$trigger = New-ScheduledTaskTrigger -AtLogOn; " ^
  "$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit 0 -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable; " ^
  "Register-ScheduledTask -TaskName 'BinanceDemoMonitor' -Action $action -Trigger $trigger -Settings $settings -Description 'Monitor trading Binance Futures DEMO (baca-saja dulu)' -Force | Out-Null; " ^
  "Start-ScheduledTask -TaskName 'BinanceDemoMonitor'; " ^
  "Write-Host ' Task terdaftar dan dimulai.'"
if errorlevel 1 (
  echo.
  echo  Gagal mendaftarkan task. Coba jalankan file ini sebagai Administrator.
  echo  Alternatif: jalankan manual:  python monitor.py
  echo.
  pause
  exit /b 1
)

echo.
echo SELESAI. Monitor jalan di background.
echo Cek log: logs\monitor-YYYY-MM-DD.log  dan  logs\heartbeat.txt
echo Mode awal: BACA-SAJA (tidak ada order dikirim). Lihat README.md.
echo.
pause
