"""Stateful, one-pass fraud monitor. Every feature uses only what was seen before the event.
Mirrored line for line in app/monitor.js.
"""
from __future__ import annotations

import math
from collections import deque

CATS = ["entertainment", "food_dining", "gas_transport", "grocery_net", "grocery_pos", "health_fitness", "home", "kids_pets",
        "misc_net", "misc_pos", "personal_care", "shopping_net", "shopping_pos", "travel"]
NUM = ["log_amt", "amt_z", "n10m", "n1h", "n24h", "dist_home", "speed", "night", "online", "new_device", "dev_cards", "gap_min"]
FEATURES = NUM + ["cat_" + c for c in CATS]
RULES = {"velocity": "4+ payments in 10 min or 6+ in 1 h", "travel": "Impossible travel (> 900 km/h)",
         "amount": "Amount far above the card's normal", "device": "Device used by 3+ cards in 24 h"}


def km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1.0, a)))


class Monitor:
    def __init__(self, model=None):
        self.cards, self.devices, self.model = {}, {}, model

    def process(self, e: dict) -> dict:
        t, card, amt = e["t"], e["card"], e["amt"]
        s = self.cards.get(card)
        if s is None:
            s = self.cards[card] = {"ts": deque(), "n": 0, "mean": 0.0, "m2": 0.0, "last_t": None, "pos": None, "devs": set()}
        q = s["ts"]
        while q and q[0] <= t - 86400:
            q.popleft()
        n10 = n1h = 0
        for x in reversed(q):
            if x > t - 600:
                n10 += 1
            if x > t - 3600:
                n1h += 1
            else:
                break
        n24 = len(q)
        sd = math.sqrt(s["m2"] / (s["n"] - 1)) if s["n"] >= 2 else 0.0
        z = (amt - s["mean"]) / max(sd, 1.0) if s["n"] >= 5 else 0.0
        dist_home = km(e["lat"], e["lon"], e["mlat"], e["mlon"])
        speed, dist_last = 0.0, 0.0
        if not e["online"] and s["pos"] is not None:
            dist_last = km(s["pos"][1], s["pos"][2], e["mlat"], e["mlon"])
            speed = dist_last / (max(t - s["pos"][0], 60) / 3600)
        dev, dev_cards, new_dev = e["device"], 0, 0
        if e["online"] and dev:
            new_dev = int(s["n"] > 0 and dev not in s["devs"])
            dq = self.devices.setdefault(dev, deque())
            while dq and dq[0][0] <= t - 86400:
                dq.popleft()
            dq.append((t, card))
            dev_cards = len({c for _, c in dq})
        hour = (t // 3600) % 24  # Sparkov stores local clock time as if it were UTC
        gap = (t - s["last_t"]) / 60 if s["last_t"] is not None else 10080.0
        f = {"log_amt": math.log1p(amt), "amt_z": max(-5.0, min(20.0, z)), "n10m": math.log1p(n10), "n1h": math.log1p(n1h), "n24h": math.log1p(n24),
             "dist_home": math.log1p(dist_home), "speed": math.log1p(min(speed, 5000.0)), "night": int(hour >= 22 or hour < 4), "online": int(e["online"]),
             "new_device": new_dev, "dev_cards": math.log1p(max(dev_cards - 1, 0)), "gap_min": math.log1p(min(gap, 10080.0))}
        for c in CATS:
            f["cat_" + c] = int(e["category"] == c)
        rules = []
        if n10 >= 3 or n1h >= 5:
            rules.append("velocity")
        if not e["online"] and dist_last > 300 and speed > 900:
            rules.append("travel")
        if (s["n"] >= 5 and z > 4 and amt > 300) or (s["n"] < 5 and amt > 1500):
            rules.append("amount")
        if e["online"] and dev_cards >= 3:
            rules.append("device")
        score = self.score(f) if self.model else None
        # update state after scoring
        q.append(t)
        s["n"] += 1
        d1 = amt - s["mean"]
        s["mean"] += d1 / s["n"]
        s["m2"] += d1 * (amt - s["mean"])
        s["last_t"] = t
        if not e["online"]:
            s["pos"] = (t, e["mlat"], e["mlon"])
        if e["online"] and dev:
            s["devs"].add(dev)
        return {"f": f, "rules": rules, "score": score, "dev_cards": dev_cards, "speed": speed}

    def score(self, f):
        m = self.model
        z = m["intercept"]
        for k, w, mu, sd in zip(FEATURES, m["coef"], m["mean"], m["sd"]):
            z += w * (f[k] - mu) / sd
        return 1.0 / (1.0 + math.exp(-z))


def events(df):
    for r in df.itertuples(index=False):
        yield {"id": r.trans_num, "t": int(r.unix_time), "card": r.card, "amt": float(r.amt), "category": r.category, "merchant": r.merchant,
               "lat": float(r.lat), "lon": float(r.long), "mlat": float(r.merch_lat), "mlon": float(r.merch_long), "online": int(r.online), "device": r.device if isinstance(r.device, str) else ""}
