/** @jsx React.createElement */
/**
 * ICRE Dashboard — React Frontend
 * Uses React 18 via CDN + Babel standalone (no build step)
 * API: FastAPI backend at http://localhost:8000/api/v1
 */

const { useState, useEffect, useCallback, useRef, createContext, useContext } = React;

const API_BASE = 'http://localhost:8000/api/v1';

/* ─── API ────────────────────────────────────────────────── */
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

/* ─── Helpers ────────────────────────────────────────────── */
const fmt = (v, fallback = '—') => (v === null || v === undefined || v === '') ? fallback : v;

function fmtDt(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('en-GB', {
      day: '2-digit', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
    });
  } catch { return iso; }
}

function fmtDuration(start, end) {
  if (!start || !end) return '—';
  const ms = new Date(end) - new Date(start);
  if (isNaN(ms) || ms < 0) return '—';
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${sec}s`;
  return `${sec}s`;
}

function truncate(str, n = 16) {
  if (!str) return '—';
  return str.length > n ? str.slice(0, n) + '…' : str;
}

function pct(val) {
  const n = parseFloat(val);
  return isNaN(n) ? '—' : (n * 100).toFixed(1) + '%';
}

function severityClass(sev) {
  const s = (sev || 'info').toLowerCase();
  return `badge badge-${s}`;
}

/* ─── Toast Context ──────────────────────────────────────── */
const ToastCtx = createContext(null);

function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const idRef = useRef(0);

  const addToast = useCallback((message, type = 'info') => {
    const id = ++idRef.current;
    setToasts(prev => [...prev, { id, message, type }]);
    setTimeout(() => {
      setToasts(prev => prev.map(t => t.id === id ? { ...t, exiting: true } : t));
      setTimeout(() => setToasts(prev => prev.filter(t => t.id !== id)), 350);
    }, 3500);
  }, []);

  return React.createElement(ToastCtx.Provider, { value: addToast },
    children,
    React.createElement('div', { className: 'toast-container' },
      toasts.map(t =>
        React.createElement('div', {
          key: t.id,
          className: `toast toast-${t.type}${t.exiting ? ' exiting' : ''}`,
        },
          React.createElement('span', { className: 'toast-dot' }),
          t.message,
        )
      )
    )
  );
}
const useToast = () => useContext(ToastCtx);

/* ─── Icons ──────────────────────────────────────────────── */
const Icon = ({ d, size = 18, ...props }) =>
  React.createElement('svg', {
    viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
    strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round',
    width: size, height: size, ...props,
  },
    React.createElement('path', { d })
  );

const Icons = {
  Grid: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 17, height: 17 },
    React.createElement('rect', { x: 3, y: 3, width: 7, height: 7, rx: 1 }),
    React.createElement('rect', { x: 14, y: 3, width: 7, height: 7, rx: 1 }),
    React.createElement('rect', { x: 3, y: 14, width: 7, height: 7, rx: 1 }),
    React.createElement('rect', { x: 14, y: 14, width: 7, height: 7, rx: 1 }),
  ),
  Alert: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 17, height: 17 },
    React.createElement('path', { d: 'M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z' }),
    React.createElement('line', { x1: 12, y1: 9, x2: 12, y2: 13 }),
    React.createElement('line', { x1: 12, y1: 17, x2: 12.01, y2: 17 }),
  ),
  Bell: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 17, height: 17 },
    React.createElement('path', { d: 'M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9' }),
    React.createElement('path', { d: 'M13.73 21a2 2 0 01-3.46 0' }),
  ),
  Check: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 17, height: 17 },
    React.createElement('path', { d: 'M9 11l3 3L22 4' }),
    React.createElement('path', { d: 'M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11' }),
  ),
  Refresh: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 16, height: 16 },
    React.createElement('polyline', { points: '23 4 23 10 17 10' }),
    React.createElement('polyline', { points: '1 20 1 14 7 14' }),
    React.createElement('path', { d: 'M3.51 9a9 9 0 0114.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0020.49 15' }),
  ),
  Search: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 15, height: 15 },
    React.createElement('circle', { cx: 11, cy: 11, r: 8 }),
    React.createElement('line', { x1: 21, y1: 21, x2: 16.65, y2: 16.65 }),
  ),
  Play: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 15, height: 15 },
    React.createElement('polygon', { points: '5 3 19 12 5 21 5 3' }),
  ),
  X: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 16, height: 16 },
    React.createElement('line', { x1: 18, y1: 6, x2: 6, y2: 18 }),
    React.createElement('line', { x1: 6, y1: 6, x2: 18, y2: 18 }),
  ),
  Layers: () => React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 20, height: 20 },
    React.createElement('path', { d: 'M12 2L2 7l10 5 10-5-10-5z' }),
    React.createElement('path', { d: 'M2 17l10 5 10-5' }),
    React.createElement('path', { d: 'M2 12l10 5 10-5' }),
  ),
};

/* ─── Health Hook ────────────────────────────────────────── */
function useHealth() {
  const [status, setStatus] = useState('connecting');
  const check = useCallback(async () => {
    try {
      const d = await apiFetch('/health');
      setStatus(d.status === 'ok' ? 'healthy' : 'error');
    } catch {
      setStatus('error');
    }
  }, []);

  useEffect(() => {
    check();
    const t = setInterval(check, 30000);
    return () => clearInterval(t);
  }, [check]);

  return status;
}

/* ─── SIDEBAR ────────────────────────────────────────────── */
function Sidebar({ view, onNav, health, incidentCount, pendingCount, open }) {
  const navItem = (key, label, IconComp, badge) =>
    React.createElement('button', {
      key,
      className: `nav-item${view === key ? ' active' : ''}`,
      onClick: () => onNav(key),
      id: `nav-${key}`,
    },
      React.createElement(IconComp),
      React.createElement('span', { className: 'nav-label' }, label),
      badge != null && React.createElement('span', {
        className: `nav-badge${key === 'review' && pendingCount > 0 ? ' danger' : ''}`,
      }, badge),
    );

  return React.createElement('aside', { className: `sidebar${open ? ' open' : ''}` },
    /* Brand */
    React.createElement('div', { className: 'sidebar-brand' },
      React.createElement('div', { className: 'brand-icon' },
        React.createElement(Icons.Layers),
      ),
      React.createElement('div', { className: 'brand-text' },
        React.createElement('div', { className: 'brand-name' }, 'ICRE'),
        React.createElement('div', { className: 'brand-sub' }, 'Correlation Engine'),
      ),
    ),
    /* Nav */
    React.createElement('nav', { className: 'sidebar-nav' },
      React.createElement('div', { className: 'nav-section-label' }, 'Monitor'),
      navItem('overview', 'Overview', Icons.Grid),
      navItem('incidents', 'Incidents', Icons.Alert,
        incidentCount != null ? incidentCount : '—',
      ),
      React.createElement('div', { className: 'nav-section-label' }, 'Operations'),
      navItem('process', 'Process Alert', Icons.Bell),
      navItem('review', 'Review Queue', Icons.Check,
        pendingCount != null ? pendingCount : '—',
      ),
    ),
    /* Footer */
    React.createElement('div', { className: 'sidebar-footer' },
      React.createElement('div', { className: 'health-row' },
        React.createElement('div', { className: `health-dot ${health}` }),
        React.createElement('span', { className: 'health-label' },
          health === 'healthy' ? 'API Healthy'
          : health === 'error'  ? 'API Offline'
          : 'Connecting…'
        ),
      ),
      React.createElement('div', { className: 'api-url' }, 'localhost:8000'),
    ),
  );
}

/* ─── TOPBAR ─────────────────────────────────────────────── */
function Topbar({ title, onRefresh, lastUpdated, onMenuToggle }) {
  return React.createElement('header', { className: 'topbar' },
    React.createElement('div', { className: 'topbar-left' },
      React.createElement('button', {
        className: 'btn btn-ghost btn-sm',
        onClick: onMenuToggle,
        style: { padding: '7px', display: 'none' }, // shown via media query via JS
        id: 'menu-toggle',
      },
        React.createElement(Icons.Refresh),
      ),
      React.createElement('h1', { className: 'page-title' }, title),
    ),
    React.createElement('div', { className: 'topbar-right' },
      React.createElement('span', { className: 'last-updated' }, lastUpdated),
      React.createElement('button', {
        className: 'btn btn-ghost btn-sm',
        onClick: onRefresh,
        id: 'refresh-btn',
      },
        React.createElement(Icons.Refresh),
        'Refresh',
      ),
    ),
  );
}

/* ─── OVERVIEW VIEW ──────────────────────────────────────── */
function OverviewView({ onIncidentClick }) {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const toast = useToast();
  const ringRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const d = await apiFetch('/incidents/summary');
      setSummary(d);
    } catch (err) {
      toast(`Overview error: ${err.message}`, 'error');
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => { load(); }, [load]);

  // Animate ring after mount
  useEffect(() => {
    if (!summary || !ringRef.current) return;
    const rate = parseFloat(summary.reduction_rate) || 0;
    const circumference = 150.8;
    ringRef.current.style.strokeDashoffset = (circumference - rate * circumference).toString();
  }, [summary]);

  const statCards = [
    {
      id: 'alerts', label: 'Total Alerts', value: summary?.total_alerts_processed,
      iconClass: 'icon-alerts',
      icon: React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 21, height: 21 },
        React.createElement('path', { d: 'M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9' }),
        React.createElement('path', { d: 'M13.73 21a2 2 0 01-3.46 0' }),
      ),
    },
    {
      id: 'incidents', label: 'Total Incidents', value: summary?.total_incidents,
      iconClass: 'icon-incidents',
      icon: React.createElement(Icons.Alert),
    },
    {
      id: 'merged', label: 'Alerts Merged', value: summary?.alerts_merged,
      iconClass: 'icon-merged',
      icon: React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 21, height: 21 },
        React.createElement('circle', { cx: 18, cy: 18, r: 3 }),
        React.createElement('circle', { cx: 6, cy: 6, r: 3 }),
        React.createElement('path', { d: 'M13 6h3a2 2 0 012 2v7' }),
        React.createElement('line', { x1: 6, y1: 9, x2: 6, y2: 21 }),
      ),
    },
    {
      id: 'reduction', label: 'Reduction Rate', value: summary ? pct(summary.reduction_rate) : null,
      iconClass: 'icon-reduction', highlight: true,
      icon: React.createElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, width: 21, height: 21 },
        React.createElement('polyline', { points: '22 7 13.5 15.5 8.5 10.5 2 17' }),
        React.createElement('polyline', { points: '16 7 22 7 22 13' }),
      ),
    },
  ];

  const sourceColors = {
    access: 'linear-gradient(90deg,#6366f1,#818cf8)',
    cctv:   'linear-gradient(90deg,#38bdf8,#60d8fc)',
    sensor: 'linear-gradient(90deg,#22c55e,#4ade80)',
    legacy: 'linear-gradient(90deg,#555c72,#6b7280)',
  };

  const sourceEntries = summary?.source_type_breakdown
    ? Object.entries(summary.source_type_breakdown).sort((a,b) => b[1]-a[1])
    : [];
  const maxSource = sourceEntries[0]?.[1] || 1;

  return React.createElement('div', { className: 'view-container' },
    /* Stat row */
    React.createElement('div', { className: 'stats-grid' },
      statCards.map(c =>
        React.createElement('div', { key: c.id, className: `stat-card${c.highlight ? ' highlight' : ''}` },
          React.createElement('div', { className: `stat-icon-wrap ${c.iconClass}` }, c.icon),
          React.createElement('div', { className: 'stat-body' },
            React.createElement('div', { className: 'stat-value', id: `sv-${c.id}` },
              loading ? React.createElement('div', { className: 'skeleton-line', style:{ width:'70px', height:'28px', marginBottom:0 } })
                : (c.value != null ? c.value.toLocaleString?.() ?? c.value : '—')
            ),
            React.createElement('div', { className: 'stat-label' }, c.label),
          ),
          c.highlight && React.createElement('div', { className: 'reduction-ring' },
            React.createElement('svg', { viewBox: '0 0 60 60', className: 'ring-svg' },
              React.createElement('circle', { cx: 30, cy: 30, r: 24, className: 'ring-bg' }),
              React.createElement('circle', { cx: 30, cy: 30, r: 24, className: 'ring-fill', ref: ringRef }),
            ),
          ),
        )
      )
    ),
    /* Dashboard grid */
    React.createElement('div', { className: 'dashboard-grid' },
      /* Source breakdown */
      React.createElement('div', { className: 'card' },
        React.createElement('div', { className: 'card-header' },
          React.createElement('span', { className: 'card-title' }, 'Alert Sources'),
          React.createElement('span', { className: 'live-badge' }, 'Live'),
        ),
        React.createElement('div', { className: 'source-bars' },
          loading
            ? [1,2,3].map(i => React.createElement('div', { key: i, className: 'skeleton-line' }))
            : sourceEntries.length === 0
              ? React.createElement('p', { style:{color:'var(--text-muted)',fontSize:'0.8rem'} }, 'No source data.')
              : sourceEntries.map(([src, count]) =>
                  React.createElement('div', { key: src, className: 'source-bar-item' },
                    React.createElement('div', { className: 'source-bar-meta' },
                      React.createElement('span', { className: 'source-bar-name' }, src),
                      React.createElement('span', { className: 'source-bar-count' }, count.toLocaleString()),
                    ),
                    React.createElement('div', { className: 'source-bar-track' },
                      React.createElement('div', {
                        className: 'source-bar-fill',
                        style: {
                          width: ((count / maxSource) * 100).toFixed(1) + '%',
                          background: sourceColors[src.toLowerCase()] || 'linear-gradient(90deg,#f97316,#fb923c)',
                        },
                      }),
                    ),
                  )
                )
        ),
      ),
      /* Top incidents */
      React.createElement('div', { className: 'card' },
        React.createElement('div', { className: 'card-header' },
          React.createElement('span', { className: 'card-title' }, 'Top Incidents by Alert Count'),
        ),
        React.createElement('div', { className: 'top-incidents-list' },
          loading
            ? [1,2,3,4,5].map(i => React.createElement('div', { key: i, className: 'skeleton-line', style:{margin:'10px 22px'} }))
            : !summary?.top_incidents?.length
              ? React.createElement('div', { className: 'empty-state', style:{padding:'32px'} },
                  React.createElement('p', null, 'No incident data yet.'),
                )
              : summary.top_incidents.map((inc, i) =>
                  React.createElement('div', {
                    key: inc.incident_id,
                    className: 'top-incident-row',
                    onClick: () => onIncidentClick(inc.incident_id),
                    role: 'button',
                    tabIndex: 0,
                  },
                    React.createElement('div', {
                      className: `top-rank${i===0?' gold':i===1?' silver':i===2?' bronze':''}`,
                    }, i + 1),
                    React.createElement('div', { className: 'top-info' },
                      React.createElement('div', { className: 'top-id', title: inc.incident_id }, truncate(inc.incident_id, 22)),
                      React.createElement('div', { className: 'top-site' }, fmt(inc.site_code)),
                    ),
                    React.createElement('div', { className: 'top-alert-count' },
                      React.createElement('strong', null, inc.alerts_count),
                      ' alerts',
                    ),
                  )
                )
        ),
      ),
    ),
  );
}

/* ─── INCIDENTS VIEW ─────────────────────────────────────── */
function IncidentsView({ onDetail, refreshTrigger, onCountChange }) {
  const [incidents, setIncidents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [severity, setSeverity] = useState('all');
  const [search, setSearch] = useState('');
  const toast = useToast();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const d = await apiFetch('/incidents');
      setIncidents(d);
      onCountChange(d.length);
    } catch (err) {
      toast(`Incidents error: ${err.message}`, 'error');
    } finally {
      setLoading(false);
    }
  }, [toast, onCountChange]);

  useEffect(() => { load(); }, [load, refreshTrigger]);

  const filtered = incidents.filter(inc => {
    if (severity !== 'all' && inc.severity?.toLowerCase() !== severity) return false;
    if (search) {
      const q = search.toLowerCase();
      return inc.id?.toLowerCase().includes(q)
        || inc.site_code?.toLowerCase().includes(q)
        || inc.severity?.toLowerCase().includes(q);
    }
    return true;
  });

  const severities = ['all','critical','high','medium','low','info'];

  return React.createElement('div', { className: 'view-container' },
    React.createElement('div', { className: 'view-toolbar' },
      React.createElement('div', { className: 'search-box' },
        React.createElement(Icons.Search),
        React.createElement('input', {
          type: 'text',
          placeholder: 'Filter by ID, site, severity…',
          value: search,
          onChange: e => setSearch(e.target.value),
          id: 'incident-search',
        }),
      ),
      React.createElement('div', { className: 'chips-group', id: 'severity-filters' },
        severities.map(s =>
          React.createElement('button', {
            key: s,
            className: `chip${severity === s ? ' active' : ''}${s !== 'all' ? ` c-${s}` : ''}`,
            onClick: () => setSeverity(s),
            'data-severity': s,
          }, s.charAt(0).toUpperCase() + s.slice(1))
        )
      ),
    ),
    React.createElement('div', { className: 'table-wrapper' },
      React.createElement('table', { className: 'data-table', id: 'incidents-table' },
        React.createElement('thead', null,
          React.createElement('tr', null,
            ['ID', 'Site', 'Severity', 'Start', 'End', 'Duration', ''].map(h =>
              React.createElement('th', { key: h }, h)
            )
          )
        ),
        React.createElement('tbody', { id: 'incidents-tbody' },
          loading
            ? React.createElement('tr', null,
                React.createElement('td', { colSpan: 7, className: 'table-empty' },
                  React.createElement('div', { className: 'spinner' }),
                )
              )
            : filtered.length === 0
              ? React.createElement('tr', null,
                  React.createElement('td', { colSpan: 7, className: 'table-empty' }, 'No incidents match your filters.')
                )
              : filtered.map(inc =>
                  React.createElement('tr', {
                    key: inc.id,
                    onClick: () => onDetail(inc.id),
                    'data-id': inc.id,
                  },
                    React.createElement('td', null,
                      React.createElement('span', { className: 'id-chip', title: inc.id }, truncate(inc.id, 14)),
                    ),
                    React.createElement('td', null,
                      React.createElement('strong', null, fmt(inc.site_code)),
                    ),
                    React.createElement('td', null,
                      React.createElement('span', { className: severityClass(inc.severity) }, fmt(inc.severity, 'info')),
                    ),
                    React.createElement('td', { className: 'mono', style:{fontSize:'0.75rem'} }, fmtDt(inc.start_time)),
                    React.createElement('td', { className: 'mono', style:{fontSize:'0.75rem'} }, fmtDt(inc.end_time)),
                    React.createElement('td', { style:{color:'var(--text-secondary)'} }, fmtDuration(inc.start_time, inc.end_time)),
                    React.createElement('td', null,
                      React.createElement('button', {
                        className: 'btn btn-ghost btn-sm',
                        onClick: e => { e.stopPropagation(); onDetail(inc.id); },
                        'data-id': inc.id,
                      }, 'View'),
                    ),
                  )
                )
        )
      )
    )
  );
}

/* ─── INCIDENT DETAIL DRAWER ─────────────────────────────── */
function IncidentDrawer({ incidentId, onClose }) {
  const [data, setData] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [timeline, setTimeline] = useState(null);
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  useEffect(() => {
    if (!incidentId) return;
    setLoading(true);
    setData(null);
    Promise.all([
      apiFetch(`/incidents/${incidentId}`),
      apiFetch(`/incidents/${incidentId}/alerts`).catch(() => []),
      apiFetch(`/incidents/${incidentId}/timeline`).catch(() => null),
    ]).then(([inc, al, tl]) => {
      setData(inc);
      setAlerts(al);
      setTimeline(tl);
    }).catch(err => {
      toast(`Detail error: ${err.message}`, 'error');
    }).finally(() => setLoading(false));
  }, [incidentId]);

  const timelineAlerts = timeline?.alerts || [];

  return React.createElement(React.Fragment, null,
    React.createElement('div', { className: 'drawer-overlay', onClick: onClose }),
    React.createElement('div', { className: 'drawer' },
      React.createElement('div', { className: 'drawer-header' },
        React.createElement('div', null,
          React.createElement('div', { className: 'drawer-title' },
            loading ? 'Loading…' : `Incident — ${truncate(data?.id, 22)}`
          ),
          !loading && data && React.createElement('div', { className: 'drawer-meta' },
            React.createElement('span', { className: severityClass(data.severity) }, fmt(data.severity,'info')),
            React.createElement('span', { style:{fontSize:'0.78rem',color:'var(--text-secondary)'} }, fmt(data.site_code)),
            React.createElement('span', { style:{fontSize:'0.78rem',color:'var(--text-muted)'} }, `${alerts.length} alert${alerts.length !== 1 ? 's' : ''}`),
          ),
        ),
        React.createElement('button', { className: 'close-btn', onClick: onClose },
          React.createElement(Icons.X),
        ),
      ),
      React.createElement('div', { className: 'drawer-body' },
        loading
          ? React.createElement('div', { className: 'spinner' })
          : React.createElement(React.Fragment, null,
              /* Details */
              React.createElement('div', { className: 'detail-section' },
                React.createElement('div', { className: 'detail-section-title' }, 'Incident Details'),
                React.createElement('div', { className: 'detail-props' },
                  [
                    { label: 'Incident ID', value: data?.id, mono: true },
                    { label: 'Site Code',   value: data?.site_code },
                    { label: 'Start',       value: fmtDt(data?.start_time), mono: true, small: true },
                    { label: 'End',         value: fmtDt(data?.end_time),   mono: true, small: true },
                    { label: 'Duration',    value: fmtDuration(data?.start_time, data?.end_time) },
                    { label: 'Created',     value: fmtDt(data?.created_at), mono: true, small: true },
                  ].map(p =>
                    React.createElement('div', { key: p.label, className: 'detail-prop' },
                      React.createElement('div', { className: 'detail-prop-label' }, p.label),
                      React.createElement('div', {
                        className: 'detail-prop-value',
                        style: {
                          ...(p.mono ? {fontFamily:'JetBrains Mono,monospace'} : {}),
                          ...(p.small ? {fontSize:'0.72rem'} : {}),
                        },
                        title: p.value,
                      }, truncate(String(p.value || '—'), 24)),
                    )
                  )
                ),
              ),
              /* Explanation */
              data?.explanation && React.createElement('div', { className: 'detail-section' },
                React.createElement('div', { className: 'detail-section-title' }, 'LLM Explanation'),
                React.createElement('div', { className: 'explanation-box' }, data.explanation),
              ),
              /* Timeline */
              timelineAlerts.length > 0 && React.createElement('div', { className: 'detail-section' },
                React.createElement('div', { className: 'detail-section-title' }, `Timeline (${timelineAlerts.length})`),
                React.createElement('div', { className: 'timeline' },
                  timelineAlerts.map((a, i) =>
                    React.createElement('div', { key: i, className: 'timeline-item' },
                      React.createElement('div', { className: 'timeline-dot' }),
                      React.createElement('div', { className: 'timeline-content' },
                        React.createElement('div', { className: 'timeline-ts' }, fmtDt(a.timestamp)),
                        React.createElement('div', { className: 'timeline-type' },
                          `${fmt(a.incident_type,'–')} — ${fmt(a.incident_category,'–')}`
                        ),
                        React.createElement('div', { className: 'timeline-zone' },
                          [a.zone_name, a.site_code].filter(Boolean).join(' · ')
                        ),
                      ),
                    )
                  )
                ),
              ),
              /* Alerts */
              alerts.length > 0 && React.createElement('div', { className: 'detail-section' },
                React.createElement('div', { className: 'detail-section-title' }, `Mapped Alerts (${alerts.length})`),
                alerts.map((a, i) =>
                  React.createElement('div', { key: i, className: 'alert-card' },
                    React.createElement('div', { className: 'alert-card-header' },
                      React.createElement('span', { className: 'alert-card-id' }, `#${a.alert_id}`),
                      React.createElement('span', { className: severityClass(a.priority) }, fmt(a.priority, 'info')),
                    ),
                    React.createElement('div', { className: 'alert-card-fields' },
                      [
                        { label: 'Type',     value: a.incident_type },
                        { label: 'Category', value: a.incident_category },
                        { label: 'Zone',     value: a.zone_name },
                        { label: 'Location', value: a.location_name },
                        { label: 'Source',   value: a.source_type },
                        { label: 'Date',     value: fmtDt(a.occurred_date) },
                      ].map(f =>
                        React.createElement('div', { key: f.label, className: 'alert-field' },
                          React.createElement('span', { className: 'alert-field-label' }, f.label),
                          React.createElement('span', { className: 'alert-field-value' }, fmt(f.value)),
                        )
                      )
                    ),
                  )
                )
              )
            )
      ),
    ),
  );
}

/* ─── PROCESS ALERT VIEW ─────────────────────────────────── */
function ProcessView() {
  const [alertId, setAlertId] = useState('');
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [lookupId, setLookupId] = useState('');
  const [lookupResult, setLookupResult] = useState(null);
  const [lookupLoading, setLookupLoading] = useState(false);
  const scoreBarRef = useRef(null);
  const scoreThreshRef = useRef(null);
  const toast = useToast();

  useEffect(() => {
    if (!result || !scoreBarRef.current) return;
    const score = Math.min(1, Math.max(0, result.score || 0));
    const thresh = Math.min(1, Math.max(0, result.threshold || 0.75));
    requestAnimationFrame(() => {
      scoreBarRef.current.style.width = (score * 100).toFixed(1) + '%';
      if (scoreThreshRef.current) scoreThreshRef.current.style.left = (thresh * 100).toFixed(1) + '%';
      const colors = { merge: 'linear-gradient(90deg,#22c55e,#4ade80)', create: 'linear-gradient(90deg,#6366f1,#818cf8)', review: 'linear-gradient(90deg,#f97316,#fb923c)' };
      scoreBarRef.current.style.background = colors[result.decision] || colors.create;
    });
  }, [result]);

  async function handleProcess() {
    const id = parseInt(alertId, 10);
    if (!id || id < 1) { toast('Enter a valid Alert ID', 'error'); return; }
    setLoading(true);
    setResult(null);
    try {
      const r = await apiFetch('/alerts/process', {
        method: 'POST',
        body: JSON.stringify({ alert_id: id }),
      });
      setResult(r);
      toast(`Alert #${id} → ${r.decision.toUpperCase()}`, 'success');
    } catch (err) {
      toast(`Processing failed: ${err.message}`, 'error');
    } finally {
      setLoading(false);
    }
  }

  async function handleLookup() {
    const id = parseInt(lookupId, 10);
    if (!id || id < 1) { toast('Enter a valid Alert ID', 'error'); return; }
    setLookupLoading(true);
    setLookupResult(null);
    try {
      const r = await apiFetch(`/alerts/${id}`);
      setLookupResult(r);
    } catch (err) {
      toast(`Lookup failed: ${err.message}`, 'error');
    } finally {
      setLookupLoading(false);
    }
  }

  const expFields = [
    { key: 'same_site',               label: 'Same Site',    type: 'bool' },
    { key: 'same_zone',               label: 'Same Zone',    type: 'bool' },
    { key: 'event_type_match',        label: 'Type Match',   type: 'bool' },
    { key: 'category_match',          label: 'Cat. Match',   type: 'bool' },
    { key: 'severity_difference',     label: 'Severity Δ',   type: 'num' },
    { key: 'time_difference_minutes', label: 'Time Δ (min)', type: 'num' },
  ];

  return React.createElement('div', { className: 'view-container' },
    React.createElement('div', { className: 'process-layout' },
      /* Left: process card */
      React.createElement('div', { className: 'card' },
        React.createElement('div', { className: 'card-header' },
          React.createElement('span', { className: 'card-title' }, 'Run Correlation Engine'),
        ),
        React.createElement('div', { className: 'card-body' },
          React.createElement('p', { className: 'process-desc' },
            'Enter an alert ID to run it through the ICRE deterministic scoring pipeline. The engine will decide to ',
            React.createElement('strong', null, 'merge'),
            ', ',
            React.createElement('strong', null, 'review'),
            ', or ',
            React.createElement('strong', null, 'create'),
            ' a new incident.',
          ),
          React.createElement('div', { className: 'form-group' },
            React.createElement('label', { className: 'form-label', htmlFor: 'alert-id-input' }, 'Alert ID'),
            React.createElement('input', {
              id: 'alert-id-input',
              className: 'form-input',
              type: 'number',
              placeholder: 'e.g. 1042',
              min: 1,
              value: alertId,
              onChange: e => setAlertId(e.target.value),
              onKeyDown: e => e.key === 'Enter' && handleProcess(),
            }),
          ),
          React.createElement('button', {
            id: 'process-btn',
            className: 'btn btn-primary',
            onClick: handleProcess,
            disabled: loading,
          },
            loading
              ? React.createElement(React.Fragment, null,
                  React.createElement('span', { className: 'spinner spinner-sm', style:{borderTopColor:'rgba(255,255,255,0.8)'} }),
                  ' Processing…',
                )
              : React.createElement(React.Fragment, null, React.createElement(Icons.Play), 'Run Correlation')
          ),
          /* Result */
          result && React.createElement('div', { className: 'result-box' },
            React.createElement('div', { className: `result-decision-bar dec-${result.decision}` },
              result.decision === 'merge'  && '✓ ',
              result.decision === 'create' && '+ ',
              result.decision === 'review' && '⚠ ',
              result.decision.toUpperCase(),
            ),
            React.createElement('div', { className: 'result-meta' },
              React.createElement('div', { className: 'result-meta-item' },
                React.createElement('div', { className: 'result-meta-label' }, 'Alert ID'),
                React.createElement('div', { className: 'result-meta-value', id: 'res-alert-id' }, result.alert_id),
              ),
              React.createElement('div', { className: 'result-meta-item' },
                React.createElement('div', { className: 'result-meta-label' }, 'Incident ID'),
                React.createElement('div', { className: 'result-meta-value', id: 'res-incident-id' }, truncate(result.incident_id, 18)),
              ),
              React.createElement('div', { className: 'result-meta-item' },
                React.createElement('div', { className: 'result-meta-label' }, 'Score'),
                React.createElement('div', { className: 'result-meta-value', id: 'res-score' },
                  typeof result.score === 'number' ? result.score.toFixed(4) : '—'
                ),
              ),
              React.createElement('div', { className: 'result-meta-item' },
                React.createElement('div', { className: 'result-meta-label' }, 'Threshold'),
                React.createElement('div', { className: 'result-meta-value', id: 'res-threshold' },
                  typeof result.threshold === 'number' ? result.threshold.toFixed(2) : '—'
                ),
              ),
            ),
            React.createElement('div', { className: 'score-section' },
              React.createElement('div', { className: 'score-top' },
                React.createElement('span', null, 'Correlation Score'),
                React.createElement('span', { className: 'score-pct', id: 'score-bar-pct' },
                  ((result.score || 0) * 100).toFixed(1) + '%',
                ),
              ),
              React.createElement('div', { className: 'score-track' },
                React.createElement('div', { className: 'score-fill', ref: scoreBarRef, id: 'score-bar-fill', style:{width:'0%'} }),
                React.createElement('div', {
                  className: 'score-threshold',
                  ref: scoreThreshRef,
                  id: 'score-threshold-marker',
                  'data-label': `${((result.threshold||0.75)*100).toFixed(0)}% threshold`,
                  style:{left:'75%'},
                }),
              ),
            ),
            /* Explanation */
            result.explanation && Object.keys(result.explanation).length > 0 &&
              React.createElement('div', { className: 'exp-section' },
                React.createElement('div', { className: 'exp-title' }, 'Explanation'),
                React.createElement('div', { className: 'exp-grid', id: 'explanation-grid' },
                  expFields.map(f => {
                    const v = result.explanation[f.key];
                    if (v === undefined || v === null) return null;
                    const isBool = f.type === 'bool';
                    const iconClass = isBool ? (v ? 'exp-true' : 'exp-false') : 'exp-num';
                    const iconText  = isBool ? (v ? '✓' : '✗') : '#';
                    const valStr    = isBool ? (v ? 'Yes' : 'No') : (typeof v === 'number' ? v.toFixed(2) : String(v));
                    return React.createElement('div', { key: f.key, className: 'exp-item' },
                      React.createElement('div', { className: `exp-icon ${iconClass}` }, iconText),
                      React.createElement('span', { className: 'exp-label' }, f.label),
                      React.createElement('span', { className: 'exp-value' }, valStr),
                    );
                  })
                ),
                result.explanation.reason && React.createElement('div', { className: 'exp-reason', id: 'explanation-reason' },
                  `"${result.explanation.reason}"`
                ),
              ),
          ),
        ),
      ),
      /* Right: lookup card */
      React.createElement('div', { className: 'card' },
        React.createElement('div', { className: 'card-header' },
          React.createElement('span', { className: 'card-title' }, 'Alert Lookup'),
        ),
        React.createElement('div', { className: 'card-body' },
          React.createElement('div', { className: 'form-group' },
            React.createElement('label', { className: 'form-label', htmlFor: 'lookup-id-input' }, 'Alert ID'),
            React.createElement('input', {
              id: 'lookup-id-input',
              className: 'form-input',
              type: 'number',
              placeholder: 'e.g. 1042',
              min: 1,
              value: lookupId,
              onChange: e => setLookupId(e.target.value),
              onKeyDown: e => e.key === 'Enter' && handleLookup(),
            }),
          ),
          React.createElement('button', {
            id: 'lookup-btn',
            className: 'btn btn-secondary',
            onClick: handleLookup,
            disabled: lookupLoading,
            style:{marginBottom:'6px'},
          },
            lookupLoading
              ? React.createElement(React.Fragment, null,
                  React.createElement('span', { className: 'spinner spinner-sm' }),
                  ' Looking up…',
                )
              : React.createElement(React.Fragment, null, React.createElement(Icons.Search), 'Lookup Alert')
          ),
          lookupResult && React.createElement('div', { className: 'lookup-result', id: 'lookup-result' },
            [
              { key: 'Alert ID',   value: lookupResult.alert_id },
              { key: 'Site',       value: lookupResult.site_code },
              { key: 'Zone',       value: lookupResult.zone_name },
              { key: 'Location',   value: lookupResult.location_name },
              { key: 'Priority',   value: lookupResult.priority },
              { key: 'Type',       value: lookupResult.incident_type },
              { key: 'Category',   value: lookupResult.incident_category },
              { key: 'Source',     value: lookupResult.source_type },
              { key: 'Occurred',   value: fmtDt(lookupResult.occurred_date) },
            ].map(f =>
              React.createElement('div', { key: f.key, className: 'lookup-field' },
                React.createElement('span', { className: 'lookup-key' }, f.key),
                React.createElement('span', { className: 'lookup-val' }, fmt(f.value)),
              )
            )
          ),
        ),
      ),
    ),
  );
}

/* ─── REVIEW QUEUE VIEW ──────────────────────────────────── */
function ReviewView({ refreshTrigger, onPendingChange }) {
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [status, setStatus] = useState('PENDING');
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const d = await apiFetch(`/review-queue?status=${status}`);
      setItems(d.items);
      setTotal(d.total);
      if (status === 'PENDING') onPendingChange(d.total);
    } catch (err) {
      toast(`Review queue error: ${err.message}`, 'error');
    } finally {
      setLoading(false);
    }
  }, [status, toast, onPendingChange]);

  useEffect(() => { load(); }, [load, refreshTrigger]);

  async function resolve(itemId, action) {
    try {
      await apiFetch(`/review-queue/${itemId}/resolve`, {
        method: 'PATCH',
        body: JSON.stringify({ action, operator_id: 'dashboard-user' }),
      });
      toast(`Item ${itemId} → ${action}`, 'success');
      load();
    } catch (err) {
      toast(`Failed: ${err.message}`, 'error');
    }
  }

  const scoreColor = s => s >= 0.9 ? 'var(--low)' : s >= 0.6 ? 'var(--medium)' : 'var(--critical)';

  const boolVal = v => v === true
    ? React.createElement('span', { className: 'check-yes' }, '✓ Yes')
    : v === false
      ? React.createElement('span', { className: 'check-no' }, '✗ No')
      : '—';

  return React.createElement('div', { className: 'view-container' },
    React.createElement('div', { className: 'view-toolbar' },
      React.createElement('div', { className: 'chips-group', id: 'review-status-filters' },
        ['PENDING','RESOLVED','REJECTED'].map(s =>
          React.createElement('button', {
            key: s,
            className: `chip${status === s ? ' active' : ''}${s==='PENDING'?' c-warn':s==='RESOLVED'?' c-low':' c-critical'}`,
            onClick: () => setStatus(s),
            'data-status': s,
          }, s.charAt(0) + s.slice(1).toLowerCase())
        )
      ),
      React.createElement('div', { className: 'queue-count' },
        React.createElement('span', { id: 'queue-count' }, total), ' items',
      ),
    ),
    loading
      ? React.createElement('div', { className: 'spinner' })
      : items.length === 0
        ? React.createElement('div', { className: 'empty-state' },
            React.createElement('svg', { className: 'empty-state-icon', viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.5 },
              React.createElement('path', { d: 'M9 11l3 3L22 4' }),
              React.createElement('path', { d: 'M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11' }),
            ),
            React.createElement('h3', null, 'Queue is empty'),
            React.createElement('p', null, `No ${status.toLowerCase()} items.`),
          )
        : React.createElement('div', { className: 'review-grid', id: 'review-list' },
            items.map(item => {
              const exp = item.explanation || {};
              return React.createElement('div', { key: item.id, className: 'review-card', 'data-id': item.id },
                React.createElement('div', { className: 'review-card-top' },
                  React.createElement('div', { className: 'review-ids' },
                    React.createElement('div', { className: 'review-label' }, 'Alert ID'),
                    React.createElement('div', { className: 'review-value' }, fmt(item.alert_id)),
                    React.createElement('div', { style:{marginTop:'10px'} },
                      React.createElement('div', { className: 'review-label' }, 'Candidate Incident'),
                      React.createElement('div', { className: 'review-value', title: item.candidate_incident_id }, truncate(item.candidate_incident_id, 24)),
                    ),
                    React.createElement('div', { style:{marginTop:'10px'} },
                      React.createElement('span', { className: `status-chip status-${item.status}` }, item.status),
                    ),
                  ),
                  React.createElement('div', { className: 'review-score-block' },
                    React.createElement('div', {
                      className: 'review-score-val',
                      style:{color: scoreColor(item.score)},
                    }, (item.score * 100).toFixed(0) + '%'),
                    React.createElement('div', { className: 'review-score-label' }, 'Score'),
                  ),
                ),
                React.createElement('div', { className: 'review-props' },
                  React.createElement('div', { className: 'review-prop' },
                    React.createElement('div', { className: 'review-prop-label' }, 'Same Site'),
                    React.createElement('div', { className: 'review-prop-value' }, boolVal(exp.same_site)),
                  ),
                  React.createElement('div', { className: 'review-prop' },
                    React.createElement('div', { className: 'review-prop-label' }, 'Same Zone'),
                    React.createElement('div', { className: 'review-prop-value' }, boolVal(exp.same_zone)),
                  ),
                  React.createElement('div', { className: 'review-prop' },
                    React.createElement('div', { className: 'review-prop-label' }, 'Type Match'),
                    React.createElement('div', { className: 'review-prop-value' }, boolVal(exp.event_type_match)),
                  ),
                  React.createElement('div', { className: 'review-prop', style:{borderRight:'none'} },
                    React.createElement('div', { className: 'review-prop-label' }, 'Cat. Match'),
                    React.createElement('div', { className: 'review-prop-value' }, boolVal(exp.category_match)),
                  ),
                  React.createElement('div', { className: 'review-prop', style:{borderRight:'none'} },
                    React.createElement('div', { className: 'review-prop-label' }, 'Time Δ (min)'),
                    React.createElement('div', { className: 'review-prop-value' },
                      exp.time_difference_minutes != null ? exp.time_difference_minutes.toFixed(1) : '—',
                    ),
                  ),
                  React.createElement('div', { className: 'review-prop', style:{borderRight:'none'} },
                    React.createElement('div', { className: 'review-prop-label' }, 'Created'),
                    React.createElement('div', { className: 'review-prop-value', style:{fontSize:'0.7rem'} }, fmtDt(item.created_at)),
                  ),
                ),
                item.status === 'PENDING'
                  ? React.createElement('div', { className: 'review-actions' },
                      React.createElement('button', {
                        className: 'btn btn-merge btn-sm resolve-btn',
                        onClick: () => resolve(item.id, 'merge'),
                        'data-id': item.id, 'data-action': 'merge',
                      }, '✓ Merge'),
                      React.createElement('button', {
                        className: 'btn btn-create btn-sm resolve-btn',
                        onClick: () => resolve(item.id, 'create_new'),
                        'data-id': item.id, 'data-action': 'create_new',
                      }, '+ Create New'),
                    )
                  : React.createElement('div', { style:{padding:'12px 16px',fontSize:'0.76rem',color:'var(--text-muted)'} },
                      exp.reason ? `Reason: ${exp.reason}` : 'Resolved',
                    ),
              );
            })
          )
  );
}

/* ─── ROOT APP ───────────────────────────────────────────── */
function App() {
  const [view, setView] = useState('overview');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [detailId, setDetailId] = useState(null);
  const [lastUpdated, setLastUpdated] = useState('Never');
  const [refreshKey, setRefreshKey] = useState(0);
  const [incidentCount, setIncidentCount] = useState(null);
  const [pendingCount, setPendingCount] = useState(null);
  const health = useHealth();

  const viewTitles = {
    overview: 'Overview',
    incidents: 'Incidents',
    process: 'Process Alert',
    review: 'Review Queue',
  };

  function handleNav(v) {
    setView(v);
    setSidebarOpen(false);
  }

  function handleRefresh() {
    setRefreshKey(k => k + 1);
    setLastUpdated('Updated ' + new Date().toLocaleTimeString('en-GB'));
  }

  function openDetail(id) {
    setDetailId(id);
    if (view !== 'incidents') setView('incidents');
  }

  const handleIncidentClick = useCallback((id) => {
    setDetailId(id);
    setView('incidents');
  }, []);

  const handleCountChange = useCallback((n) => setIncidentCount(n), []);
  const handlePendingChange = useCallback((n) => setPendingCount(n), []);

  return React.createElement(React.Fragment, null,
    React.createElement('div', { className: 'app-layout' },
      React.createElement(Sidebar, {
        view, onNav: handleNav, health,
        incidentCount, pendingCount,
        open: sidebarOpen,
      }),
      React.createElement('div', { className: 'main-content' },
        React.createElement(Topbar, {
          title: viewTitles[view] || view,
          lastUpdated,
          onRefresh: handleRefresh,
          onMenuToggle: () => setSidebarOpen(o => !o),
        }),
        view === 'overview'  && React.createElement(OverviewView, { onIncidentClick: handleIncidentClick, refreshTrigger: refreshKey }),
        view === 'incidents' && React.createElement(IncidentsView, {
          onDetail: setDetailId,
          refreshTrigger: refreshKey,
          onCountChange: handleCountChange,
        }),
        view === 'process'   && React.createElement(ProcessView),
        view === 'review'    && React.createElement(ReviewView, {
          refreshTrigger: refreshKey,
          onPendingChange: handlePendingChange,
        }),
      ),
    ),
    /* Incident detail drawer */
    detailId && React.createElement(IncidentDrawer, {
      incidentId: detailId,
      onClose: () => setDetailId(null),
    }),
  );
}

/* ─── MOUNT ──────────────────────────────────────────────── */
const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(
  React.createElement(ToastProvider, null,
    React.createElement(App),
  )
);
