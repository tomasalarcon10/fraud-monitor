"""Sample for the live dashboard (150 cards, June 2026) and the built page outputs/fraud_monitor.html."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stream import Monitor, events  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
JUNE = 1780272000  # 2026-06-01 00:00 local (Sparkov stores local clock time as if it were UTC)


def sample(df, n=150, seed=5):
    j = df[df.unix_time >= JUNE]
    r = np.random.default_rng(seed)
    bad = j.loc[j.is_fraud == 1, "card"].unique()
    good = np.setdiff1d(j.card.unique(), bad)
    cards = set(r.choice(bad, min(45, len(bad)), replace=False)) | set(r.choice(good, n - min(45, len(bad)), replace=False))
    return j[j.card.isin(cards)].reset_index(drop=True)


def main():
    df = pd.read_csv(ROOT / "data" / "stream.csv.gz", keep_default_na=False, dtype={"device": str})
    model = json.loads((OUT / "model.json").read_text())
    s = sample(df)
    rows = [[e["id"][:10], e["t"], e["card"], e["amt"], e["category"], e["merchant"], round(e["lat"], 4), round(e["lon"], 4), round(e["mlat"], 4), round(e["mlon"], 4), e["online"], e["device"], int(y)]
            for e, y in zip(events(s), s.is_fraud)]
    m = Monitor(model)
    keys = ["id", "t", "card", "amt", "category", "merchant", "lat", "lon", "mlat", "mlon", "online", "device"]
    res = [m.process(dict(zip(keys, r[:12]))) for r in rows]
    data = {"cols": ["id", "t", "card", "amt", "category", "merchant", "lat", "lon", "mlat", "mlon", "online", "device", "label"], "rows": rows, "model": model}
    (OUT / "app_data.json").write_text(json.dumps(data))
    (OUT / "parity.json").write_text(json.dumps([{"rules": x["rules"], "score": x["score"], "dev_cards": x["dev_cards"], "f": x["f"]} for x in res]))
    html = (ROOT / "app" / "index.html").read_text(encoding="utf-8")
    html = html.replace("/*MONITOR_JS*/", (ROOT / "app" / "monitor.js").read_text(encoding="utf-8")).replace("/*DATA*/null", json.dumps(data))
    (OUT / "fraud_monitor.html").write_text(html, encoding="utf-8")
    print(len(rows), int(s.is_fraud.sum()), s.card.nunique())


if __name__ == "__main__":
    main()
