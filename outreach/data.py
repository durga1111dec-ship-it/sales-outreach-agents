import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def load_offer(path=None):
    with open(path or os.path.join(DATA, "offer.json"), encoding="utf-8") as f:
        return json.load(f)


def list_prospects():
    d = os.path.join(DATA, "prospects")
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))


def load_prospect(pid):
    if pid not in list_prospects():
        raise KeyError(pid)
    with open(os.path.join(DATA, "prospects", pid + ".json"), encoding="utf-8") as f:
        return json.load(f)
