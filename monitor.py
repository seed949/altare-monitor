#!/usr/bin/env python3
"""
Monitor 24 jam untuk Seed — jalan di VPS gratis Altare (Sandbox Ubuntu).
HANYA MEMBACA API PUBLIK make.fun, tanpa login, tanpa API key, tanpa kredensial.

Yang dimonitor:
  1. Bounty GRATIS baru di make.fun  -> GET /api/competitions?status=open
  2. Hasil final entri Seed          -> GET /api/competitions/{slug}/result
  3. Tahap entri Seed (tampilan publik) -> GET /api/submissions/{id}/status

Notifikasi:
  - Selalu: tulis ke alerts.jsonl (ditarik berkala oleh cron Dorry di VM utama via SSH)
  - Opsional: kirim ke Telegram bila TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID
    diisi di file .env (dibuat Seed lewat @BotFather; token HANYA di .env,
    chmod 600, tidak pernah di-commit / ditulis di script ini).

Hanya memakai Python standard library (urllib) — tidak butuh pip install.
Jalan sebagai loop daemon (sandbox Altare TIDAK punya systemd).

Penggunaan:
  python3 monitor.py            # loop selamanya (dipakai run.sh / watchdog)
  python3 monitor.py --once     # satu siklus saja (untuk tes)
  python3 monitor.py --status   # ringkasan dari state.json, lalu keluar
"""

import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
ENV_PATH = os.path.join(HERE, ".env")
STATE_PATH = os.path.join(HERE, "state.json")
ALERTS_PATH = os.path.join(HERE, "alerts.jsonl")
LOG_PATH = os.path.join(HERE, "monitor.log")

WIB = timezone(timedelta(hours=7))


# ---------------------------------------------------------------- util
def now_utc():
    return datetime.now(timezone.utc)


def fmt_wib(dt):
    return dt.astimezone(WIB).strftime("%d %b %Y %H:%M WIB")


def load_env(path):
    env = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def atomic_write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_state():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"seen_bounty_slugs": [], "results": {}, "stages": {},
            "last_cycle": None, "alerts_sent": 0, "started": now_utc().isoformat()}


# ---------------------------------------------------------------- HTTP
# Transport memakai curl (bukan urllib): server make.fun memutus koneksi
# di tengah baca chunked untuk http.client Python (terverifikasi 9 Des 2026:
# curl mengunduh 989 KB utuh, urllib gagal IncompleteRead di ~430-560 KB
# apa pun User-Agent-nya). curl dijamin ada oleh install.sh.
def http_json(method, url, body=None, timeout=20, user_agent="curl"):
    """GET/POST JSON via curl. Kembalikan (status_code, parsed_json).
    Raise RuntimeError bila curl gagal / HTTP bukan 2xx / JSON rusak."""
    cmd = ["curl", "-sS", "-m", str(timeout), "-A", user_agent,
           "-H", "Accept: application/json", "-w", "\n%{http_code}"]
    if method == "POST":
        cmd += ["-X", "POST", "-H", "Content-Type: application/json",
                "--data", json.dumps(body or {})]
    cmd.append(url)
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        raise RuntimeError("curl gagal (%s): %s" % (url, e))
    out = p.stdout.decode("utf-8", "replace")
    if p.returncode != 0:
        raise RuntimeError("curl exit %d (%s): %s"
                           % (p.returncode, url,
                              p.stderr.decode("utf-8", "replace")[:200]))
    if "\n" not in out:
        raise RuntimeError("respons kosong dari %s" % url)
    payload, _, code = out.rpartition("\n")
    try:
        status = int(code.strip())
    except ValueError:
        raise RuntimeError("tidak bisa baca status HTTP dari %s" % url)
    try:
        data = json.loads(payload) if payload.strip() else None
    except json.JSONDecodeError:
        raise RuntimeError("respons bukan JSON dari %s" % url)
    return status, data


# ---------------------------------------------------------------- API
class MakefunClient:
    def __init__(self, cfg):
        self.base = cfg.get("makefun_base", "https://make.fun/api").rstrip("/")
        self.timeout = int(cfg.get("request_timeout", 20))
        self.ua = cfg.get("user_agent", "dorry-altare-monitor/1.0")

    def get(self, path, params=None):
        """GET publik tanpa key. Kembalikan dict/list, atau None bila 404.
        429 -> raise. Error lain di-retry 3x (GET itu idempotent)."""
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        last_err = None
        for attempt in range(3):
            try:
                status, data = http_json("GET", url, timeout=self.timeout,
                                         user_agent=self.ua)
                if status == 404:
                    return None
                if status == 429:
                    raise RuntimeError("rate-limited (429) di %s" % path)
                if status != 200:
                    raise RuntimeError("HTTP %s di %s" % (status, path))
                return data
            except RuntimeError as e:
                last_err = e
                if "429" in str(e):
                    time.sleep(60)
                    continue
                time.sleep(2 * (attempt + 1))
        raise last_err

    def list_open_competitions(self):
        """Semua bounty open (ikuti next_cursor sampai habis)."""
        out, cursor, pages = [], None, 0
        while True:
            params = {"status": "open"}
            if cursor:
                params["cursor"] = cursor
            data = self.get("/competitions", params)
            if not data:
                break
            out.extend(data.get("items", []))
            cursor = data.get("next_cursor")
            pages += 1
            if not cursor or pages > 20:
                break
        return out


def is_free(comp):
    fee = comp.get("entryFeeUsd")
    if fee is None:
        return True
    try:
        return float(fee) == 0
    except (TypeError, ValueError):
        return str(fee).strip() in ("0", "0.0", "")


# ---------------------------------------------------------------- monitor
class Monitor:
    def __init__(self, cfg):
        self.cfg = cfg
        self.api = MakefunClient(cfg)
        self.env = load_env(ENV_PATH)
        self.state = load_state()
        # Benih seen-list dari config (62 bounty lama) bila state masih kosong.
        if not self.state.get("seen_bounty_slugs"):
            self.state["seen_bounty_slugs"] = list(
                cfg.get("seen_bounty_slugs", []))
        self.seen = set(self.state["seen_bounty_slugs"])
        self.tg_token = self.env.get("TELEGRAM_BOT_TOKEN", "")
        self.tg_chat = self.env.get("TELEGRAM_CHAT_ID", "")

    # ---- notifikasi ----
    def alert(self, kind, text):
        rec = {"ts": now_utc().isoformat(), "kind": kind, "text": text}
        with open(ALERTS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.state["alerts_sent"] = self.state.get("alerts_sent", 0) + 1
        logging.warning("ALERT [%s] %s", kind, text.replace("\n", " | "))
        self.send_telegram(text)

    def send_telegram(self, text):
        if not self.tg_token or not self.tg_chat:
            return
        url = "https://api.telegram.org/bot%s/sendMessage" % self.tg_token
        try:
            status, _ = http_json(
                "POST", url, body={"chat_id": self.tg_chat, "text": text},
                timeout=20, user_agent="dorry-altare-monitor/1.0")
            if status != 200:
                logging.error("Telegram HTTP %s", status)
        except Exception as e:
            logging.error("Telegram gagal: %s", e)

    # ---- cek 1: bounty gratis baru ----
    def check_open_bounties(self):
        comps = self.api.list_open_competitions()
        logging.info("Bounty open: %d (gratis: %d)",
                     len(comps), sum(1 for c in comps if is_free(c)))
        new_free = [c for c in comps
                    if is_free(c) and c.get("slug") not in self.seen]
        for c in sorted(new_free, key=lambda x: x.get("deadline", "")):
            slug = c.get("slug")
            self.seen.add(slug)
            dl = c.get("deadline") or ""
            try:
                dl_dt = datetime.fromisoformat(dl.replace("Z", "+00:00"))
                dl_txt = fmt_wib(dl_dt)
            except Exception:
                dl_dt, dl_txt = None, dl
            # Tenggat sudah lewat >1 jam: tidak bisa ikut lagi, jangan
            # berisik — cukup tandai agar tidak di-alert di siklus berikut.
            # (Tenggat di list = entries-close/final; grace 1 jam untuk
            # antisipasi selisih jam / keterlambatan API.)
            if dl_dt and dl_dt < now_utc() - timedelta(hours=1):
                logging.info("Lewati (tenggat lewat): %s", slug)
                continue
            reward = c.get("rewardAmount")
            text = (
                "🆕 Bounty GRATIS baru di make.fun\n"
                "📌 %s\n"
                "💰 Hadiah: $%s | Kategori: %s\n"
                "⏰ Tenggat: %s\n"
                "🔗 https://make.fun/bounty/%s"
                % (c.get("title"), reward, c.get("category"), dl_txt, slug))
            self.alert("new_free_bounty", text)
        self.state["seen_bounty_slugs"] = sorted(self.seen)
        self.state["open_count"] = len(comps)

    # ---- cek 2: hasil final entri Seed ----
    def check_results(self):
        for w in self.cfg.get("watched", []):
            slug = w["slug"]
            if slug in self.state.get("results", {}):
                continue  # hasil sudah dicatat + sudah di-alert
            try:
                res = self.api.get("/competitions/%s/result" % slug)
            except RuntimeError as e:
                logging.error("result %s: %s", slug, e)
                continue
            if not res:
                continue  # belum ada hasil (404) — final belum dipublikasi
            posted = (res.get("posted") or {}).get("document") or {}
            if posted.get("phase") != "final":
                continue
            self.record_result(w, posted)

    def record_result(self, w, doc):
        slug, label = w["slug"], w["label"]
        sub_id = w.get("submission_id")
        awards = []
        for leaf in doc.get("leaves", []) or []:
            awards.extend(leaf.get("awards", []) or [])
        won = None
        if sub_id:
            for a in awards:
                if a.get("submission_id") == sub_id:
                    won = a
        entries = doc.get("entries", []) or []
        total = len(entries)
        rank_txt = ""
        if sub_id and entries:
            try:
                ordered = sorted(entries,
                                 key=lambda e: int(e.get("rank_value") or 0),
                                 reverse=True)
                pos = next((i + 1 for i, e in enumerate(ordered)
                            if e.get("submission_id") == sub_id), None)
                if pos:
                    rank_txt = ("Perkiraan peringkat: %d dari %d entri "
                                "(dihitung dari skor judge; "
                                "bukan peringkat resmi)." % (pos, total))
            except Exception:
                pass
        if won:
            amount = int(won.get("amount_base_units") or 0) / 1_000_000
            text = (
                "🏆 MENANG! %s\n"
                "Juara %s — hadiah $%s\n"
                "%s\n"
                "Cek klaim di make.fun (butuh login; Dorry bantu klaimnya)."
                % (label, won.get("place"), amount, rank_txt))
            kind = "won"
        elif sub_id:
            text = (
                "📋 Hasil keluar: %s\n"
                "Belum menang kali ini. %s\n"
                "Total entri: %d."
                % (label, rank_txt, total))
            kind = "result_lost"
        else:
            text = (
                "📋 Hasil keluar: %s\n"
                "Submission ID belum dicatat di monitor, jadi menang/kalah "
                "belum bisa dipastikan otomatis — cek manual di make.fun."
                % label)
            kind = "result_unknown"
        self.state.setdefault("results", {})[slug] = {
            "label": label, "kind": kind, "checked": now_utc().isoformat(),
            "total_entries": total}
        self.alert(kind, text)

    # ---- cek 3: tahap entri (tampilan publik, 1x/jam) ----
    def check_stages(self):
        last = self.state.get("last_stage_check")
        if last and (now_utc() - datetime.fromisoformat(last)).total_seconds() < 3600:
            return
        self.state["last_stage_check"] = now_utc().isoformat()
        for w in self.cfg.get("watched", []):
            sub_id = w.get("submission_id")
            if not sub_id or w["slug"] in self.state.get("results", {}):
                continue
            try:
                st = self.api.get("/submissions/%s/status" % sub_id)
            except RuntimeError as e:
                logging.error("status %s: %s", sub_id, e)
                continue
            if not st:
                continue
            stage = st.get("stage")
            prev = self.state.get("stages", {}).get(sub_id)
            self.state.setdefault("stages", {})[sub_id] = stage
            if st.get("problem"):
                self.alert("entry_problem",
                           "⚠️ Masalah di entri %s: %s"
                           % (w["label"], st.get("problem")))
            elif prev and prev != stage:
                logging.info("Tahap %s: %s -> %s", w["label"], prev, stage)

    # ---- siklus ----
    def cycle(self):
        # Satu cek gagal tidak boleh menggagalkan cek lain / state.
        for name, fn in (("bounty", self.check_open_bounties),
                         ("hasil", self.check_results),
                         ("tahap", self.check_stages)):
            try:
                fn()
            except Exception as e:
                logging.error("cek %s gagal: %s", name, e)
        self.state["last_cycle"] = now_utc().isoformat()
        atomic_write_json(STATE_PATH, self.state)

    def run_forever(self):
        poll = int(self.cfg.get("poll_seconds", 300))
        logging.info("Monitor jalan. Poll tiap %d detik. Telegram: %s",
                     poll, "AKTIF" if (self.tg_token and self.tg_chat)
                     else "belum disetel (alert hanya ke alerts.jsonl)")
        while True:
            try:
                self.cycle()
            except Exception as e:  # jangan pernah mati diam-diam
                logging.exception("Siklus gagal total: %s", e)
            time.sleep(poll)


def print_status(cfg):
    st = load_state()
    seen = st.get("seen_bounty_slugs") or cfg.get("seen_bounty_slugs", [])
    print("== Monitor make.fun (Altare) ==")
    print("Siklus terakhir : %s" % (st.get("last_cycle") or "-"))
    print("Bounty open     : %s" % (st.get("open_count") or "-"))
    print("Bounty ditandai : %d slug" % len(seen))
    print("Alert terkirim  : %s" % st.get("alerts_sent", 0))
    print("Hasil tercatat  :")
    for slug, r in (st.get("results") or {}).items():
        print("  - %s: %s (%s)" % (r.get("label"), r.get("kind"),
                                    r.get("checked")))
    print("Belum ada hasil :")
    for w in cfg.get("watched", []):
        if w["slug"] not in (st.get("results") or {}):
            print("  - %s (final %s)" % (w["label"], w.get("final_wib")))
    print("Alert terakhir  :")
    try:
        with open(ALERTS_PATH, encoding="utf-8") as f:
            lines = f.readlines()[-5:]
        for ln in lines:
            rec = json.loads(ln)
            print("  [%s] %s | %s" % (rec.get("ts"), rec.get("kind"),
                                       rec.get("text", "").split("\n")[0]))
    except FileNotFoundError:
        print("  (belum ada alert)")


def main():
    if not shutil.which("curl"):
        print("ERROR: curl tidak ditemukan. Jalankan install.sh dulu "
              "(ia memasang curl + python3).", file=sys.stderr)
        sys.exit(2)
    logging.basicConfig(
        filename=LOG_PATH, level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    if "--status" in sys.argv:
        print_status(cfg)
        return
    mon = Monitor(cfg)
    if "--once" in sys.argv:
        mon.cycle()
        print("Satu siklus selesai. Lihat state.json / alerts.jsonl.")
        return
    mon.run_forever()


if __name__ == "__main__":
    main()
