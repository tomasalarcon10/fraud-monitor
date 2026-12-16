"""Stream every transaction through the monitor, train the score on January-April, evaluate on May-June."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stream import FEATURES, RULES, Monitor, events  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SPLIT = 1777608000  # 2026-05-01 00:00 US Eastern (UTC-4) -> train before, test after


def load():
    return pd.read_csv(ROOT / "data" / "stream.csv.gz", keep_default_na=False, dtype={"device": str})


def featurize(df):
    m = Monitor()
    X, R = np.empty((len(df), len(FEATURES))), []
    for i, e in enumerate(events(df)):
        o = m.process(e)
        X[i] = [o["f"][k] for k in FEATURES]
        R.append(o["rules"])
    return X, R


def train(X, y):
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1
    lr = LogisticRegression(C=0.5, max_iter=2000).fit((X - mu) / sd, y)
    return {"features": FEATURES, "coef": lr.coef_[0].tolist(), "intercept": float(lr.intercept_[0]), "mean": mu.tolist(), "sd": sd.tolist()}


def score_np(model, X):
    z = model["intercept"] + ((X - np.array(model["mean"])) / np.array(model["sd"])) @ np.array(model["coef"])
    return 1 / (1 + np.exp(-z))


def pr(flag, y):
    a = int(flag.sum())
    tp = int((flag & (y == 1)).sum())
    return {"alerts": a, "precision": tp / a if a else 0.0, "recall": tp / int(y.sum())}


def main():
    df = load()
    X, R = featurize(df)
    y = df.is_fraud.to_numpy()
    tr, te = df.unix_time.to_numpy() < SPLIT, df.unix_time.to_numpy() >= SPLIT
    model = train(X[tr], y[tr])
    s = score_np(model, X)
    p, r, th = precision_recall_curve(y[tr], s[tr])
    f1 = 2 * p * r / np.maximum(p + r, 1e-12)
    thr = float(th[np.argmax(f1[:-1])])
    model["threshold"] = thr

    # Timed streaming pass with the trained score (what a live system would run).
    mon, lat = Monitor(model), []
    t0 = time.perf_counter()
    for e in events(df):
        a = time.perf_counter_ns()
        mon.process(e)
        lat.append(time.perf_counter_ns() - a)
    secs = time.perf_counter() - t0
    lat = np.array(lat) / 1000

    yt, st = y[te], s[te]
    rule_flags = {k: np.array([k in x for x in R]) for k in RULES}
    any_rule = np.any(np.vstack([v for v in rule_flags.values()]), axis=0)
    days = (df.unix_time[te].max() - df.unix_time[te].min()) / 86400
    res = {k: pr(v[te], yt) for k, v in rule_flags.items()}
    res["any_rule"] = pr(any_rule[te], yt)
    res["score"] = pr(st >= thr, yt)
    combo = any_rule[te] | (st >= thr)
    res["rules_or_score"] = pr(combo, yt)
    for v in res.values():
        v["per_day"] = v["alerts"] / days

    # Per compromised card in the test period: how many fraudulent payments before the first alert?
    dt = df[te].assign(alert=combo, score=st)
    first = []
    for c, g in dt[dt.is_fraud == 1].groupby("card"):
        g = g.sort_values("unix_time")
        hit = np.flatnonzero(g.alert.to_numpy())
        k = int(hit[0]) if hit.size else len(g)
        first.append({"card": c, "fraud_tx": len(g), "before_alert": k, "usd_before": float(g.amt.iloc[:k].sum()), "usd_total": float(g.amt.sum()), "caught": bool(hit.size)})
    fc = pd.DataFrame(first)

    legit_te = int((yt == 0).sum())
    metrics = {
        "data": {"transactions": len(df), "cards": int(df.card.nunique()), "fraud_tx": int(y.sum()), "fraud_share": float(y.mean()),
                 "train_tx": int(tr.sum()), "test_tx": int(te.sum()), "test_fraud": int(yt.sum()), "test_days": float(days),
                 "online_tx": int(df.online.sum()), "devices": int(df.device[df.device != ""].nunique()), "cloned_tx": int(df.cloned.sum())},
        "score": {"roc_auc": float(roc_auc_score(yt, st)), "pr_auc": float(average_precision_score(yt, st)), "threshold": thr},
        "test": res,
        "false_alerts_per_1000_legit": float((combo & (yt == 0)).sum() / legit_te * 1000),
        "cards": {"compromised": len(fc), "caught": int(fc.caught.sum()), "median_fraud_before_alert": float(fc.before_alert.median()),
                  "caught_on_first": int((fc.before_alert == 0).sum()), "usd_before_alert": float(fc.usd_before.sum()), "usd_fraud": float(fc.usd_total.sum())},
        "throughput": {"events_per_sec": len(df) / secs, "p50_us": float(np.percentile(lat, 50)), "p99_us": float(np.percentile(lat, 99))},
        "coef": dict(zip(FEATURES, model["coef"])),
    }
    OUT.mkdir(exist_ok=True)
    (OUT / "model.json").write_text(json.dumps(model))
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2))
    # Chart data
    pp, rr, _ = precision_recall_curve(yt, st)
    idx = np.linspace(0, len(pp) - 1, 400).astype(int)
    rule_hist = {k: [int(v[te & (y == 1)].sum()), int(v[te & (y == 0)].sum())] for k, v in rule_flags.items()}
    rng = np.random.default_rng(0)
    ti = np.flatnonzero(te)
    pick = np.concatenate([rng.choice(ti[yt == 0], 4000, replace=False), rng.choice(ti[yt == 1], 1500, replace=False)])
    cloud = {"amt": df.amt.to_numpy()[pick].round(2).tolist(), "z": X[pick, FEATURES.index("amt_z")].round(3).tolist(),
             "gap": np.expm1(X[pick, FEATURES.index("gap_min")]).round(1).tolist(), "score": s[pick].round(4).tolist(), "y": y[pick].tolist()}
    (OUT / "chart_data.json").write_text(json.dumps({"cloud": cloud, "pr": [rr[idx].tolist(), pp[idx].tolist()], "rule_points": {k: [v["recall"], v["precision"]] for k, v in res.items()},
                                                     "before_alert": fc.before_alert.tolist(), "fraud_tx": fc.fraud_tx.tolist(), "rule_hist": rule_hist,
                                                     "score_legit": np.histogram(st[yt == 0], bins=50, range=(0, 1))[0].tolist(), "score_fraud": np.histogram(st[yt == 1], bins=50, range=(0, 1))[0].tolist()}))
    print(json.dumps({k: metrics[k] for k in ("data", "score", "test", "false_alerts_per_1000_legit", "cards", "throughput")}, indent=1))
    return df, model


if __name__ == "__main__":
    main()
