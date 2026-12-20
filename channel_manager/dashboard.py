"""Static analytics dashboard: one self-contained HTML file (no network, no CDN, no tracking)."""

from __future__ import annotations

import json
from typing import Any

# Only data needed by the page is embedded, never credentials or raw API responses.
_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Channel manager dashboard</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--text:#16181d;--muted:#5b6270;--line:#e2e5ea;--accent:#2f5bd8;--good:#177a45;--warn:#a65b00;--bad:#b3261e;--bar:#e6e9f0}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#101216;--card:#181b21;--text:#eceef2;--muted:#a1a8b5;--line:#2a2e37;--accent:#7a9bff;--good:#4ec585;--warn:#f0a94d;--bad:#ff8f87;--bar:#2a2f3a}}
:root[data-theme=dark]{--bg:#101216;--card:#181b21;--text:#eceef2;--muted:#a1a8b5;--line:#2a2e37;--accent:#7a9bff;--good:#4ec585;--warn:#f0a94d;--bad:#ff8f87;--bar:#2a2f3a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:20px 16px 48px}
h1{font-size:1.5rem;margin:0}h2{font-size:1.1rem;margin:0 0 12px}h3{font-size:1rem;margin:16px 0 6px}
.sub{color:var(--muted);margin:2px 0 18px}.demo{background:var(--warn);color:#fff;padding:8px 12px;border-radius:8px;margin-bottom:14px;font-weight:600}
.grid{display:grid;gap:12px}.kpis{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}.two{grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}section{margin-top:18px}
.kpi b{display:block;font-size:1.55rem;line-height:1.2}.kpi span{color:var(--muted);font-size:.85rem}
.up{color:var(--good)}.down{color:var(--bad)}.muted{color:var(--muted)}small{color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:.9rem}th,td{text-align:left;padding:7px 6px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-weight:600;cursor:pointer;white-space:nowrap}td.n,th.n{text-align:right}
.wrap{overflow-x:auto}a{color:var(--accent)}
.progress{margin:10px 0}.progress .row{display:flex;justify-content:space-between;gap:8px;font-size:.88rem}.track{height:10px;background:var(--bar);border-radius:99px;overflow:hidden;margin-top:4px}.fill{height:100%;background:var(--accent)}.fill.met{background:var(--good)}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:.75rem;font-weight:600;border:1px solid var(--line)}.pill.high{color:var(--bad)}.pill.medium{color:var(--warn)}.pill.low{color:var(--muted)}
svg{width:100%;height:auto;display:block}.axis{stroke:var(--line)}.lbl{fill:var(--muted);font-size:11px}.line{fill:none;stroke:var(--accent);stroke-width:2}.line2{fill:none;stroke:var(--good);stroke-width:2}
details{margin:6px 0}summary{cursor:pointer}pre{white-space:pre-wrap;background:var(--bg);padding:10px;border-radius:8px;border:1px solid var(--line);font-size:.85rem}
footer{margin-top:28px;color:var(--muted);font-size:.85rem}
</style>
</head>
<body>
<main>
<h1 id="title"></h1>
<p class="sub" id="meta"></p>
<div id="demo"></div>
<div class="grid kpis" id="kpis"></div>

<section class="grid two">
  <div class="card"><h2>Subscribers (estimated daily total)</h2><div id="chart-subs"></div></div>
  <div class="card"><h2>Daily views</h2><div id="chart-views"></div></div>
</section>

<section class="card"><h2>Weekly and monthly growth</h2><div class="wrap" id="growth"></div></section>

<section class="card"><h2>Monetization eligibility progress</h2><p class="muted" id="ypp-note"></p><div class="grid two" id="ypp"></div><div id="ypp-extra"></div></section>

<section class="card"><h2>Best performing videos</h2><div class="wrap"><table id="best"></table></div></section>
<section class="card"><h2>Shorts performance and SEO score</h2><p class="muted">Click a column header to sort. Lowest SEO scores first by default.</p><div class="wrap"><table id="shorts"></table></div></section>
<section class="card"><h2>SEO opportunities</h2><div id="seo"></div></section>
<section class="grid two">
  <div class="card"><h2>Trending in your niche</h2><div id="trends"></div></div>
  <div class="card"><h2>Tracked search keywords</h2><div id="keywords"></div></div>
</section>
<section class="card"><h2>Optimization record</h2><div id="tasks"></div></section>
<footer id="foot"></footer>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
"use strict";
const D = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const n = v => (v === null || v === undefined) ? "n/a" : Math.round(v).toLocaleString();
const pct = v => v === null || v === undefined ? "n/a" : (v > 0 ? "+" : "") + v.toFixed(0) + "%";
const cls = v => v === null || v === undefined ? "" : v >= 0 ? "up" : "down";

$("title").textContent = D.channel.title + " - channel dashboard";
$("meta").textContent = "Updated " + D.today + " · read-only analytics from the YouTube Data and Analytics APIs";
if (D.demo) $("demo").innerHTML = '<div class="demo">DEMO DATA: synthetic numbers for previewing the layout, not your channel.</div>';

const w = D.growth.week, m = D.growth.month;
const kpi = (v, l, sub) => `<div class="card kpi"><b>${v}</b><span>${l}</span>${sub ? `<br><small class="${sub[1]}">${sub[0]}</small>` : ""}</div>`;
$("kpis").innerHTML = [
  kpi(n(D.channel.subscribers), "Subscribers", [(D.channel_change ? (D.channel_change.subscribers >= 0 ? "+" : "") + D.channel_change.subscribers + " since last run" : "baseline"), D.channel_change && D.channel_change.subscribers < 0 ? "down" : "up"]),
  kpi(n(m.current.views), "Views, 30 days", [pct(m.change_pct.views) + " vs previous 30", cls(m.change_pct.views)]),
  kpi(n(m.current.watch_hours), "Watch hours, 30 days", [pct(m.change_pct.watch_hours) + " vs previous 30", cls(m.change_pct.watch_hours)]),
  kpi(n(D.content_types["90d"].SHORTS ? D.content_types["90d"].SHORTS.views : 0), "Shorts views, 90 days"),
  kpi(D.seo.average_score === null ? "n/a" : D.seo.average_score, "Average Shorts SEO score"),
  kpi(D.tasks.open.length, "Open optimization tasks"),
].join("");

function lineChart(el, rows, key, css) {
  const W = 520, H = 190, P = {l: 46, r: 10, t: 10, b: 24};
  if (!rows.length) { $(el).innerHTML = '<p class="muted">No data yet.</p>'; return; }
  const vals = rows.map(r => r[key]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (lo === hi) { lo -= 1; hi += 1; }
  const x = i => P.l + (W - P.l - P.r) * (rows.length === 1 ? .5 : i / (rows.length - 1));
  const y = v => P.t + (H - P.t - P.b) * (1 - (v - lo) / (hi - lo));
  const pts = rows.map((r, i) => x(i).toFixed(1) + "," + y(r[key]).toFixed(1)).join(" ");
  const ticks = [lo, (lo + hi) / 2, hi].map(v => `<line class="axis" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text class="lbl" x="${P.l - 6}" y="${y(v) + 4}" text-anchor="end">${n(v)}</text>`).join("");
  $(el).innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(key)} over time">${ticks}<polyline class="${css}" points="${pts}"/><text class="lbl" x="${P.l}" y="${H - 6}">${esc(rows[0].date)}</text><text class="lbl" x="${W - P.r}" y="${H - 6}" text-anchor="end">${esc(rows[rows.length - 1].date)}</text></svg>`;
}
lineChart("chart-subs", D.growth.subscriber_series.slice(-90), "subscribers", "line");
lineChart("chart-views", D.growth.daily.slice(-90), "views", "line2");

$("growth").innerHTML = `<table><tr><th>Period</th><th class="n">Views</th><th class="n">Watch hours</th><th class="n">Net subscribers</th></tr>` +
 [["Last 7 days", w, 1], ["Previous 7 days", w, 0], ["Last 30 days", m, 1], ["Previous 30 days", m, 0]].map(([l, p, cur]) => {
   const s = cur ? p.current : p.previous, c = p.change_pct;
   return `<tr><td>${l}</td><td class="n">${n(s.views)} ${cur ? `<small class="${cls(c.views)}">${pct(c.views)}</small>` : ""}</td><td class="n">${s.watch_hours.toFixed(1)} ${cur ? `<small class="${cls(c.watch_hours)}">${pct(c.watch_hours)}</small>` : ""}</td><td class="n">${s.subs_net > 0 ? "+" : ""}${n(s.subs_net)}</td></tr>`;
 }).join("") + "</table>";

const Y = D.monetization;
$("ypp-note").textContent = Y.disclaimer + " Thresholds verified " + Y.thresholds_verified_on + ".";
const tierNames = {early: "Earlier-access tier (fan funding, Shopping)", full: "Full tier (ad revenue sharing)"};
$("ypp").innerHTML = ["early", "full"].map(t => {
  const reqs = Y.tiers[t].requirements;
  return `<div><h3>${tierNames[t]}</h3>` + ["subscribers", "public_uploads", "watch_hours", "shorts_views"].filter(k => reqs[k].target > 0).map(k => {
    const r = reqs[k];
    return `<div class="progress"><div class="row"><span>${esc(r.label)}</span><span>${n(r.value)} / ${n(r.target)}${r.met ? " ✓" : ""}</span></div><div class="track" role="progressbar" aria-valuenow="${r.pct.toFixed(0)}" aria-valuemin="0" aria-valuemax="100"><div class="fill ${r.met ? "met" : ""}" style="width:${r.pct}%"></div></div></div>`;
  }).join("") + `<small>Needs either the watch-hours path or the Shorts-views path.</small></div>`;
}).join("");
$("ypp-extra").innerHTML = `<h3>Recommendations</h3><ul>${D.monetization_notes.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` +
  `<h3>Check yourself in YouTube Studio &gt; Earn</h3><ul>${Y.manual_checks.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` +
  (D.policy.filter(p => p.severity !== "info").length ? `<h3>Policy and availability checks</h3><ul>${D.policy.filter(p => p.severity !== "info").map(p => `<li><span class="pill ${esc(p.severity)}">${esc(p.severity)}</span> ${esc(p.title)}: ${esc(p.message)}</li>`).join("")}</ul>` : "");

const link = v => `<a href="https://youtu.be/${esc(v.id)}" rel="noopener noreferrer" target="_blank">${esc(v.title)}</a>`;
$("best").innerHTML = `<tr><th>Video</th><th class="n">Views (28d)</th><th class="n">Lifetime views</th><th class="n">Retention</th><th class="n">Subs gained</th></tr>` +
 D.growth.best.by_views_28d.map(v => `<tr><td>${link(v)}</td><td class="n">${n(v.views_28d)}</td><td class="n">${n(v.views)}</td><td class="n">${v.retention_pct == null ? "n/a" : v.retention_pct.toFixed(0) + "%"}</td><td class="n">${n(v.subs_gained)}</td></tr>`).join("");

const rows = D.seo.videos.map(r => ({id: r.video_id, title: r.title, score: r.score, views: r.performance.views, status: r.performance.status, ratio: r.performance.vs_median, issues: r.issues.length}));
let sortKey = "score", sortDir = 1;
function drawShorts() {
  const data = [...rows].sort((a, b) => ((a[sortKey] ?? -1) > (b[sortKey] ?? -1) ? 1 : -1) * sortDir);
  const th = (k, l, c) => `<th class="${c || ""}" data-k="${k}" tabindex="0">${l}</th>`;
  $("shorts").innerHTML = `<tr>${th("title", "Short")}${th("score", "SEO score", "n")}${th("views", "Views", "n")}${th("ratio", "vs median", "n")}${th("status", "Status")}${th("issues", "Issues", "n")}</tr>` +
   data.map(r => `<tr><td>${link(r)}</td><td class="n">${r.score}</td><td class="n">${n(r.views)}</td><td class="n">${r.ratio == null ? "n/a" : r.ratio.toFixed(2) + "x"}</td><td>${esc(r.status.replace("_", " "))}</td><td class="n">${r.issues}</td></tr>`).join("");
  document.querySelectorAll("#shorts th").forEach(h => { const go = () => { const k = h.dataset.k; sortDir = k === sortKey ? -sortDir : 1; sortKey = k; drawShorts(); }; h.onclick = go; h.onkeydown = e => { if (e.key === "Enter") go(); }; });
}
drawShorts();

const withIssues = D.seo.videos.filter(r => r.issues.length).slice(0, 8);
$("seo").innerHTML = withIssues.length ? withIssues.map(r => `<details><summary><b>${esc(r.title)}</b> <small>score ${r.score}</small></summary><ul>${r.issues.map(i => `<li><span class="pill ${esc(i.severity)}">${esc(i.severity)}</span> ${esc(i.message)} <small>${esc(i.fix)}</small></li>`).join("")}</ul>` +
  (r.suggestions ? `<h3>Draft title ideas</h3><ul>${r.suggestions.titles.map(t => `<li>${esc(t)}</li>`).join("")}</ul><h3>Description draft</h3><pre>${esc(r.suggestions.description)}</pre><p><small>Hashtags: ${esc(r.suggestions.hashtags.join(" "))}<br>Tags: ${esc(r.suggestions.tags.join(", "))}</small></p><p><small>${esc(r.suggestions.note)}</small></p>` : "") + `</details>`).join("") : '<p class="muted">No significant SEO issues found.</p>';

const T = D.trends;
$("trends").innerHTML = T.topics.length ? `<ul>${T.topics.slice(0, 8).map(t => `<li><b>${esc(t.phrase)}</b> <small>${t.videos} recent popular Shorts · ${t.covered_by_you ? "already covered" : "not covered yet"}</small></li>`).join("")}</ul><small>${esc(T.note)}</small>` : `<p class="muted">${esc(T.error || "No recurring topics found this week.")}</p>`;
$("keywords").innerHTML = D.tracked_keywords.length ? `<table><tr><th>Search term</th><th class="n">Views (28d)</th><th class="n">Δ ~7d</th></tr>${D.tracked_keywords.slice(0, 10).map(k => `<tr><td>${esc(k.term)}</td><td class="n">${n(k.views_28d)}</td><td class="n">${k.delta == null ? "n/a" : (k.delta > 0 ? "+" : "") + k.delta}</td></tr>`).join("")}</table>` : '<p class="muted">No search-term data yet.</p>';

const openTasks = D.tasks.open, done = D.tasks.completed_recent.slice(0, 10);
$("tasks").innerHTML = `<p>Open: <b>${openTasks.length}</b>. Apply a change in YouTube Studio, then run <code>python -m channel_manager tasks done &lt;id&gt;</code>.</p>` +
 (openTasks.length ? `<table><tr><th>ID</th><th>Priority</th><th>Video</th><th>Problem</th></tr>${openTasks.slice(0, 15).map(t => `<tr><td><code>${esc(t.id)}</code></td><td><span class="pill ${esc(t.severity)}">${esc(t.severity)}</span></td><td>${esc(t.video_title)}</td><td>${esc(t.problem)}</td></tr>`).join("")}</table>` : "") +
 (done.length ? `<h3>Recently closed</h3><ul>${done.map(t => `<li>${esc(t.closed)} <code>${esc(t.id)}</code> ${esc(t.status)} (${esc(t.closed_by)}): ${esc(t.video_title)}</li>`).join("")}</ul>` : "");

$("foot").textContent = "Recommendations are drafts. This tool reads your channel data and changes nothing on YouTube. Monetization figures are estimates; approval is decided by YouTube and is never guaranteed.";
</script>
</body>
</html>
"""


def render_dashboard(analysis: dict[str, Any]) -> str:
    payload = {
        key: analysis[key]
        for key in (
            "today", "demo", "channel", "channel_change", "seo", "tasks", "monetization",
            "monetization_notes", "policy", "growth", "content_types", "trends", "tracked_keywords",
        )
    }
    data = json.dumps(payload, ensure_ascii=False, default=str)
    # Prevent the JSON from ending the <script> block or being parsed as markup.
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return _TEMPLATE.replace("__DATA__", data)
