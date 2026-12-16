"""Streaming pipeline: replay payments in time order through the monitor and push alerts to dashboards.

    python src/server.py                 # May-June 2026 at 1 simulated hour per second, ws://localhost:8765

Message to clients, a few times a second: {"t": clock, "processed": n, "alerts": [{"e": payment, "r": result}], "recent": [payments]}
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import pandas as pd
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stream import Monitor, events  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class Pipeline:
    def __init__(self, df, model):
        self.ev, self.mon, self.model = list(events(df)), Monitor(model), model
        self.clients, self.i = set(), 0

    def advance(self, to):
        alerts, recent = [], []
        while self.i < len(self.ev) and self.ev[self.i]["t"] <= to:
            e = self.ev[self.i]
            r = self.mon.process(e)
            self.i += 1
            recent.append(e)
            if r["rules"] or r["score"] >= self.model["threshold"]:
                alerts.append({"e": e, "r": r})
        return {"t": to, "processed": self.i, "alerts": alerts, "recent": recent[-50:]}

    async def run(self, speed, tick=0.25):
        clock = self.ev[0]["t"]
        while self.i < len(self.ev):
            clock += speed * tick
            msg = json.dumps(self.advance(clock))
            websockets.broadcast(self.clients, msg)
            await asyncio.sleep(tick)

    async def serve(self, ws):
        self.clients.add(ws)
        try:
            await ws.wait_closed()
        finally:
            self.clients.discard(ws)


async def main(port, speed):
    df = pd.read_csv(ROOT / "data" / "stream.csv.gz", keep_default_na=False, dtype={"device": str})
    df = df[df.unix_time >= 1777608000]
    model = json.loads((ROOT / "outputs" / "model.json").read_text())
    p = Pipeline(df, model)
    async with websockets.serve(p.serve, "localhost", port):
        print(f"fraud monitor streaming on ws://localhost:{port}")
        await p.run(speed)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--speed", type=float, default=3600, help="simulated seconds per real second")
    args = a.parse_args()
    asyncio.run(main(args.port, args.speed))
