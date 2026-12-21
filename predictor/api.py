"""Reads Veikkaus toto data and turns it into simple dicts the rest of the code uses.

The Veikkaus feed is undocumented, so every field is read through `pick()` with
several possible names. Every raw reply is also saved under raw/<date>/ so that a
changed field name can be spotted and fixed quickly.
"""
import json
import os
import re
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

HEL = ZoneInfo("Europe/Helsinki")
BASE = "https://www.veikkaus.fi/api/toto-info/v1"
HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "X-ESA-API-Key": "ROBOT",
    "User-Agent": "Mozilla/5.0 (toto-tracker; personal research)",
}


def pick(d, *keys, default=None):
    """First key present (and not None) in dict d."""
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def items(reply):
    """Veikkaus wraps lists as {"collection": [...]}; accept a bare list too."""
    if isinstance(reply, list):
        return reply
    if isinstance(reply, dict):
        for k in ("collection", "items", "data", "results", "odds", "runners"):
            if isinstance(reply.get(k), list):
                return reply[k]
    return []


def money(v, cents_hint=True):
    """Veikkaus gives money in cents. Returns euros (float) or None."""
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v / 100.0 if cents_hint else v


def odds_value(v):
    """Win odds may come as 345 (=3.45) or 3.45."""
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    return v / 100.0 if v >= 50 else v


def hhmm(v):
    if v is None:
        return ""
    if isinstance(v, (int, float)):
        ts = v / 1000 if v > 1e11 else v
        return datetime.fromtimestamp(ts, HEL).strftime("%H:%M")
    s = str(v)
    m = re.search(r"T(\d\d:\d\d)", s) or re.search(r"(\d\d:\d\d)", s)
    if m:
        if "T" in s and ("Z" in s or "+" in s[10:]):
            try:
                return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(HEL).strftime("%H:%M")
            except ValueError:
                pass
        return m.group(1)
    return s


def pool_kind(p):
    t = str(pick(p, "poolType", "type", "poolName", "name", default="")).upper()
    t = re.sub(r"[^A-Z0-9]", "", t)
    for kind, pats in (("T75", ("T75", "TOTO75", "V75")), ("T65", ("T65", "TOTO65")),
                       ("T86", ("T86", "TOTO86")), ("T64", ("T64", "TOTO64")),
                       ("T5", ("T5", "TOTO5")), ("T4", ("T4", "TOTO4")),
                       ("VOI", ("VOI", "WIN", "VOITTAJA"))):
        if any(t == x or t.startswith(x) for x in pats):
            return kind
    return t


class Source:
    """Live Veikkaus source. `FixtureSource` (tests) has the same get()."""

    def __init__(self, raw_dir=None):
        self.raw_dir = raw_dir
        self.cache = {}

    def get(self, path):
        if path in self.cache:
            return self.cache[path]
        url = f"{BASE}/{path}"
        last = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=HEADERS)
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.loads(r.read().decode("utf-8"))
                break
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(2 + attempt * 3)
        else:
            print(f"[api] FAILED {url}: {last}")
            self.cache[path] = None
            return None
        if self.raw_dir:
            os.makedirs(self.raw_dir, exist_ok=True)
            fn = os.path.join(self.raw_dir, path.replace("/", "_") + ".json")
            with open(fn, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        self.cache[path] = data
        return data


class FixtureSource(Source):
    def __init__(self, folder):
        super().__init__(None)
        self.folder = folder

    def get(self, path):
        fn = os.path.join(self.folder, path.replace("/", "_") + ".json")
        if not os.path.exists(fn):
            return None
        with open(fn, encoding="utf-8") as f:
            return json.load(f)


# ---------------------------------------------------------------- normalisers

def cards(src, date):
    out = []
    for c in items(src.get(f"cards/date/{date}")):
        out.append({
            "id": pick(c, "cardId", "id"),
            "track": pick(c, "trackName", "track", "name", default="?"),
            "country": str(pick(c, "country", "countryCode", default="FI")).upper()[:2],
            "raceType": str(pick(c, "raceType", default="TROT")).upper(),
            "totoPools": [pool_kind({"poolType": t}) for t in (pick(c, "totoPools", default=None) or [])],
            "raw": c,
        })
    return [c for c in out if c["id"] is not None]


def races(src, card_id):
    out = []
    for r in items(src.get(f"card/{card_id}/races")):
        st = str(pick(r, "startType", "startMethod", default="")).upper()
        res = pick(r, "toteResultString", "resultString", "result", default="")
        winners = []
        if isinstance(res, str) and res.strip():
            first = re.split(r"[-–,\s]", res.strip())[0]
            winners = [int(x) for x in re.findall(r"\d+", first)]
        elif isinstance(res, list) and res:
            winners = [int(res[0])] if str(res[0]).isdigit() else []
        out.append({
            "id": pick(r, "raceId", "id"),
            "number": int(pick(r, "number", "raceNumber", default=0) or 0),
            "time": hhmm(pick(r, "startTime", "start", "scheduledStart")),
            "startType": "auto" if ("CAR" in st or st in ("A", "AUTO", "AUTOSTART")) else "volt",
            "distance": pick(r, "distance", default=None),
            "status": str(pick(r, "raceStatus", "status", default="")),
            "winners": winners,
            "raw": r,
        })
    return sorted([r for r in out if r["id"] is not None], key=lambda r: r["number"])


def pools(src, card_id, race_list):
    out = []
    by_id = {r["id"]: r for r in race_list}
    by_no = {r["number"]: r for r in race_list}
    for p in items(src.get(f"card/{card_id}/pools")):
        kind = pool_kind(p)
        legs = pick(p, "legs", "races", "raceIds", default=None)
        leg_ids = []
        if isinstance(legs, list) and legs:
            for l in legs:
                if isinstance(l, dict):
                    rid = pick(l, "raceId", "id")
                    if rid is None and pick(l, "raceNumber", "number") in by_no:
                        rid = by_no[pick(l, "raceNumber", "number")]["id"]
                    leg_ids.append(rid)
                elif l in by_id:
                    leg_ids.append(l)
                elif isinstance(l, int) and l in by_no:
                    leg_ids.append(by_no[l]["id"])
        if not leg_ids:
            first = pick(p, "firstRaceId", "raceId")
            n = {"T4": 4, "T5": 5, "T75": 7, "T64": 6, "T65": 6, "T86": 8, "VOI": 1}.get(kind, 1)
            if first in by_id:
                start = by_id[first]["number"]
                leg_ids = [by_no[k]["id"] for k in range(start, start + n) if k in by_no]
            elif pick(p, "firstRaceNumber", "raceNumber") in by_no:
                start = pick(p, "firstRaceNumber", "raceNumber")
                leg_ids = [by_no[k]["id"] for k in range(start, start + n) if k in by_no]
        row = pick(p, "minimumStake", "minStake", "rowPrice", "baseStake", default=None)
        row = money(row) if row is not None and float(row) >= 5 else (float(row) if row else None)
        jp = pick(p, "jackpot", "jackpotAmount", "estimatedJackpot", "guaranteedPool", default=0)
        if isinstance(jp, dict):
            jp = pick(jp, "amount", "value", default=0)
        out.append({
            "id": pick(p, "poolId", "id"),
            "kind": kind,
            "legs": leg_ids,
            "rowPrice": row,
            "jackpot": money(jp) or 0.0,
            "status": str(pick(p, "poolStatus", "status", default="")),
            "raw": p,
        })
    return out


def _result_code(s):
    return str(pick(s, "result", "position", "placement", "finishPosition", "place", default="")).strip().lower()


def runners(src, race_id):
    out = []
    for r in items(src.get(f"race/{race_id}/runners")):
        prev = []
        for s in pick(r, "prevStarts", "previousStarts", "starts", default=[]) or []:
            prev.append({
                "date": str(pick(s, "shortMeetDate", "meetDate", "date", default="")),
                "result": _result_code(s),
                "distance": pick(s, "distance", default=None),
                "odds": odds_value(pick(s, "odds", "winOdds", default=None)),
                "lane": pick(s, "startTrack", "lane", "post", default=None),
            })
        stats = pick(r, "stats", "statistics", default={}) or {}
        cy = pick(stats, "currentYear", "thisYear", default={}) or {}
        py = pick(stats, "previousYear", "lastYear", default={}) or {}
        tot = pick(stats, "total", "career", default={}) or {}

        def sw(d):
            return (int(pick(d, "starts", default=0) or 0),
                    int(pick(d, "position1", "wins", "firsts", default=0) or 0))
        fs = str(pick(r, "frontShoes", default="")).upper()
        rs = str(pick(r, "rearShoes", default="")).upper()
        out.append({
            "no": int(pick(r, "startNumber", "number", "programNumber", default=0) or 0),
            "horse": pick(r, "horseName", "name", default="?"),
            "driver": pick(r, "driverName", "driver", default=""),
            "trainer": pick(r, "coachName", "trainerName", "trainer", default=""),
            "scratched": bool(pick(r, "scratched", "isScratched", "withdrawn", default=False)),
            "handicap": pick(r, "handicap", "distance", "startDistance", default=None),
            "lane": pick(r, "startTrack", "lane", "post", default=None),
            "prev": prev,
            "year": sw(cy), "lastYear": sw(py), "total": sw(tot),
            "driverStats": pick(r, "driverStats", default=None),
            "shoesOffFront": "NO" in fs or "WITHOUT" in fs or fs in ("FALSE", "0"),
            "shoesOffRear": "NO" in rs or "WITHOUT" in rs or rs in ("FALSE", "0"),
            "shoesChanged": bool(pick(r, "frontShoesChanged", "shoesChanged", default=False))
                            or bool(pick(r, "rearShoesChanged", default=False)),
            "finish": pick(r, "finishPosition", "position", "placement", default=None),
            "raw": None,
        })
    return [x for x in out if x["no"]]


def win_odds(src, pool_id):
    """{start number: odds} from a win (VOI) pool."""
    d = src.get(f"pool/{pool_id}/odds")
    res = {}
    for o in items(d):
        no = pick(o, "runnerNumber", "startNumber", "number")
        val = odds_value(pick(o, "probable", "odds", "winOdds", "finalOdds", default=None))
        if no is not None and val:
            res[int(no)] = val
    return res


def payouts(src, pool_id):
    """List of {correct, amount (euros, per base stake), baseStake}. Tries a few endpoints."""
    out = []
    for path in (f"pool/{pool_id}/payouts", f"pool/{pool_id}/dividends", f"pool/{pool_id}"):
        d = src.get(path)
        if not d:
            continue
        lst = items(d)
        if not lst and isinstance(d, dict):
            lst = pick(d, "payouts", "dividends", "winShares", default=[]) or []
        for p in lst:
            amt = pick(p, "amount", "value", "dividend", "payout", default=None)
            corr = pick(p, "correct", "rights", "winCount", "hits", "level", default=None)
            base = pick(p, "baseStake", "stake", default=None)
            if amt is None:
                continue
            out.append({
                "correct": int(corr) if corr is not None and str(corr).isdigit() else None,
                "amount": money(amt),
                "baseStake": money(base) if base is not None else None,
            })
        if out:
            break
    return out
