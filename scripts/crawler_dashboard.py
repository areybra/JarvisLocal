"""Dashboard FastAPI untuk progres crawler ilmiah.

Membaca data read-only dari CrawlerDB (SQLite WAL) dan menampilkan:
- Ringkasan total entri, URL, duplikat, error
- Tabel progres per sumber
- Entri terbaru yang dipanen
- Status siklus terakhir

Jalankan:
    .venv/bin/python scripts/scientific_crawler.py --dashboard
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

from scientific_crawler import CrawlerDB  # noqa: E402

_HTML = """
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<title>J.A.R.V.I.S. Crawler Dashboard</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background: #f5f7fa; color: #1f2937; }
  header { background: #0f172a; color: #fff; padding: 1rem 2rem; }
  header h1 { margin: 0; font-size: 1.25rem; }
  header p { margin: 0.25rem 0 0; opacity: 0.8; font-size: 0.9rem; }
  .container { max-width: 1200px; margin: 0 auto; padding: 1.5rem; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }
  .card { background: #fff; border-radius: 10px; padding: 1rem 1.25rem; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
  .card h2 { margin: 0 0 0.5rem; font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.05em; color: #64748b; }
  .card .big { font-size: 2rem; font-weight: 700; color: #0f172a; }
  .card .small { font-size: 0.85rem; color: #64748b; margin-top: 0.25rem; }
  table { width: 100%; border-collapse: collapse; background: #fff; border-radius: 10px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
  th, td { padding: 0.75rem 1rem; text-align: left; border-bottom: 1px solid #e2e8f0; }
  th { background: #f8fafc; font-weight: 600; font-size: 0.85rem; color: #475569; text-transform: uppercase; letter-spacing: 0.05em; }
  tr:nth-child(even) td { background: #fafbfc; }
  tr:hover td { background: #f1f5f9; }
  .badge { display: inline-block; padding: 0.125rem 0.5rem; border-radius: 999px; font-size: 0.75rem; font-weight: 600; }
  .badge-ok { background: #dcfce7; color: #166534; }
  .badge-idle { background: #e2e8f0; color: #475569; }
  .badge-error { background: #fee2e2; color: #991b1b; }
  .badge-running { background: #dbeafe; color: #1e40af; }
  .muted { color: #64748b; font-size: 0.85rem; }
  .refresh { margin-bottom: 1rem; }
  .refresh button { background: #0f172a; color: #fff; border: none; padding: 0.5rem 1rem; border-radius: 6px; cursor: pointer; font-size: 0.9rem; }
  .refresh button:hover { background: #1e293b; }
  .entries { margin-top: 1.5rem; }
  .entry { background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.75rem 1rem; margin-bottom: 0.75rem; }
  .entry .title { font-weight: 600; color: #0f172a; }
  .entry .meta { font-size: 0.8rem; color: #64748b; margin-top: 0.25rem; }
  .entry .text { margin-top: 0.25rem; color: #334155; font-size: 0.9rem; max-height: 60px; overflow: hidden; text-overflow: ellipsis; }
  .empty { text-align: center; color: #64748b; padding: 2rem; }
</style>
</head>
<body>
<header>
  <h1>J.A.R.V.I.S. Crawler Dashboard</h1>
  <p>Progres panen pengetahuan ilmiah &amp; ensiklopedia untuk pelatihan AI</p>
</header>
<div class="container">
  <div class="refresh">
    <button onclick="location.reload()">Segarkan</button>
    <span class="muted" style="margin-left:1rem">Data dari SQLite state database</span>
  </div>

  <div class="grid">
    <div class="card">
      <h2>Total Entri</h2>
      <div class="big" id="stat-total-entries">-</div>
      <div class="small">Entri unik dalam database crawler</div>
    </div>
    <div class="card">
      <h2>URL Terkrawl</h2>
      <div class="big" id="stat-total-urls">-</div>
      <div class="small">Halaman/API yang telah dikunjungi</div>
    </div>
    <div class="card">
      <h2>Baru (Siklus Terakhir)</h2>
      <div class="big" id="stat-session-new">-</div>
      <div class="small">Entri baru yang ditambahkan</div>
    </div>
    <div class="card">
      <h2>Status</h2>
      <div class="big" id="stat-status">-</div>
      <div class="small" id="stat-status-detail"></div>
    </div>
  </div>

  <table>
    <thead>
      <tr>
        <th>Sumber</th><th>Tipe</th><th>Diambil</th><th>Baru</th><th>Duplikat</th><th>Error</th><th>Status</th>
      </tr>
    </thead>
    <tbody id="tbody-sources">
    </tbody>
  </table>

  <div class="entries">
    <h3 style="margin:0 0 0.5rem;font-size:1rem;">Entri Terbaru</h3>
    <div id="tbody-entries">
    </div>
  </div>
</div>
<script>
async function load() {
  const [stats, sources, entries] = await Promise.all([
    fetch('/api/stats').then(r => r.json()),
    fetch('/api/sources').then(r => r.json()),
    fetch('/api/entries?limit=10').then(r => r.json()),
  ]);

  document.getElementById('stat-total-entries').textContent = stats.total_entries ?? 0;
  document.getElementById('stat-total-urls').textContent = stats.total_urls ?? 0;

  const tbody = document.getElementById('tbody-sources');
  tbody.innerHTML = '';
  for (const s of sources) {
    const tr = document.createElement('tr');
    let badgeClass = 'badge-idle';
    let badgeText = s.status || 'idle';
    if (s.status === 'running') badgeClass = 'badge-running';
    if (s.status === 'error') badgeClass = 'badge-error';
    if (s.total_new > 0) badgeClass = 'badge-ok';
    tr.innerHTML = `
      <td><strong>${escapeHtml(s.source_id)}</strong><br><span class="muted">${escapeHtml(s.name)}</span></td>
      <td class="muted">${escapeHtml(s.source_type || '')}</td>
      <td>${s.total_fetched ?? 0}</td>
      <td>${s.total_new ?? 0}</td>
      <td>${s.total_duplicates ?? 0}</td>
      <td>${s.total_errors ?? 0}</td>
      <td><span class="badge ${badgeClass}">${badgeText}</span></td>
    `;
    tbody.appendChild(tr);
  }

  const sessionNew = document.getElementById('stat-session-new');
  if (stats.session_total_new !== undefined) {
    sessionNew.textContent = stats.session_total_new;
  }

  const statusDiv = document.getElementById('stat-status');
  const statusDetail = document.getElementById('stat-status-detail');
  statusDiv.textContent = stats.status || 'idle';
  statusDetail.textContent = stats.session_started ? `Terakhir: ${stats.session_started}` : '';

  const entryDiv = document.getElementById('tbody-entries');
  entryDiv.innerHTML = '';
  if (!entries || entries.length === 0) {
    entryDiv.innerHTML = '<div class="empty">Belum ada entri.</div>';
  } else {
    for (const e of entries) {
      const el = document.createElement('div');
      el.className = 'entry';
      const text = (e.text || '').slice(0, 200);
      el.innerHTML = `
        <div class="title">${escapeHtml(e.title || '(tanpa judul)')}</div>
        <div class="meta">${escapeHtml(e.source_id || '')} &bull; ${escapeHtml(e.fetched_at || '')} &bull; ${escapeHtml(e.keywords || '')}</div>
        <div class="text">${escapeHtml(text)}${ (e.text||'').length > 200 ? '…' : '' }</div>
      `;
      entryDiv.appendChild(el);
    }
  }
}

function escapeHtml(s) {
  if (s == null) return '';
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

load();
setInterval(load, 10000);
</script>
</body>
</html>
"""


def build_dashboard_app(db: CrawlerDB) -> FastAPI:
    app = FastAPI(title="J.A.R.V.I.S. Crawler Dashboard")

    @app.get("/", response_class=HTMLResponse)
    async def index() -> str:
        return _HTML

    @app.get("/api/stats")
    async def api_stats() -> dict[str, Any]:
        stats = db.get_stats()
        progress = db.get_progress()
        stats["status"] = progress.get("status", "idle")
        stats["session_started"] = progress.get("session_started", "")
        stats["session_total_new"] = progress.get("session_total_new", "0")
        stats["session_total_fetched"] = progress.get("session_total_fetched", "0")
        return stats

    @app.get("/api/sources")
    async def api_sources() -> list[dict[str, Any]]:
        return db.get_stats().get("by_source", [])

    @app.get("/api/entries")
    async def api_entries(limit: int = 10) -> list[dict[str, Any]]:
        return db.get_recent_entries(limit=max(1, min(limit, 100)))

    return app
