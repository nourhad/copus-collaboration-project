"""Genere dashboard.html (autonome) a partir de data/output/dashboard_data.json."""
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "output"
OUT_PATH = Path(__file__).resolve().parent.parent / "dashboard.html"

data = json.loads((DATA_DIR / "dashboard_data.json").read_text(encoding="utf-8"))
DATA_JSON = json.dumps(data, ensure_ascii=False)

HTML_TEMPLATE = """<!doctype html>
<title>Tableau de bord des tendances — Recherche</title>
<style>
:root {
  color-scheme: light;
  --surface-1:      #fcfcfb;
  --page-plane:      #f9f9f7;
  --text-primary:   #0b0b0b;
  --text-secondary: #52514e;
  --text-muted:     #898781;
  --gridline:       #e1e0d9;
  --baseline:       #c3c2b7;
  --border:         rgba(11,11,11,0.10);
  --series-1: #2a78d6; --series-2: #eb6834; --series-3: #1baf7a; --series-4: #eda100;
  --series-5: #e87ba4; --series-6: #008300; --series-7: #4a3aa7; --series-8: #e34948;
  --seq-100: #cde2fb; --seq-300: #6da7ec; --seq-500: #256abf; --seq-700: #0d366b;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --surface-1: #1a1a19; --page-plane: #0d0d0d; --text-primary: #ffffff;
    --text-secondary: #c3c2b7; --text-muted: #898781; --gridline: #2c2c2a;
    --baseline: #383835; --border: rgba(255,255,255,0.10);
    --series-1: #3987e5; --series-2: #d95926; --series-3: #199e70; --series-4: #c98500;
    --series-5: #d55181; --series-6: #008300; --series-7: #9085e9; --series-8: #e66767;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --surface-1: #1a1a19; --page-plane: #0d0d0d; --text-primary: #ffffff;
  --text-secondary: #c3c2b7; --text-muted: #898781; --gridline: #2c2c2a;
  --baseline: #383835; --border: rgba(255,255,255,0.10);
  --series-1: #3987e5; --series-2: #d95926; --series-3: #199e70; --series-4: #c98500;
  --series-5: #d55181; --series-6: #008300; --series-7: #9085e9; --series-8: #e66767;
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 24px; background: var(--page-plane); color: var(--text-primary);
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
}
h1 { font-size: 20px; margin: 0 0 4px; }
.subtitle { color: var(--text-secondary); font-size: 13px; margin: 0 0 24px; }
.stat-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin-bottom: 24px; }
.stat-tile {
  background: var(--surface-1); border: 1px solid var(--border); border-radius: 10px;
  padding: 14px 16px;
}
.stat-tile .value { font-size: 26px; font-weight: 600; font-variant-numeric: tabular-nums; }
.stat-tile .label { font-size: 12px; color: var(--text-secondary); margin-top: 2px; }
.panel {
  background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px;
  padding: 18px 20px; margin-bottom: 20px;
}
.panel h2 { font-size: 14px; margin: 0 0 2px; }
.panel .desc { font-size: 12px; color: var(--text-secondary); margin: 0 0 14px; }
.grid-2 { display: grid; grid-template-columns: 1.3fr 1fr; gap: 20px; }
@media (max-width: 900px) { .grid-2 { grid-template-columns: 1fr; } }
svg text { font-family: inherit; }
.axis-label { fill: var(--text-muted); font-size: 10px; }
.grid-line { stroke: var(--gridline); stroke-width: 1; }
.baseline { stroke: var(--baseline); stroke-width: 1; }
.tooltip {
  position: fixed; pointer-events: none; background: var(--text-primary); color: var(--surface-1);
  font-size: 12px; padding: 6px 9px; border-radius: 6px; opacity: 0; transition: opacity 0.1s;
  z-index: 10; max-width: 240px;
}
.legend { display: flex; flex-wrap: wrap; gap: 10px 16px; margin-top: 10px; font-size: 11px; color: var(--text-secondary); }
.legend-item { display: flex; align-items: center; gap: 5px; }
.legend-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
details { margin-top: 12px; }
summary { cursor: pointer; font-size: 12px; color: var(--text-secondary); }
table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
th, td { text-align: left; padding: 5px 8px; border-bottom: 1px solid var(--gridline); }
th { color: var(--text-muted); font-weight: 500; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
canvas { display: block; width: 100%; }
</style>

<h1>Tableau de bord des tendances de recherche</h1>
<p class="subtitle">FSBM et établissements associés — 215 chercheurs recensés, données Scopus</p>

<div class="stat-row" id="stats"></div>

<div class="panel">
  <h2>Volumétrie annuelle des publications</h2>
  <p class="desc">Nombre de publications indexées Scopus par année de couverture.</p>
  <svg id="line-chart" viewBox="0 0 900 260" style="width:100%; height:auto;"></svg>
</div>

<div class="grid-2">
  <div class="panel">
    <h2>Sujets émergents</h2>
    <p class="desc">Termes (titre + mots-clés) dont la fréquence a le plus augmenté entre 2019-2022 et 2023-2026 (min. 8 occurrences récentes).</p>
    <svg id="bar-chart" viewBox="0 0 620 420" style="width:100%; height:auto;"></svg>
    <details>
      <summary>Voir en table</summary>
      <table id="topics-table"><thead><tr><th>Terme</th><th class="num">Récent (23-26)</th><th class="num">Antérieur (19-22)</th><th class="num">Croissance</th></tr></thead><tbody></tbody></table>
    </details>
  </div>

  <div class="panel">
    <h2>Réseau de collaboration</h2>
    <p class="desc">Chercheurs ayant co-publié avec au moins un autre chercheur du recensement. Couleur = laboratoire.</p>
    <canvas id="network" width="600" height="420"></canvas>
    <div class="legend" id="legend"></div>
    <details>
      <summary>Voir en table (top connexions)</summary>
      <table id="network-table"><thead><tr><th>Chercheur 1</th><th>Chercheur 2</th><th class="num">Publications communes</th></tr></thead><tbody></tbody></table>
    </details>
  </div>
</div>

<div class="tooltip" id="tooltip"></div>

<script id="dashboard-data" type="application/json">__DATA_JSON__</script>
<script>
const DATA = JSON.parse(document.getElementById('dashboard-data').textContent);
const tooltip = document.getElementById('tooltip');
function showTip(html, x, y) { tooltip.innerHTML = html; tooltip.style.left = (x+12)+'px'; tooltip.style.top = (y+12)+'px'; tooltip.style.opacity = 1; }
function hideTip() { tooltip.style.opacity = 0; }

// ---- Stat tiles ----
const s = DATA.stats;
document.getElementById('stats').innerHTML = [
  [s.nb_chercheurs, 'Chercheurs recensés'],
  [s.nb_publications, 'Publications indexées'],
  [s.nb_collaborations, 'Collaborations existantes détectées'],
  [s.nb_chercheurs_connectes, 'Chercheurs avec ≥1 collaboration'],
].map(([v,l]) => `<div class="stat-tile"><div class="value">${v.toLocaleString('fr-FR')}</div><div class="label">${l}</div></div>`).join('');

// ---- Line chart: yearly counts ----
(function() {
  const years = Object.keys(DATA.yearly_counts).map(Number).sort((a,b)=>a-b).filter(y => y >= 1995);
  const counts = years.map(y => DATA.yearly_counts[String(y)] || 0);
  const svg = document.getElementById('line-chart');
  const W = 900, H = 260, padL = 36, padB = 24, padT = 10, padR = 10;
  const maxC = Math.max(...counts);
  const x = i => padL + (i/(years.length-1)) * (W-padL-padR);
  const y = v => H-padB - (v/maxC) * (H-padB-padT);
  let svgHtml = '';
  for (let g=0; g<=4; g++) {
    const val = Math.round(maxC*g/4);
    const yy = y(val);
    svgHtml += `<line class="grid-line" x1="${padL}" x2="${W-padR}" y1="${yy}" y2="${yy}"/>`;
    svgHtml += `<text class="axis-label" x="4" y="${yy+3}">${val}</text>`;
  }
  years.forEach((yr,i) => { if (i%5===0 || i===years.length-1) svgHtml += `<text class="axis-label" x="${x(i)-8}" y="${H-6}">${yr}</text>`; });
  const path = years.map((yr,i) => (i===0?'M':'L') + x(i).toFixed(1) + ',' + y(counts[i]).toFixed(1)).join(' ');
  svgHtml += `<path d="${path}" fill="none" stroke="var(--series-1)" stroke-width="2"/>`;
  years.forEach((yr,i) => {
    svgHtml += `<circle cx="${x(i).toFixed(1)}" cy="${y(counts[i]).toFixed(1)}" r="3" fill="var(--series-1)" data-yr="${yr}" data-c="${counts[i]}" class="pt"/>`;
  });
  svg.innerHTML = svgHtml;
  svg.querySelectorAll('.pt').forEach(pt => {
    pt.addEventListener('mousemove', e => showTip(`<b>${pt.dataset.yr}</b>: ${pt.dataset.c} publications`, e.clientX, e.clientY));
    pt.addEventListener('mouseleave', hideTip);
  });
})();

// ---- Bar chart: emerging topics ----
(function() {
  const topics = DATA.emerging_topics.slice(0, 15);
  const svg = document.getElementById('bar-chart');
  const W = 620, H = 420, padL = 10, padR = 50, rowH = H/topics.length;
  const maxG = Math.max(...topics.map(t => t.croissance));
  let html = '';
  topics.forEach((t,i) => {
    const y0 = i*rowH + rowH*0.2, bh = rowH*0.6;
    const w = (t.croissance/maxG) * (W-padL-padR-140);
    html += `<text class="axis-label" x="${padL}" y="${y0+bh/2+3}" fill="var(--text-primary)" font-size="11">${t.terme}</text>`;
    html += `<rect x="140" y="${y0}" width="${Math.max(w,2)}" height="${bh}" rx="3" fill="var(--seq-500)" class="bar"
      data-term="${t.terme}" data-r="${t.occurrences_recentes}" data-p="${t.occurrences_anterieures}" data-g="${t.croissance}"/>`;
    html += `<text class="axis-label" x="${140+w+6}" y="${y0+bh/2+3}" font-size="10">${t.occurrences_recentes}</text>`;
  });
  svg.innerHTML = html;
  svg.querySelectorAll('.bar').forEach(b => {
    b.addEventListener('mousemove', e => showTip(`<b>${b.dataset.term}</b><br>Récent: ${b.dataset.r} · Antérieur: ${b.dataset.p}<br>Croissance: ×${b.dataset.g}`, e.clientX, e.clientY));
    b.addEventListener('mouseleave', hideTip);
  });
  const tbody = document.querySelector('#topics-table tbody');
  tbody.innerHTML = DATA.emerging_topics.map(t => `<tr><td>${t.terme}</td><td class="num">${t.occurrences_recentes}</td><td class="num">${t.occurrences_anterieures}</td><td class="num">×${t.croissance}</td></tr>`).join('');
})();

// ---- Network graph (force-directed, static layout computed then drawn on canvas) ----
(function() {
  const { nodes, edges, top_laboratoires } = DATA.network;
  const palette = ['var(--series-1)','var(--series-2)','var(--series-3)','var(--series-4)','var(--series-5)','var(--series-6)','var(--series-7)','var(--series-8)'];
  const labColor = {};
  top_laboratoires.forEach((l,i) => labColor[l] = palette[i]);
  labColor['Autres'] = palette[7];

  const canvas = document.getElementById('network');
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;

  const idx = {}; nodes.forEach((n,i) => idx[n.id] = i);
  const pos = nodes.map(() => ({x: Math.random()*W, y: Math.random()*H, vx:0, vy:0}));

  // simulation simple (repulsion + ressorts + centrage), executee une fois avant le premier rendu
  const edgeIdx = edges.map(e => [idx[e.source], idx[e.target], e.weight]);
  for (let iter=0; iter<180; iter++) {
    for (let i=0; i<nodes.length; i++) {
      for (let j=i+1; j<nodes.length; j++) {
        let dx = pos[i].x-pos[j].x, dy = pos[i].y-pos[j].y;
        let d2 = Math.max(dx*dx+dy*dy, 25);
        let f = 900/d2;
        let d = Math.sqrt(d2);
        pos[i].vx += f*dx/d; pos[i].vy += f*dy/d;
        pos[j].vx -= f*dx/d; pos[j].vy -= f*dy/d;
      }
    }
    edgeIdx.forEach(([a,b]) => {
      let dx = pos[a].x-pos[b].x, dy = pos[a].y-pos[b].y;
      let d = Math.sqrt(dx*dx+dy*dy) || 1;
      let f = (d-60)*0.02;
      pos[a].vx -= f*dx/d; pos[a].vy -= f*dy/d;
      pos[b].vx += f*dx/d; pos[b].vy += f*dy/d;
    });
    for (let i=0; i<nodes.length; i++) {
      pos[i].vx += (W/2-pos[i].x)*0.002; pos[i].vy += (H/2-pos[i].y)*0.002;
      pos[i].vx *= 0.85; pos[i].vy *= 0.85;
      pos[i].x += pos[i].vx; pos[i].y += pos[i].vy;
      pos[i].x = Math.max(12, Math.min(W-12, pos[i].x));
      pos[i].y = Math.max(12, Math.min(H-12, pos[i].y));
    }
  }

  function resolveColor(cssVar) {
    const el = document.createElement('div'); el.style.color = cssVar; document.body.appendChild(el);
    const c = getComputedStyle(el).color; document.body.removeChild(el); return c;
  }
  const resolved = {}; Object.entries(labColor).forEach(([k,v]) => resolved[k] = resolveColor(v));
  const edgeColor = getComputedStyle(document.body).getPropertyValue('--gridline').trim() || '#ccc';

  function draw() {
    ctx.clearRect(0,0,W,H);
    ctx.strokeStyle = edgeColor;
    edgeIdx.forEach(([a,b,w]) => {
      ctx.lineWidth = Math.min(1+w*0.3, 3);
      ctx.beginPath(); ctx.moveTo(pos[a].x,pos[a].y); ctx.lineTo(pos[b].x,pos[b].y); ctx.stroke();
    });
    nodes.forEach((n,i) => {
      const r = 3 + Math.min(n.degree, 12)*0.6;
      ctx.beginPath(); ctx.arc(pos[i].x,pos[i].y,r,0,7);
      ctx.fillStyle = resolved[n.laboratoire] || resolved['Autres'];
      ctx.fill();
    });
  }
  draw();

  canvas.addEventListener('mousemove', e => {
    const rect = canvas.getBoundingClientRect();
    const scale = canvas.width/rect.width;
    const mx = (e.clientX-rect.left)*scale, my = (e.clientY-rect.top)*scale;
    let hit = null;
    for (let i=0;i<nodes.length;i++) {
      const r = 3 + Math.min(nodes[i].degree,12)*0.6;
      if ((pos[i].x-mx)**2+(pos[i].y-my)**2 < (r+3)**2) { hit = i; break; }
    }
    if (hit !== null) {
      const n = nodes[hit];
      showTip(`<b>${n.id}</b><br>${n.laboratoire_complet}<br>${n.degree} collaboration(s) · h-index ${n.h_index}`, e.clientX, e.clientY);
      canvas.style.cursor = 'pointer';
    } else { hideTip(); canvas.style.cursor = 'default'; }
  });
  canvas.addEventListener('mouseleave', hideTip);

  document.getElementById('legend').innerHTML = Object.keys(resolved).map(l =>
    `<span class="legend-item"><span class="legend-dot" style="background:${resolved[l]}"></span>${l}</span>`
  ).join('');

  const tbody = document.querySelector('#network-table tbody');
  const sortedEdges = [...edges].sort((a,b) => b.weight-a.weight).slice(0, 40);
  tbody.innerHTML = sortedEdges.map(e => `<tr><td>${e.source}</td><td>${e.target}</td><td class="num">${e.weight}</td></tr>`).join('');
})();
</script>
"""

html = HTML_TEMPLATE.replace("__DATA_JSON__", DATA_JSON)
OUT_PATH.write_text(html, encoding="utf-8")
print(f"Ecrit: {OUT_PATH} ({len(html)/1024:.0f} Ko)")
