// Shared helpers for all pages: data loading, volleyball probability math, formatting, layout.
const VB = (() => {
  const cache = {};
  async function load(name) {
    if (!cache[name]) cache[name] = fetch(`data/${name}.json`).then((r) => {
      if (!r.ok) throw new Error(`failed to load ${name}.json`);
      return r.json();
    });
    return cache[name];
  }

  // ---- probability math (mirrors vbrank/model.py) ----
  const sigmoid = (x) => 1 / (1 + Math.exp(-x));
  const pm100 = (logitDiff) => 100 * (2 * sigmoid(logitDiff) - 1);

  function setWin(p, target) {
    const q = 1 - p;
    const reach = Array.from({ length: target + 1 }, () => new Float64Array(target + 1));
    reach[0][0] = 1;
    let win = 0;
    for (let a = 0; a < target; a++) {
      for (let b = 0; b < target; b++) {
        const r = reach[a][b];
        if (!r) continue;
        if (a === target - 1 && b === target - 1) { win += (r * p * p) / (p * p + q * q); continue; }
        if (a + 1 === target) win += r * p; else reach[a + 1][b] += r * p;
        if (b + 1 < target) reach[a][b + 1] += r * q;
      }
    }
    return win;
  }

  function outcomes(p) {
    const s = setWin(p, 25), s5 = setWin(p, 15), t = 1 - s, tt = 6 * s * s * t * t;
    return {
      "3-0": s ** 3, "3-1": 3 * s ** 3 * t, "3-2": tt * s5,
      "2-3": tt * (1 - s5), "1-3": 3 * t ** 3 * s, "0-3": t ** 3,
    };
  }

  // Predict a match from the ratings file. venue: "home" (a hosts), "away" (b hosts), "neutral"
  function predict(meta, a, b, venue) {
    const h = venue === "home" ? meta.hca_logit : venue === "away" ? -meta.hca_logit : 0;
    const p = sigmoid(a.r - b.r + h);
    const o = outcomes(p);
    const win = o["3-0"] + o["3-1"] + o["3-2"];
    return { p, win, outcomes: o, sets: setWin(p, 25), margin: pm100(a.r - b.r + h) };
  }

  function likely(o, aWins) {
    const keys = aWins ? ["3-0", "3-1", "3-2"] : ["2-3", "1-3", "0-3"];
    return keys.reduce((best, k) => (o[k] > o[best] ? k : best), keys[0]);
  }

  // ---- formatting ----
  const f1 = (x) => (x == null ? "—" : (x > 0 ? "+" : "") + x.toFixed(1));
  const f2 = (x) => (x == null ? "—" : (x > 0 ? "+" : "") + x.toFixed(2));
  const hit = (x) => (x == null ? "—" : (x < 0 ? "-" : "") + Math.abs(x).toFixed(3).replace(/^0/, ""));
  const pct = (x, d = 0) => (x == null ? "—" : (100 * x).toFixed(d) + "%");
  const luck = (x) => (x == null ? "—" : (x > 0 ? "+" : x < 0 ? "-" : "") + Math.abs(x).toFixed(3).replace(/^0/, ""));
  const rk = (n) => (n == null ? "" : `<span class="rk">${n}</span>`);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const teamLink = (t) => `<a href="team.html?t=${encodeURIComponent(t.slug)}">${esc(t.team)}</a>`;
  const confLink = (c) => `<a href="conf.html?c=${encodeURIComponent(c)}">${esc(c)}</a>`;
  const fmtDate = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const fmtDateLong = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
  const cls = (x) => (x > 0 ? "pos" : x < 0 ? "neg" : "");

  // ---- layout ----
  async function chrome(active) {
    const { meta } = await load("ratings");
    const links = [["index.html", "Ratings"], ["games.html", "Matches"], ["matchup.html", "Compare"], ["conf.html", "Conferences"], ["about.html", "Methodology"]];
    const nav = links.map(([h, l]) => `<a href="${h}" class="${h === active ? "active" : ""}">${l}</a>`).join("");
    const header = document.createElement("header");
    header.className = "site";
    header.innerHTML = `<div class="inner"><a class="brand" href="index.html">Dig<span>Metrics</span></a>
      <nav>${nav}</nav><div class="asof">Data through ${fmtDateLong(meta.as_of)}</div></div>`;
    document.body.prepend(header);
    if (meta.sample) {
      const b = document.createElement("div");
      b.className = "banner";
      b.textContent = `Demo mode: ${meta.sample_note || "synthetic data"}`;
      header.after(b);
    }
    const foot = document.createElement("footer");
    foot.innerHTML = `${meta.teams} teams · ${meta.matches_played} matches rated · ratings generated ${esc(meta.generated)}`
      + (meta.source ? `<br>${esc(meta.source)}` : "");
    document.body.append(foot);
    return meta;
  }

  // Generic sortable table. cols: [{key, label, cls, get(row)->sortValue, html(row)->cell, desc, title, sep}]
  function sortableTable(el, cols, rows, initial, opts = {}) {
    let sortKey = initial.key, asc = !!initial.asc;
    const groupRow = opts.groups
      ? `<tr class="group">${opts.groups.map((g) => `<th colspan="${g.span}" class="${g.sep ? "sep" : ""}">${g.label}</th>`).join("")}</tr>`
      : "";
    function render() {
      const col = cols.find((c) => c.key === sortKey);
      const sorted = rows.slice().sort((a, b) => {
        const va = col.get(a), vb = col.get(b);
        if (va == null) return 1;
        if (vb == null) return -1;
        const d = typeof va === "string" ? va.localeCompare(vb) : va - vb;
        return asc ? d : -d;
      });
      const head = cols.map((c) =>
        `<th class="${c.cls || ""} ${c.sep ? "sep" : ""} ${c.get ? "sortable" : ""} ${c.key === sortKey ? "sorted" + (asc ? " asc" : "") : ""}"
             data-k="${c.key}" title="${c.title || ""}">${c.label}</th>`).join("");
      const body = sorted.map((r, i) => `<tr class="${opts.rowClass ? opts.rowClass(r) : ""}">${cols.map((c) =>
        `<td class="${c.cls || ""} ${c.sep ? "sep" : ""}">${c.html(r, i)}</td>`).join("")}</tr>`).join("");
      el.innerHTML = `<table class="data"><thead>${groupRow}<tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
      el.querySelectorAll("th.sortable").forEach((th) => th.addEventListener("click", () => {
        const c = cols.find((x) => x.key === th.dataset.k);
        if (sortKey === c.key) asc = !asc; else { sortKey = c.key; asc = !(c.desc ?? true); }
        render();
      }));
    }
    render();
    return { setRows(r) { rows = r; render(); } };
  }

  function distHTML(o) {
    const keys = ["3-0", "3-1", "3-2", "2-3", "1-3", "0-3"];
    const max = Math.max(...keys.map((k) => o[k]));
    return `<div class="dist">${keys.map((k, i) =>
      `<div class="${i > 2 ? "lose" : ""}" style="height:${(100 * o[k]) / max}%" title="${k}: ${pct(o[k], 1)}"></div>`).join("")}</div>
      <div class="distlab">${keys.map((k) => `<span>${k}<br>${pct(o[k])}</span>`).join("")}</div>`;
  }

  const param = (k) => new URLSearchParams(location.search).get(k);

  // ---- excitement ----
  // Pre-match excitement, 0-100: how good both teams are (weighted toward the weaker one,
  // since a mismatch with one great team isn't must-watch) times how competitive it should be.
  function excitement(a, b, pHome, outcomes, nTeams) {
    const pct = (t) => 1 - (t.rk.adjpm - 1) / (nTeams - 1);
    const pa = pct(a), pb = pct(b);
    const quality = 0.6 * Math.min(pa, pb) + 0.4 * (pa + pb) / 2;
    const close = 1 - Math.abs(2 * pHome - 1);
    const five = (outcomes["3-2"] + outcomes["2-3"]) / 0.375; // 0.375 = most likely a 5-setter can be
    const comp = 0.6 * close + 0.4 * Math.min(1, five);
    const score = Math.round(100 * quality ** 1.5 * (0.35 + 0.65 * comp));
    return { score, quality, close, five: outcomes["3-2"] + outcomes["2-3"] };
  }
  const exciteLabel = (s) => (s >= 75 ? "Must watch" : s >= 55 ? "Worth watching" : s >= 35 ? "Decent" : "");

  // Post-match: was it a thriller? The fifth set went the distance (decided by two),
  // or at least two sets went past their target score. Tags about one match in nine.
  function thriller(g) {
    if (!g.played) return false;
    const extra = g.sets.filter(([h, a], i) => Math.max(h, a) > (i === 4 ? 15 : 25)).length;
    const last = g.sets[g.sets.length - 1];
    return (g.sets.length === 5 && Math.abs(last[0] - last[1]) <= 2) || extra >= 2;
  }

  // ---- per-team box-score aggregates (with ranks across all teams) ----
  const STAT_SPEC = {
    // key: [label, higher is better, formatter]
    hit: ["Hitting %", true, (x) => hit(x)],
    opp_hit: ["Opp. hitting %", false, (x) => hit(x)],
    kps: ["Kills / set", true, (x) => x.toFixed(2)],
    aps: ["Aces / set", true, (x) => x.toFixed(2)],
    seps: ["Serve errors / set", false, (x) => x.toFixed(2)],
    bps: ["Blocks / set", true, (x) => x.toFixed(2)],
    dps: ["Digs / set", true, (x) => x.toFixed(2)],
    ptw: ["Points won", true, (x) => pct(x, 1)],
    setw: ["Sets won", true, (x) => pct(x, 1)],
  };
  let statCache = null;
  function teamStats(games) {
    if (statCache) return statCache;
    const acc = {};
    const get = (t) => (acc[t] ??= { sets: 0, boxSets: 0, sw: 0, pf: 0, pa: 0, k: 0, e: 0, ta: 0, ok: 0, oe: 0, ota: 0, ace: 0, se: 0, blk: 0, dig: 0 });
    for (const g of games) {
      if (!g.played) continue;
      for (const [me, side, other] of [[g.home, "home", "away"], [g.away, "away", "home"]]) {
        const a = get(me), n = g.sets.length;
        a.sets += n;
        a.sw += side === "home" ? g.hs : g.as;
        a.pf += side === "home" ? g.hp : g.ap;
        a.pa += side === "home" ? g.ap : g.hp;
        if (g.box) {
          const b = g.box[side], o = g.box[other];
          a.boxSets += n;
          a.k += b.k; a.e += b.e; a.ta += b.ta; a.ace += b.ace; a.se += b.se; a.blk += b.blk; a.dig += b.dig;
          a.ok += o.k; a.oe += o.e; a.ota += o.ta;
        }
      }
    }
    const out = {};
    for (const [t, a] of Object.entries(acc)) {
      const bs = Math.max(1, a.boxSets);
      out[t] = {
        hit: a.ta ? (a.k - a.e) / a.ta : null, opp_hit: a.ota ? (a.ok - a.oe) / a.ota : null,
        kps: a.k / bs, aps: a.ace / bs, seps: a.se / bs, bps: a.blk / bs, dps: a.dig / bs,
        ptw: a.pf / Math.max(1, a.pf + a.pa), setw: a.sw / Math.max(1, a.sets), rk: {},
      };
    }
    for (const [k, [, desc]] of Object.entries(STAT_SPEC)) {
      Object.entries(out).filter(([, s]) => s[k] != null)
        .sort((x, y) => (desc ? y[1][k] - x[1][k] : x[1][k] - y[1][k]))
        .forEach(([t], i) => (out[t].rk[k] = i + 1));
    }
    return (statCache = out);
  }

  // Link to a played match's recap (by ncaa.com id when there is one).
  const recapHref = (g, away, home) => g.id ? `recap.html?id=${encodeURIComponent(g.id)}`
    : `recap.html?d=${g.date}&home=${encodeURIComponent(home.slug)}&away=${encodeURIComponent(away.slug)}`;

  // Link to the matchup page. away/home are team objects; neutral flag; optional date picks a specific match.
  const matchupHref = (away, home, neutral, date) =>
    `matchup.html?away=${encodeURIComponent(away.slug)}&home=${encodeURIComponent(home.slug)}` +
    (neutral ? "&n=1" : "") + (date ? `&d=${date}` : "");

  return { load, sigmoid, pm100, setWin, outcomes, predict, likely, f1, f2, hit, pct, luck, rk, esc,
           teamLink, confLink, fmtDate, fmtDateLong, cls, chrome, sortableTable, distHTML, param,
           excitement, exciteLabel, thriller, teamStats, STAT_SPEC, matchupHref, recapHref };
})();
