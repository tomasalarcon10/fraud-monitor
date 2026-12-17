# Real-Time Transaction Fraud Monitor

**Every card payment is checked the moment it arrives.** A one-pass streaming monitor keeps a running state per card and per device and flags four things:
- too many payments in a few minutes;
- two in-person purchases too far apart for the time between them;
- an amount far above the card's normal;
- a device used by several cards.

A logistic score learned from the same streaming features adds a second opinion. A live dashboard replays the stream, lists the alerts and shows how each card links to devices, other cards and merchants.

All numbers come from `outputs/metrics.json`.

![Precision and recall](outputs/charts/precision_recall.png)

## Results

The data is 854,750 payments by 1,995 cardholders between January and June 2026, made with Sparkov, the generator behind Kaggle's "Credit Card Transactions Fraud Detection" dataset. 18,718 payments (2.19%) are fraudulent. The score is trained on January-April and every number below is measured on May-June: 342,512 payments, 5,917 of them fraudulent, over 61 days.

| Check | Fraud flagged (recall) | Alerts that are fraud (precision) | Alerts per day |
|---|---|---|---|
| Unusual amount (more than 4 standard deviations above the card's history and over $300) | 35.7% | 48.9% | 71 |
| Shared device (3+ cards in 24 h) | 2.9% | 100.0% | 3 |
| Impossible travel (> 900 km/h, > 300 km) | 0.5% | 61.7% | 1 |
| Velocity (4+ payments in 10 min or 6+ in 1 h) | 0.3% | 33.3% | 1 |
| Any rule | 37.0% | 49.2% | 73 |
| Learned score | 62.2% | 69.0% | 87 |
| **Rules or score** | **66.9%** | **53.5%** | **121** |

1. **The learned score does most of the work.**
   - It ranks fraud with ROC-AUC 0.94 and PR-AUC 0.68.
   - At the threshold chosen on the training months, it flags 62.2% of fraudulent payments, against 37.0% for all four rules together.
   - Rules and score together flag 66.9%, with 53.5% of the alerts being fraud. That is 121 alerts a day, and 10.2 false alerts per 1,000 legitimate payments.
2. **Cards are caught early.**
   - 617 of 624 compromised cards in the test months are flagged at some point.
   - 326 of them are flagged on their very first fraudulent payment, and the median card has no fraud pass before its first alert.
   - $123,597 of $3,154,945 in fraud (3.9%) goes through before a card's first alert. After that alert, the bank can block the card.
3. **Velocity barely fires, and that is a finding about the data.** Sparkov spreads each fraud burst (about ten payments) over roughly two days, so "many payments in a few minutes" almost never happens. On real data with card-testing attacks, velocity is usually the first rule to fire.
4. **Impossible travel fires once per cloned card, then on the owner's next purchase at home.**
   - After the first purchase in the distant city, the fraudster's later purchases in that city are close to the previous one, so they are not flagged.
   - The owner's next purchase at home is flagged too. It counts as a false alarm here, but it is still a useful signal that the card was cloned.
5. **It runs in real time.** The monitor processes about 70,000 payments a second in pure Python. The median payment takes 9.3 µs and 99% take less than 27.8 µs (Linux, 2 CPUs, Python 3.13).

![Detection delay](outputs/charts/detection_delay.png)

![Score space](outputs/charts/score_space_3d.png)

## Data

- **Generator.** `src/generate.py` runs [Sparkov](https://github.com/namebrandon/Sparkov_Data_Generation) release v0.5 for 2,000 cardholders, January to June 2026.
  - Kaggle's dataset was made with the same generator, for 1,000 cardholders over two years. Generating avoids a 200 MB download and lets the dates match this project.
  - Release v1.0 is avoided on purpose. It assigns legitimate categories by date (all legitimate purchases in a given month fall in a few categories), which would make category a perfect but meaningless fraud signal. I caught this when the first model scored worse than random on the test months.
- **What Sparkov lacks.** Sparkov records card, merchant, category, amount, time and both locations. It has no device, and it places every merchant within about one degree of the cardholder's home, so impossible travel never happens. `src/data.py` adds two seeded, documented things:
  - **Devices.** Each card has a home device (a second one for 20% of cards) for its online purchases. Fraudulent online purchases come from a pool of 60 fraudster devices, one or two per compromised card.
  - **Cloned cards.** For one in three compromised cards, the in-person fraudulent purchases are moved to a US metro more than 800 km from home.

  The shared-device and travel results measure these additions, which is why the shared-device rule reaches 100% precision. They show the rules work; they are not evidence of how often such fraud happens.
- **Time.** Sparkov stores the cardholder's local clock time as if it were UTC, so hours are read directly from the timestamp, without a time-zone shift.
- **Privacy.** Card numbers are replaced by `C0001`-style ids, and names, addresses and SSNs are dropped.

## How it works

- **Monitor (`src/stream.py`).** For every payment it reads only the state built from earlier payments, so it never looks ahead:
  - counts in the last 10 minutes, hour and day;
  - the card's running mean and variance of amounts (Welford's method);
  - distance from home and speed since the last in-person purchase;
  - hour of day, whether the payment is online, a new device for the card, and how many cards used the device in 24 hours;
  - the merchant category.

  It then applies the four rules, computes the score, and only then updates the state.
- **Score.** A logistic regression on those 26 features, standardized and trained on January-April. The alert threshold maximizes F1 on the training months. The coefficients are in `outputs/model.json`; the largest are the amount, a night-time hour and distance from home.
- **Pipeline (`src/server.py`).** It replays May-June in time order at a chosen speed (default: one simulated hour per second) through the monitor, and pushes alerts to every connected dashboard over WebSockets.
- **Dashboard (`outputs/fraud_monitor.html`).** It replays June for 150 cardholders, either in the browser with `app/monitor.js` or live from the Python pipeline. It shows:
  - the alert feed, with the reasons for each alert and its score;
  - a map of recent payments, with impossible-travel jumps drawn as lines;
  - for the selected alert, the card's devices, the other cards that used them and its merchants;
  - the features that pushed the score up the most.

  A "Show labels" switch reveals the ground truth.

## Checks

- **`tests/test_monitor.py` (pytest, 8 tests):**
  - the haversine distance from New York to Los Angeles;
  - velocity fires on the fourth payment in ten minutes;
  - impossible travel needs both distance and speed (a 10-hour gap is a flight);
  - the amount rule uses only the card's past;
  - the shared-device rule counts distinct cards in a 24-hour window;
  - features never use later payments;
  - the WebSocket pipeline pushes alerts to a connected client;
  - the README's numbers match `metrics.json`.
- **`tests/parity_test.js` (Node and Playwright):**
  - `app/monitor.js` reproduces the Python monitor on all 13,491 payments of the dashboard sample: identical rules, scores within 3e-16 and features within 9e-16.
  - The built page in Chromium raises the same 440 alerts as Python, with no page errors.

## Limitations

- **Synthetic data.** Sparkov's fraud is simpler than real fraud, and devices and cloned cards are added. Real systems also see chargebacks weeks later, so their labels arrive late.
- **Simple model.** A gradient-boosted model would likely score higher. Logistic regression was chosen so that the browser can reproduce every score exactly and an analyst can read why each payment scored high.
- **One machine.** The pipeline runs in one process. At bank scale, the same per-card state would live in a stream processor such as Kafka Streams or Flink, partitioned by card.

## Development process and use of AI

I scoped the project and decided which checks matter and how to evaluate them. I built it with Claude (Anthropic) as a coding assistant. It helped write the data preparation, the monitor, the model, the streaming server, the dashboard, the tests and this README. Every number here is produced by the code and checked by the tests.

## Run

```bash
pip install -r requirements.txt Faker==13.12.0
python src/generate.py      # Sparkov v0.5 -> data/sparkov (~260 MB, not committed)
python src/data.py          # data/stream.csv.gz with devices and cloned cards
python src/run.py           # monitor + score, outputs/metrics.json, outputs/model.json
python src/build_app.py     # outputs/fraud_monitor.html
python src/charts.py
pytest -q
python src/server.py        # then open the dashboard and press Connect
```

## Sources

- Sparkov Data Generation, [namebrandon/Sparkov_Data_Generation](https://github.com/namebrandon/Sparkov_Data_Generation), release v0.5.
- Kaggle, [Credit Card Transactions Fraud Detection Dataset](https://www.kaggle.com/datasets/kartik2112/fraud-detection), made with Sparkov.
