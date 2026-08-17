/**
 * ICRE Dashboard — Frontend Application
 * Connects to FastAPI backend at localhost:8000
 */

const API_BASE = 'http://localhost:8000/api/v1';

// ─── State ───────────────────────────────────────────────
let allIncidents = [];
let currentSeverityFilter = 'all';
let currentReviewStatus = 'PENDING';
let searchQuery = '';

// ─── Utility ─────────────────────────────────────────────
function fmt(val, fallback = '—') {
  if (val === null || val === undefined || val === '') return fallback;
  return val;
}

function fmtDt(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('en-GB', {
      day: '2-digit', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', second: '2-digit',
      hour12: false,
    });
  } catch { return iso; }
}

function fmtDuration(startIso, endIso) {
  if (!startIso || !endIso) return '—';
  const diffMs = new Date(endIso) - new Date(startIso);
  if (isNaN(diffMs) || diffMs < 0) return '—';
  const totalSeconds = Math.floor(diffMs / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const mins  = Math.floor((totalSeconds % 3600) / 60);
  const secs  = totalSeconds % 60;
  if (hours > 0) return `${hours}h ${mins}m`;
  if (mins  > 0) return `${mins}m ${secs}s`;
  return `${secs}s`;
}

function truncate(str, n = 16) {
  if (!str) return '—';
  return str.length > n ? str.slice(0, n) + '…' : str;
}

function pct(val) {
  const n = parseFloat(val);
  if (isNaN(n)) return '—';
  return (n * 100).toFixed(1) + '%';
}

async function apiFetch(path, options = {}) {
  const resp = await fetch(API_BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(body.detail || `HTTP ${resp.status}`);
  }
  return resp.json();
}

// ─── Toast ───────────────────────────────────────────────
function toast(message, type = 'info') {
  const container = document.getElementById('toast-container');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.innerHTML = `<span class="toast-dot"></span>${message}`;
  container.appendChild(el);
  setTimeout(() => {
    el.classList.add('removing');
    el.addEventListener('animationend', () => el.remove());
  }, 3500);
}

// ─── Health Check ─────────────────────────────────────────
async function checkHealth() {
  const dot   = document.querySelector('.health-pulse');
  const label = document.getElementById('health-label');
  try {
    const data = await apiFetch('/health');
    dot.className   = 'health-pulse healthy';
    label.textContent = data.status === 'ok' ? 'API Healthy' : data.status;
  } catch {
    dot.className   = 'health-pulse unhealthy';
    label.textContent = 'API Offline';
  }
}

// ─── Navigation ───────────────────────────────────────────
function switchView(viewName) {
  document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
  document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));

  const view = document.getElementById(`view-${viewName}`);
  const nav  = document.getElementById(`nav-${viewName}`);
  if (view) view.classList.add('active');
  if (nav)  nav.classList.add('active');

  const titles = {
    overview:  'Overview',
    incidents: 'Incidents',
    alerts:    'Process Alert',
    review:    'Review Queue',
  };
  document.getElementById('page-title').textContent = titles[viewName] || viewName;

  if (viewName === 'overview')  loadOverview();
  if (viewName === 'incidents') loadIncidents();
  if (viewName === 'review')    loadReviewQueue();
}

document.querySelectorAll('.nav-item').forEach(item => {
  item.addEventListener('click', e => {
    e.preventDefault();
    const view = item.dataset.view;
    if (view) switchView(view);
    // close sidebar on mobile
    if (window.innerWidth < 768) {
      document.getElementById('sidebar').classList.remove('open');
    }
  });
});

document.getElementById('sidebar-toggle').addEventListener('click', () => {
  document.getElementById('sidebar').classList.toggle('open');
});

document.getElementById('refresh-btn').addEventListener('click', () => {
  const active = document.querySelector('.nav-item.active');
  if (active) switchView(active.dataset.view);
  checkHealth();
  toast('Refreshed', 'info');
});

function updateLastUpdated() {
  document.getElementById('last-updated').textContent =
    'Updated ' + new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

// ─── Overview ─────────────────────────────────────────────
async function loadOverview() {
  try {
    const summary = await apiFetch('/incidents/summary');
    renderSummaryStats(summary);
    renderSourceBars(summary.source_type_breakdown || {});
    renderTopIncidents(summary.top_incidents || []);
    updateLastUpdated();
  } catch (err) {
    toast(`Failed to load overview: ${err.message}`, 'error');
  }
}

function renderSummaryStats(s) {
  document.getElementById('sv-alerts').textContent    = (s.total_alerts_processed ?? '—').toLocaleString();
  document.getElementById('sv-incidents').textContent = (s.total_incidents ?? '—').toLocaleString();
  document.getElementById('sv-merged').textContent    = (s.alerts_merged ?? '—').toLocaleString();
  document.getElementById('sv-reduction').textContent = pct(s.reduction_rate);

  // Animated ring
  const rate = parseFloat(s.reduction_rate) || 0;
  const circumference = 150.8;
  const offset = circumference - rate * circumference;
  const ringFill = document.getElementById('ring-fill-circle');
  if (ringFill) ringFill.style.strokeDashoffset = offset;

  document.getElementById('incidents-badge').textContent = s.total_incidents ?? '—';
}

function renderSourceBars(breakdown) {
  const container = document.getElementById('source-bars');
  if (!breakdown || Object.keys(breakdown).length === 0) {
    container.innerHTML = '<p style="color:var(--text-muted);font-size:0.82rem;padding:8px 0;">No source data available.</p>';
    return;
  }

  const entries = Object.entries(breakdown).sort((a, b) => b[1] - a[1]);
  const max = entries[0][1] || 1;

  const colorMap = {
    access: 'fill-access',
    cctv:   'fill-cctv',
    sensor: 'fill-sensor',
    legacy: 'fill-legacy',
  };

  container.innerHTML = entries.map(([source, count]) => {
    const fillClass = colorMap[source.toLowerCase()] || 'fill-default';
    const widthPct  = ((count / max) * 100).toFixed(1);
    return `
      <div class="source-bar-item">
        <div class="source-bar-label">
          <span class="source-bar-name">${source}</span>
          <span class="source-bar-count">${count.toLocaleString()}</span>
        </div>
        <div class="source-bar-track">
          <div class="source-bar-fill ${fillClass}" style="width:0%" data-target="${widthPct}"></div>
        </div>
      </div>`;
  }).join('');

  // Animate bars
  requestAnimationFrame(() => {
    container.querySelectorAll('.source-bar-fill').forEach(bar => {
      setTimeout(() => { bar.style.width = bar.dataset.target + '%'; }, 80);
    });
  });
}

function renderTopIncidents(top) {
  const container = document.getElementById('top-incidents-list');
  if (!top.length) {
    container.innerHTML = `<div class="empty-state" style="padding:24px">
      <p>No incident data yet.</p></div>`;
    return;
  }
  container.innerHTML = top.map((inc, i) => `
    <div class="top-incident-row" data-id="${inc.incident_id}" role="button">
      <div class="top-incident-rank">${i + 1}</div>
      <div class="top-incident-info">
        <div class="top-incident-id" title="${inc.incident_id}">${truncate(inc.incident_id, 20)}</div>
        <div class="top-incident-site">${fmt(inc.site_code)}</div>
      </div>
      <div class="top-incident-alerts"><span>${inc.alerts_count}</span> alerts</div>
    </div>`).join('');

  container.querySelectorAll('.top-incident-row').forEach(row => {
    row.addEventListener('click', () => {
      switchView('incidents');
      setTimeout(() => openDetail(row.dataset.id), 100);
    });
  });
}

// ─── Incidents ────────────────────────────────────────────
async function loadIncidents() {
  document.getElementById('incidents-tbody').innerHTML =
    '<tr><td colspan="7" class="table-loading">Loading incidents…</td></tr>';
  try {
    allIncidents = await apiFetch('/incidents');
    renderIncidentsTable();
    updateLastUpdated();
  } catch (err) {
    document.getElementById('incidents-tbody').innerHTML =
      `<tr><td colspan="7" class="table-loading" style="color:var(--critical)">Error: ${err.message}</td></tr>`;
    toast(`Failed to load incidents: ${err.message}`, 'error');
  }
}

function renderIncidentsTable() {
  const tbody = document.getElementById('incidents-tbody');
  let filtered = allIncidents;

  if (currentSeverityFilter !== 'all') {
    filtered = filtered.filter(i => i.severity?.toLowerCase() === currentSeverityFilter);
  }

  if (searchQuery) {
    const q = searchQuery.toLowerCase();
    filtered = filtered.filter(i =>
      i.id?.toLowerCase().includes(q) ||
      i.site_code?.toLowerCase().includes(q) ||
      i.severity?.toLowerCase().includes(q)
    );
  }

  document.getElementById('incidents-badge').textContent = allIncidents.length;

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="table-loading">No incidents match your filters.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map(inc => `
    <tr data-id="${inc.id}">
      <td><span class="id-cell" title="${inc.id}">${truncate(inc.id, 14)}</span></td>
      <td><strong>${fmt(inc.site_code)}</strong></td>
      <td><span class="severity-badge severity-${inc.severity?.toLowerCase() || 'info'}">${fmt(inc.severity, 'info')}</span></td>
      <td class="mono" style="font-size:0.78rem">${fmtDt(inc.start_time)}</td>
      <td class="mono" style="font-size:0.78rem">${fmtDt(inc.end_time)}</td>
      <td style="color:var(--text-secondary)">${fmtDuration(inc.start_time, inc.end_time)}</td>
      <td>
        <button class="btn btn-ghost btn-sm detail-btn" data-id="${inc.id}">
          View
        </button>
      </td>
    </tr>`).join('');

  tbody.querySelectorAll('tr').forEach(row => {
    row.addEventListener('click', e => {
      if (!e.target.classList.contains('detail-btn')) {
        openDetail(row.dataset.id);
      }
    });
  });

  tbody.querySelectorAll('.detail-btn').forEach(btn => {
    btn.addEventListener('click', e => {
      e.stopPropagation();
      openDetail(btn.dataset.id);
    });
  });
}

// Severity filter chips
document.querySelectorAll('#severity-filters .chip').forEach(chip => {
  chip.addEventListener('click', () => {
    document.querySelectorAll('#severity-filters .chip').forEach(c => c.classList.remove('active'));
    chip.classList.add('active');
    currentSeverityFilter = chip.dataset.severity;
    renderIncidentsTable();
  });
});

// Search
document.getElementById('incident-search').addEventListener('input', e => {
  searchQuery = e.target.value.trim();
  renderIncidentsTable();
});

// ─── Detail Panel ─────────────────────────────────────────
async function openDetail(incidentId) {
  const panel = document.getElementById('detail-panel');
  const body  = document.getElementById('detail-body');
  const title = document.getElementById('detail-title');
  const meta  = document.getElementById('detail-meta');

  panel.classList.add('open');
  title.textContent = 'Loading…';
  meta.innerHTML = '';
  body.innerHTML = '<div class="loading-spinner"></div>';

  try {
    const [incident, alerts, timeline] = await Promise.all([
      apiFetch(`/incidents/${incidentId}`),
      apiFetch(`/incidents/${incidentId}/alerts`).catch(() => []),
      apiFetch(`/incidents/${incidentId}/timeline`).catch(() => null),
    ]);

    title.textContent = `Incident — ${truncate(incident.id, 20)}`;
    meta.innerHTML = `
      <span class="severity-badge severity-${incident.severity?.toLowerCase() || 'info'}">${fmt(incident.severity,'info')}</span>
      <span>${fmt(incident.site_code)}</span>
      <span>${alerts.length} alert${alerts.length !== 1 ? 's' : ''}</span>`;

    body.innerHTML = renderDetailBody(incident, alerts, timeline);
  } catch (err) {
    body.innerHTML = `<p style="color:var(--critical);padding:20px">Failed to load: ${err.message}</p>`;
    toast(`Error: ${err.message}`, 'error');
  }
}

function renderDetailBody(incident, alerts, timeline) {
  const timelineAlerts = timeline?.alerts || [];

  return `
    <div class="detail-section">
      <div class="detail-section-title">Incident Details</div>
      <div class="detail-props">
        <div class="detail-prop">
          <div class="detail-prop-label">Incident ID</div>
          <div class="detail-prop-value mono" title="${incident.id}">${truncate(incident.id, 20)}</div>
        </div>
        <div class="detail-prop">
          <div class="detail-prop-label">Site Code</div>
          <div class="detail-prop-value">${fmt(incident.site_code)}</div>
        </div>
        <div class="detail-prop">
          <div class="detail-prop-label">Start Time</div>
          <div class="detail-prop-value mono" style="font-size:0.75rem">${fmtDt(incident.start_time)}</div>
        </div>
        <div class="detail-prop">
          <div class="detail-prop-label">End Time</div>
          <div class="detail-prop-value mono" style="font-size:0.75rem">${fmtDt(incident.end_time)}</div>
        </div>
        <div class="detail-prop">
          <div class="detail-prop-label">Duration</div>
          <div class="detail-prop-value">${fmtDuration(incident.start_time, incident.end_time)}</div>
        </div>
        <div class="detail-prop">
          <div class="detail-prop-label">Created</div>
          <div class="detail-prop-value mono" style="font-size:0.75rem">${fmtDt(incident.created_at)}</div>
        </div>
      </div>
    </div>

    ${incident.explanation ? `
    <div class="detail-section">
      <div class="detail-section-title">Explanation</div>
      <div style="background:var(--bg-elevated);border-radius:var(--radius-md);padding:14px;font-size:0.82rem;color:var(--text-secondary);line-height:1.6">
        ${incident.explanation}
      </div>
    </div>` : ''}

    ${timelineAlerts.length ? `
    <div class="detail-section">
      <div class="detail-section-title">Alert Timeline (${timelineAlerts.length})</div>
      <div class="timeline">
        ${timelineAlerts.map(a => `
          <div class="timeline-item">
            <div class="timeline-ts">${fmtDt(a.timestamp)}</div>
            <div class="timeline-type">${fmt(a.incident_type, 'Unknown Type')} — ${fmt(a.incident_category, 'Unknown Category')}</div>
            <div class="timeline-zone">${fmt(a.zone_name, '')}${a.zone_name && a.site_code ? ' · ' : ''}${fmt(a.site_code, '')}</div>
          </div>`).join('')}
      </div>
    </div>` : ''}

    ${alerts.length ? `
    <div class="detail-section">
      <div class="detail-section-title">Mapped Alerts (${alerts.length})</div>
      ${alerts.map(a => `
        <div class="alert-card">
          <div class="alert-card-header">
            <span class="alert-card-id">#${a.alert_id}</span>
            <span class="severity-badge severity-${(a.priority || 'info').toLowerCase()}">${fmt(a.priority,'info')}</span>
          </div>
          <div class="alert-card-fields">
            <div class="alert-card-field">
              <span class="alert-card-field-label">Type</span>
              <span class="alert-card-field-value">${fmt(a.incident_type)}</span>
            </div>
            <div class="alert-card-field">
              <span class="alert-card-field-label">Category</span>
              <span class="alert-card-field-value">${fmt(a.incident_category)}</span>
            </div>
            <div class="alert-card-field">
              <span class="alert-card-field-label">Zone</span>
              <span class="alert-card-field-value">${fmt(a.zone_name)}</span>
            </div>
            <div class="alert-card-field">
              <span class="alert-card-field-label">Location</span>
              <span class="alert-card-field-value">${fmt(a.location_name)}</span>
            </div>
            <div class="alert-card-field">
              <span class="alert-card-field-label">Source</span>
              <span class="alert-card-field-value">${fmt(a.source_type)}</span>
            </div>
            <div class="alert-card-field">
              <span class="alert-card-field-label">Occurred</span>
              <span class="alert-card-field-value">${fmtDt(a.occurred_date)}</span>
            </div>
          </div>
        </div>`).join('')}
    </div>` : ''}`;
}

// Close detail panel
document.getElementById('close-detail').addEventListener('click', closeDetail);
document.getElementById('detail-overlay').addEventListener('click', closeDetail);

function closeDetail() {
  document.getElementById('detail-panel').classList.remove('open');
}

// ─── Process Alert ────────────────────────────────────────
document.getElementById('process-btn').addEventListener('click', async () => {
  const input = document.getElementById('alert-id-input');
  const alertId = parseInt(input.value, 10);
  if (!alertId || alertId < 1) {
    toast('Please enter a valid Alert ID', 'error');
    return;
  }

  const btn = document.getElementById('process-btn');
  btn.disabled = true;
  btn.innerHTML = '<div class="loading-spinner" style="width:16px;height:16px;margin:0;border-width:2px;animation:spin 0.8s linear infinite"></div> Processing…';

  try {
    const result = await apiFetch('/alerts/process', {
      method: 'POST',
      body: JSON.stringify({ alert_id: alertId }),
    });
    renderProcessResult(result);
    toast(`Alert #${alertId} processed — ${result.decision.toUpperCase()}`, 'success');
  } catch (err) {
    toast(`Processing failed: ${err.message}`, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="5 3 19 12 5 21 5 3"/></svg> Run Correlation`;
  }
});

function renderProcessResult(r) {
  const container = document.getElementById('process-result');
  container.classList.remove('hidden');

  const decBadge = document.getElementById('result-decision-badge');
  decBadge.className = `result-decision decision-${r.decision}`;
  decBadge.innerHTML = `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" style="width:14px;height:14px">
      ${r.decision === 'merge'  ? '<path d="M22 11.08V12a10 10 0 11-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>' : ''}
      ${r.decision === 'create' ? '<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/>' : ''}
      ${r.decision === 'review' ? '<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>' : ''}
    </svg>
    ${r.decision.toUpperCase()}`;

  document.getElementById('res-alert-id').textContent    = r.alert_id;
  document.getElementById('res-incident-id').textContent = truncate(r.incident_id, 20);
  document.getElementById('res-score').textContent       = typeof r.score === 'number' ? r.score.toFixed(4) : '—';
  document.getElementById('res-threshold').textContent   = typeof r.threshold === 'number' ? r.threshold.toFixed(2) : '—';

  // Score bar
  const score     = Math.min(1, Math.max(0, r.score || 0));
  const threshold = Math.min(1, Math.max(0, r.threshold || 0.75));
  const barFill   = document.getElementById('score-bar-fill');
  const barMarker = document.getElementById('score-threshold-marker');
  const barPct    = document.getElementById('score-bar-pct');

  requestAnimationFrame(() => {
    barFill.style.width   = (score    * 100).toFixed(1) + '%';
    barMarker.style.left  = (threshold * 100).toFixed(1) + '%';
    barPct.textContent    = (score * 100).toFixed(1) + '%';

    // Color the bar based on decision
    if (r.decision === 'merge')  barFill.style.background = 'linear-gradient(90deg, #22c55e, #4ade80)';
    if (r.decision === 'create') barFill.style.background = 'linear-gradient(90deg, #6366f1, #818cf8)';
    if (r.decision === 'review') barFill.style.background = 'linear-gradient(90deg, #eab308, #facc15)';
  });

  // Explanation grid
  const exp = r.explanation || {};
  const grid = document.getElementById('explanation-grid');
  const fields = [
    { key: 'same_site',            label: 'Same Site',          type: 'bool' },
    { key: 'same_zone',            label: 'Same Zone',          type: 'bool' },
    { key: 'event_type_match',     label: 'Type Match',         type: 'bool' },
    { key: 'category_match',       label: 'Category Match',     type: 'bool' },
    { key: 'severity_difference',  label: 'Severity Δ',         type: 'num' },
    { key: 'time_difference_minutes', label: 'Time Δ (min)',    type: 'num' },
  ];

  grid.innerHTML = fields.map(f => {
    const v = exp[f.key];
    if (v === undefined || v === null) return '';
    let iconClass = 'exp-neutral';
    let iconText  = '—';
    let valStr    = '—';

    if (f.type === 'bool') {
      iconClass = v ? 'exp-true' : 'exp-false';
      iconText  = v ? '✓' : '✗';
      valStr    = v ? 'Yes' : 'No';
    } else if (f.type === 'num') {
      valStr    = typeof v === 'number' ? v.toFixed(2) : String(v);
      iconText  = '#';
    }

    return `
      <div class="explanation-item">
        <div class="exp-icon ${iconClass}">${iconText}</div>
        <span class="exp-label">${f.label}</span>
        <span class="exp-value">${valStr}</span>
      </div>`;
  }).join('');

  const reasonEl = document.getElementById('explanation-reason');
  reasonEl.textContent = exp.reason ? `"${exp.reason}"` : '';
}

// ─── Alert Lookup ─────────────────────────────────────────
document.getElementById('lookup-btn').addEventListener('click', async () => {
  const input   = document.getElementById('lookup-id-input');
  const alertId = parseInt(input.value, 10);
  if (!alertId || alertId < 1) {
    toast('Enter a valid Alert ID', 'error');
    return;
  }

  const btn = document.getElementById('lookup-btn');
  btn.disabled = true;
  btn.textContent = 'Looking up…';

  try {
    const alert = await apiFetch(`/alerts/${alertId}`);
    renderLookupResult(alert);
  } catch (err) {
    toast(`Lookup failed: ${err.message}`, 'error');
    document.getElementById('lookup-result').classList.add('hidden');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg> Lookup Alert`;
  }
});

function renderLookupResult(a) {
  const container = document.getElementById('lookup-result');
  container.classList.remove('hidden');

  const fields = [
    { label: 'Alert ID',      value: a.alert_id },
    { label: 'Site Code',     value: a.site_code },
    { label: 'Zone',          value: a.zone_name },
    { label: 'Location',      value: a.location_name },
    { label: 'Priority',      value: a.priority },
    { label: 'Type',          value: a.incident_type },
    { label: 'Category',      value: a.incident_category },
    { label: 'Source',        value: a.source_type },
    { label: 'Occurred',      value: fmtDt(a.occurred_date) },
  ];

  container.innerHTML = fields.map(f => `
    <div class="lookup-field">
      <span class="lookup-field-label">${f.label}</span>
      <span class="lookup-field-value">${fmt(f.value)}</span>
    </div>`).join('');
}

// ─── Review Queue ─────────────────────────────────────────
async function loadReviewQueue() {
  const container = document.getElementById('review-list');
  container.innerHTML = '<div class="table-loading">Loading review queue…</div>';

  try {
    const data = await apiFetch(`/review-queue?status=${currentReviewStatus}`);
    document.getElementById('queue-count').textContent = data.total;
    document.getElementById('review-badge').textContent = currentReviewStatus === 'PENDING' ? data.total : '—';
    renderReviewList(data.items);
    updateLastUpdated();
  } catch (err) {
    container.innerHTML = `<div class="table-loading" style="color:var(--critical)">Error: ${err.message}</div>`;
    toast(`Failed to load review queue: ${err.message}`, 'error');
  }
}

function renderReviewList(items) {
  const container = document.getElementById('review-list');
  if (!items.length) {
    container.innerHTML = `
      <div class="empty-state">
        <svg class="empty-state-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11"/>
        </svg>
        <h3>Queue is empty</h3>
        <p>No items with status "${currentReviewStatus}"</p>
      </div>`;
    return;
  }

  container.innerHTML = items.map(item => {
    const exp = item.explanation || {};
    const scoreColor = item.score >= 0.9 ? 'var(--low)' : item.score >= 0.6 ? 'var(--medium)' : 'var(--critical)';

    return `
      <div class="review-card" data-id="${item.id}">
        <div class="review-card-header">
          <div class="review-card-ids">
            <div class="review-label">Alert ID</div>
            <div class="review-id-value">${fmt(item.alert_id)}</div>
            <div class="review-label" style="margin-top:6px">Candidate Incident</div>
            <div class="review-id-value" title="${item.candidate_incident_id}">${truncate(item.candidate_incident_id, 22)}</div>
          </div>
          <div class="review-score-section">
            <div class="review-label">Score</div>
            <div class="review-score-value" style="color:${scoreColor}">${(item.score * 100).toFixed(0)}%</div>
            <div style="margin-top:6px"><span class="status-badge status-${item.status}">${item.status}</span></div>
          </div>
        </div>

        <div class="review-card-body">
          <div class="review-prop">
            <div class="review-prop-label">Same Site</div>
            <div class="review-prop-value">${exp.same_site !== undefined ? (exp.same_site ? '✓ Yes' : '✗ No') : '—'}</div>
          </div>
          <div class="review-prop">
            <div class="review-prop-label">Same Zone</div>
            <div class="review-prop-value">${exp.same_zone !== undefined ? (exp.same_zone ? '✓ Yes' : '✗ No') : '—'}</div>
          </div>
          <div class="review-prop">
            <div class="review-prop-label">Time Δ</div>
            <div class="review-prop-value">${exp.time_difference_minutes !== undefined ? exp.time_difference_minutes.toFixed(1) + ' min' : '—'}</div>
          </div>
          <div class="review-prop">
            <div class="review-prop-label">Type Match</div>
            <div class="review-prop-value">${exp.event_type_match !== undefined ? (exp.event_type_match ? '✓ Yes' : '✗ No') : '—'}</div>
          </div>
          <div class="review-prop">
            <div class="review-prop-label">Category Match</div>
            <div class="review-prop-value">${exp.category_match !== undefined ? (exp.category_match ? '✓ Yes' : '✗ No') : '—'}</div>
          </div>
          <div class="review-prop">
            <div class="review-prop-label">Created</div>
            <div class="review-prop-value">${fmtDt(item.created_at)}</div>
          </div>
        </div>

        ${item.status === 'PENDING' ? `
        <div class="review-actions">
          <button class="btn btn-merge btn-sm resolve-btn" data-id="${item.id}" data-action="merge">
            ✓ Merge into Incident
          </button>
          <button class="btn btn-create btn-sm resolve-btn" data-id="${item.id}" data-action="create_new">
            + Create New
          </button>
        </div>` : `
        <div style="font-size:0.78rem;color:var(--text-muted);margin-top:4px">
          ${exp.reason ? `Reason: ${exp.reason}` : 'Resolved'}
        </div>`}
      </div>`;
  }).join('');

  // Attach resolve handlers
  container.querySelectorAll('.resolve-btn').forEach(btn => {
    btn.addEventListener('click', () => resolveReviewItem(parseInt(btn.dataset.id), btn.dataset.action));
  });
}

async function resolveReviewItem(itemId, action) {
  try {
    await apiFetch(`/review-queue/${itemId}/resolve`, {
      method: 'PATCH',
      body: JSON.stringify({ action, operator_id: 'dashboard-user' }),
    });
    toast(`Item ${itemId} resolved as ${action}`, 'success');
    loadReviewQueue();
  } catch (err) {
    toast(`Failed to resolve: ${err.message}`, 'error');
  }
}

// Review status filter chips
document.querySelectorAll('#review-status-filters .chip').forEach(chip => {
  chip.addEventListener('click', () => {
    document.querySelectorAll('#review-status-filters .chip').forEach(c => c.classList.remove('active'));
    chip.classList.add('active');
    currentReviewStatus = chip.dataset.status;
    loadReviewQueue();
  });
});

// ─── Init ─────────────────────────────────────────────────
(function init() {
  checkHealth();
  setInterval(checkHealth, 30_000);
  switchView('overview');
})();
