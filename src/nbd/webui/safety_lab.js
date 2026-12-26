const fmt = n => Number(n).toFixed(2)
const safe = s => String(s).replace(/[&<>]/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;"}[c]))

export function mount(root, execute) {
  root.innerHTML = `<h2>Vegvesen · Safety investment</h2>
    <form><label>Budget MNOK <input name="budget" type="number" min="0" value="60"></label>
    <label>Serious crash weight <input name="severity" type="number" min="1" value="4"></label>
    <label>Downside weight <input name="downside" type="number" min="0" max="1" step=".05" value="0"></label><details><summary>Measures · name, beta shapes, cost factor</summary><textarea name="priors" rows="3">[["Barrier",3,9,1],["Markings",2,12,0.55]]</textarea></details>
    <label>Optional inventory JSON <input type="file" accept=".json"></label>
    <button>Compare portfolio</button></form>
    <select><option>Expected crashes</option><option>Risk interval width</option><option>Residual</option></select>
    <article></article>`
  const form = root.querySelector('form'), out = root.querySelector('article')
  const mode = root.querySelector('select')
  let prior, data, selected = 0
  function render() {
    if (!data) return
    const d = data, rows = d.segments, s = rows[selected]
    const scale = key => {
      const a = rows.map(r=>r[key]), lo = Math.min(...a)
      return r => (r[key]-lo)/(Math.max(...a)-lo || 1)
    }
    const x = scale('x'), y = scale('y')
    const metric = r => [r.annual, r.risk[2]-r.risk[0], r.residual][mode.selectedIndex]
    const peak = Math.max(...rows.map(r=>Math.abs(metric(r)))) || 1
    const funded = rows.filter(r=>r.funded).sort((a,b)=>b.per_mnok-a.per_mnok)
    const ids = funded.map(r=>r.id)
    out.innerHTML = `<p>${safe(d.evidence)} · ${fmt(d.spend)} / ${fmt(d.budget)} MNOK · Annual weighted burden avoided P05 / median / P95 · ${d.weighted_benefit.map(fmt).join(' / ')}</p>
      <p>${prior ? 'Entered '+safe(ids.filter(id=>!prior.includes(id)).join(', ')||'—')+' · Left '+safe(prior.filter(id=>!ids.includes(id)).join(', ')||'—') : 'Gold outlines indicate funding. Select a segment.'}</p>
      <svg viewBox="0 0 760 330" width="100%" style="background:#102332">
      ${rows.map((r,i)=>`<circle data-i="${i}" cx="${26+420*x(r)}" cy="${300-270*y(r)}" r="${5+15*Math.abs(metric(r))/peak}" fill="${metric(r)<0?'#ee827a':'#36c4b5'}" stroke="${i===selected?'white':r.funded?'gold':'none'}" stroke-width="3"><title>${safe(r.id)} · ${fmt(metric(r))}</title></circle>`).join('')}
      <text x="490" y="26" fill="white">Holdout · observed vs EB</text>
      ${(()=>{const m=Math.max(...rows.flatMap(r=>[r.observed,r.annual]),1)
        return '<path d="M490 290L730 50" stroke="#778899"/>'+rows.map((r,i)=>`<circle data-i="${i}" cx="${490+240*r.annual/m}" cy="${290-240*r.observed/m}" r="4" fill="${i===selected?'gold':'#77bdce'}"/>`).join('')})()}
      </svg>
      <p>${safe(s.id)} · ${s.serious} serious of ${s.observed} held-out crashes · risk ${s.risk.map(fmt).join(' / ')} · predictive counts ${s.predictive.map(fmt).join(' / ')} · residual ${fmt(s.residual)}</p>
      <p>${d.assumed_eligibility} segments assume all measures eligible. Held-out nominal 90% count interval coverage by region</p>
      ${Object.entries(d.calibration).map(([key,v])=>`<div>${safe(key)} · n=${v.n} · ${fmt(100*v.coverage)}% covered · observed minus predicted ${fmt(v.bias)}</div>`).join("")}
      <p>${safe(s.measure)}${s.eligible?` · ${fmt(s.cost)} MNOK · ${fmt(s.per_mnok)} weighted benefit/MNOK · ${s.funded?"Selected":"Best local ratio, excluded from portfolio"}`:""}</p>
      <p>Holdout MAE ${Object.entries(d.mae).map(([k,v])=>k+' '+fmt(v)).join(' · ')} · Residual Moran I ${d.moran==null?'undefined':fmt(d.moran)}</p>
      <h3>Budget allocation · selected measures</h3>
      <div style="display:flex">${funded.map(r=>`<button data-i="${rows.indexOf(r)}" style="padding:0;width:${100*r.cost/d.budget}%;height:20px;background:#409f99" title="${safe(r.id).replaceAll('"','&quot;')}"></button>`).join('')}</div>
      ${funded.map(r=>`<button data-i="${rows.indexOf(r)}">${safe(r.id)} · ${safe(r.measure)} · ${fmt(r.cost)} MNOK · ${fmt(r.per_mnok)}/MNOK</button>`).join('')}`
  }
  out.onclick = e => { if (e.target.dataset.i != null) { selected = +e.target.dataset.i; render() } }
  mode.onchange = render
  form.onsubmit = async e => {
    e.preventDefault()
    const file = form.querySelector('[type=file]').files[0]
    try {
      const p = {measures:JSON.parse(form.elements.priors.value),downside_weight:+form.elements.downside.value,budget:+form.elements.budget.value, severity:+form.elements.severity.value}
      if (file) p.inventory = JSON.parse(await file.text())
      const next = await execute(p)
      prior = data?.segments.filter(r=>r.funded).map(r=>r.id)
      data = next; selected = 0; render()
    } catch(err) {out.textContent=err.message}
  }
}


