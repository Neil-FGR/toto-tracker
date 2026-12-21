"""Morning picks, midday check, evening results + learning."""
import math
from datetime import date as Date, timedelta

from . import api, store
from .model import rank_race
from .system import build, value_single
from .learn import learn, running

GAME_NAME = {"T4": "Toto4", "T5": "Toto5", "T75": "Toto75"}
TRACKER_URL = ""  # filled from config by run.py


def _eur(x):
    return f"€{x:.2f}" if x is not None else "–"


# ------------------------------------------------------------------ morning

def morning(src, d: Date, model):
    msgs = []
    # retry yesterday's unsettled game first
    y = (d - timedelta(days=1)).isoformat()
    yd = store.day(y)
    if yd and any(g.get("status") in ("pending", "nodata") for g in yd.get("toto", [])):
        m = evening(src, Date.fromisoformat(y), model, quiet_if_nodata=True)
        if m:
            msgs.append(m)

    ds = d.isoformat()
    existing = store.day(ds)
    if existing and existing.get("toto"):
        print(f"[morning] {ds} already has a game; not rebuilding")
        return "\n\n".join(msgs) or None

    toto_rules = model["rules"]["toto"]
    home = toto_rules.get("home_countries", ["FI"])
    backup = toto_rules.get("backup_countries", ["SE", "NO"])
    games = []
    for c in api.cards(src, ds):
        if c["raceType"] != "TROT" or c["country"] not in home + backup:
            continue  # trotting only, Nordic tracks only
        if c["totoPools"] and not set(c["totoPools"]) & {"T4", "T5", "T75"}:
            continue
        rl = api.races(src, c["id"])
        for p in api.pools(src, c["id"], rl):
            if p["kind"] in ("T4", "T5", "T75") and len(p["legs"]) >= (7 if p["kind"] == "T75" else int(p["kind"][1])):
                first = next((r for r in rl if r["id"] == p["legs"][0]), None)
                games.append({"card": c, "races": rl, "pool": p, "first": first["time"] if first else "99:99"})
            if p["kind"] == "VOI":
                c.setdefault("winPools", {})
                for rid in p["legs"][:1]:
                    c["winPools"][rid] = p["id"]

    saturday = d.weekday() == 5
    choice = None
    t75 = [g for g in games if g["pool"]["kind"] == "T75" and g["pool"]["jackpot"] > 0]
    if saturday and t75:
        choice = max(t75, key=lambda g: g["pool"]["jackpot"])
    else:
        # Finnish Toto4, then Finnish Toto5, then a Swedish/Norwegian Toto4
        for kind, countries in (("T4", home), ("T5", home), ("T4", backup)):
            opts = sorted([g for g in games if g["pool"]["kind"] == kind and g["card"]["country"] in countries],
                          key=lambda g: g["first"])
            if opts:
                choice = opts[0]
                break

    day = {"date": ds, "toto": [], "valueSingle": None, "midday": "", "review": "", "note": "", "messages": {}}
    if not choice:
        day["note"] = "No Finnish Toto4/Toto5, Swedish/Norwegian trotting Toto4 or jackpot Toto75 in the Veikkaus feed today."
        store.save_day(ds, day)
        print(day["note"])
        return "\n\n".join(msgs) or None

    rules = model["rules"]
    pool, card, rl = choice["pool"], choice["card"], choice["races"]
    row_price = pool["rowPrice"] or rules["toto"]["default_row_price"]
    price_est = pool["rowPrice"] is None
    if row_price > rules["daily_budget"]:
        day["note"] = f"{GAME_NAME[pool['kind']]} minimum row costs more than the €1.50 daily budget – skipped."
        store.save_day(ds, day)
        return "\n\n".join(msgs) or None

    legs_ranked, legs_meta, fields = [], [], []
    for rid in pool["legs"]:
        race = next(r for r in rl if r["id"] == rid)
        field = api.runners(src, rid)
        wp = card.get("winPools", {}).get(rid)
        odds = api.win_odds(src, wp) if wp else {}
        ranked = rank_race(race, field, odds, model, d)
        fields.append(ranked)
        pickable = [h for h in ranked if h["breaksRecent"] < 2] or ranked
        legs_ranked.append(pickable)
        legs_meta.append({"race": race["number"], "raceId": rid, "time": race["time"], "winPool": wp,
                          "startType": race["startType"], "distance": race["distance"]})

    chosen = build(legs_ranked, model, row_price)
    if not chosen:
        day["note"] = "Runner data missing for at least one leg – no system built."
        store.save_day(ds, day)
        return "\n\n".join(msgs) or None

    nrows = math.prod(len(c) for c in chosen)
    legs = []
    for meta, ch, field in zip(legs_meta, chosen, fields):
        fav = min(field, key=lambda h: h["odds"] or 999)["no"] if any(h["odds"] for h in field) else field[0]["no"]
        legs.append({**meta,
                     "picks": [{**{k: h[k] for k in ("no", "horse", "driver", "prob", "crowd", "crowdEst", "edge", "odds", "why", "factors")},
                               "outsider": bool(h.get("outsider"))} for h in ch],
                     "field": [{k: h[k] for k in ("no", "horse", "prob", "crowd", "edge", "odds", "factors")} for h in field],
                     "favourite": fav, "winner": None, "winnerNo": None, "winnerOdds": None})
    game = {"game": GAME_NAME[pool["kind"]], "poolId": pool["id"], "cardId": card["id"], "track": card["track"], "country": card["country"],
            "jackpot": pool["jackpot"], "legs": legs, "rows": nrows, "stakePerRow": row_price, "priceEst": price_est,
            "cost": round(nrows * row_price, 2), "status": "pending", "legsCorrect": None, "payout": None,
            "ret": None, "poolPer1": None, "accaPer1": None}
    day["toto"] = [game]
    day["valueSingle"] = value_single(legs_ranked, legs_meta, model)
    day["note"] = f"Built from Veikkaus feed at {pool['kind']} pool {pool['id']}."

    lines = [f"🌅 Picks – {ds}",
             f"🎯 {game['game']} – {game['track']}{' (jackpot ' + _eur(game['jackpot']) + ')' if game['jackpot'] else ''}: "
             f"{nrows} rows × {_eur(row_price)} = {_eur(game['cost'])}"]
    for l in legs:
        ps = " / ".join(("🐴 " if p.get("outsider") else "") + f"#{p['no']} {p['horse']} ({round(p['prob']*100)}%"
                        + (f", crowd {round(p['crowd']*100)}%" if p['crowd'] else "") + ")" for p in l["picks"])
        lines.append(f"R{l['race']} {l['time']}: {ps}")
        for p in l["picks"]:
            if p.get("outsider"):
                lines.append(f"   🐴 outsider #{p['no']}: {p['why'].replace('OUTSIDER: ', '')}")
    vs = day["valueSingle"]
    if vs:
        lines.append(f"💎 Value single: R{vs['race']} #{vs['no']} {vs['horse']} – chance {round(vs['prob']*100)}%"
                     + (f" vs crowd {round(vs['crowd']*100)}% (edge {vs['edge']})" if vs["crowd"] else ""))
    msg = "\n".join(lines)
    day["messages"]["morning"] = msg
    store.save_day(ds, day)
    msgs.append(msg)
    return "\n\n".join(msgs)


# ------------------------------------------------------------------ midday

def midday(src, d: Date, model):
    ds = d.isoformat()
    day = store.day(ds)
    if not day or not day.get("toto"):
        return None
    notes = []
    for g in day["toto"]:
        for leg in g["legs"]:
            field = api.runners(src, leg["raceId"])
            if not field:
                continue
            scratched = {r["no"] for r in field if r["scratched"]}
            odds = api.win_odds(src, leg["winPool"]) if leg.get("winPool") else {}
            ranked = rank_race({"startType": leg.get("startType", "auto"), "distance": leg.get("distance")},
                               field, odds, model, d)
            byno = {h["no"]: h for h in ranked}
            new_picks = []
            for p in leg["picks"]:
                if p["no"] in scratched:
                    repl = next((h for h in ranked if h["no"] not in {x["no"] for x in leg["picks"]} | {x["no"] for x in new_picks}), None)
                    notes.append(f"R{leg['race']}: #{p['no']} {p['horse']} scratched" + (f", replaced by #{repl['no']} {repl['horse']}" if repl else ""))
                    if repl:
                        new_picks.append({k: repl[k] for k in ("no", "horse", "driver", "prob", "crowd", "crowdEst", "edge", "odds", "why", "factors")})
                else:
                    h = byno.get(p["no"])
                    if h and h["odds"]:
                        p.update({"crowd": h["crowd"], "edge": h["edge"], "odds": h["odds"]})
                    new_picks.append(p)
            leg["picks"] = new_picks
            if ranked:
                leg["field"] = [{k: h[k] for k in ("no", "horse", "prob", "crowd", "edge", "odds", "factors")} for h in ranked]
    day["midday"] = "; ".join(notes) or "No changes – no scratchings among our picks; crowd shares refreshed."
    msg = f"🕛 Midday check – {ds}\n{day['midday']}"
    day.setdefault("messages", {})["midday"] = msg
    store.save_day(ds, day)
    return msg if notes else None  # only message when something changed


# ------------------------------------------------------------------ evening

def _rows_with_k_right(legs):
    """dp over legs: number of system rows with exactly k races right."""
    dist = {0: 1}
    for leg in legs:
        n = len(leg["picks"])
        hit = 1 if leg["winnerNo"] in [p["no"] for p in leg["picks"]] else 0
        miss = n - hit
        nd = {}
        for k, c in dist.items():
            if hit:
                nd[k + 1] = nd.get(k + 1, 0) + c * hit
            if miss:
                nd[k] = nd.get(k, 0) + c * miss
        dist = nd
    return dist


def evening(src, d: Date, model, quiet_if_nodata=False):
    ds = d.isoformat()
    day = store.day(ds)
    if not day or not day.get("toto"):
        return None
    base_cfg = model["rules"]["toto"].get("payout_base_stake", {})
    for g in day["toto"]:
        if g["status"] in ("won", "lost"):
            continue
        cards = [c for c in api.cards(src, ds) if g.get("cardId") in (None, c["id"])]
        race_by_id = {}
        for c in cards:
            for r in api.races(src, c["id"]):
                race_by_id[r["id"]] = r
        missing = False
        for leg in g["legs"]:
            r = race_by_id.get(leg["raceId"])
            if not r or not r["winners"]:
                missing = True
                continue
            wno = r["winners"][0]
            leg["winnerNo"] = wno
            fh = next((h for h in leg.get("field", []) if h["no"] == wno), None)
            leg["winner"] = fh["horse"] if fh else next((x["horse"] for x in api.runners(src, leg["raceId"]) if x["no"] == wno), f"#{wno}")
            fo = api.win_odds(src, leg["winPool"]) if leg.get("winPool") else {}
            leg["winnerOdds"] = fo.get(wno) or (fh or {}).get("odds")
            leg["winnerCrowd"] = (fh or {}).get("crowd")
        if missing:
            g["status"] = "nodata"
            continue
        g["legsCorrect"] = sum(1 for l in g["legs"] if l["winnerNo"] in [p["no"] for p in l["picks"]])
        n = len(g["legs"])
        pays = api.payouts(src, g["poolId"])
        base_default = base_cfg.get(g["game"], 1.0)
        per1 = {}
        for p in pays:
            k = p["correct"] if p["correct"] is not None else n
            base = p["baseStake"] or base_default
            if p["amount"] is not None and base:
                per1[k] = round(p["amount"] / base, 2)
        g["poolPer1"] = per1.get(n)
        odds = [l["winnerOdds"] for l in g["legs"]]
        g["accaPer1"] = round(math.prod(odds), 2) if all(odds) else None
        rowsk = _rows_with_k_right(g["legs"])
        won = g["legsCorrect"] == n
        if won and g["poolPer1"] is None:
            g["status"] = "nodata"
            continue
        ret = 0.0
        for k, cnt in rowsk.items():
            if k in per1 and (k == n or g["game"] == "Toto75"):
                ret += cnt * per1[k] * g["stakePerRow"]
        g["payout"] = per1.get(n)
        g["ret"] = round(ret, 2)
        g["status"] = "won" if won else "lost"

    vs = day.get("valueSingle")
    if vs and vs.get("status") in ("pending", "nodata", None):
        leg = next((l for g in day["toto"] for l in g["legs"] if l["race"] == vs["race"]), None)
        if leg and leg.get("winnerNo"):
            if leg["winnerNo"] == vs["no"]:
                if leg.get("winnerOdds"):
                    vs.update(oddsFinal=leg["winnerOdds"], ret=round(leg["winnerOdds"] * vs["stake"], 2), status="won")
                else:
                    vs["status"] = "nodata"
            else:
                vs.update(ret=0, status="lost")

    g = day["toto"][0]
    if g["status"] == "nodata":
        day.setdefault("messages", {})["evening"] = "Results not in the feed yet – the morning run retries."
        store.save_day(ds, day)
        return None if quiet_if_nodata else f"🏁 Results – {ds}\nResults not in the feed yet – the morning run will retry."

    day["review"] = review(g)
    store.save_day(ds, day)

    change = learn(model, ds)  # may write model.json
    day = store.day(ds)
    msg = evening_message(day, model, change)
    day.setdefault("messages", {})["evening"] = msg
    store.save_day(ds, day)
    return msg


def review(g):
    n = len(g["legs"])
    singles = [l for l in g["legs"] if len(l["picks"]) == 1]
    held = sum(1 for l in singles if l["winnerNo"] == l["picks"][0]["no"])
    missed = [l for l in g["legs"] if l["winnerNo"] not in [p["no"] for p in l["picks"]]]
    parts = []
    if singles:
        parts.append(f"Single picks held in {held} of {len(singles)}")
    else:
        parts.append(f"Right in {g['legsCorrect']} of {n} races")
    if missed:
        l = missed[0]
        c = l.get("winnerCrowd")
        who = f"#{l['winnerNo']} {l['winner']}"
        if c is not None:
            parts.append(f"R{l['race']} went to {who}, backed by {round(c*100)}% of the crowd")
        else:
            parts.append(f"R{l['race']} went to {who}, a horse we left out")
        if len(missed) > 1:
            parts[-1] += f" (and {len(missed)-1} more miss{'es' if len(missed) > 2 else ''})"
    for l in g["legs"]:
        for p in l["picks"]:
            if p.get("outsider") and l.get("winnerNo") is not None:
                parts.append(f"Outsider #{p['no']} in R{l['race']} " + ("WON" if l["winnerNo"] == p["no"] else "lost"))
    return "; ".join(parts) + "."


def evening_message(day, model, change):
    g = day["toto"][0]
    n = len(g["legs"])
    res = f"won {_eur(g['ret'])}" if g["status"] == "won" else "lost"
    if g["status"] == "lost" and g["ret"]:
        res = f"lost the top prize, consolation {_eur(g['ret'])}"
    lines = [f"🏁 Results – {day['date']}",
             f"🎯 {g['game']} – {g['track']}: {g['legsCorrect']}/{n} races right – {res} (cost {_eur(g['cost'])})"]
    for l in g["legs"]:
        ok = l["winnerNo"] in [p["no"] for p in l["picks"]]
        extra = []
        if l.get("winnerOdds"):
            extra.append(f"{l['winnerOdds']:.2f}")
        if l.get("winnerCrowd") is not None:
            extra.append(f"crowd {round(l['winnerCrowd']*100)}%")
        lines.append(f"R{l['race']}: {'✅' if ok else '❌'} won by #{l['winnerNo']} {l['winner']}" + (f" ({', '.join(extra)})" if extra else ""))
    if g.get("poolPer1") is not None and g.get("accaPer1") is not None:
        lines.append(f"Pool vs fixed odds: €1 row paid {_eur(g['poolPer1'])}; €1 accumulator on the same winners ≈ {_eur(g['accaPer1'])}")
    vs = day.get("valueSingle")
    if vs and vs.get("status") in ("won", "lost"):
        lines.append(f"💎 Value single: #{vs['no']} {vs['horse']} " +
                     (f"✅ won at {vs['oddsFinal']:.2f} → {_eur(vs['ret'])}" if vs["status"] == "won" else "❌ lost (€1)"))
    profit = (g["ret"] or 0) - g["cost"]
    lines.append(f"Today: {'+' if profit >= 0 else '-'}€{abs(profit):.2f} (system)")
    s = running()
    lines.append(f"Running – system: {s['gamesWon']}/{s['games']} games, {s['racesRight']}/{s['races']} races right "
                 f"(expected {s['expected']:.1f}), staked {_eur(s['staked'])} → returned {_eur(s['returned'])} ({s['roi']:+.0f}%)")
    if s["vsBets"]:
        lines.append(f"Running – value singles: {s['vsWon']}/{s['vsBets']} won, staked {_eur(s['vsStaked'])} → "
                     f"returned {_eur(s['vsReturned'])} ({s['vsRoi']:+.0f}%)")
    if s["valuePicks"] >= 5:
        lines.append(f"Value picks: {s['valueWon']}/{s['valuePicks']} won (expected {s['valueExpected']:.1f})")
    lines.append(day["review"])
    if change:
        lines.append(f"🔧 {change}")
    if TRACKER_URL:
        lines.append(f"Tracker: {TRACKER_URL}")
    return "\n".join(lines)
