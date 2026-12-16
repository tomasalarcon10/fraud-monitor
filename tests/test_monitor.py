import asyncio
import json
import sys
from pathlib import Path

import pandas as pd
import websockets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from server import Pipeline  # noqa: E402
from stream import FEATURES, Monitor, km  # noqa: E402

BASE = {"card": "C1", "category": "grocery_pos", "merchant": "M", "lat": 40.0, "lon": -75.0, "mlat": 40.1, "mlon": -75.1, "online": 0, "device": ""}


def ev(t, **k):
    return {**BASE, "t": t, "amt": 50.0, **k}


def test_haversine_new_york_to_los_angeles():
    assert abs(km(40.71, -74.01, 34.05, -118.24) - 3936) < 15


def test_velocity_fires_on_the_fourth_payment_in_ten_minutes():
    m = Monitor()
    out = [m.process(ev(1000 + 60 * i)) for i in range(4)]
    assert [("velocity" in o["rules"]) for o in out] == [False, False, False, True]


def test_impossible_travel_needs_distance_and_speed():
    m = Monitor()
    m.process(ev(0))
    assert "travel" in m.process(ev(3600, mlat=34.05, mlon=-118.24))["rules"]
    m2 = Monitor()
    m2.process(ev(0))
    assert "travel" not in m2.process(ev(10 * 3600, mlat=34.05, mlon=-118.24))["rules"]  # 3,900 km in 10 h is a flight


def test_amount_rule_uses_only_past_history_of_the_card():
    m = Monitor()
    for i in range(10):
        m.process(ev(i * 86400, amt=40.0 + i))
    o = m.process(ev(11 * 86400, amt=900.0))
    assert "amount" in o["rules"] and o["f"]["amt_z"] > 4
    assert "amount" not in Monitor().process(ev(0, amt=900.0))["rules"]


def test_shared_device_counts_distinct_cards_in_24_hours():
    m = Monitor()
    r = [m.process(ev(i * 600, card=f"C{i}", online=1, device="X1", category="shopping_net")) for i in range(3)]
    assert [x["dev_cards"] for x in r] == [1, 2, 3] and "device" in r[2]["rules"]
    assert m.process(ev(200000, card="C9", online=1, device="X1", category="shopping_net"))["dev_cards"] == 1


def test_scoring_does_not_look_ahead():
    m1, m2 = Monitor(), Monitor()
    seq = [ev(i * 300, amt=20.0 + 5 * i) for i in range(8)]
    a = [m1.process(e)["f"] for e in seq]
    b = [m2.process(e)["f"] for e in seq[:5]]
    assert a[:5] == b and len(FEATURES) == 26


def test_server_pushes_alerts_to_clients():
    model = {"coef": [0.0] * len(FEATURES), "intercept": -10.0, "mean": [0.0] * len(FEATURES), "sd": [1.0] * len(FEATURES), "threshold": 0.5}
    df = pd.DataFrame([{"trans_num": f"t{i}", "unix_time": 1000 + 60 * i, "card": "C1", "amt": 50.0, "category": "grocery_pos", "merchant": "M",
                        "lat": 40.0, "long": -75.0, "merch_lat": 40.1, "merch_long": -75.1, "online": 0, "device": ""} for i in range(5)])

    async def go():
        p = Pipeline(df, model)
        async with websockets.serve(p.serve, "localhost", 0) as srv:
            port = srv.sockets[0].getsockname()[1]
            async with websockets.connect(f"ws://localhost:{port}") as c:
                await asyncio.sleep(0.05)
                task = asyncio.create_task(p.run(speed=600, tick=0.01))
                got = []
                while p.i < 5 or not got or got[-1]["processed"] < 5:
                    got.append(json.loads(await c.recv()))
                await task
        return got

    got = asyncio.run(go())
    alerts = [a for m in got for a in m["alerts"]]
    assert got[-1]["processed"] == 5 and len(alerts) == 2 and all("velocity" in a["r"]["rules"] for a in alerts)


def test_readme_numbers_match_metrics():
    m = json.loads((ROOT / "outputs" / "metrics.json").read_text())
    readme = (ROOT / "README.md").read_text()
    t = m["test"]
    for s in (f"{m['data']['transactions']:,}", f"{m['score']['pr_auc']:.2f}", f"{t['rules_or_score']['recall'] * 100:.1f}%",
              f"{t['rules_or_score']['precision'] * 100:.1f}%", f"{m['cards']['caught']} of {m['cards']['compromised']}"):
        assert s in readme, s
