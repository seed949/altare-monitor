#!/usr/bin/env python3
"""Pembaca status untuk cron Dorry di VM utama (SSH-pull).

Dipakai dari VM Dorry, BUKAN di VPS:
  ssh <vps> "cd /root/monitor && python3 status.py --since <TS_TERAKHIR>"

Keluaran JSON:
  {"state": {...isi state.json...},
   "new_alerts": [ {...alert dengan ts > since...} ]}

Cron Dorry menyimpan TS terakhir yang sudah diteruskan ke Seed di file
lokal VM sendiri, lalu memanggil status.py --since <ts> itu.
Tanpa --since: tampilkan ringkasan + 5 alert terakhir (untuk dibaca manusia).
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(HERE, "state.json")
ALERTS_PATH = os.path.join(HERE, "alerts.jsonl")


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def load_alerts():
    out = []
    if os.path.exists(ALERTS_PATH):
        with open(ALERTS_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return out


def main():
    args = sys.argv[1:]
    since = None
    if "--since" in args:
        since = args[args.index("--since") + 1]
    state = load_state()
    alerts = load_alerts()
    if since:
        new = [a for a in alerts if a.get("ts", "") > since]
        print(json.dumps({"state": state, "new_alerts": new},
                         ensure_ascii=False))
        return
    print("== Monitor make.fun (Altare) ==")
    print("Siklus terakhir : %s" % (state.get("last_cycle") or "-"))
    print("Bounty open     : %s" % (state.get("open_count") or "-"))
    print("Bounty ditandai : %d slug"
          % len(state.get("seen_bounty_slugs", [])))
    print("Alert terkirim  : %s" % state.get("alerts_sent", 0))
    print("Hasil tercatat  :")
    for _slug, r in (state.get("results") or {}).items():
        print("  - %s: %s" % (r.get("label"), r.get("kind")))
    print("Belum ada hasil :")
    cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    done = set((state.get("results") or {}).keys())
    for w in cfg.get("watched", []):
        if w["slug"] not in done:
            print("  - %s (final %s)" % (w["label"], w.get("final_wib")))
    print("5 alert terakhir:")
    for a in alerts[-5:]:
        print("  [%s] %s | %s" % (a.get("ts"), a.get("kind"),
                                  a.get("text", "").split("\n")[0]))


if __name__ == "__main__":
    main()
