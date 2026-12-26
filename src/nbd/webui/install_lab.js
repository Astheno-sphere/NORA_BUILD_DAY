export function mount(root, execute) {
  const defaults = {columns:10,rows:6,crews:3,crane_min:2,install_min:6,learning:.12,defect:.08,
                    weather_min:12,panel_kg:22,walk_m_min:50,reach_m:100,repeats:40,seed:41}
  root.innerHTML = `<h2>FUSen · Team flow</h2><form><details><summary>Trial settings</summary>
    ${Object.entries(defaults).map(([k,v])=>`<label>${k} <input name="${k}" type="number" min="0" step="any" required value="${v}"></label>`).join('')}
    <label>Blocked stage positions (zero-based JSON)<input name="blocked" value="[]"></label>
    <label>Team summaries · JSON only, no identifiers<input type="file" accept=".json"></label>
    </details><button>Run paired trial</button></form>
    <select><option value="after">Optimised staging + serpentine</option><option value="before">First permitted stage</option></select>
    <label>Replay <input type="range" min="0" max="100" value="100"></label><article></article>`
  const form=root.querySelector('form'), slider=root.querySelector('[type=range]')
  const mode=root.querySelector('select'), out=root.querySelector('article')
  const f=x=>x.toFixed(1)
  let d
  function paint(){
    if(!d)return
    const r=d[mode.value], p=d.params, t=r.makespan*slider.value/100
    const project=(x,y)=>[260+210*(x/p.columns-y/(2*p.rows)),40+125*(x/p.columns+y/(2*p.rows))]
    const stage=project(...r.stage), time=x=>560*x/r.makespan
    const waste=['queue','walking','weather','rework'].sort((a,b)=>r.totals[b]-r.totals[a])
    const diff=d.samples.map(([a,b])=>a-b), avg=diff.reduce((a,b)=>a+b)/diff.length
    const sd=Math.sqrt(diff.reduce((a,b)=>a+(b-avg)**2,0)/diff.length)||1
    out.innerHTML=`<p>${d.audit.evidence} · ${d.calibration_rows} calibration rows · ${d.permitted_stages.length} permitted stages · team replay ${f(t)} min · Before → after ${f(d.before.makespan)} → ${f(d.after.makespan)} min · Paired minutes saved P05 / median / P95 ${d.audit.uncertainty.map(f).join(' / ')}</p>
    <svg viewBox="0 0 600 490" width="100%" style="background:#112631">
      ${r.jobs.map(j=>{
        const pt=project(j.x,j.y), color=j.end<=t?'#37c6b0':j.start<=t?'gold':'#476373'
        return `<path d="M${stage}L${pt}" stroke="orange" opacity="${j.start<=t?.21:0}"/>
          <rect x="-7" y="-5" width="14" height="10" transform="translate(${pt}) rotate(30)" fill="${color}"><title>Panel ${j.panel} · ${f(j.end)} min</title></rect>
          <g transform="translate(20 ${320+12*j.crew})">${[j.request,j.start,j.lift_end,j.fit].map((a,i)=>`<rect x="${time(a)}" width="${time([j.start,j.lift_end,j.fit,j.end][i]-a)}" height="9" fill="${['#ed826b','#e7bb51','#6098db','#35c7aa'][i]}"/>`).join('')}</g>`
      }).join('')}
      <circle cx="${stage[0]}" cy="${stage[1]}" r="6" fill="orange"/>
      <path d="M${20+time(t)} 320v155" stroke="white"/>
    </svg>
    <p>Crew lanes · coral queue / amber lift / blue walking / green installation incl. rework</p>
    <p>Assembly ${f(r.totals.assembly)} crew-min · ${f(r.totals.distance)} m · handling proxy ${f(r.totals.handling_kg_m)} kg·m</p>
    ${waste.map(k=>`<div>${k} <meter max="${r.totals[waste[0]]||1}" value="${r.totals[k]}"></meter> ${f(r.totals[k])} crew-min</div>`).join('')}
    <p>Input ${r.installed_kg+r.discarded_kg} kg → installed ${r.installed_kg} kg + discarded ${r.discarded_kg} kg</p>
    <p>Trial differences · ±3 SD reference lines</p><svg viewBox="0 0 600 100" width="100%">
    <path d="M0 20h600 M0 80h600" stroke="orange"/>
    <polyline fill="none" stroke="#27ae97" points="${diff.map((v,i)=>[600*i/diff.length,50-10*(v-avg)/sd].join(',')).join(' ')}"/></svg>`
  }
  slider.oninput=mode.onchange=paint
  form.onsubmit=async e=>{
    e.preventDefault()
    try {
      const p=Object.fromEntries(Object.keys(defaults).map(k=>[k,+form.elements.namedItem(k).value]))
      p.blocked_stages=JSON.parse(form.elements.namedItem('blocked').value)
      const file=form.querySelector('[type=file]').files[0]
      if(file)p.observations=JSON.parse(await file.text())
      d=await execute(p);paint()
    }
    catch(err){out.textContent=err.message}
  }
}


