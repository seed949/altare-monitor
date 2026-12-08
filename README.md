# Monitoring 24 Jam di VPS Altare — Desain (Fase 1)

**Status: riset + script SELESAI dan sudah dites. Server seed-server RUNNING
(9 Des 2026 05:44 WIB).** Install lewat konsol web Altare dari repo publik ini
(lihat §8) — SSH langsung dari VM Dorry terblokir proxy egress, jadi instalasi
tidak lewat SSH. Pemilik: Seed (akun Altare `seed949`,
`otherxx.001@gmail.com`, paket Always Free).

## 0. Status saat ini (9 Des 2026 ~05:45 WIB)

1. ✅ **Server seed-server RUNNING** (Debian 13, Singapore,
   `sg-sgp06.altare.global:25719`, root). HP sudah ditautkan, akun Discord
   sudah dibuat + ditautkan (syarat Start). "Pause when idle" OFF.
2. ✅ **SSH keypair dibuat** (ed25519, label `dorry-monitor`): private key HANYA
   di VM Dorry, public key sudah di Team → Settings → SSH keys. Tapi key itu
   **tidak otomatis masuk** ke server yang sudah dibuat — harus ditambahkan
   manual ke `/root/.ssh/authorized_keys` di dalam server (langkah 1 di §8).
3. ⚠️ **SSH langsung dari VM Dorry ke server TERBLOKIR** (proxy egress VM
   me-reset koneksi; ProxyCommand juga timeout). Karena itu instalasi lewat
   **konsol web Altare** (paste perintah §8), bukan lewat SSH.

## 1. Jenis server — yang dipakai dan kenapa

Altare punya 2 jenis mesin (dibaca dari docs.altare.gg, 9 Des 2026):

|  | Sandbox | Workstation |
|---|---|---|
| Apa | Linux persisten, SSH sebagai root | VM penuh + systemd + Docker |
| Paket gratis | ✅ jalur normal (Apps → New app → Software → Sandboxes) | ⚠️ BETA — Always Free hanya 30 orang pertama yang gabung di Account → Experiments |
| systemd | ❌ TIDAK ADA | ✅ ada |
| Akses | SSH, hostname `<nama>.go.altare.global` | SSH, hostname `<nama>.ws.altare.global` |
| Lokasi | (tidak dinyatakan) | London saja |

**Keputusan: Sandbox Ubuntu 24.04.** Itu jalur gratis yang pasti tersedia.
Karena tidak ada systemd, monitor jalan sebagai **loop daemon Python +
watchdog shell** (`run.sh`): kalau `monitor.py` mati, watchdog menyalakan
lagi dalam 5 detik. File `monitor.service` disertakan hanya bila ternyata
yang dibuat adalah Workstation.

**Pengaturan wajib setelah server dibuat — "Pause when idle" HARUS OFF**
(Settings → General). Default-nya OFF, tapi wajib diverifikasi: monitor
itu sepi (poll tiap 5 menit), dan jeda idle bisa sesingkat 10 menit — kalau
pengaturan ini ON, sandbox bisa berhenti sendiri di tengah jalan.

Sumber daya: monitor memakai ~30–50 MB RAM + CPU nyaris nol. Muai di pool
gratis (konsol Seed: 4 GiB / 125% CPU / 15 GiB disk / 1 app slot).

## 2. Apa yang dimonitor — dan buktinya

Semua dicek **TANPA login, tanpa API key**. Diverifikasi langsung 9 Des 2026
dari VM ini (HTTP 200, tanpa kredensial):

### a. Bounty GRATIS baru di make.fun ✅
- `GET https://make.fun/api/competitions?status=open` (+ ikuti `next_cursor`,
  50 item/halaman). Gratis = `entryFeeUsd` null/0.
- Alert tiap bounty gratis baru: judul, hadiah $, kategori, tenggat (WIB),
  link. Bounty yang tenggatnya sudah lewat >1 jam dilewati diam-diam (tidak
  bisa diikuti lagi) — hanya ditandai agar tidak di-alert ulang.
- Daftar awal ("seen") sudah berisi 62 bounty dari pantauan 8 Des 08:18 WIB
  + 21 bounty yang ketemu saat tes 9 Des 05:25 WIB (total 83 slug).

### b. Hasil final entri Seed ✅
- `GET /api/competitions/{slug}/result` — publik. Bila `posted.document.phase
  == "final"`, baca `leaves[].awards[]` (place, submission_id, jumlah USDC).
  Menang → alert "MENANG + hadiah $X". Kalah → alert hasil + perkiraan
  peringkat (dihitung dari `rank_value`, **dijelaskan di alert bahwa itu
  bukan peringkat resmi**).
- 11 kompetisi diawasi (lihat `config.json`): 6 entri 8 Des (final 9 Des
  06:00–07:05 WIB), 2 draf 9 Des (crypto + CAPTCHA, submit dijadwalkan
  06:30 WIB — `submission_id` masih kosong, diisi setelah submit),
  Viral AI Jokes, Office Joke-Off (final 11 Des 04:45 WIB), news-image
  (final 21 Des 15:00 WIB, `submission_id` belum tercatat — TODO).

### c. Tahap entri Seed (tampilan publik, 1x/jam) ✅
- `GET /api/submissions/{id}/status` — publik. Memberi `stage` + tenggat.
  **Batasi:** tampilan publik TIDAK menunjukkan hasil/menang/kalah/payout
  ("owner's view needs key") — itulah kenapa sumber kebenaran menang/kalah
  adalah endpoint `/result` di atas, bukan endpoint ini.
- Hanya dicatat; alert hanya bila ada `problem`.

### d. Temuan teknis saat pengetesan (penting)
- Python `urllib`/`http.client` **gagal** membaca API make.fun: koneksi
  diputus di tengah (IncompleteRead di ~430–560 KB) apa pun User-Agent-nya,
  sementara `curl` mengunduh 989 KB utuh. Karena itu transport script ini
  memakai **`curl` sebagai subprocess** (dijamin ada oleh `install.sh`).
- Poll tiap 5 menit ≈ 12 request kecil/siklus ≈ ~1.000 request/hari — ringan.
  Rate limit: 429 ditangani (tunggu 60 detik + retry); tiap siklus dibungkus
  try/except agar satu cek gagal tidak mematikan monitor.

### e. Hasil tes langsung 9 Des 2026 05:25 WIB (dari VM ini)
- Bounty open: **131** (gratis baru yang belum dikenal: 21, sudah difilter
  yang tenggatnya lewat).
- **Viral AI One-Line Jokes: TIDAK MENANG**, perkiraan peringkat **3661 dari
  7219 entri** (final 8 Des 23:10 WIB; hasil ini sebelumnya belum tercatat).
- 7 entri Seed yang punya submission ID semuanya berstatus `stage: scored`.
- Bounty baru yang menarik: "Boost make.fun's newest posts on X" ($100,
  tenggat 11 Des 03:00 WIB — butuh akun X publik, seperti sebelumnya) dan
  "Get the most money contributed…" ($175, tenggat 12 Des 15:00 WIB).

## 3. Apa yang TIDAK bisa dimonitor dari VPS — jujur

| Target | Kenapa tidak |
|---|---|
| Adobe Stock (In review → Approved/Rejected) | Dashboard kontributor butuh login Google; **tidak ada API publik**. Tetap dicek Dorry dari VM utama lewat browser (rutinitas yang sudah ada). |
| Content Rewards / FundingPips | Butuh login. |
| Threads (balasan/komentar baru) | Butuh akun; ada batas tulis harian. |
| YouTube (subs/views), TikTok (followers), Pinterest | Butuh login/API key, atau scraping rapuh yang gampang diblokir. |
| Amazon Associates | Butuh login + Amazon memblokir akses agen. |
| Populix (survei baru) | Butuh login. |
| ZoyaLink (saldo/views) | Saldo butuh login. |
| Email / Gmail | **Dilarang aturan Seed** — Dorry tidak boleh buka email apa pun. |

Yang di atas tetap tugas cron/browser Dorry di VM utama, bukan VPS.

## 4. Jalur notifikasi ke Seed

**Primer — Bot Telegram (butuh Seed, ±2 menit):**
Seed chat `@BotFather` → `/newbot` → salin token → kirim 1 pesan ke bot →
ambil chat ID dari `api.telegram.org/bot<TOKEN>/getUpdates`. Token + chat ID
dikirim ke Dorry **lewat kartu Secure Vault** (seperti password), lalu Dorry
menulisnya ke `/root/monitor/.env` (chmod 600). Script kirim alert langsung
ke HP Seed via `api.telegram.org` (outbound HTTPS — tidak butuh port masuk).

**Cadangan — SSH-pull oleh cron Dorry (tanpa perlu Seed):**
Cron di VM utama SSH ke VPS (`status.py --since <TS_TERAKHIR>`) dan
meneruskan alert baru ke Seed di chat utama. Butuh keypair ed25519 khusus:
private key HANYA di VM Dorry, public key ditambahkan ke VPS. Berfungsi
bahkan sebelum Telegram disetel.

**Yang sengaja TIDAK dipakai — port publik/HTTPS di VPS:**
Port tambahan di sandbox harganya pakai Bolts di paket gratis (Plus sudah
termasuk 10/server), dan endpoint publik = permukaan serangan. Semua
notifikasi di atas hanya butuh koneksi **keluar**, tanpa port masuk.

## 5. Keamanan — yang TIDAK BOLEH ada di VPS

- ❌ Kredensial make.fun (`~/.makefun/credentials`) — TETAP di VM ini saja.
- ❌ Login Adobe/Google, keypair Solana, password apa pun.
- ❌ Token Telegram disimpan HANYA di `/root/monitor/.env` (chmod 600) +
  Secure Vault Dorry — tidak di script, tidak di git, tidak di chat biasa.
- ❌ Otomasi login medsos, bot watch-hours YouTube, bayar apa pun.
- ✅ Script hanya memakai Python standard library + curl; tidak ada
  dependensi pihak ketiga, tidak ada kode yang diunduh saat jalan.
- ✅ Script HANYA MEMBACA API publik — tidak pernah submit entri, klaim
  hadiah, atau mengubah apa pun di make.fun.

## 6. File-file

```
~/workspace/altare-monitoring/
  README.md        # dokumen ini
  monitor.py       # monitor utama (loop daemon)
  config.json      # 11 kompetisi diawasi + 83 slug bounty yang sudah dikenal
  status.py        # pembaca status (untuk SSH-pull cron Dorry)
  run.sh           # watchdog (restart monitor.py bila mati)
  install.sh       # setup di VPS (root): pasang python3+curl, tes 1 siklus,
                   #   cron @reboot, jalankan watchdog
  monitor.service  # unit systemd — HANYA bila servernya Workstation
  .env.example     # contoh .env Telegram (kosong; JANGAN isi token di sini)
```

File runtime di VPS (`state.json`, `alerts.jsonl`, `monitor.log`,
`watchdog.log`) dibuat otomatis di `/root/monitor/`.

## 7. Yang dibutuhkan dari Dorry (induk) sebelum install

1. ✅ **Server sudah dibuat + RUNNING** (9 Des 05:44 WIB).
2. ✅ **Detail SSH**: Sandbox Debian 13, `sg-sgp06.altare.global:25719`,
   username root.
3. ✅ **Keypair ed25519 dibuat** (`~/workspace/altare-monitoring/ssh/`,
   label `dorry-monitor`); public key sudah di Team → Settings → SSH keys.
   Langkah sisa: tambahkan public key ke `/root/.ssh/authorized_keys` di
   dalam server (langkah 1 di §8 — lewat konsol web). **Jangan kirim
   password/kunci lewat chat biasa.**
4. ✅ **"Pause when idle" OFF** (Team default off, diverifikasi 9 Des 05:44 WIB).
5. **Keputusan Telegram**: apakah Seed mau alert instan via bot Telegram?
   Bila ya, minta token + chat ID via kartu Secure Vault.
6. **Submission ID susulan** (untuk `config.json`, bisa di-update kapan saja
   via SSH tanpa restart — script baca ulang config tiap siklus? **Tidak:**
   script membaca config sekali saat start. Setelah menambah submission ID,
   restart watchdog: `pkill -f monitor.py` — watchdog menyalakan lagi):
   - crypto-ai-2027 + CAPTCHA: setelah job submit 9 Des 06:30 WIB jalan.
   - news-image: belum tercatat di mana pun — cek via `makefun status` /
     daftar submissions API.

## 8. Cara install (lewat konsol web Altare — SSH dari VM terblokir)

Buka konsol web server
(`https://console.altare.gg/server/612bc6ef-dc38-465d-9df0-b28988b20b58/console`),
tempel perintah di bawah **berurutan** (daftar lengkap di
`PERINTAH-KONSOL-WEB.md`):

```sh
# 1. Tambahkan public key Dorry ke authorized_keys server:
mkdir -p /root/.ssh && chmod 700 /root/.ssh
echo 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFjAn/WajGHE8Z4yBaFh8uVMcXrp8IlSkmKCSPMl1ywU dorry-monitor-seed-server' >> /root/.ssh/authorized_keys
chmod 600 /root/.ssh/authorized_keys
# 2. Download + jalankan installer dari repo publik ini:
curl -fsSL https://raw.githubusercontent.com/seed949/altare-monitor/main/install.sh -o /tmp/install.sh && sh /tmp/install.sh
# install.sh: unduh tarball repo, tes 1 siklus --once, pasang cron @reboot, jalankan watchdog.
# 3. Verifikasi: pgrep -af monitor.py ; tail -20 /root/monitor/monitor.log ; python3 /root/monitor/status.py
```

## 9. Operasional & troubleshooting

- **Cek hidup/mati**: `python3 /root/monitor/status.py` (di VPS) atau via
  SSH-pull dari VM Dorry. `last_cycle` yang basi >15 menit = monitor mati.
- **Sandbox restart** (oleh Altare / manual): semua proses berhenti. Kalau
  cron `@reboot` terpasang, watchdog naik sendiri. Kalau tidak, jalankan
  manual: `nohup /root/monitor/run.sh >/dev/null 2>&1 &`. Ambil snapshot
  setelah install berhasil (Settings → Snapshots) untuk pemulihan cepat.
- **Alert ganda**: tidak terjadi — hasil dicatat di `state.json` (sekali
  alert per hasil), bounty dicatat di `seen` (sekali alert per slug).
- **Log membesar**: `monitor.log` ditambah terus (rotasi belum ada — v1;
  bersihkan manual tiap bulan: `: > /root/monitor/monitor.log`).
- **Tambah kompetisi yang diawasi**: edit `/root/monitor/config.json`
  (tambah objek ke `watched`), lalu `pkill -f monitor.py`.
- **Matikan monitor**: `pkill -f run.sh; pkill -f monitor.py` + hapus cron
  `@reboot` bila ada.
