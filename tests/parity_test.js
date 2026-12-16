// app/monitor.js against src/stream.py on the dashboard's 150-card June sample, then the built page in Chromium.
const fs = require("fs"), path = require("path");
const root = path.resolve(__dirname, "..");
eval(fs.readFileSync(path.join(root, "app/monitor.js"), "utf8"));
const D = JSON.parse(fs.readFileSync(path.join(root, "outputs/app_data.json"), "utf8"));
const P = JSON.parse(fs.readFileSync(path.join(root, "outputs/parity.json"), "utf8"));
const C = D.cols.reduce((o, k, i) => (o[k] = i, o), {});
const m = new FM.Monitor(D.model);
let ruleBad = 0, worst = 0, fworst = 0;
D.rows.forEach((r, k) => {
  const e = { t: r[C.t], card: r[C.card], amt: r[C.amt], category: r[C.category], lat: r[C.lat], lon: r[C.lon], mlat: r[C.mlat], mlon: r[C.mlon], online: r[C.online], device: r[C.device] };
  const o = m.process(e), p = P[k];
  if (JSON.stringify(o.rules) !== JSON.stringify(p.rules) || o.dev_cards !== p.dev_cards) { ruleBad++; if (ruleBad < 4) console.log("rule mismatch", k, o.rules, p.rules); }
  worst = Math.max(worst, Math.abs(o.score - p.score));
  for (const f of FM.FEATURES) fworst = Math.max(fworst, Math.abs(o.f[f] - p.f[f]));
});
console.log(`monitor parity: ${D.rows.length} payments, ${ruleBad} rule mismatches, worst score gap ${worst.toExponential(2)}, worst feature gap ${fworst.toExponential(2)}`);
(async () => {
  const { chromium } = require("playwright");
  const b = await chromium.launch(process.env.BP ? { executablePath: process.env.BP } : {});
  const pg = await b.newPage({ viewport: { width: 1500, height: 950 } });
  const errs = []; pg.on("pageerror", e => errs.push(String(e)));
  if (process.env.PLOTLY_JS) await pg.route(/cdnjs/, r => r.fulfill({ path: process.env.PLOTLY_JS, contentType: "text/javascript" }));
  await pg.goto("file://" + path.join(root, "outputs/fraud_monitor.html"));
  await pg.waitForTimeout(800);
  const r = await pg.evaluate(() => window.__runAll());
  const want = P.filter(p => p.rules.length || p.score >= D.model.threshold).length;
  const ds = await pg.evaluate(() => window.__select(0));
  if (process.env.SHOT) { await pg.check("#evalmode"); await pg.evaluate(() => { const k = alerts.findIndex(a => a.r.rules.includes("device")); return window.__select(k); }); await pg.waitForTimeout(500); await pg.screenshot({ path: process.env.SHOT }); }
  await pg.click("#play"); await pg.waitForTimeout(400); await pg.click("#play"); await pg.waitForTimeout(800);
  await pg.click("#play"); await pg.waitForTimeout(1200); await pg.click("#play");
  await pg.evaluate(() => window.__select(3));
  console.log(`browser: processed ${r.processed}/${D.rows.length}, alerts ${r.alerts} (python ${want}); selected alert score ${ds}; ${errs.length} page errors`);
  await b.close();
  const ok = ruleBad === 0 && worst < 1e-9 && r.processed === D.rows.length && r.alerts === want && errs.length === 0;
  console.log(ok ? "PASS" : "FAIL"); process.exit(ok ? 0 : 1);
})();
