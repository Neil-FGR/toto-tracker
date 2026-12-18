"""JSON files under docs/data, served by GitHub Pages and read by the tracker page."""
import json
import os

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "data")


def _path(*p):
    return os.path.join(ROOT, *p)


def load(rel, default=None):
    fn = _path(rel)
    if not os.path.exists(fn):
        return default
    with open(fn, encoding="utf-8") as f:
        return json.load(f)


def save(rel, data):
    fn = _path(rel)
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    with open(fn, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def model():
    return load("model.json")


def save_model(m):
    save("model.json", m)


def day(d):
    return load(f"days/{d}.json")


def save_day(d, data):
    save(f"days/{d}.json", data)
    idx = load("index.json", {"days": []})
    if d not in idx["days"]:
        idx["days"].append(d)
        idx["days"].sort()
    save("index.json", idx)


def all_days():
    idx = load("index.json", {"days": []})
    return [x for x in (day(d) for d in idx["days"]) if x]
