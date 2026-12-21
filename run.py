"""Usage:  python run.py morning|midday|evening|probe [--date YYYY-MM-DD] [--fixture DIR]

morning  – (re)settles yesterday if needed, builds today's €1.50 system (with outsider rule) + value single
midday   – checks scratchings, refreshes crowd shares
evening  – settles results, updates running totals, runs the learning step
probe    – just downloads today's raw Veikkaus data into raw/<date>/ (for debugging)
"""
import argparse
import json
import os
import sys
from datetime import date as Date, datetime

from predictor import api, steps, store, notify

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["morning", "midday", "evening", "probe"])
    ap.add_argument("--date")
    ap.add_argument("--fixture")
    a = ap.parse_args()

    d = Date.fromisoformat(a.date) if a.date else datetime.now(api.HEL).date()
    cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    steps.TRACKER_URL = cfg.get("tracker_url", "")

    if a.fixture:
        src = api.FixtureSource(a.fixture)
    else:
        raw = os.path.join(HERE, "raw", d.isoformat()) if cfg.get("save_raw", True) else None
        src = api.Source(raw)

    if a.step == "probe":
        for c in api.cards(src, d.isoformat()):
            rl = api.races(src, c["id"])
            ps = api.pools(src, c["id"], rl)
            print(f"{c['track']} ({c['country']}): {len(rl)} races; pools: "
                  + ", ".join(sorted({p['kind'] for p in ps})))
            for r in rl[:2]:
                api.runners(src, r["id"])
            for p in ps:
                if p["kind"] in ("T4", "T5", "T75"):
                    print(f"  {p['kind']} legs={p['legs']} row={p['rowPrice']} jackpot={p['jackpot']}")
                if p["kind"] == "VOI":
                    api.win_odds(src, p["id"])
                    break
        return

    model = store.model()
    fn = {"morning": steps.morning, "midday": steps.midday, "evening": steps.evening}[a.step]
    msg = fn(src, d, model)
    if msg:
        print(msg)
        notify.send(msg)
    else:
        print(f"[{a.step}] nothing to report")


if __name__ == "__main__":
    sys.exit(main())
