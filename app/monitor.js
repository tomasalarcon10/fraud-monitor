// Mirrors src/stream.py: one-pass fraud monitor with per-card and per-device state.
(function (g) {
  const CATS = ["entertainment", "food_dining", "gas_transport", "grocery_net", "grocery_pos", "health_fitness", "home", "kids_pets", "misc_net", "misc_pos", "personal_care", "shopping_net", "shopping_pos", "travel"];
  const NUM = ["log_amt", "amt_z", "n10m", "n1h", "n24h", "dist_home", "speed", "night", "online", "new_device", "dev_cards", "gap_min"];
  const FEATURES = NUM.concat(CATS.map(c => "cat_" + c));
  function km(lat1, lon1, lat2, lon2) {
    const p = Math.PI / 180;
    const a = Math.sin((lat2 - lat1) * p / 2) ** 2 + Math.cos(lat1 * p) * Math.cos(lat2 * p) * Math.sin((lon2 - lon1) * p / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(Math.min(1.0, a)));
  }
  class Monitor {
    constructor(model) { this.cards = new Map(); this.devices = new Map(); this.model = model || null; }
    process(e) {
      const t = e.t, card = e.card, amt = e.amt;
      let s = this.cards.get(card);
      if (!s) { s = { ts: [], h: 0, n: 0, mean: 0, m2: 0, last_t: null, pos: null, devs: new Set() }; this.cards.set(card, s); }
      while (s.h < s.ts.length && s.ts[s.h] <= t - 86400) s.h++;
      if (s.h > 256) { s.ts = s.ts.slice(s.h); s.h = 0; }
      let n10 = 0, n1h = 0;
      for (let i = s.ts.length - 1; i >= s.h; i--) { const x = s.ts[i]; if (x > t - 600) n10++; if (x > t - 3600) n1h++; else break; }
      const n24 = s.ts.length - s.h;
      const sd = s.n >= 2 ? Math.sqrt(s.m2 / (s.n - 1)) : 0.0;
      const z = s.n >= 5 ? (amt - s.mean) / Math.max(sd, 1.0) : 0.0;
      const distHome = km(e.lat, e.lon, e.mlat, e.mlon);
      let speed = 0.0, distLast = 0.0;
      if (!e.online && s.pos !== null) { distLast = km(s.pos[1], s.pos[2], e.mlat, e.mlon); speed = distLast / (Math.max(t - s.pos[0], 60) / 3600); }
      const dev = e.device; let devCards = 0, newDev = 0;
      if (e.online && dev) {
        newDev = (s.n > 0 && !s.devs.has(dev)) ? 1 : 0;
        let dq = this.devices.get(dev); if (!dq) { dq = []; this.devices.set(dev, dq); }
        while (dq.length && dq[0][0] <= t - 86400) dq.shift();
        dq.push([t, card]);
        devCards = new Set(dq.map(x => x[1])).size;
      }
      const hour = (((Math.floor(t / 3600) - 5) % 24) + 24) % 24;
      const gap = s.last_t !== null ? (t - s.last_t) / 60 : 10080.0;
      const f = { log_amt: Math.log1p(amt), amt_z: Math.max(-5.0, Math.min(20.0, z)), n10m: Math.log1p(n10), n1h: Math.log1p(n1h), n24h: Math.log1p(n24),
        dist_home: Math.log1p(distHome), speed: Math.log1p(Math.min(speed, 5000.0)), night: (hour >= 22 || hour < 4) ? 1 : 0, online: e.online ? 1 : 0,
        new_device: newDev, dev_cards: Math.log1p(Math.max(devCards - 1, 0)), gap_min: Math.log1p(Math.min(gap, 10080.0)) };
      for (const c of CATS) f["cat_" + c] = e.category === c ? 1 : 0;
      const rules = [];
      if (n10 >= 3 || n1h >= 5) rules.push("velocity");
      if (!e.online && distLast > 300 && speed > 900) rules.push("travel");
      if ((s.n >= 5 && z > 4 && amt > 300) || (s.n < 5 && amt > 1500)) rules.push("amount");
      if (e.online && devCards >= 3) rules.push("device");
      const score = this.model ? this.score(f) : null;
      s.ts.push(t); s.n += 1;
      const d1 = amt - s.mean; s.mean += d1 / s.n; s.m2 += d1 * (amt - s.mean);
      s.last_t = t;
      if (!e.online) s.pos = [t, e.mlat, e.mlon];
      if (e.online && dev) s.devs.add(dev);
      return { f, rules, score, dev_cards: devCards, speed };
    }
    score(f) {
      const m = this.model; let z = m.intercept;
      for (let i = 0; i < FEATURES.length; i++) z += m.coef[i] * (f[FEATURES[i]] - m.mean[i]) / m.sd[i];
      return 1.0 / (1.0 + Math.exp(-z));
    }
  }
  g.FM = { Monitor, FEATURES, km };
})(typeof window !== "undefined" ? window : globalThis);
