# Monitor Binance Futures DEMO — image Docker untuk Northflank Sandbox.
#
# DEMO SAJA. Guard di monitor.py menolak start bila base URL bukan
# demo-fapi.binance.com atau testnet.binancefuture.com.
#
# Kredensial WAJIB diisi lewat environment (Northflank Secrets), BUKAN
# lewat file dan BUKAN di-build ke dalam image ini. Jangan pernah
# menulis API key/secret di Dockerfile, repo, atau chat.
#
# Build:  docker build -t binance-demo-monitor .
#         (Northflank membangun image ini sendiri dari repo GitHub.)

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# User non-root + folder data (nantinya di-mount volume persisten /app/data).
RUN useradd -m -u 10001 app \
    && mkdir -p /app/data/logs \
    && chown -R app:app /app /app/data

COPY --chown=app:app monitor.py probe-demo-api.py ./
COPY --chown=app:app config.example.ini ./

# Railway: volume /app/data di-mount sebagai milik root saat runtime,
# sehingga user "app" (uid 10001) tidak bisa membuat /app/data/logs
# (PermissionError, service CRASHED 15 Des 2026). Karena itu container
# sengaja jalan sebagai root di Railway; kredensial tetap hanya lewat
# environment, bukan file. Di host lain, USER app bisa diaktifkan lagi.
# USER app  (dimatikan untuk Railway)

# Default aman: mode baca-saja + path data di volume persisten.
# Semua nilai ini boleh ditimpa dari Northflank Secrets / env var.
ENV BINANCE_BASE_URL=https://demo-fapi.binance.com \
    MONITOR_READ_ONLY=true \
    MONITOR_INTERVAL_SECONDS=45 \
    MONITOR_LOG_DIR=/app/data/logs \
    MONITOR_STATE_FILE=/app/data/state.json \
    MONITOR_SIM_LOG=/app/data/sim-50-usdt.md

# Tanpa config.ini: monitor membaca kredensial dari environment.
# Service ini TIDAK membuka port publik (worker latar belakang).
CMD ["python", "monitor.py"]
