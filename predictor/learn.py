"""Running totals and the every-7-settled-days weight adjustment."""
from datetime import date as Date

from . import store


def settled_games():
    out = []
    for d in store.all_days():
        for g in d.get("toto", []) or []:
            if g.get("status") in ("won", "lost") and g.get("legs"):
                out.append((d, g))
    return out


def running():
    s = dict(games=0, gamesWon=0, races=0, racesRight=0, expected=0.0, staked=0.0, returned=0.0,
             vsBets=0, vsWon=0, vsStaked=0.0, vsReturned=0.0, valuePicks=0, valueWon=0, valueExpected=0.0)
    model = store.model()
    mn = model["rules"]["value"]["min_edge"]
    for d, g in settled_games():
        s["games"] += 1
        s["gamesWon"] += g["status"] == "won"
        s["staked"] += g.get("cost") or 0
        s["returned"] += g.get("ret") or 0
        for l in g["legs"]:
            if not l.get("winnerNo"):
                continue
            s["races"] += 1
            nos = [p["no"] for p in l["picks"]]
            s["racesRight"] += l["winnerNo"] in nos
            s["expected"] += min(1.0, sum(p.get("prob") or 0 for p in l["picks"]))
            for p in l["picks"]:
                if p.get("edge") is not None and p["edge"] >= mn:
                    s["valuePicks"] += 1
                    s["valueWon"] += p["no"] == l["winnerNo"]
                    s["valueExpected"] += p.get("prob") or 0
    for d in store.all_days():
        vs = d.get("valueSingle")
        if vs and vs.get("status") in ("won", "lost"):
            s["vsBets"] += 1
            s["vsWon"] += vs["status"] == "won"
            s["vsStaked"] += vs.get("stake", 1)
            s["vsReturned"] += vs.get("ret") or 0
    s["roi"] = (s["returned"] - s["staked"]) / s["staked"] * 100 if s["staked"] else 0
    s["vsRoi"] = (s["vsReturned"] - s["vsStaked"]) / s["vsStaked"] * 100 if s["vsStaked"] else 0
    for k in ("staked", "returned", "vsStaked", "vsReturned"):
        s[k] = round(s[k], 2)
    store.save("stats.json", s)
    return s


def learn(model, on_date=None):
    """Adjusts the model only when settled days hit a multiple of N. Returns changelog text or None."""
    rules = model["rules"]
    n_every = rules.get("adjust_every_n_settled_days", 7)
    games = settled_games()
    days = sorted({d["date"] for d, _ in games})
    n = len(days)
    if n == 0 or n % n_every or rules.get("last_adjust_at") == n:
        return None
    recent = set(days[-n_every:])
    step = rules.get("max_weight_step", 0.02)
    won_f, lost_f = [], []
    banker = [0, 0]
    for d, g in games:
        if d["date"] not in recent:
            continue
        for l in g["legs"]:
            wno = l.get("winnerNo")
            if not wno:
                continue
            for p in l["picks"]:
                (won_f if p["no"] == wno else lost_f).append(p.get("factors") or {})
            if wno not in [p["no"] for p in l["picks"]]:
                fh = next((h for h in l.get("field", []) if h["no"] == wno), None)
                if fh:
                    won_f.append(fh.get("factors") or {})
            if len(l["picks"]) == 1:
                banker[0] += 1
                banker[1] += l["picks"][0]["no"] == wno

    notes = []
    w = dict(model["weights"])
    if won_f and lost_f:
        diffs = {}
        for k in w:
            a = [f[k] for f in won_f if k in f]
            b = [f[k] for f in lost_f if k in f]
            if a and b and len(set(a + b)) > 1:  # skip factors held constant (no data)
                diffs[k] = sum(a) / len(a) - sum(b) / len(b)
        for k, dv in diffs.items():
            w[k] = max(0.005, w[k] + max(-step, min(step, dv * 0.01)))
        tot = sum(w.values())
        w = {k: round(v / tot, 4) for k, v in w.items()}
        ups = [k for k in sorted(diffs, key=lambda k: -diffs[k]) if diffs[k] > 0.3][:2]
        downs = [k for k in sorted(diffs, key=lambda k: diffs[k]) if diffs[k] < -0.3][:2]
        bits = []
        if ups:
            bits.append(f"{' and '.join(ups).capitalize()} up (winners scored higher)")
        if downs:
            bits.append(f"{' and '.join(downs)} down (losers scored as high or higher)")
        notes.append("; ".join(bits) or "weights barely moved – no factor clearly separated winners")
    toto = rules["toto"]
    if banker[0]:
        rate = banker[1] / banker[0]
        if rate < 0.5:
            toto["banker_prob"] = round(min(0.8, toto["banker_prob"] + 0.05), 2)
            notes.append(f"bankers stricter (won {banker[1]} of {banker[0]})")
        elif rate > 0.7:
            toto["banker_prob"] = round(max(0.3, toto["banker_prob"] - 0.05), 2)
            notes.append(f"bankers looser (won {banker[1]} of {banker[0]})")

    s = running()
    val = rules["value"]
    if s["valuePicks"] >= 15:
        crowd_exp = 0.0
        for d, g in games:
            for l in g["legs"]:
                for p in l["picks"]:
                    if p.get("edge") is not None and p["edge"] >= val["min_edge"] and p.get("crowd"):
                        crowd_exp += p["crowd"]
        if s["valueWon"] > crowd_exp * 1.2:
            val["min_edge"] = round(max(1.05, val["min_edge"] - 0.05), 2)
            notes.append("value threshold lowered (value picks beat the crowd)")
        elif s["valueWon"] < crowd_exp:
            val["min_edge"] = round(val["min_edge"] + 0.05, 2)
            notes.append("value threshold raised (value picks did worse than the crowd)")
    if s["races"] >= 20 and s["racesRight"] and s["expected"] > s["racesRight"] * 1.25:
        rules["softmax_k"] = round(rules.get("softmax_k", 0.9) * 0.9, 3)
        notes.append(f"chances shrunk – expected {s['expected']:.1f} right vs {s['racesRight']} actual")

    model["weights"] = w
    model["version"] = model.get("version", 1) + 1
    rules["last_adjust_at"] = n
    text = f"v{model['version']}: " + "; ".join(notes) + "."
    model.setdefault("changelog", []).append({"date": on_date or Date.today().isoformat(), "change": text})
    store.save_model(model)
    return text
