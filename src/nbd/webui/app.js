(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const ART_LABELS = { brief_html: 'Open brief ↗', result_csv: 'CSV table', report_json: 'report.json', workflow_json: 'workflow.json', card_json: 'card.json', result_json: 'result.json', science_json: 'Scientific packet', provenance_json: 'Input provenance' };
  const ART_ORDER = ['brief_html', 'result_csv', 'report_json', 'science_json', 'provenance_json', 'workflow_json', 'card_json', 'result_json'];
  const LEVEL_LABEL = { synthetic: 'Synthetic data', live: 'Live data', cache: 'Cached data', mixed: 'Mixed data', labelled: 'Labelled data', unverified: 'Unverified data' };
  const INPUT_LEVEL_LABEL = { live: 'Live', cache: 'Cache', synthetic: 'Synthetic', labelled: 'Label', unverified: 'Unverified' };

  const state = {
    system: null, layers: [], tools: [], layer: 'all', busy: false, probing: false,
    capabilities: [], winterShift: 260, probes: {}, runRecords: {}, runsByDemo: {}, currentRun: null, activeDemo: null,
  };
  const inspector = $('#inspector');

  // ------------------------------------------------------------------ helpers
  function fmtValue(value, digits) {
    const n = Number(value);
    if (!Number.isFinite(n)) return esc(value);
    const abs = Math.abs(n);
    let d = digits;
    if (d === undefined) d = abs >= 10000 ? 0 : abs >= 100 ? 1 : abs >= 1 ? 2 : 3;
    return n.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: d });
  }

  function fmtRuntime(seconds) {
    const n = Number(seconds);
    if (!Number.isFinite(n)) return '—';
    return `${n >= 10 ? n.toFixed(1) : n.toFixed(2)} s`;
  }

  function fmtWhen(iso) {
    try { return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); }
    catch (_) { return ''; }
  }

  function getDemo(id) { return (state.system?.demos || []).find((d) => d.id === id); }

  function summaryOf(run) {
    const total = run.checks ? run.checks.length : 7;
    return {
      run_id: run.run_id, demo: run.demo, company: run.company, short: run.short,
      all_passed: run.all_passed, checks_passed: run.checks_passed ?? 0, checks_total: total,
      runtime_s: run.runtime_s, data_level: run.data_level, created: run.created,
    };
  }

  function syncControls() {
    const runDisabled = state.busy;
    $$('#run-all-btn, [data-run], [data-run-now], #winter-scenario-shift').forEach((el) => { el.disabled = runDisabled; });
    $$('#probe-btn, #probe-hero-btn').forEach((el) => { el.disabled = state.busy || state.probing; });
    const total = state.system ? state.system.demos.length : 9;
    const runLabel = $('#run-all-btn .btn-label');
    if (runLabel) runLabel.textContent = state.busy ? 'Running workflows…' : `Run all ${total} workflows`;
    const heroProbe = $('#probe-hero-btn');
    if (heroProbe) heroProbe.textContent = state.probing ? 'Probing sources…' : 'Probe live sources';
    const probeBtn = $('#probe-btn');
    if (probeBtn) probeBtn.textContent = state.probing ? 'Probing…' : 'Probe live sources';
  }

  function setBusyUi(busy, text = '', progress = null) {
    const bar = $('#run-bar');
    const barText = $('#run-bar-text');
    const barProgress = $('#run-bar-progress');
    bar.hidden = !busy;
    if (busy) {
      barText.textContent = text || 'Running workflow…';
      if (progress == null) {
        barProgress.classList.add('is-indeterminate');
        barProgress.style.width = '';
      } else {
        barProgress.classList.remove('is-indeterminate');
        barProgress.style.width = `${Math.max(2, Math.min(100, Math.round(progress * 100)))}%`;
      }
    }
    syncControls();
  }

  function showFatal(err) {
    const main = $('#main');
    const banner = document.createElement('div');
    banner.className = 'wrap';
    banner.innerHTML = `<div class="fatal" role="alert">Could not reach the engine API. Start the server with <code>nbd serve</code>, then reload this page. <br>${esc(err.message || err)}</div>`;
    main.prepend(banner);
    $('#mode-chip-text').textContent = 'Offline';
    syncControls();
    const runAllBtn = $('#run-all-btn');
    if (runAllBtn) runAllBtn.disabled = true;
  }

  // ------------------------------------------------------------------ health
  function provLine(source, runId, when, level) {
    return `<small>source: ${esc(source || 'unlabelled')} · run: ${esc(runId || '—')} · ${esc(when || 'no timestamp')} · <span class="label-chip is-${esc(level || 'unverified')}">${esc(INPUT_LEVEL_LABEL[level] || LEVEL_LABEL[level] || level || 'unverified')}</span></small>`;
  }
  function renderHealth(data) {
    const h = data.health;
    const needs = data.sources.filter((x) => x.status === 'needs_key');
    const chip = $('#mode-chip');
    chip.classList.toggle('is-offline', !!h.offline);
    $('#mode-chip-text').textContent = h.offline ? 'Offline · fallback labelled' : 'Configured · not probed';
    $('#prov-strip').textContent = `Snapshot ${data.generated_at || 'no timestamp'} · source: GET /api/system · tools configured ${h.tools_ready}/${h.tools_total} (configured \u2260 probed live) · ${needs.length} source(s) need keys: ${needs.map((x) => x.id).join(', ') || 'none'} · cache files ${h.cache_files} · workflows ${h.workflows} · MCP tools ${h.mcp_tools} · runs on disk ${h.runs}`;
    $('#cock-workflow-count').textContent = `· ${h.workflows}`;
    $('#demo-count').textContent = `${h.workflows} workflows`;
    renderCockpit();
  }
  function renderCockpit() {
    const data = state.system; if (!data) return;
    const h = data.health;
    $('#cock-workflows').innerHTML = data.demos.map((d) => {
      const rec = state.runsByDemo[d.id];
      const badge = rec ? (rec.all_passed ? `${rec.checks_passed}/${rec.checks_total || 7} gates · ${esc(rec.data_level || '')}` : 'refused') : 'not run';
      return `<button type="button" class="cock-wf${state.activeDemo === d.id ? ' is-active' : ''}" data-cock-run="${esc(d.id)}"><span>${esc(d.short)}<br><small>${esc(d.tool)}</small></span><small>${esc(badge)}<br>run \u2192</small></button>`;
    }).join('');
    $('#cock-apis').innerHTML = data.sources.map((src) => {
      const probe = state.probes[src.probe];
      const st = probe ? `${probe.status}${probe.ms ? ` · ${probe.ms} ms` : ''} · probed` : (src.status === 'connected' ? 'configured · not probed' : `needs ${src.missing} · fallback labelled`);
      const lvl = probe?.status === 'ok' ? 'live' : src.status === 'connected' ? 'cache' : 'synthetic';
      return `<div class="cock-row"><span>${esc(src.name)}<br><small>${esc(src.source)}</small></span><small>${esc(st)}<br><span class="label-chip is-${lvl}">${lvl === 'live' ? 'Live' : lvl === 'cache' ? 'Cache/configured' : 'Synthetic fallback'}</span></small></div>`;
    }).join('') + `<p class="cock-note">Source: GET /api/system · snapshot ${esc(data.generated_at || '')} · probe button tests live endpoints; until then nothing here claims live.</p>`;
    const run = state.currentRun;
    const needs = data.sources.filter((x) => x.status === 'needs_key').length;
    const gateChips = run?.checks?.length ? run.checks.map((c) => `<span class="gate-chip ${c.passed ? 'is-pass' : 'is-fail'}" title="${esc(c.label)}: ${esc(c.detail)}">${esc(c.id)} ${c.passed ? '\u2713' : '\u2715'}</span>`).join('') : '<span class="cock-note">No run yet — gates render from the run record, never all-green by construction.</span>';
    $('#cock-gates').innerHTML = `<div class="gate-chips">${gateChips}</div>
      <div class="cock-row"><span>Tools configured</span><small>${h.tools_ready}/${h.tools_total} · snapshot ${esc(data.generated_at || '')}</small></div>
      <div class="cock-row"><span>Sources needing keys</span><small>${needs} of ${h.sources} · fallback is labelled, not hidden</small></div>
      <div class="cock-row"><span>Cache</span><small>${h.cache_files} file(s) · empty cache \u2192 synthetic, labelled</small></div>
      <div class="cock-row"><span>Operational approval</span><small>none · method evidence only</small></div>`;
    if (!run) { $('#cock-evidence').innerHTML = 'No run yet in this out dir. Run a workflow; KPIs appear only after G0\u2013G6 pass.'; $('#cock-compare').textContent = 'Run a workflow to compare computed scenarios. No interpolation.'; return; }
    if (!run.all_passed) {
      $('#cock-evidence').innerHTML = `<p><strong>Refused — no KPIs shown.</strong></p><p class="cock-note">${esc(run.refused || '')}</p>${provLine(run.data_source, run.run_id, run.created, run.data_level)}`;
      $('#cock-compare').textContent = 'Comparison withheld for a refused run.';
      return;
    }
    $('#cock-evidence').innerHTML = `<p class="cock-note">${esc(run.company)} · ${esc(run.problem || '')}</p>` +
      (run.kpis || []).slice(0, 4).map((k) => `<div class="cock-kpi"><span>${esc(k.key)}${provLine(k.source, k.run_id || run.run_id, run.created, run.data_level)}</span><b>${fmtValue(k.value)} ${esc(k.unit || '')}</b></div>`).join('') +
      (run.data_inputs || []).slice(0, 3).map((i) => `<div class="cock-row"><span>${esc(i.label || i.key)}</span><small>${esc(i.source || '')} · ${esc(run.created || '')} <span class="label-chip is-${esc(i.level)}">${esc(INPUT_LEVEL_LABEL[i.level] || i.level)}</span></small></div>`).join('');
    const surf = run.surface;
    $('#cock-compare').innerHTML = surf?.rows?.length
      ? `<p class="cock-note">${esc(surf.label || '')} · ${esc(surf.distinct_outcomes)} distinct outcomes · run ${esc(run.run_id)} · ${esc(run.created || '')} · <span class="label-chip is-${esc(run.data_level)}">${esc(LEVEL_LABEL[run.data_level] || run.data_level)}</span></p>` +
        surf.rows.map((r) => `<div class="cock-row"><span>${fmtValue(r[surf.param])} ${esc(surf.unit || '')}</span><small>${esc(scenarioRow(surf, r))}</small></div>`).join('') +
        '<p class="cock-note">Computed points only. No interpolation, no saving claim.</p>'
      : 'No sensitivity surface on this run.';
  }
  async function renderTwin() {
    const prov = $('#twin-prov');
    try {
      const res = await fetch('/api/twin/molde'); const t = await res.json();
      if (!t.available) { prov.textContent = `${t.detail} · label: unverified until built`; return; }
      const m = t.manifest;
      prov.innerHTML = `source: ${esc(m.source)} · OSM snapshot ${esc(m.source_timestamp_osm_base)} · fetched ${esc(m.fetched_date)} · graph ${esc(String(m.graph_hash).slice(0, 12))}\u2026 · ${esc(m.edges)} edges / ${esc(m.nodes)} nodes / ${esc(m.ferry_edges)} ferry · route ${(t.route_summary.distance_m / 1000).toFixed(2)} km · ${esc(m.licence)} ${esc(m.attribution)} · <span class="label-chip is-cache">Cache</span> scenario time, not a measured trip<br>route summary: ${(t.route_summary.distance_m/1000).toFixed(2)} km · ${(t.route_summary.duration_s/60).toFixed(1)} min scenario (drive+wait+ferry) · ferry ${(t.route_summary.ferry_m/1000).toFixed(2)} km on OSM way · wait = interval/2 assumption, timetable not connected`;
      const cv = $('#twin-canvas'), ctx = cv.getContext('2d');
      const [x0, y0, x1, y1] = m.view_bbox_wgs84;
      const px = (lon) => (lon - x0) / (x1 - x0) * cv.width;
      const py = (lat) => cv.height - (lat - y0) / (y1 - y0) * cv.height;
      ctx.fillStyle = '#081019'; ctx.fillRect(0, 0, cv.width, cv.height);
      ctx.strokeStyle = 'rgba(125,184,232,.55)'; ctx.lineWidth = 1;
      (t.coastline || []).forEach((w) => { ctx.beginPath(); (w.coords || []).forEach((c, i) => i ? ctx.lineTo(px(c[0]), py(c[1])) : ctx.moveTo(px(c[0]), py(c[1]))); ctx.stroke(); });
      (t.route.features || []).forEach((f) => {
        const ferry = String(f.properties?.role || '').includes('ferry');
        ctx.strokeStyle = ferry ? '#e0a458' : '#5fc98d'; ctx.lineWidth = ferry ? 3 : 2.5;
        const lines = f.geometry?.type === 'MultiLineString' ? f.geometry.coordinates
          : f.geometry?.type === 'LineString' ? [f.geometry.coordinates] : [];
        lines.forEach((line) => { ctx.beginPath();
          line.forEach((c, i) => i ? ctx.lineTo(px(c[0]), py(c[1])) : ctx.moveTo(px(c[0]), py(c[1]))); ctx.stroke(); });
      });
      ctx.font = '12px monospace';
      (t.route.features || []).filter((f) => f.geometry?.type === 'Point').forEach((f) => {
        const c = f.geometry.coordinates;
        ctx.fillStyle = '#eef2f7'; ctx.beginPath(); ctx.arc(px(c[0]), py(c[1]), 4, 0, 7); ctx.fill();
        ctx.fillText(f.properties?.name || f.properties?.role || '', Math.min(px(c[0]) + 8, cv.width - 90), py(c[1]) - 8);
      });
      ctx.fillStyle = '#e0a458'; ctx.fillText('ferry leg on OSM geometry', 12, cv.height - 12);
    } catch (err) { prov.textContent = `Twin unavailable: ${err.message} · label: unverified`; }
  }

  // -------------------------------------------------------------- architecture
  function renderPipeline(layers) {
    const pipeline = $('#pipeline');
    pipeline.innerHTML = layers.map((layer, i) => {
      const link = i ? '<div class="layer-link" aria-hidden="true"></div>' : '';
      return `${link}<button type="button" class="layer-node" data-layer="${esc(layer.id)}" aria-pressed="false" aria-label="${esc(layer.id)} ${esc(layer.name)}: ${layer.tool_count} tools. ${esc(layer.description)}">
        <span class="layer-node-top"><span class="layer-id">${esc(layer.id)}</span><span class="layer-count">${layer.tool_count} tools</span></span>
        <span class="layer-name">${esc(layer.name)}</span>
        <span class="layer-tagline">${esc(layer.tagline)}</span>
        <span class="layer-verb">${esc(layer.verb)}</span>
      </button>`;
    }).join('');
  }

  function renderFilters(layers) {
    const filters = $('#tool-filters');
    const all = state.tools.length;
    const items = [{ id: 'all', label: 'All tools', count: all }, ...layers.map((l) => ({ id: l.id, label: `${l.id} ${l.name}`, count: l.tool_count }))];
    filters.innerHTML = items.map((it) => `<button type="button" class="filter-btn${state.layer === it.id ? ' is-active' : ''}" data-filter="${esc(it.id)}" aria-pressed="${state.layer === it.id}">${esc(it.label)} <span>${it.count}</span></button>`).join('');
  }

  function setLayerFilter(layerId, scroll = false) {
    state.layer = layerId;
    $$('.layer-node').forEach((node) => {
      const on = node.dataset.layer === layerId;
      node.classList.toggle('is-active', on);
      node.setAttribute('aria-pressed', String(on));
    });
    $$('.filter-btn').forEach((btn) => {
      const on = btn.dataset.filter === layerId;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    renderTools();
    if (scroll) $('#tools').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // ------------------------------------------------------------------- tools
  function toolStatus(tool) {
    if (tool.status === 'connected') return `<span class="tool-status ok"><i></i>Connected</span>`;
    if (tool.status === 'needs_key') return `<span class="tool-status key" title="${esc(tool.note)}"><i></i>Needs key</span>`;
    return `<span class="tool-status extra"><i></i>Needs extra</span>`;
  }

  function toolCard(tool) {
    return `<article class="tool-card">
      <div class="tool-top"><span class="tool-kind">${esc(tool.kind)}</span>${toolStatus(tool)}</div>
      <h4>${esc(tool.name)}</h4>
      <p>${esc(tool.description)}</p>
      <div class="tool-foot"><code title="${esc(tool.code)}">${esc(tool.code)}</code>${tool.mcp ? '<span class="mcp-pill">MCP</span>' : ''}</div>
      ${tool.note ? `<span class="tool-note">${esc(tool.note)}</span>` : ''}
    </article>`;
  }

  function renderTools() {
    const host = $('#tool-groups');
    const layers = state.layers.filter((l) => state.layer === 'all' || l.id === state.layer);
    host.innerHTML = layers.map((layer) => {
      const members = state.tools.filter((t) => t.layer === layer.id);
      return `<section class="tool-group" aria-labelledby="tool-group-${esc(layer.id)}">
        <div class="tool-group-head">
          <div class="tool-group-title"><span class="group-id">${esc(layer.id)}</span><h3 id="tool-group-${esc(layer.id)}">${esc(layer.name)}</h3><span class="group-count">${members.length} tools · ${layer.ready_count} ready</span></div>
          <p>${esc(layer.description)}</p>
        </div>
        <div class="tool-grid">${members.map(toolCard).join('')}</div>
      </section>`;
    }).join('');
  }

  // --------------------------------------------------------------- capabilities
  const ACCESS_LABELS = {
    keyless_identified: 'Keyless / identified', registered_account: 'Account required',
    restricted_or_contract: 'Restricted / contract', local_software: 'Local software',
    licensed_software: 'Licensed software',
  };
  const INTEGRATION_LABELS = { connector_implemented: 'Connector implemented', candidate_only: 'Candidate only' };
  const VERIFICATION_LABELS = { official_documentation_reviewed: 'Official documentation reviewed', requires_independent_review: 'Independent review required' };

  function safeDocumentation(value) {
    try { const url = new URL(value); return url.protocol === 'https:' ? url.href : null; }
    catch (_) { return null; }
  }

  function fillCapabilityFilters() {
    const domains = [...new Set(state.capabilities.flatMap((c) => c.domains || []))].sort();
    const access = [...new Set(state.capabilities.map((c) => c.access))].sort();
    $('#cap-domain').innerHTML = '<option value="">All domains</option>' + domains.map((d) => `<option value="${esc(d)}">${esc(d)}</option>`).join('');
    $('#cap-access').innerHTML = '<option value="">All access types</option>' + access.map((a) => `<option value="${esc(a)}">${esc(ACCESS_LABELS[a] || a)}</option>`).join('');
  }

  function renderCapabilities() {
    const tokens = $('#cap-query').value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const domain = $('#cap-domain').value;
    const access = $('#cap-access').value;
    const integration = $('#cap-integration').value;
    const rows = state.capabilities.filter((c) => {
      const text = [c.id, c.name, c.purpose, c.limitations, c.licence, ...(c.domains || [])].join(' ').toLowerCase();
      return tokens.every((token) => text.includes(token)) && (!domain || (c.domains || []).includes(domain)) &&
        (!access || c.access === access) && (!integration || c.integration === integration);
    });
    const executable = rows.filter((c) => c.executable === true && c.integration === 'connector_implemented').length;
    $('#cap-summary').textContent = state.capabilities.length
      ? `${rows.length} of ${state.capabilities.length} resources · ${executable} implemented, ${rows.length - executable} candidate or unconfirmed`
      : 'Capability registry unavailable in this server response.';
    $('#cap-grid').innerHTML = rows.length ? rows.map((c) => {
      const implemented = c.executable === true && c.integration === 'connector_implemented';
      const url = safeDocumentation(c.documentation);
      return `<article class="cap-card">
        <div class="cap-card-head"><span class="cap-id">${esc(c.id)}</span>
          <span class="cap-state ${implemented ? 'implemented' : 'candidate'}">${esc(implemented ? INTEGRATION_LABELS.connector_implemented : INTEGRATION_LABELS[c.integration] || 'Unconfirmed')}</span></div>
        <h3>${esc(c.name)}</h3><p>${esc(c.purpose)}</p>
        <div class="cap-domains">${(c.domains || []).map((d) => `<span>${esc(d)}</span>`).join('')}</div>
        <dl><div><dt>Access</dt><dd>${esc(ACCESS_LABELS[c.access] || c.access)}</dd></div>
        <div><dt>Evidence status</dt><dd>${esc(VERIFICATION_LABELS[c.verification] || c.verification)}</dd></div>
        <div><dt>Licence</dt><dd>${esc(c.licence)}</dd></div></dl>
        <div class="cap-limit"><strong>Limitations</strong><p>${esc(c.limitations)}</p></div>
        ${url ? `<a class="cap-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Provider documentation ↗</a>` : ''}
      </article>`;
    }).join('') : '<p class="cap-empty">No matching resources. Clear a filter or try another search.</p>';
  }

  // ------------------------------------------------------------------- demos
  function badgeMarkup(rec, running) {
    if (running) return '<span class="demo-badge is-running"><span class="mini-spin" aria-hidden="true"></span>Running</span>';
    if (!rec) return '<span class="demo-badge">Not run</span>';
    if (rec.all_passed) {
      const total = rec.checks_total || 7;
      return `<span class="demo-badge is-pass">${esc(rec.checks_passed ?? total)}/${esc(total)} gates</span>`;
    }
    if (rec.error) return '<span class="demo-badge is-fail">Error</span>';
    return '<span class="demo-badge is-fail">Refused</span>';
  }

  function renderDemos(demos) {
    $('#demo-list').innerHTML = demos.map((d) => {
      const rec = state.runsByDemo[d.id];
      return `<article class="demo-card" data-demo="${esc(d.id)}">
        <div class="demo-top">
          <span class="demo-index">${String(d.index).padStart(2, '0')}</span>
          <span class="demo-company">${esc(d.short)}</span>
          <span class="badge-slot" data-badge-slot="${esc(d.id)}">${badgeMarkup(rec, false)}</span>
        </div>
        <h4>${esc(d.decision)}</h4>
        ${d.description ? `<p class="demo-desc">${esc(d.description)}</p>` : ''}
        <div class="demo-meta">
          <span class="verb-pill">${esc(d.verb)}</span>
          <code>${esc(d.tool)}</code>
          <span class="kpi-count">${d.kpis.length} KPIs</span>
        </div>
        ${d.id === 'vegvesen_winter' ? `<label class="winter-scenario" for="winter-scenario-shift">Experimental shift budget
          <select id="winter-scenario-shift" aria-label="Winter method scenario shift budget">
            ${[260,340,400].map((v) => `<option value="${v}"${v === state.winterShift ? ' selected' : ''}>${v} km${v === 260 ? ' (default)' : ''}</option>`).join('')}
          </select><small>Next individual run only. Simulated capacity comparison, not a field recommendation.</small></label>` : ''}
        <div class="demo-foot">
          <span class="demo-objective">${esc(d.objective)}</span>
          <button type="button" class="run-btn" data-run="${esc(d.id)}" aria-label="Run ${esc(d.short)} workflow">Run <span aria-hidden="true">→</span></button>
        </div>
      </article>`;
    }).join('');
    syncControls();
  }

  function updateDemoCard(demoId, rec) {
    const slot = document.querySelector(`[data-badge-slot="${demoId}"]`);
    if (slot) slot.innerHTML = badgeMarkup(rec, false);
  }

  function markCardRunning(demoId, running) {
    const card = document.querySelector(`.demo-card[data-demo="${demoId}"]`);
    if (card) card.classList.toggle('is-running', running);
    const slot = document.querySelector(`[data-badge-slot="${demoId}"]`);
    if (slot) slot.innerHTML = running ? badgeMarkup(null, true) : badgeMarkup(state.runsByDemo[demoId], false);
  }

  function markActiveCard(demoId) {
    state.activeDemo = demoId;
    $$('.demo-card').forEach((card) => card.classList.toggle('is-active', card.dataset.demo === demoId));
  }

  // --------------------------------------------------------------- inspector
  function renderInspectorIdle() {
    inspector.innerHTML = `<div class="inspector-idle">
      <p class="eyebrow light"><span aria-hidden="true"></span>Awaiting a run</p>
      <h3>No number<br>without a gate.</h3>
      <p>Choose a workflow and run it. The inspector shows the Decision Card, seven gate checks, sourced KPIs, the sensitivity surface and every artifact.</p>
      <dl class="inspector-facts">
        <div><dt>L5 policy</dt><dd>Report or refuse</dd></div>
        <div><dt>L6 output</dt><dd>Offline brief + CSV</dd></div>
        <div><dt>Provenance</dt><dd>Every KPI tagged</dd></div>
      </dl>
    </div>`;
  }

  function renderInspectorPreview(demoId) {
    const d = getDemo(demoId);
    if (!d) { renderInspectorIdle(); return; }
    const kpis = (d.kpis || []).map((k) => `<span class="chip">${esc(k)}</span>`).join('');
    const options = (d.options || []).map((o) => `<span class="chip">${esc(o)}</span>`).join('');
    const caps = (d.capabilities || []).map((c) => `<span class="chip">${esc(c)}</span>`).join('');
    inspector.innerHTML = `<div class="inspector-preview">
      <p class="eyebrow light"><span aria-hidden="true"></span>Workflow preview</p>
      <span class="run-company">${esc(d.short)}</span>
      <h3>${esc(d.decision)}</h3>
      <p class="inspector-lede">${esc(d.description || d.objective)}.</p>
      <dl class="preview-grid">
        <div><dt>Verb</dt><dd>${esc(d.verb)}</dd></div>
        <div><dt>Decider</dt><dd>${esc(d.decider)}</dd></div>
        <div><dt>Contract</dt><dd>${esc(d.contract)}</dd></div>
        <div><dt>Tool</dt><dd>${esc(d.tool)}</dd></div>
      </dl>
      ${caps ? `<div class="preview-block"><h4>Capabilities</h4><div class="chip-row">${caps}</div></div>` : ''}
      <div class="preview-block"><h4>Contract KPIs</h4><div class="chip-row">${kpis}</div></div>
      <div class="preview-block"><h4>Options</h4><div class="chip-row">${options}</div></div>
      <button type="button" class="btn btn-gold btn-wide" data-run-now="${esc(d.id)}">Run ${esc(d.tool)} <span aria-hidden="true">→</span></button>
      <p class="inspector-small">Runs offline with labelled synthetic data when live sources or cache are unavailable.</p>
    </div>`;
    syncControls();
  }

  function renderInspectorLoading(demo, title, sub) {
    inspector.innerHTML = `<div class="inspector-loading">
      <div class="loader" aria-hidden="true"></div>
      <p class="eyebrow light"><span aria-hidden="true"></span>Workflow in progress</p>
      <h3>${esc(title)}</h3>
      <p>${esc(sub)}</p>
      <ol class="loading-steps">
        <li>Compile Decision Card</li>
        <li>Load sources and fallbacks</li>
        <li>Run ${esc(demo.tool)}</li>
        <li>Check gates G0–G6</li>
        <li>Write report, CSV and brief</li>
      </ol>
    </div>`;
    window.requestAnimationFrame(() => { inspector.scrollTop = 0; });
  }

  function renderInspectorError(demo, err) {
    inspector.innerHTML = `<div class="inspector-preview">
      <p class="eyebrow light"><span aria-hidden="true"></span>Run failed</p>
      <span class="run-company">${esc(demo.short)}</span>
      <h3>The workflow did not complete.</h3>
      <div class="refusal"><strong>Engine error</strong><p>${esc(err.message || String(err))}</p></div>
      <button type="button" class="btn btn-gold btn-wide" data-run-now="${esc(demo.id)}">Try ${esc(demo.short)} again <span aria-hidden="true">→</span></button>
      <p class="inspector-small">No report or brief was written for this attempt.</p>
    </div>`;
    syncControls();
  }

  function artifactLinks(run) {
    const files = run.artifacts || {};
    return ART_ORDER.filter((key) => typeof run.run_id === 'string' && /^[a-zA-Z0-9_-]+$/.test(run.run_id)
      && files[key] === `/artifacts/${run.run_id}/${key.replace(/_(json|html|csv)$/, '.$1')}`).map((key) => {
      const cls = key === 'brief_html' ? 'artifact-link is-primary' : 'artifact-link';
      const dl = key === 'result_csv' ? ' download="result.csv"' : '';
      return `<a class="${cls}" href="${esc(files[key])}" target="_blank" rel="noopener"${dl}>${esc(ART_LABELS[key] || key)}</a>`;
    }).join('');
  }

  function renderScience(run) {
    const science = run.science;
    const integrity = run.science_integrity;
    const blocked = Array.isArray(science?.blocked_checks) ? science.blocked_checks.filter((v) => typeof v === 'string') : [];
    const failed = Array.isArray(integrity?.failed_checks) ? integrity.failed_checks.filter((v) => typeof v === 'string') : [];
    const hasPacket = Boolean(science?.packet_sha256);
    const status = integrity?.integrity_passed === true ? 'Hash checks passed'
      : integrity?.integrity_passed === false ? 'Integrity failed'
      : hasPacket ? 'Packet recorded; not rechecked yet' : 'No scientific packet';
    return `<section class="science-panel" aria-label="Scientific evidence status">
      <div class="science-top"><strong>Method evidence only</strong><span class="science-lock">Not operationally approved</span></div>
      <p>Passing method gates does not establish physical validity, independent approval or real-world savings.</p>
      <dl class="science-facts"><div><dt>Integrity</dt><dd>${esc(status)}</dd></div>
        <div><dt>Review</dt><dd>${science?.review_eligible === false ? 'Blocked' : 'Not established'}</dd></div>
        <div><dt>Inputs</dt><dd>${hasPacket ? 'Metadata, not raw input replay' : 'No bound input replay'}</dd></div>
        ${run.demo === 'vegvesen_winter' && typeof run.parameters?.shift_km === 'number' && Number.isFinite(run.parameters.shift_km) ? `<div><dt>Scenario</dt><dd>${fmtValue(run.parameters.shift_km)} km simulated shift budget</dd></div>` : ''}
      </dl>
      ${blocked.length ? `<ul class="science-checks">${blocked.map((check) => `<li>${esc(check.replaceAll('_', ' '))}</li>`).join('')}</ul>` : ''}
      ${failed.length ? `<p class="science-failed">Failed integrity checks: ${esc(failed.join(', '))}</p>` : ''}
      ${hasPacket ? `<details class="science-hashes"><summary>Packet and manifest SHA-256</summary><code>${esc(science.packet_sha256)}</code><code>${esc(science.manifest_sha256 || '')}</code></details>` : ''}
      ${hasPacket ? '<button type="button" class="link-btn" data-recheck-science>Recheck stored packet</button>' : ''}
    </section>`;
  }

  function scenarioRow(surface, row) {
    if (row.status === 'abstain' && row[surface.kpi] === null) return `Abstained: ${esc(row.reason || 'no feasible outcome')}`;
    let result = surface.kind === 'winner' ? esc(row[surface.kpi]) : `${fmtValue(row[surface.kpi])} ${esc(surface.kpi_unit || '')}`;
    if (surface.kind === 'winner' && typeof row.winner_cost_mnok_year === 'number' && Number.isFinite(row.winner_cost_mnok_year)) {
      result += ` · ${fmtValue(row.winner_cost_mnok_year)} MNOK/yr`;
    }
    return result;
  }

  function renderSurface(surface) {
    if (!surface || !Array.isArray(surface.rows) || !surface.rows.length) {
      return '<div class="run-section"><div class="run-section-head"><h4>Sensitivity sweep</h4><span>not available</span></div><p class="surface-label">No sensitivity grid was produced.</p></div>';
    }
    const rows = surface.rows;
    const numeric = surface.kind !== 'winner';
    const abstains = (r) => r.status === 'abstain' && r[surface.kpi] === null;
    const valid = rows.every((r) => typeof r[surface.param] === 'number' && Number.isFinite(r[surface.param]) &&
      (abstains(r) || (numeric ? typeof r[surface.kpi] === 'number' && Number.isFinite(r[surface.kpi]) : typeof r[surface.kpi] === 'string')));
    if (!valid) return '<div class="run-section"><h4>Sensitivity sweep unavailable</h4><p class="surface-label">Malformed or missing scenario outcomes.</p></div>';
    const selected = rows.findIndex((r) => !abstains(r));
    let plot = '';
    if (numeric && selected >= 0) {
      const xs = rows.map((r) => r[surface.param]);
      const ys = rows.filter((r) => !abstains(r)).map((r) => r[surface.kpi]);
      const xmin = Math.min(...xs), xmax = Math.max(...xs), ymin = Math.min(...ys), ymax = Math.max(...ys);
      const x = (v) => xmin === xmax ? 180 : 56 + 248 * ((v - xmin) / (xmax - xmin));
      const y = (v) => ymin === ymax ? 77 : 132 - 108 * ((v - ymin) / (ymax - ymin));
      const yTicks = ymin === ymax ? [ymin] : [ymin, (ymin + ymax) / 2, ymax];
      plot = `<svg class="scenario-plot" viewBox="0 0 330 163" role="img" aria-label="Computed scenario points with independent vertical and horizontal scales">
        ${yTicks.map((v) => `<line x1="56" x2="304" y1="${y(v)}" y2="${y(v)}" class="plot-grid"/><text x="49" y="${y(v) + 3}" text-anchor="end">${esc(fmtValue(v, 1))}</text>`).join('')}
        <line x1="56" x2="304" y1="132" y2="132" class="plot-axis"/>
        ${(xmin === xmax ? [xmin] : [xmin, xmax]).map((v) => `<text x="${x(v)}" y="150" text-anchor="middle">${esc(fmtValue(v))}</text>`).join('')}
        ${rows.map((r, i) => abstains(r) ? '' : `<circle data-plot-point="${i}" class="plot-point${i === selected ? ' is-selected' : ''}" cx="${x(r[surface.param])}" cy="${y(r[surface.kpi])}" r="5"><title>${esc(fmtValue(r[surface.param]))} ${esc(surface.unit)}: ${esc(fmtValue(r[surface.kpi]))} ${esc(surface.kpi_unit || '')}</title></circle>`).join('')}
      </svg><p class="plot-caption">${esc(surface.param)} (${esc(surface.unit || 'input')}) · ${esc(surface.kpi)} (${esc(surface.kpi_unit || 'value')}). Axis ranges are data-scaled; no interpolation.</p>`;
    }
    const overrides = Object.entries(surface.fixed_overrides || {}).map(([k,v]) => `${k}=${String(v)}`).join(', ');
    return `<div class="run-section">
      <div class="run-section-head"><h4>Sensitivity sweep</h4><span>${esc(surface.distinct_outcomes)} distinct outcomes</span></div>
      <p class="surface-label">${esc(surface.label)}. Inspect computed points or compare two scenarios. These are method outputs, not operational recommendations.</p>
      ${overrides ? `<p class="surface-label">Sweep overrides: ${esc(overrides)}.</p>` : ''}
      ${plot}
      <div class="scenario-options" role="group" aria-label="Computed scenarios">
        ${rows.map((r, i) => `<button type="button" class="scenario-option${i === selected ? ' is-selected' : ''}" data-scenario="${i}" aria-pressed="${i === selected}"${abstains(r) ? ' disabled' : ''}><span>${fmtValue(r[surface.param])} ${esc(surface.unit)}</span><strong>${scenarioRow(surface, r)}</strong></button>`).join('')}
      </div>
      ${selected >= 0 ? `<label class="scenario-reference">Compare selected against
        <select data-scenario-reference>${rows.map((r, i) => `<option value="${i}"${abstains(r) ? ' disabled' : ''}${i === selected ? ' selected' : ''}>${fmtValue(r[surface.param])} ${esc(surface.unit)}</option>`).join('')}</select>
      </label>
      <p class="scenario-comparison" data-scenario-result role="status">Selected: ${scenarioRow(surface, rows[selected])}. Same reference scenario.</p>` : '<p class="scenario-comparison">All scenarios abstained; no comparison is available.</p>'}
    </div>`;
  }

  function updateScenario(index) {
    const surface = state.currentRun?.surface;
    const selected = surface?.rows?.[index];
    const reference = surface?.rows?.[Number($('[data-scenario-reference]', inspector)?.value)];
    if (!selected || !reference || selected[surface.kpi] === null || reference[surface.kpi] === null) return;
    $$('[data-scenario]', inspector).forEach((btn) => {
      const on = Number(btn.dataset.scenario) === index;
      btn.classList.toggle('is-selected', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    $$('[data-plot-point]', inspector).forEach((point) => point.classList.toggle('is-selected', Number(point.dataset.plotPoint) === index));
    const out = $('[data-scenario-result]', inspector);
    if (surface.kind === 'winner') {
      out.textContent = selected[surface.kpi] === reference[surface.kpi] ? `Same winner: ${selected[surface.kpi]}`
        : `Winner changes: ${reference[surface.kpi]} → ${selected[surface.kpi]}`;
      if (typeof selected.winner_cost_mnok_year === 'number' && typeof reference.winner_cost_mnok_year === 'number') {
        const d = selected.winner_cost_mnok_year - reference.winner_cost_mnok_year;
        out.textContent += ` · winner-cost difference: ${d > 0 ? '+' : ''}${fmtValue(d)} MNOK/yr.`;
      }
    } else {
      const delta = selected[surface.kpi] - reference[surface.kpi];
      out.textContent = `Selected minus reference: ${delta > 0 ? '+' : ''}${fmtValue(delta)} ${surface.kpi_unit || ''}. No interpolation.`;
    }
  }

  async function recheckPacket(btn) {
    const id = state.currentRun?.run_id;
    if (!id) return;
    btn.disabled = true;
    btn.textContent = 'Checking packet…';
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(id)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const run = await res.json();
      if (state.currentRun?.run_id !== id) return;
      state.currentRun = run; state.runRecords[run.demo] = run;
      state.runsByDemo[run.demo] = summaryOf(run);
      renderInspector(run); updateDemoCard(run.demo, state.runsByDemo[run.demo]);
    } catch (_) {
      if (state.currentRun?.run_id !== id) return;
      const blocked = { ...state.currentRun, all_passed: false, kpis: [], surface: null,
        refused: 'Recheck failed; stored run could not be confirmed. Try again.', science_integrity: null };
      state.currentRun = blocked;
      state.runRecords[blocked.demo] = blocked;
      renderInspector(blocked);
    }
  }

  function renderKpis(run) {
    const kpis = run.kpis || [];
    if (!kpis.length) return '';
    const card = (k, index) => `<div class="kpi${index >= 6 ? ' is-extra' : ''}"${index >= 6 ? ' hidden' : ''}>
      <span class="kpi-key">${esc(k.key)}</span>
      <span class="kpi-value">${fmtValue(k.value)}${k.unit && k.unit !== 'value' ? ` <small>${esc(k.unit)}</small>` : ''}</span>
      <span class="kpi-prov">${provLine(k.source, k.run_id || run.run_id, run.created, run.data_level)}</span>
    </div>`;
    const toggle = kpis.length > 6 ? `<button type="button" class="link-btn" data-show-all-kpis aria-expanded="false">Show all ${kpis.length} KPIs</button>` : '';
    return `<div class="run-section">
      <div class="run-section-head"><h4>Headline numbers</h4><span>${kpis.length} KPIs · sourced</span></div>
      <div class="kpi-grid">${kpis.map(card).join('')}</div>
      ${toggle}
    </div>`;
  }

  function renderDataInputs(run) {
    const inputs = run.data_inputs || [];
    if (!inputs.length) return '';
    const real = inputs.filter((i) => i.level === 'live' || i.level === 'cache').length;
    const rows = inputs.map((i) => {
      const meta = [i.source, run.created, i.rows ? `${Number(i.rows).toLocaleString('en-US')} rows` : '', i.note]
        .filter(Boolean).join(' · ');
      return `<li class="data-input">
        <span class="input-level is-${esc(i.level)}">${esc(INPUT_LEVEL_LABEL[i.level] || i.level)}</span>
        <div><strong>${esc(i.label || i.key)}</strong><p>${esc(meta)}</p></div>
      </li>`;
    }).join('');
    const summary = real ? `${real} of ${inputs.length} live or cached` : inputs.every((i) => i.level === 'synthetic') ? `${inputs.length} inputs · all synthetic fallback` : `${inputs.length} labelled inputs`;
    return `<div class="run-section">
      <div class="run-section-head"><h4>Data inputs</h4><span>${esc(summary)}</span></div>
      <ul class="data-input-list">${rows}</ul>
    </div>`;
  }

  function renderInspector(run) {
    if (!run) { renderInspectorIdle(); return; }
    const checks = run.checks || [];
    const passed = run.checks_passed ?? checks.filter((c) => c.passed).length;
    const level = LEVEL_LABEL[run.data_level] ? run.data_level : 'labelled';
    const head = `<div class="run-head">
      <div>
        <p class="eyebrow light"><span aria-hidden="true"></span>${run.all_passed ? 'Gated run' : 'Refused run'} · ${esc(run.run_id)}</p>
        <h3>${esc(run.company)}</h3>
        <p class="run-problem">${esc(run.problem)}</p>
      </div>
      <span class="source-pill is-${esc(level)}">${esc(LEVEL_LABEL[level] || 'Labelled data')}</span>
    </div>
    <div class="run-facts">
      <span><b>${esc(fmtRuntime(run.runtime_s))}</b>runtime</span>
      <span><b>${esc(passed)}/${esc(checks.length)}</b>gates</span>
      <span><b>${esc(run.verb || '—')}</b>verb</span>
      <span><b title="${esc(run.contract || '')}">${esc(run.contract || '—')}</b>contract</span>
    </div>`;
    const gates = `<div class="run-section">
      <div class="run-section-head"><h4>Gates G0–G6</h4><span>${esc(passed)} of ${esc(checks.length)} passed</span></div>
      <ul class="gate-list">${checks.map((c) => `<li class="${c.passed ? 'is-pass' : 'is-fail'}">
        <span class="gate-mark" aria-hidden="true">${c.passed ? '✓' : '✕'}</span>
        <div><div class="gate-title"><code>${esc(c.id)}</code><strong>${esc(c.label)}</strong></div><p>${esc(c.detail)}</p></div>
      </li>`).join('')}</ul>
    </div>`;
    if (!run.all_passed) {
      const wf = typeof run.run_id === "string" && /^[a-zA-Z0-9_-]+$/.test(run.run_id) && run.artifacts?.workflow_json === `/artifacts/${run.run_id}/workflow.json` ? `<a class="artifact-link" href="${esc(run.artifacts.workflow_json)}" target="_blank" rel="noopener">workflow.json</a>` : '';
      inspector.innerHTML = `${head}
        <div class="refusal"><strong>Report withheld</strong><p>${esc(run.refused || "A method gate or integrity check failed. No decision numbers are exposed.")}</p></div>
        ${renderScience(run)}${gates}
        ${wf ? `<div class="artifact-row">${wf}</div>` : ''}`;
      window.requestAnimationFrame(() => { inspector.scrollTop = 0; });
      return;
    }
    const pilot = run.pilot ? `<div class="pilot-box"><span>Proposed pilot</span><p>${esc(run.pilot)}</p></div>` : '';
    const assumptions = (run.assumptions || []).length
      ? `<details class="assumptions"><summary>Assumptions &amp; limits (${run.assumptions.length})</summary><ul>${run.assumptions.map((a) => `<li>${esc(a)}</li>`).join('')}</ul></details>`
      : '';
    inspector.innerHTML = `${head}${renderScience(run)}${gates}${renderDataInputs(run)}${renderKpis(run)}${renderSurface(run.surface)}
      <div class="run-section">
        <div class="run-section-head"><h4>Method</h4><span>baseline → ML → optimise</span></div>
        <ol class="approach-list">${(run.approach || []).map((a, i) => `<li><span>${String(i + 1).padStart(2, '0')}</span><p>${esc(a)}</p></li>`).join('')}</ol>
      </div>
      ${pilot}${assumptions}
      <div class="artifact-row">${artifactLinks(run)}</div>
      <p class="run-source"><span>Data source</span>${esc(run.data_source || 'not labelled')}</p>`;
    window.requestAnimationFrame(() => { inspector.scrollTop = 0; });
  }

  // ----------------------------------------------------------------- sources
  function renderSources() {
    const host = $('#source-grid');
    const sources = state.system?.sources || [];
    host.innerHTML = sources.map((src, i) => {
      const probe = state.probes[src.probe];
      let stateBadge;
      if (probe) {
        const cls = probe.status === 'ok' ? 'ok' : probe.status === 'skipped' ? 'skip' : 'fail';
        const label = probe.status === 'ok' ? 'Live OK' : probe.status === 'skipped' ? 'Key missing' : 'Failed';
        const extra = probe.status === 'ok' && probe.ms ? ` · ${probe.ms} ms` : '';
        stateBadge = `<span class="source-probe ${cls}" title="${esc(probe.detail)}"><i></i>${esc(label)}${esc(extra)}</span>`;
      } else {
        const cls = src.status === 'connected' ? 'ok' : 'key';
        const label = src.status === 'connected' ? 'Keyless / configured' : `Needs ${src.missing}`;
        stateBadge = `<span class="source-keystate ${cls}"><i></i>${esc(label)}</span>`;
      }
      return `<article class="source-card" data-source="${esc(src.id)}">
        <div class="source-top"><span class="source-index">${String(i + 1).padStart(2, '0')}</span>${stateBadge}</div>
        <h3>${esc(src.name)}</h3>
        <p class="source-provider">${esc(src.source)}</p>
        <p class="source-desc">${esc(src.description)}</p>
        <div class="source-foot"><code>${esc(src.id)}</code>${src.probe ? `<span class="probe-name">probe: ${esc(src.probe)}</span>` : ''}</div>
      </article>`;
    }).join('');
  }

  async function probeSources() {
    if (state.busy || state.probing) return;
    state.probing = true;
    syncControls();
    const summary = $('#probe-summary');
    summary.classList.remove('has-fail');
    summary.textContent = 'Probing live endpoints now. Sources with missing keys are skipped.';
    try {
      const res = await fetch('/api/probe', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Probe failed with HTTP ${res.status}`);
      state.probes = {};
      data.results.forEach((r) => { state.probes[r.probe] = r; });
      renderSources(); renderCockpit();
      const ok = data.results.filter((r) => r.status === 'ok').length;
      const skipped = data.results.filter((r) => r.status === 'skipped').length;
      const failed = data.results.filter((r) => r.status === 'fail').length;
      summary.textContent = `${ok} live · ${skipped} skipped (optional key) · ${failed} failed. Probed at ${fmtWhen(data.when)}. Workflows still run with cache or labelled synthetic data.`;
      summary.classList.toggle('has-fail', failed > 0);
    } catch (err) {
      summary.textContent = `Probe failed: ${err.message}`;
      summary.classList.add('has-fail');
    } finally {
      state.probing = false;
      syncControls();
    }
  }

  // -------------------------------------------------------------------- runs
  async function selectDemo(demoId) {
    if (state.busy) return;
    const rec = state.runRecords[demoId];
    if (rec) {
      state.currentRun = rec;
      renderInspector(rec);
      markActiveCard(demoId);
      return;
    }
    const sum = state.runsByDemo[demoId];
    if (sum && sum.run_id) {
      try {
        const res = await fetch(`/api/runs/${encodeURIComponent(sum.run_id)}`);
        if (res.ok) {
          const full = await res.json();
          state.runRecords[demoId] = full;
          state.currentRun = full;
          renderInspector(full);
          markActiveCard(demoId);
          return;
        }
      } catch (_) { /* fall through to preview */ }
    }
    state.currentRun = null;
    renderInspectorPreview(demoId);
    markActiveCard(demoId);
  }

  async function runDemo(demoId) {
    if (state.busy || state.probing) return;
    const demo = getDemo(demoId);
    if (!demo) return;
    state.busy = true;
    setBusyUi(true, `Running ${demo.short} · ${demo.tool}`, null);
    markCardRunning(demoId, true);
    renderInspectorLoading(demo, `Running ${demo.short}`, `${demo.tool} compiles the Decision Card, calls its tools and checks G0–G6.`);
    revealInspector();
    try {
      const payload = { demo: demoId };
      if (demoId === 'vegvesen_winter') payload.params = {shift_km: state.winterShift};
      const res = await fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Run failed with HTTP ${res.status}`);
      const run = data.latest;
      state.runRecords[demoId] = run;
      state.runsByDemo[demoId] = summaryOf(run);
      state.currentRun = run;
      renderInspector(run); renderCockpit();
      markActiveCard(demoId);
      updateDemoCard(demoId, state.runsByDemo[demoId]);
    } catch (err) {
      state.currentRun = null;
      renderInspectorError(demo, err);
    } finally {
      state.busy = false;
      setBusyUi(false);
      markCardRunning(demoId, false);
    }
  }

  async function runAll() {
    if (state.busy || state.probing || !state.system) return;
    const demos = state.system.demos;
    state.busy = true;
    try {
      for (let i = 0; i < demos.length; i++) {
        const demo = demos[i];
        setBusyUi(true, `Running ${i + 1} of ${demos.length} · ${demo.short}`, i / demos.length);
        markCardRunning(demo.id, true);
        renderInspectorLoading(demo, `Workflow ${i + 1} of ${demos.length}`, `Running ${demo.short}. All workflows run in sequence; each writes its own gated folder.`);
        if (i === 0) revealInspector();
        try {
          const res = await fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ demo: demo.id }) });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(data.error || `Run failed with HTTP ${res.status}`);
          const run = data.latest;
          state.runRecords[demo.id] = run;
          state.runsByDemo[demo.id] = summaryOf(run);
          state.currentRun = run;
          updateDemoCard(demo.id, state.runsByDemo[demo.id]);
          markActiveCard(demo.id);
        } catch (err) {
          state.runsByDemo[demo.id] = { run_id: '', demo: demo.id, all_passed: false, checks_passed: 0, checks_total: 7, error: err.message };
          state.runRecords[demo.id] = null;
          state.currentRun = null;
          updateDemoCard(demo.id, state.runsByDemo[demo.id]);
          renderInspectorError(demo, err);
        } finally {
          markCardRunning(demo.id, false);
        }
      }
      if (state.currentRun) renderInspector(state.currentRun);
      renderCockpit();
    } finally {
      state.busy = false;
      setBusyUi(false);
    }
  }

  function revealInspector() {
    if (window.matchMedia('(max-width: 900px)').matches) {
      inspector.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function toggleKpis(btn) {
    const extras = $$('.kpi.is-extra', inspector);
    const open = btn.getAttribute('aria-expanded') === 'true';
    extras.forEach((el) => { el.hidden = open; });
    btn.setAttribute('aria-expanded', String(!open));
    const total = state.currentRun?.kpis?.length || extras.length + 6;
    btn.textContent = open ? `Show all ${total} KPIs` : 'Show fewer KPIs';
  }

  // -------------------------------------------------------------- events/init
  function bindEvents() {
    $('#run-all-btn').addEventListener('click', runAll);
    $('#cap-query').addEventListener('input', renderCapabilities);
    ['#cap-domain', '#cap-access', '#cap-integration'].forEach((id) => $(id).addEventListener('change', renderCapabilities));
    inspector.addEventListener('change', (e) => {
      if (e.target.matches('[data-scenario-reference]')) {
        const selected = $('[data-scenario][aria-pressed="true"]', inspector);
        if (selected) updateScenario(Number(selected.dataset.scenario));
      }
    });
    $('#cock-workflows').addEventListener('click', (e) => { const b = e.target.closest('[data-cock-run]'); if (b) runDemo(b.dataset.cockRun); });
    $('#probe-btn').addEventListener('click', probeSources);
    $('#probe-hero-btn').addEventListener('click', probeSources);
    $('#pipeline').addEventListener('click', (e) => {
      const node = e.target.closest('.layer-node');
      if (node) setLayerFilter(node.dataset.layer, true);
    });
    $('#tool-filters').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-filter]');
      if (btn) setLayerFilter(btn.dataset.filter, false);
    });
    $('#demo-list').addEventListener('change', (e) => {
      if (e.target.id === 'winter-scenario-shift') {
        const value = Number(e.target.value);
        if ([260,340,400].includes(value)) state.winterShift = value;
      }
    });
    $('#demo-list').addEventListener('click', (e) => {
      if (e.target.closest('.winter-scenario')) return;
      const runBtn = e.target.closest('[data-run]');
      if (runBtn) { runDemo(runBtn.dataset.run); return; }
      const card = e.target.closest('.demo-card');
      if (card) selectDemo(card.dataset.demo);
    });
    inspector.addEventListener('click', (e) => {
      const runNow = e.target.closest('[data-run-now]');
      if (runNow) { runDemo(runNow.dataset.runNow); return; }
      const scenarioBtn = e.target.closest('[data-scenario]');
      if (scenarioBtn) { updateScenario(Number(scenarioBtn.dataset.scenario)); return; }
      const recheck = e.target.closest('[data-recheck-science]');
      if (recheck) { recheckPacket(recheck); return; }
      const kpiBtn = e.target.closest('[data-show-all-kpis]');
      if (kpiBtn) toggleKpis(kpiBtn);
    });
  }

  async function init() {
    bindEvents();
    renderInspectorIdle();
    try {
      const res = await fetch('/api/system');
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `System snapshot failed with HTTP ${res.status}`);
      state.system = data;
      state.layers = data.layers;
      state.tools = data.tools;
      state.capabilities = Array.isArray(data.capabilities) ? data.capabilities : [];
      fillCapabilityFilters();
      renderCapabilities();
      (data.runs || []).forEach((s) => { if (!state.runsByDemo[s.demo]) state.runsByDemo[s.demo] = s; });
      if (data.latest_run) {
        state.runRecords[data.latest_run.demo] = data.latest_run;
        state.runsByDemo[data.latest_run.demo] = summaryOf(data.latest_run);
        state.currentRun = data.latest_run;
      }
      renderHealth(data);
      renderPipeline(data.layers);
      renderDemos(data.demos);
      renderFilters(data.layers);
      renderTools();
      renderSources();
      if (state.currentRun) {
        renderInspector(state.currentRun);
        markActiveCard(state.currentRun.demo);
      } else {
        renderInspectorIdle();
      }
      renderTwin();
      syncControls();
    } catch (err) {
      showFatal(err);
    }
  }

  init();
})();
