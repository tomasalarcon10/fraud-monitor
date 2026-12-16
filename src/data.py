"""Load Sparkov's output and add what it lacks: device ids and cloned-card travel.

Sparkov records card, merchant, category, amount, time and locations, but no device, and it places every
merchant within about one degree of the cardholder's home, so "impossible travel" never occurs. Two seeded,
documented additions make those two checks testable:
1. Devices. Each card has a home device (a second one for 20% of cards) used for its online purchases.
   Fraudulent online purchases come from a pool of 60 fraudster devices, each compromised card using one or two.
2. Cloned cards. For one in three compromised cards, the in-person fraudulent purchases are moved to a
   US metro more than 800 km from home, as when a cloned card is used in another city.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
METROS = [("New York", 40.71, -74.01), ("Los Angeles", 34.05, -118.24), ("Chicago", 41.88, -87.63), ("Houston", 29.76, -95.37),
          ("Phoenix", 33.45, -112.07), ("Miami", 25.76, -80.19), ("Seattle", 47.61, -122.33), ("Denver", 39.74, -104.99),
          ("Atlanta", 33.75, -84.39), ("Boston", 42.36, -71.06), ("Las Vegas", 36.17, -115.14), ("Dallas", 32.78, -96.80)]
COLS = ["trans_num", "cc_num", "unix_time", "category", "amt", "merchant", "lat", "long", "merch_lat", "merch_long", "is_fraud"]


def km(lat1, lon1, lat2, lon2):
    p = np.pi / 180
    a = np.sin((lat2 - lat1) * p / 2) ** 2 + np.cos(lat1 * p) * np.cos(lat2 * p) * np.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * np.arcsin(np.sqrt(a))


def load(folder=ROOT / "data" / "sparkov"):
    fs = sorted(f for f in Path(folder).glob("*.csv") if f.name != "customers.csv")
    d = pd.concat([pd.read_csv(f, sep="|", usecols=COLS) for f in fs], ignore_index=True)
    d["merchant"] = d.merchant.str.replace("^fraud_", "", regex=True)  # Sparkov prefixes every merchant name with "fraud_"
    return d.sort_values(["unix_time", "trans_num"], kind="stable").reset_index(drop=True)


def augment(d: pd.DataFrame, seed=13) -> pd.DataFrame:
    r = np.random.default_rng(seed)
    cards = d.cc_num.unique()
    home = {c: [f"D{i:05d}a"] + ([f"D{i:05d}b"] if r.random() < 0.2 else []) for i, c in enumerate(cards)}
    pool = [f"X{i:03d}" for i in range(60)]
    fraud_cards = d.loc[d.is_fraud == 1, "cc_num"].unique()
    ring = {c: list(r.choice(pool, int(r.integers(1, 3)), replace=False)) for c in fraud_cards}
    cloned = set(r.choice(fraud_cards, len(fraud_cards) // 3, replace=False))
    online = d.category.str.endswith("_net").to_numpy()
    dev = np.array([""] * len(d), dtype=object)
    u = r.random(len(d))
    for i, (c, f, on) in enumerate(zip(d.cc_num.to_numpy(), d.is_fraud.to_numpy(), online)):
        if on:
            opts = ring[c] if f else home[c]
            dev[i] = opts[int(u[i] * len(opts))]
    d = d.assign(device=dev, online=online.astype(int), cloned=0)
    first_fraud_city = {}
    for c in cloned:
        lat, lon = d.loc[d.cc_num == c, ["lat", "long"]].iloc[0]
        far = [m for m in METROS if km(lat, lon, m[1], m[2]) > 800]
        first_fraud_city[c] = far[int(r.integers(0, len(far)))]
    m = (d.is_fraud == 1) & (d.online == 0) & d.cc_num.isin(cloned)
    jit = r.normal(0, 0.05, (m.sum(), 2))
    d.loc[m, "merch_lat"] = [first_fraud_city[c][1] for c in d.loc[m, "cc_num"]] + jit[:, 0]
    d.loc[m, "merch_long"] = [first_fraud_city[c][2] for c in d.loc[m, "cc_num"]] + jit[:, 1]
    d.loc[m, "cloned"] = 1
    d["card"] = d.cc_num.map({c: f"C{i:04d}" for i, c in enumerate(cards)})
    return d.drop(columns=["cc_num"])


def build():
    d = augment(load())
    d.to_csv(ROOT / "data" / "stream.csv.gz", index=False)
    return d


if __name__ == "__main__":
    d = build()
    print(len(d), d.is_fraud.mean(), d.cloned.sum(), (d.device != "").sum())
