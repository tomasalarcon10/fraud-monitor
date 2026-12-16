"""Generate the raw transactions with Sparkov (release v0.5), the generator behind Kaggle's "Credit Card
Transactions Fraud Detection" dataset, at a smaller size: 2,000 cardholders over the first half of 2026.

    python src/generate.py      # needs git and Faker==13.12.0; writes data/sparkov/*.csv (~260 MB, not committed)

Release v0.5 is used on purpose: v1.0 assigns legitimate categories by date (every legitimate purchase in one
month falls in the same few categories), which makes category a perfect but meaningless fraud signal.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/namebrandon/Sparkov_Data_Generation"


def main():
    src, out = ROOT / "data" / "sparkov_src", ROOT / "data" / "sparkov"
    if not src.exists():
        subprocess.run(["git", "clone", "--depth", "1", "-b", "release/v0.5", REPO, str(src)], check=True)
    out.mkdir(parents=True, exist_ok=True)
    cust = out / "customers.csv"
    with open(cust, "w") as f:
        subprocess.run([sys.executable, "datagen_customer.py", "2000", "4444", "profiles/main_config.json"], cwd=src, stdout=f, check=True)
    procs = []
    for p in sorted((src / "profiles").glob("*.json")):
        if p.stem in ("main_config", "template") or p.stem.startswith("fraud_"):
            continue
        f = open(out / f"{p.stem}.csv", "w")
        procs.append((subprocess.Popen([sys.executable, "datagen_transaction.py", str(cust), str(p), "1-1-2026", "6-30-2026"], cwd=src, stdout=f), f))
    for pr, f in procs:
        pr.wait()
        f.close()
    for f in out.glob("*.csv"):
        if f.stat().st_size == 0:
            f.unlink()


if __name__ == "__main__":
    main()
