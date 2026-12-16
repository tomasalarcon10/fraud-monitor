"""README charts: PNG (kaleido) and interactive HTML."""
import json
from pathlib import Path

import numpy as np
import plotly.graph_objects as go

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "charts"
INK, MUTED, GRID = "#1F2430", "#5B6475", "#E3E7EE"
TEAL, ORANGE, RED, LIGHT = "#00798C", "#D9822B", "#B3412E", "#7FB8C2"
NAMES = {"velocity": "Velocity", "travel": "Impossible travel", "amount": "Unusual amount", "device": "Shared device", "any_rule": "Any rule",
         "score": "Learned score", "rules_or_score": "Rules or score"}


def style(fig, title, subtitle=None, h=520, w=1000):
    t = f"<b>{title}</b>" + (f"<br><span style='font-size:13px;color:{MUTED}'>{subtitle}</span>" if subtitle else "")
    fig.update_layout(title=dict(text=t, x=0.01, xanchor="left", y=0.96), font=dict(family="Calibri, Carlito, Arial", size=14, color=INK),
                      paper_bgcolor="white", plot_bgcolor="white", height=h, width=w, margin=dict(l=70, r=30, t=100, b=60))
    fig.update_xaxes(gridcolor=GRID, zerolinecolor="#9AA3B2", linecolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zerolinecolor="#9AA3B2", linecolor=GRID)
    return fig


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.write_html(OUT / f"{name}.html", include_plotlyjs="cdn")
    fig.write_image(OUT / f"{name}.png", scale=2)


def pr(m, d):
    fig = go.Figure(go.Scatter(x=np.array(d["pr"][0]) * 100, y=np.array(d["pr"][1]) * 100, mode="lines", line=dict(color=TEAL, width=2.6), name=f"Learned score (PR-AUC {m['score']['pr_auc']:.2f})"))
    pts = {k: v for k, v in m["test"].items()}
    cols = {"velocity": MUTED, "travel": MUTED, "amount": ORANGE, "device": MUTED, "any_rule": ORANGE, "score": TEAL, "rules_or_score": RED}
    for k, v in pts.items():
        fig.add_trace(go.Scatter(x=[v["recall"] * 100], y=[v["precision"] * 100], mode="markers+text", marker=dict(size=11, color=cols[k]),
                                 text=[f"{NAMES[k]} ({v['per_day']:.0f}/day)"], textposition={"amount": "bottom center", "any_rule": "top center"}.get(k, "middle right"), showlegend=False))
    fig.update_xaxes(title="Fraudulent payments flagged (recall, %)", range=[-2, 100]); fig.update_yaxes(title="Alerts that are fraud (precision, %)", range=[0, 105])
    fig.update_layout(legend=dict(x=0.6, y=0.98))
    c = m["test"]["rules_or_score"]
    style(fig, f"Rules alone flag {m['test']['any_rule']['recall'] * 100:.0f}% of fraud; adding the score lifts it to {c['recall'] * 100:.0f}%",
          f"May-June 2026 test period ({m['data']['test_tx']:,} payments, {m['data']['test_fraud']:,} fraudulent); score trained on January-April", h=540)
    save(fig, "precision_recall")


def delay(m, d):
    b = np.array(d["before_alert"])
    v, c = np.unique(np.minimum(b, 6), return_counts=True)
    lab = [str(x) if x < 6 else "6+" for x in v]
    fig = go.Figure(go.Bar(x=lab, y=c, marker_color=[TEAL if x == 0 else LIGHT for x in v], text=c, textposition="outside", cliponaxis=False))
    fig.update_xaxes(title="Fraudulent payments that went through before the first alert on the card"); fig.update_yaxes(title="Compromised cards")
    k = m["cards"]
    style(fig, f"{k['caught_on_first']} of {k['compromised']} compromised cards are flagged on their very first fraudulent payment",
          f"{k['caught']} are flagged at some point; ${k['usd_before_alert']:,.0f} of ${k['usd_fraud']:,.0f} in fraud ({k['usd_before_alert'] / k['usd_fraud'] * 100:.1f}%) went through before the first alert", h=460)
    save(fig, "detection_delay")


def cloud(d):
    c = d["cloud"]
    y = np.array(c["y"])
    fig = go.Figure()
    for lab, name, col in ((0, "Legitimate", "#9AA3B2"), (1, "Fraud (label)", RED)):
        i = y == lab
        fig.add_trace(go.Scatter3d(x=np.log10(np.array(c["amt"])[i]), y=np.array(c["z"])[i], z=np.array(c["score"])[i] * 100, mode="markers", name=name,
                                   marker=dict(size=2.6, color=col, opacity=0.55)))
    fig.update_layout(scene=dict(xaxis=dict(title="Amount (USD, log10)", tickvals=[0, 1, 2, 3], ticktext=["1", "10", "100", "1,000"]),
                                 yaxis_title="Amount vs card's history (z)", zaxis_title="Score", camera=dict(eye=dict(x=1.7, y=-1.4, z=0.6))), legend=dict(orientation="h", y=1.02))
    style(fig, "Where fraud sits: large, unusual for the card, and high-scoring", "5,500 test payments (4,000 legitimate, 1,500 fraudulent), sampled", h=700)
    save(fig, "score_space_3d")


def main():
    m = json.loads((ROOT / "outputs" / "metrics.json").read_text())
    d = json.loads((ROOT / "outputs" / "chart_data.json").read_text())
    pr(m, d); delay(m, d); cloud(d)


if __name__ == "__main__":
    main()
