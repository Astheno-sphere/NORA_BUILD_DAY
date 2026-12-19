(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const ART_LABELS = { brief_html: 'Open brief ↗', result_csv: 'CSV table', report_json: 'report.json', workflow_json: 'workflow.json', card_json: 'card.json', result_json: 'result.json' };
  const ART_ORDER = ['brief_html', 'result_csv', 'report_json', 'workflow_json', 'card_json', 'result_json'];
  const LEVEL_LABEL = { synthetic: 'Synthetic data', live: 'Live data', cache: 'Cached data', mixed: 'Mixed data', labelled: 'Labelled data' };
  const INPUT_LEVEL_LABEL = { live: 'Live', cache: 'Cache', synthetic: 'Synthetic', labelled: 'Label' };

  const state = {
    system: null, layers: [], tools: [], layer: 'all', busy: false, probing: false,
    probes: {}, runRecords: {}, runsByDemo: {}, currentRun: null, activeDemo: null,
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
    $$('#run-all-btn, [data-run], [data-run-now]').forEach((el) => { el.disabled = runDisabled; });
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
    $('#status-mode').textContent = 'No API';
    syncControls();
    const runAllBtn = $('#run-all-btn');
    if (runAllBtn) runAllBtn.disabled = true;
  }

  // ------------------------------------------------------------------ health
  function renderHealth(data) {
    const h = data.health;
    $('#stat-tools').textContent = h.tools_total;
    $('#stat-layers').textContent = h.layers;
    $('#stat-workflows').textContent = h.workflows;
    $('#stat-mcp').textContent = h.mcp_tools;

    const chip = $('#mode-chip');
    chip.classList.toggle('is-offline', !!h.offline);
    chip.classList.toggle('is-online', !h.offline);
    $('#mode-chip-text').textContent = h.offline ? 'Offline ready' : 'Live + fallback';
    $('#status-mode').textContent = h.offline ? 'Offline mode' : 'Live + fallback';
    $('#status-ready').textContent = h.tools_ready;
    $('#status-sources').textContent = h.sources;

    const needs = data.sources.filter((s) => s.status === 'needs_key');
    const keys = $('#status-keys');
    keys.textContent = needs.length ? `${needs.length} need keys` : 'All set';
    keys.className = needs.length ? 'warn' : 'ok';
    $('#status-cache').textContent = h.cache_files
      ? `${h.cache_files} cached response${h.cache_files === 1 ? '' : 's'}`
      : 'Empty · fallback on';
    $('#demo-count').textContent = `${h.workflows} workflows`;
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
    return ART_ORDER.filter((key) => files[key]).map((key) => {
      const cls = key === 'brief_html' ? 'artifact-link is-primary' : 'artifact-link';
      const dl = key === 'result_csv' ? ' download="result.csv"' : '';
      return `<a class="${cls}" href="${esc(files[key])}" target="_blank" rel="noopener"${dl}>${esc(ART_LABELS[key] || key)}</a>`;
    }).join('');
  }

  function renderSurface(surface) {
    if (!surface || !surface.rows || !surface.rows.length) {
      return `<div class="run-section"><div class="run-section-head"><h4>Sensitivity surface</h4><span>not available</span></div><p class="surface-label">No sensitivity grid was produced, so G6 cannot pass.</p></div>`;
    }
    const rows = surface.rows;
    let body;
    if (surface.kind === 'winner') {
      body = `<div class="winner-rows">${rows.map((r) => `<div class="winner-row"><span class="winner-param">${esc(fmtValue(r[surface.param]))} ${esc(surface.unit)}</span><span class="winner-name">${esc(r[surface.kpi])}</span>${r.winner_cost_mnok_year != null ? `<span class="winner-cost">${esc(fmtValue(r.winner_cost_mnok_year))} MNOK/yr</span>` : ''}</div>`).join('')}</div>`;
    } else {
      const vals = rows.map((r) => Number(r[surface.kpi]));
      const min = Math.min(...vals);
      const max = Math.max(...vals);
      const span = max - min || 1;
      body = `<div class="surface-bars">${rows.map((r) => {
        const v = Number(r[surface.kpi]);
        const width = 22 + 78 * ((v - min) / span);
        return `<div class="surface-row"><span class="surface-x">${esc(fmtValue(r[surface.param]))} ${esc(surface.unit)}</span><div class="surface-bar-track"><span class="surface-bar" style="width:${width.toFixed(1)}%"></span></div><span class="surface-y">${esc(fmtValue(v))} <small>${esc(surface.kpi_unit || '')}</small></span></div>`;
      }).join('')}</div>`;
    }
    return `<div class="run-section">
      <div class="run-section-head"><h4>Sensitivity surface</h4><span>${esc(surface.distinct_outcomes)} distinct outcomes</span></div>
      <p class="surface-label">${esc(surface.label)}. G6 passes only when the outcome changes across the grid.</p>
      ${body}
    </div>`;
  }

  function renderKpis(run) {
    const kpis = run.kpis || [];
    if (!kpis.length) return '';
    const card = (k, index) => `<div class="kpi${index >= 6 ? ' is-extra' : ''}"${index >= 6 ? ' hidden' : ''}>
      <span class="kpi-key">${esc(k.key)}</span>
      <span class="kpi-value">${fmtValue(k.value)}${k.unit && k.unit !== 'value' ? ` <small>${esc(k.unit)}</small>` : ''}</span>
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
      const meta = [i.source, i.rows ? `${Number(i.rows).toLocaleString('en-US')} rows` : '', i.note]
        .filter(Boolean).join(' · ');
      return `<li class="data-input">
        <span class="input-level is-${esc(i.level)}">${esc(INPUT_LEVEL_LABEL[i.level] || i.level)}</span>
        <div><strong>${esc(i.label || i.key)}</strong><p>${esc(meta)}</p></div>
      </li>`;
    }).join('');
    const summary = real ? `${real} of ${inputs.length} live or cached` : `${inputs.length} inputs · all synthetic fallback`;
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
      const wf = run.artifacts?.workflow_json ? `<a class="artifact-link" href="${esc(run.artifacts.workflow_json)}" target="_blank" rel="noopener">workflow.json</a>` : '';
      inspector.innerHTML = `${head}
        <div class="refusal"><strong>Report refused. No brief was written.</strong><p>A gate failed, so this run has no table-ready numbers. Read the failed gate, fix the cause and run again.</p></div>
        ${gates}
        ${wf ? `<div class="artifact-row">${wf}</div>` : ''}`;
      window.requestAnimationFrame(() => { inspector.scrollTop = 0; });
      return;
    }
    const pilot = run.pilot ? `<div class="pilot-box"><span>Proposed pilot</span><p>${esc(run.pilot)}</p></div>` : '';
    const assumptions = (run.assumptions || []).length
      ? `<details class="assumptions"><summary>Assumptions &amp; limits (${run.assumptions.length})</summary><ul>${run.assumptions.map((a) => `<li>${esc(a)}</li>`).join('')}</ul></details>`
      : '';
    inspector.innerHTML = `${head}${gates}${renderDataInputs(run)}${renderKpis(run)}${renderSurface(run.surface)}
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
      renderSources();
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
      const res = await fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ demo: demoId }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Run failed with HTTP ${res.status}`);
      const run = data.latest;
      state.runRecords[demoId] = run;
      state.runsByDemo[demoId] = summaryOf(run);
      state.currentRun = run;
      renderInspector(run);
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
    $('#demo-list').addEventListener('click', (e) => {
      const runBtn = e.target.closest('[data-run]');
      if (runBtn) { runDemo(runBtn.dataset.run); return; }
      const card = e.target.closest('.demo-card');
      if (card) selectDemo(card.dataset.demo);
    });
    inspector.addEventListener('click', (e) => {
      const runNow = e.target.closest('[data-run-now]');
      if (runNow) { runDemo(runNow.dataset.runNow); return; }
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
      syncControls();
    } catch (err) {
      showFatal(err);
    }
  }

  init();
})();
