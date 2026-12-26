export function mount(root, execute) {
  root.innerHTML = `<h2>Molde / Winter operations</h2>
    <details><summary>Inputs · JSON overrides and imports</summary>
    <textarea rows="10" style="width:100%">{"hours":24,"trucks":4,"failure_truck":-1,"failure_hour":6,"dose":12}</textarea></details>
    <button>Compare policies</button> <output></output><section></section>`
  const q=s=>root.querySelector(s), box=q('section')
  let timer
  q('button').onclick=async()=>{
    clearInterval(timer)
    q('output').textContent='Computing…'
    try {
      const param=JSON.parse(q('textarea').value)
      const d=await execute(param)
      q('output').textContent=d.evidence
      q('textarea').value=JSON.stringify({...d.config,...param},null,2)
      const {nodes,edges}=d.network, n=d.config.hours
      let r=d.runs[0], edge=0, tick=0
      const scale=(axis,size)=>{
        const a=nodes.map(p=>p[axis]), min=Math.min(...a)
        return i=>35+size*(a[i]-min)/(Math.max(...a)-min||1)
      }
      const x=scale(0,810), y=scale(1,300), f=v=>Number(v).toFixed(2)
      box.innerHTML=`<p>Scenario costs · risk index · ★ Pareto frontier · missed trips require review</p>
      <table><thead><tr>${'Policy kg Risk Hours NOK Sensitive-kg Fuel-L Missed'.split(' ').map(k=>'<th>'+k+'</th>').join('')}</tr></thead>
      <tbody>${d.runs.map((s,i)=>`<tr><td><button data-p="${i}">${s.policy} ${s.frontier?'★':''}</button></td>${[s.salt_kg,s.risk,s.hours,s.nok,s.sensitive_kg,s.fuel_l,s.missed].map(v=>'<td>'+f(v)+'</td>').join('')}</tr>`).join('')}</tbody></table>
      <div style="position:sticky;top:0;background:#123041;color:white;padding:10px"><button id="play">▶ / Ⅱ</button>
      <input type="range" min="0" max="${60*n-1}" value="0" style="width:42%">
      <select>${['friction','surface_c','salt_g_m2','runoff_kg','ice_pct','snow_mm','applied'].map(k=>'<option>'+k+'</option>').join('')}</select> <b></b></div>
      <article></article>`
      function draw(){
        const h=Math.floor(tick/60), m=tick%60, key=q('select').value
        q('b').textContent=r.policy+' · '+h+':'+String(m).padStart(2,'0')
        q('input').value=tick
        const rows=r.rows.filter(a=>a.hour===h), history=r.rows.filter(a=>a.edge===edge)
        const vals=rows.map(a=>a[key]), lo=Math.min(...vals), hi=Math.max(...vals)
        const jobs=r.jobs.filter(j=>j.hour===h)
        q('article').innerHTML=`<svg viewBox="0 0 880 380" style="width:100%;background:#102839">
        ${rows.map(a=>{
          const [u,v]=edges[a.edge], hue=210-185*(a[key]-lo)/(hi-lo||1)
          const dx=x(v)-x(u),dy=y(u)-y(v),len=Math.hypot(dx,dy)||1
          return `<line data-edge="${a.edge}" style="cursor:pointer" transform="translate(${-5*dy/len} ${5*dx/len})" x1="${x(u)}" y1="${370-y(u)}" x2="${x(v)}" y2="${370-y(v)}" stroke="${edge===a.edge?'white':'hsl('+hue+' 80% 60%)'}" stroke-width="8"><title>Edge ${a.edge} · ${u} → ${v} · ${f(a[key])}</title></line>`
        }).join('')}
        ${jobs.filter(j=>j.start<=m&&m<j.end).map(j=>{
          const t=Math.max(0,m-j.start-j.reload)/(j.end-j.start-j.reload)*j.path.length
          const [u,v]=edges[j.path[Math.floor(t)]], z=t%1
          return `<circle cx="${x(u)*(1-z)+x(v)*z}" cy="${370-y(u)*(1-z)-y(v)*z}" r="8" fill="#ffba35"><title>Truck ${j.truck}</title></circle>`
        }).join('')}</svg>
        Blue ${f(lo)} → orange ${f(hi)} · selected edge ${edge} white · schematic vehicle interpolation
        <h3>Dispatch · click a trip to inspect</h3>
        ${d.fleet.map((_,i)=>`Truck ${i}<div style="position:relative;height:25px;background:#dce6ed">${jobs.filter(j=>j.truck===i).map(j=>`<button data-edge="${j.edge}" title="Remaining ${f(j.hopper)} kg · ${f(j.brine)} L · reload ${j.reload} min" style="position:absolute;overflow:hidden;padding:0;left:${j.start/0.6}%;width:${(j.end-j.start)/0.6}%">${j.edge}</button>`).join('')}</div>`).join('')}
        <p>Edge ${edge} · request / applied in g/m² · forecast ± band in °C. Risk increases as friction falls below 0.5.</p>
        <div style="overflow:auto;max-height:360px"><table><thead><tr>${Object.keys(history[0]).map(k=>'<th>'+k+'</th>').join('')}</tr></thead>
        <tbody>${history.map(a=>`<tr style="background:${a.hour===h?'#ceebed':'transparent'}">${Object.values(a).map(v=>'<td>'+f(v)+'</td>').join('')}</tr>`).join('')}</tbody></table></div>
        <details><summary>Missed jobs · ${r.missed}</summary>${r.violations.map(a=>a.join(' · ')).join('<br>')}</details>`
      }
      box.onclick=e=>{
        const a=e.target.dataset
        if(a.p!==undefined)r=d.runs[+a.p]
        if(a.edge!==undefined)edge=+a.edge
        if(e.target.id==='play'){
          if(timer){clearInterval(timer);timer=null}
          else timer=setInterval(()=>{if(!root.contains(box)){clearInterval(timer);return}tick=(tick+3)%(60*n);draw()},350)
        }
        if(a.p!==undefined||a.edge!==undefined)draw()
      }
      q('input').oninput=e=>{tick=+e.target.value;draw()}
      q('select').onchange=draw
      draw()
    }catch(e){q('output').textContent=e.message}
  }
}
