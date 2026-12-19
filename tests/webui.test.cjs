'use strict';
// Execute the real renderer in an isolated DOM harness. This deliberately
// checks markup, filtering, interaction arithmetic and evidence labels, not layout.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

function harness() {
  const make = (value = '') => ({ value, innerHTML: '', textContent: '', classList: {toggle() {}}, setAttribute() {} });
  const nodes = new Map(['#inspector','#cap-query','#cap-domain','#cap-access','#cap-integration',
    '#cap-summary','#cap-grid','[data-scenario-reference]','[data-scenario-result]'].map(k => [k, make()]));
  const selected = [];
  const document = {querySelector: k => nodes.get(k), querySelectorAll: () => selected};
  nodes.get('#inspector').querySelector = document.querySelector;
  nodes.get('#inspector').querySelectorAll = document.querySelectorAll;
  const js = fs.readFileSync(path.join(__dirname, '../src/nbd/webui/app.js'), 'utf8');
  const rewritten = js.replace(/  init\(\);\n\}\)\(\);\s*$/, '  globalThis.exports = {state, renderCapabilities, renderScience, renderSurface, updateScenario, artifactLinks};\n})();');
  assert.notEqual(rewritten, js, 'test harness export hook missing');
  const context = vm.createContext({document, URL});
  vm.runInContext(rewritten, context);
  return {api: context.exports, nodes};
}

test('registry filters implemented and candidate records, escapes provider text', () => {
  const {api,nodes} = harness();
  api.state.capabilities = [
    {id:'crossref',name:'Crossref',purpose:'<img onerror=evil()>',domains:['research'],access:'keyless_identified',
      integration:'connector_implemented',executable:true,verification:'official_documentation_reviewed',documentation:'https://example.org',licence:'open',limitations:'Metadata only'},
    {id:'road',name:'Road model',purpose:'physics',domains:['road'],access:'local_software',
      integration:'candidate_only',executable:false,verification:'requires_independent_review',documentation:'javascript:alert(1)',licence:'verify',limitations:'Calibration required'},
  ];
  api.renderCapabilities();
  let html = nodes.get('#cap-grid').innerHTML;
  assert.match(html, /Connector implemented/);
  assert.match(html, /Candidate only/);
  assert.match(html, /&lt;img onerror=evil\(\)&gt;/);
  assert.doesNotMatch(html, /href="javascript:/);
  nodes.get('#cap-integration').value = 'connector_implemented';
  api.renderCapabilities();
  assert.match(nodes.get('#cap-summary').textContent, /1 of 2 resources/);
  assert.doesNotMatch(nodes.get('#cap-grid').innerHTML, /Road model/);
  nodes.get('#cap-query').value = 'absent';
  api.renderCapabilities();
  assert.match(nodes.get('#cap-grid').innerHTML, /No matching resources/);
});

test('scientific labels never equate hash integrity with approval; malformed optional fields tolerated', () => {
  const {api} = harness();
  const good = api.renderScience({science:{packet_sha256:'abc',manifest_sha256:'def',review_eligible:false,blocked_checks:['raw_input_replay']}, science_integrity:{integrity_passed:true}});
  assert.match(good,/Hash checks passed/);
  assert.match(good,/Not operationally approved/);
  assert.match(good,/raw input replay/);
  assert.match(good,/Blocked/);
  assert.match(api.renderScience({science:{blocked_checks:{},packet_sha256:'abc'},science_integrity:{failed_checks:[1,'bad'],integrity_passed:false}}),/Integrity failed/);
  assert.match(api.renderScience({}), /No scientific packet/);
});

test('numeric comparison uses only recorded points; winner comparison computes measured delta', () => {
  const {api,nodes} = harness();
  const surface = {kind:'numeric',rows:[{x:0,y:1},{x:10,y:3}],param:'x',kpi:'y',unit:'km',kpi_unit:'h',distinct_outcomes:2};
  let html = api.renderSurface(surface);
  assert.equal((html.match(/data-plot-point=/g)||[]).length,2);
  assert.match(html,/no interpolation/);
  api.state.currentRun = {surface};
  nodes.get('[data-scenario-reference]').value = '0';
  api.updateScenario(1);
  assert.match(nodes.get('[data-scenario-result]').textContent,/\+2 h/);
  nodes.get('[data-scenario-reference]').value = '1';
  api.updateScenario(1);
  assert.match(nodes.get('[data-scenario-result]').textContent,/0 h/);
  const winner = {...surface,kind:'winner',rows:[{x:0,y:'wait',winner_cost_mnok_year:2},{x:1,y:'battery',winner_cost_mnok_year:3}]};
  api.state.currentRun.surface = winner;
  nodes.get('[data-scenario-reference]').value = '0'; api.updateScenario(1);
  assert.match(nodes.get('[data-scenario-result]').textContent,/wait → battery/);
  assert.match(nodes.get('[data-scenario-result]').textContent,/\+1 MNOK\/yr/);
  assert.match(api.renderSurface({...surface,rows:[{x:0,y:NaN}]}),/unavailable/);
  const partlyFeasible = {...surface, rows:[{x:0,y:null,status:'abstain',reason:'coverage failed'}, {x:4,y:8}]};
  html = api.renderSurface(partlyFeasible);
  assert.match(html,/Abstained: coverage failed/);
  assert.match(html,/data-scenario="0" aria-pressed="false" disabled/);
  assert.match(html,/data-scenario="1" aria-pressed="true"/);
  assert.equal((html.match(/data-plot-point=/g)||[]).length,1);
});

test('artifact link allows only known local run filename', () => {
  const {api} = harness();
  const html = api.artifactLinks({run_id:'r1',artifacts:{science_json:'/artifacts/r1/science.json',report_json:'javascript:alert(1)',brief_html:'/artifacts/r2/brief.html'}});
  assert.match(html,/Scientific packet/);
  assert.doesNotMatch(html,/javascript:|r2/);
});
