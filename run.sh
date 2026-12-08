#!/bin/sh
# Watchdog monitor make.fun — jalan di VPS Altare (Sandbox: TIDAK ada systemd,
# jadi proses dijaga oleh loop ini, bukan oleh systemd).
# Dijalankan lewat install.sh dengan nohup; kalau monitor.py mati karena
# apa pun, loop ini menyalakannya lagi setelah 5 detik.
cd "$(dirname "$0")" || exit 1
while true; do
  python3 monitor.py >> monitor.log 2>&1
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) monitor.py berhenti, restart 5 detik lagi" >> watchdog.log
  sleep 5
done
