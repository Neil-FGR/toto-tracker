"""Builds the one small (max €1.50) system per day, adds one outsider in the most open race
when it qualifies, and picks the value single."""


def build(legs, model, row_price):
    """legs: list of ranked runner lists (best first). Returns per-leg pick counts."""
    rules = model["rules"]
    toto = rules["toto"]
    val = rules["value"]
    budget = min(rules.get("daily_budget", 1.5), 1.5)  # never above €1.50 (15 rows at 10c)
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
    return add_outsider(legs, chosen, model, row_price, budget)


def _rows(ch):
    n = 1
    for c in ch:
        n *= len(c)
    return n


def is_outsider(h, rank, o):
    if h["crowd"] is not None:
        return h["crowd"] <= o.get("crowd_max", 0.10)
    return rank >= 3  # no crowd data: 4th choice or worse in our own ranking


def add_outsider(legs, chosen, model, row_price, budget):
    """In the most open race only, add ONE outsider if its chance beats the crowd's
    (edge >= value.min_edge) or it has hidden form. Must stay within budget: if it doesn't fit,
    drop an extra horse from another race or swap out this race's weakest extra,
    whichever leaves the best chance of getting every race right."""
    rules = model["rules"]
    o = rules.get("outsider", {})
    if not o.get("enabled", True):
        return chosen
    min_edge = rules["value"]["min_edge"]
    i = min(range(len(legs)), key=lambda k: legs[k][0]["prob"])  # most open race
    cands = []
    for rank, h in enumerate(legs[i]):
        if h in chosen[i] or h["prob"] < o.get("min_prob", 0.04) or not is_outsider(h, rank, o):
            continue
        value = h["edge"] is not None and h["edge"] >= min_edge
        hidden = h.get("hidden") or []
        if value or hidden:
            reason = (["chance above crowd's (edge %s)" % h["edge"]] if value else []) + hidden
            cands.append(((1 if value else 0, h["edge"] or 0, h["prob"]), h, reason))
    if not cands:
        return chosen
    _, h, reason = max(cands, key=lambda x: x[0])
    pick = {**h, "outsider": True, "why": ("OUTSIDER: " + "; ".join(reason))[:120]}

    trial = [list(c) for c in chosen]
    trial[i].append(pick)
    if _rows(trial) * row_price <= budget + 1e-9:
        return trial
    # Over budget: try dropping the last extra horse from each other race, or swapping out this
    # race's weakest extra pick; keep whichever fits and gives the best chance of all races right.
    options = []
    for k in range(len(trial)):
        if k != i and len(trial[k]) >= 2:
            t = [list(c) for c in trial]
            t[k].pop()
            options.append(t)
    if len(chosen[i]) >= 2:
        t = [list(c) for c in chosen]
        t[i][-1] = pick
        options.append(t)
    options = [t for t in options if _rows(t) * row_price <= budget + 1e-9]
    if not options:
        return chosen
    return max(options, key=_hit_chance)


def _hit_chance(ch):
    p = 1.0
    for c in ch:
        p *= min(1.0, sum(h["prob"] for h in c))
    return p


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
