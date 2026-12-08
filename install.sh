#!/bin/sh
# Install monitor make.fun di VPS Altare (Sandbox Debian).
# Jalankan sebagai root, dari konsol web Altare atau SSH:
#   curl -fsSL https://raw.githubusercontent.com/seed949/altare-monitor/main/install.sh -o /tmp/install.sh && sh /tmp/install.sh
# Script ini mengunduh paket dari repo PUBLIK seed949/altare-monitor
# (tarball GitHub — tanpa login, tanpa git), menyalinnya ke /root/monitor.
# TIDAK memasang apa pun selain python3 + curl (bila belum ada).
# TIDAK menyalin kredensial apa pun ke VPS.
set -e
REPO="seed949/altare-monitor"
BRANCH="main"
DIR=/root/monitor
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo ">> Mengunduh paket dari github.com/$REPO ..."
curl -fsSL "https://codeload.github.com/$REPO/tar.gz/refs/heads/$BRANCH" -o "$TMP/repo.tar.gz"
tar -xzf "$TMP/repo.tar.gz" -C "$TMP"
SRC=$(find "$TMP" -maxdepth 1 -type d -name "altare-monitor-*" | head -1)
[ -n "$SRC" ] || { echo "GAGAL: folder hasil ekstrak tidak ketemu"; exit 1; }
for f in monitor.py config.json status.py run.sh .env.example; do
  [ -f "$SRC/$f" ] || { echo "GAGAL: $f tidak ada di paket"; exit 1; }
done

mkdir -p "$DIR"
cp "$SRC/monitor.py" "$SRC/config.json" "$SRC/status.py" "$SRC/run.sh" "$SRC/.env.example" "$DIR/"
if [ ! -f "$DIR/.env" ]; then
  cp "$DIR/.env.example" "$DIR/.env"
  chmod 600 "$DIR/.env"
  echo ">> .env dibuat dari contoh (Telegram masih kosong — isi nanti bila perlu)."
fi
chmod +x "$DIR/monitor.py" "$DIR/status.py" "$DIR/run.sh"
cd "$DIR"

command -v python3 >/dev/null 2>&1 || { echo ">> python3 tidak ada, memasang..."; apt-get update -qq && apt-get install -y -qq python3; }
command -v curl >/dev/null 2>&1 || { echo ">> curl tidak ada, memasang..."; apt-get update -qq && apt-get install -y -qq curl; }
echo ">> python3: $(python3 --version) | curl: $(curl --version | head -1)"

# Hentikan watchdog lama bila ada (install ulang yang bersih).
pkill -f "run.sh" 2>/dev/null || true
pkill -f "monitor.py" 2>/dev/null || true
sleep 2

# Tes satu siklus dulu — kalau gagal, berhenti di sini, jangan lanjut.
python3 monitor.py --once

# Daftarkan @reboot bila cron tersedia (cadangan kalau sandbox restart).
if command -v crontab >/dev/null 2>&1; then
  (crontab -l 2>/dev/null | grep -v "monitor/run.sh" || true
   echo "@reboot sleep 10 && $DIR/run.sh >/dev/null 2>&1") | crontab -
  echo ">> cron @reboot terpasang."
else
  echo ">> cron tidak ada — lewati @reboot (watchdog nohup tetap jalan)."
fi

# Jalankan watchdog di latar (tetap jalan setelah logout).
nohup "$DIR/run.sh" >/dev/null 2>&1 &
sleep 5
echo ">> Watchdog jalan? $(pgrep -f 'monitor.py' >/dev/null && echo YA || echo TIDAK — cek monitor.log)"
echo ">> Status:"
python3 status.py
echo
echo "SELESAI. Perintah berguna:"
echo "  tail -f /root/monitor/monitor.log   # lihat log"
echo "  python3 /root/monitor/status.py     # ringkasan"
echo "  cat /root/monitor/alerts.jsonl      # semua alert"
