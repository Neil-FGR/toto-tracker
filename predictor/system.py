"""Builds the one small (max €1) system per day and picks the value single."""


def build(legs, model, row_price):
    """legs: list of ranked runner lists (best first). Returns per-leg pick counts."""
    rules = model["rules"]
    toto = rules["toto"]
    val = rules["value"]
    budget = min(rules.get("daily_budget", 1), 1)  # never above €1
    banker_p = toto["banker_prob"]
    two_p = toto.get("two_horse_prob", 0.3)
    over = val["overbacked_edge"]
    max_h = toto.get("max_horses_per_leg", 5)

    chosen = [[ranked[0]] if ranked else [] for ranked in legs]
    if any(not c for c in chosen):
        return None

    def is_banker(i):
        top = legs[i][0]
        ok_edge = top["edge"] is None or top["edge"] >= 1.0
        return top["prob"] >= banker_p and ok_edge

    def overbacked_fav(i):
        top = legs[i][0]
        return top["edge"] is not None and top["edge"] < over

    def rows(ch):
        n = 1
        for c in ch:
            n *= len(c)
        return n

    def next_horse(i):
        rest = [h for h in legs[i] if h not in chosen[i]]
        if not rest:
            return None
        best = rest[0]["prob"]
        close = [h for h in rest if best - h["prob"] <= 0.03]
        return max(close, key=lambda h: (h["edge"] or 0, h["prob"]))

    while True:
        cands = []
        for i in range(len(legs)):
            n = len(chosen[i])
            if n >= max_h or next_horse(i) is None:
                continue
            if is_banker(i) and not overbacked_fav(i):
                continue
            cover = sum(h["prob"] for h in chosen[i])
            if n >= 2 and legs[i][0]["prob"] >= two_p:  # 3rd+ horse only in very open legs
                continue
            priority = (0 if overbacked_fav(i) and n == 1 else 1, cover)
            cands.append((priority, i))
        added = False
        for _, i in sorted(cands):
            trial = [list(c) for c in chosen]
            trial[i].append(next_horse(i))
            if rows(trial) * row_price <= budget + 1e-9:
                chosen = trial
                added = True
                break
        if not added:
            break
    return chosen


def value_single(legs_ranked, legs_meta, model):
    mn = model["rules"]["value"]["min_edge"]
    pool = []
    for ranked, meta in zip(legs_ranked, legs_meta):
        for h in ranked:
            if h["edge"] is not None and h["prob"] >= 0.2:
                pool.append((h, meta))
    if not pool:
        return None
    good = [x for x in pool if x[0]["edge"] >= mn] or pool
    h, meta = max(good, key=lambda x: x[0]["edge"])
    return {"race": meta["race"], "no": h["no"], "horse": h["horse"], "prob": h["prob"],
            "crowd": h["crowd"], "edge": h["edge"], "oddsMorning": h["odds"], "stake": 1,
            "oddsFinal": None, "status": "pending", "ret": None}
