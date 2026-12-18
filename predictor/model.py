"""Scores every runner 0-10 on each factor, turns weighted scores into win chances,
and compares them with the crowd (toto win odds) to get the value 'edge'."""
import math
import re
from datetime import date as Date, datetime

FORM_POINTS = {"1": 10, "2": 7, "3": 5, "4": 3, "5": 3}
RECENCY = [1.0, 0.8, 0.6, 0.45, 0.3]
BREAK_MARKS = ("x", "h", "hyl", "d", "dq", "k", "lauk", "hylätty", "diskv")


def _is_break(code):
    c = code.lower()
    return any(c.startswith(m) for m in BREAK_MARKS) or "x" in c


def _place(code):
    m = re.match(r"\d+", code)
    return m.group(0) if m else None


def _parse_date(s, today):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d.%m."):
        try:
            d = datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).date()
            if fmt == "%d.%m.":
                d = d.replace(year=today.year)
                if d > today:
                    d = d.replace(year=today.year - 1)
            return d
        except ValueError:
            continue
    return None


def breaks_recent(r, n=4):
    return sum(1 for s in r["prev"][:n] if _is_break(s["result"]))


def factors(r, race, field, odds, today: Date):
    f = {}
    prev = r["prev"]

    # form: last 5 starts, recent count more
    if prev:
        tot = wsum = 0.0
        for i, s in enumerate(prev[:5]):
            w = RECENCY[i]
            p = _place(s["result"])
            tot += w * (FORM_POINTS.get(p, 0) if p and not _is_break(s["result"]) else 0)
            wsum += w
        f["form"] = round(tot / wsum, 1)
    else:
        f["form"] = 4.0

    # breaks: 0 in last 4 = 10, 1 = 6, 2+ = 1
    b = breaks_recent(r)
    f["breaks"] = 10.0 if b == 0 else 6.0 if b == 1 else 1.0
    if not prev:
        f["breaks"] = 6.0

    # win rate this + last year, shrunk toward average for small samples
    s = r["year"][0] + r["lastYear"][0]
    w = r["year"][1] + r["lastYear"][1]
    if s == 0:
        s, w = r["total"]
    rate = (w + 0.5) / (s + 3)
    f["winrate"] = round(min(10.0, rate * 30), 1)

    # driver: season win % if the feed has it, else neutral
    ds = r.get("driverStats")
    dp = None
    if isinstance(ds, dict):
        st = ds.get("starts") or ds.get("currentYearStarts")
        wn = ds.get("wins") or ds.get("currentYearWins") or ds.get("position1")
        if st:
            dp = (wn or 0) / st
        elif ds.get("winPercentage") is not None:
            dp = float(ds["winPercentage"]) / 100
    f["driver"] = round(min(10.0, dp * 40), 1) if dp is not None else 5.0

    f["trainer"] = 5.0  # not in feed; kept neutral

    # post position
    if race["startType"] == "auto":
        lane = r.get("lane") or r["no"]
        try:
            lane = int(lane)
        except (TypeError, ValueError):
            lane = r["no"]
        f["post"] = 9.0 if lane <= 3 else 6.0 if lane <= 6 else 4.0 if lane <= 8 else 2.0
    else:
        hs = [x.get("handicap") for x in field if isinstance(x.get("handicap"), (int, float))]
        h = r.get("handicap")
        if hs and isinstance(h, (int, float)):
            behind = (h - min(hs)) / 20.0
            f["post"] = max(1.0, 8.0 - 2.0 * behind)
        else:
            f["post"] = 5.0

    # market: share of win pool relative to the race favourite
    if odds and r["no"] in odds:
        shares = {k: 1 / v for k, v in odds.items()}
        f["market"] = round(10 * shares[r["no"]] / max(shares.values()), 1)
    else:
        f["market"] = 5.0

    # freshness: days since last start
    last = _parse_date(prev[0]["date"], today) if prev else None
    if last:
        d = (today - last).days
        f["freshness"] = 9.0 if 7 <= d <= 21 else 6.0 if d < 7 or d <= 35 else 4.0 if d <= 60 else 2.0
    else:
        f["freshness"] = 5.0

    # shoes off today
    if r["shoesOffFront"] and r["shoesOffRear"]:
        f["shoes"] = 9.0 if r["shoesChanged"] else 7.0
    elif r["shoesOffFront"] or r["shoesOffRear"]:
        f["shoes"] = 6.5 if r["shoesChanged"] else 5.5
    else:
        f["shoes"] = 5.0

    # distance: form at similar distance
    dist = race.get("distance")
    if isinstance(dist, (int, float)):
        near = [s for s in prev if isinstance(s.get("distance"), (int, float)) and abs(s["distance"] - dist) <= 150]
        if near:
            pts = [FORM_POINTS.get(_place(s["result"]) or "", 0) for s in near[:5]]
            f["distance"] = round(sum(pts) / len(pts), 1)
        else:
            f["distance"] = 5.0
    else:
        f["distance"] = 5.0

    f["conditions"] = 5.0  # neutral (no reliable feed field)
    f["tips"] = 5.0        # neutral (no free tips feed)
    return f


def score(f, weights):
    return sum(weights.get(k, 0) * v for k, v in f.items())


def rank_race(race, field, odds, model, today):
    """Returns runners (not scratched) with factors, prob, crowd, edge – best first."""
    w = model["weights"]
    k = model["rules"].get("softmax_k", 0.9)
    live = [r for r in field if not r["scratched"]]
    rows = []
    for r in live:
        fac = factors(r, race, live, odds, today)
        rows.append({"r": r, "factors": fac, "score": score(fac, w)})
    if not rows:
        return []
    mx = max(x["score"] for x in rows)
    ex = [math.exp(k * (x["score"] - mx)) for x in rows]
    tot = sum(ex)
    shares = None
    if odds:
        inv = {n: 1 / o for n, o in odds.items() if any(x["r"]["no"] == n for x in rows)}
        s = sum(inv.values())
        shares = {n: v / s for n, v in inv.items()} if s else None
    out = []
    for x, e in zip(rows, ex):
        r = x["r"]
        prob = e / tot
        crowd = shares.get(r["no"]) if shares else None
        out.append({
            "no": r["no"], "horse": r["horse"], "driver": r["driver"],
            "prob": round(prob, 3),
            "crowd": round(crowd, 3) if crowd else None,
            "crowdEst": True,
            "edge": round(prob / crowd, 2) if crowd else None,
            "odds": odds.get(r["no"]) if odds else None,
            "factors": x["factors"],
            "breaksRecent": breaks_recent(r),
            "why": why(x["factors"], r),
        })
    out.sort(key=lambda x: -x["prob"])
    return out


LABELS = {
    "form": ("good recent form", "poor recent form"),
    "winrate": ("wins often", "rarely wins"),
    "driver": ("strong driver", "weak driver"),
    "post": ("good post", "poor post"),
    "market": ("backed by the crowd", "little crowd support"),
    "breaks": ("no recent breaks", "recent breaks"),
    "freshness": ("well spaced runs", "long break"),
    "shoes": ("shoes off", None),
    "distance": ("likes the distance", None),
}


def why(f, r):
    good = sorted(((v, k) for k, v in f.items() if k in LABELS and v >= 7.5), reverse=True)
    bad = sorted((v, k) for k, v in f.items() if k in LABELS and v <= 3 and LABELS[k][1])
    parts = [LABELS[k][0] for _, k in good[:2]]
    if bad:
        parts.append(LABELS[bad[0][1]][1])
    y = r["year"]
    if y[0]:
        parts.append(f"{y[1]} wins in {y[0]} this year")
    return ", ".join(parts)[:90] or "average profile"
