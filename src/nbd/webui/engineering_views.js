// All diagrams consume the current experiment. No reference data or network requests.
const fmt=x=>Number(x).toLocaleString('en',{maximumFractionDigits:2})
const card=(name,body)=>'<article class="card"><h3>'+name+'</h3>'+body+'</article>'
function bar(label,value,max,unit=''){
  return '<div style="display:grid;grid-template-columns:145px 1fr 115px;gap:8px;align-items:center;margin:8px 0">'+label+'<div style="background:#dfebed"><div style="height:14px;background:#147b75;width:'+100*value/(max||1)+'%"></div></div>'+fmt(value)+' '+unit+'</div>'
}
function roof(root,columns,rows,count,tilt){
  // Orthographic projection of a flat panel array. Orientation affects this view only.
  const box=document.createElement('article')
  box.className='card'
  box.innerHTML='<h3>Concept roof · 3D projection</h3><label>Orbit <input type="range" min="-180" max="180" value="35"></label><label>Elevation <input type="range" min="10" max="85" value="40"></label> <button>Export OBJ</button><div></div><small>Nominal 1 × 2 display units. No structural, clearance or site survey claim.</small>'
  root.append(box)
  const [orbit,elevation]=box.querySelectorAll('input')
  const angle=tilt*Math.PI/180
  const vertex=(x,y)=>[x-columns/2,(y-rows)*Math.cos(angle),(y-rows)*Math.sin(angle)]
  const panels=Array.from({length:count},(_,i)=>{
    const x=i%columns,y=2*Math.floor(i/columns)
    return [vertex(x,y),vertex(x+.96,y),vertex(x+.96,y+1.96),vertex(x,y+1.96)]
  })
  function paint(){
    const a=orbit.value*Math.PI/180,b=elevation.value*Math.PI/180
    const scale=310/Math.hypot(columns,rows*2)
    function project([x,y,z]){
      const u=x*Math.cos(a)-y*Math.sin(a),v=x*Math.sin(a)+y*Math.cos(a)
      return [400+u*scale,180+scale*(v*Math.sin(b)-z*Math.cos(b))]
    }
    box.querySelector('div').innerHTML='<svg viewBox="0 0 800 360" style="width:100%;background:#e7f0f2">'+panels.map((points,i)=>'<polygon fill="'+(i%2?'#22536c':'#19495e')+'" stroke="#93cad2" stroke-width=".45" points="'+points.map(project).join(' ')+'"><title>Module '+(i+1)+'</title></polygon>').join('')+'</svg>'
  }
  orbit.oninput=elevation.oninput=paint
  box.querySelector('button').onclick=()=>{
    const obj=panels.flatMap((points,i)=>[...points.map(p=>'v '+p.join(' ')),'f '+[1,2,3,4].map(j=>4*i+j).join(' ')]).join('\n')
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([obj],{type:'text/plain'}));link.download='concept-roof.obj'
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000)
  }
  paint()
}
function solar(root,r){
  const p=r.parameters,n=Math.round(r.size[0]*1000/p.module_W),cols=Math.ceil(Math.sqrt(2*n))
  if(n>0&&n<=5000)roof(root,cols,Math.ceil(n/cols),n,p.tilt)
  const scenarios=Object.entries(r.sensitivity).map(([k,v])=>[k,...v.map(x=>x-r.npv)]).sort((a,b)=>Math.abs(b[2]-b[1])-Math.abs(a[2]-a[1]))
  const scale=220/Math.max(1,...scenarios.flatMap(a=>a.slice(1).map(Math.abs)))
  const diagram=scenarios.map(([k,x,y],i)=>'<text x="5" y="'+(i*60+30)+'">'+k+'</text>'+[x,y].map((d,j)=>'<rect x="'+(395+Math.min(0,d*scale))+'" y="'+(i*60+j*20+6)+'" width="'+Math.abs(d*scale)+'" height="18" fill="'+(j?'#096c68':'#cb8032')+'"><title>'+fmt(d)+' NOK</title></rect>').join('')+'<text x="630" y="'+(i*60+30)+'">'+fmt(x)+' / '+fmt(y)+'</text>').join('')
  const low=Math.min(...r.surface.map(s=>s.npv)),range=Math.max(...r.surface.map(s=>s.npv))-low
  const cells=r.surface.map(s=>'<tr><td>'+s.size.map(fmt).join(' / ')+'</td><td style="background:rgba(30,166,139,'+(.05+.45*(s.npv-low)/(range||1))+')">'+fmt(s.npv)+'</td><td>'+s.npv_quantiles.map(fmt).join(' · ')+'</td></tr>').join('')
  root.insertAdjacentHTML('beforeend',card('NPV change · NOK','Orange −20% input · green +20% input. All other assumptions fixed.<svg viewBox="0 0 890 190" style="width:100%"><path stroke="#abc" d="M395 0v180"/>'+diagram+'</svg>')+card('Sampled design surface · NOK','<table><tr><th>kWp / kWh / kW</th><th>NPV</th><th>P10 · P50 · P90</th></tr>'+cells+'</table>'))
}
function installation(root,r){
  const p=r.params
  roof(root,p.columns,p.rows,p.columns*p.rows,0)
  const view=document.createElement('div')
  root.append(view)
  const slider=document.querySelector('#studio input[type=range]'),mode=document.querySelector('#studio select')
  function draw(){
    const sample=r[mode.value],end=sample.makespan*Number(slider.value)/100
    const density=new Float64Array(p.columns*p.rows),last=new Map()
    function segment(a,b){
      const length=Math.hypot(a[0]-b[0],a[1]-b[1]),n=Math.ceil(length*8)
      for(let i=0;i<n;i++){
        const t=(i+.5)/n
        const x=Math.min(p.columns-1,Math.floor(a[0]*(1-t)+b[0]*t)),y=Math.floor((a[1]*(1-t)+b[1]*t)/2)
        density[y*p.columns+x]+=length/n
      }
    }
    for(const job of sample.jobs){
      if(job.fit>end)continue
      segment(last.get(job.crew)||sample.stage,sample.stage)
      const target=[job.x,job.y]
      segment(sample.stage,target);last.set(job.crew,target)
    }
    const peak=Math.max(...density)||1
    const map=Array.from(density,v=>'<div style="padding:6px;background:rgba(12,122,113,'+(.05+.55*v/peak)+')">'+fmt(v)+'</div>').join('')
    const totals={...sample.totals,lifting:sample.jobs.length*p.crane_min}
    const keys=['queue','lifting','walking','assembly','rework','weather']
    const max=Math.max(...keys.map(k=>totals[k]))
    const input=sample.installed_kg+sample.discarded_kg,f=sample.installed_kg/input
    view.innerHTML=card('Movement density · completed walks through '+fmt(end)+' min','<div style="display:grid;grid-template-columns:repeat('+p.columns+',minmax(48px,1fr));gap:2px">'+map+'</div>Team metres per cell · sampled straight paths')+
      card('Whole trial · team minutes by activity',keys.map(k=>bar(k,totals[k],max,'min')).join(''))+
      card('Material split · kg','<svg viewBox="0 0 810 200" style="width:100%"><path fill="none" stroke="#198178" stroke-width="'+120*f+'" d="M160 '+(40+60*f)+' C360 '+(40+60*f)+' 420 70 610 70"/><path fill="none" stroke="#c98542" stroke-width="'+120*(1-f)+'" d="M160 '+(100+60*f)+' C360 '+(100+60*f)+' 420 '+(135+60*f)+' 610 '+(135+60*f)+'"/><text x="5" y="102">Input '+fmt(input)+'</text><text x="625" y="76">Installed '+fmt(sample.installed_kg)+'</text><text x="625" y="180">Waste '+fmt(sample.discarded_kg)+'</text></svg>')
  }
  const controller=new AbortController()
  for(const el of [slider,mode])el.addEventListener('input',()=>view.isConnected?draw():controller.abort(),{signal:controller.signal})
  draw()
}
function safety(root,r){
  const all=r.segments.reduce((n,s)=>n+s.observed,0),serious=r.segments.reduce((n,s)=>n+s.serious,0)
  const funded=r.segments.filter(s=>s.funded).sort((a,b)=>b.per_mnok-a.per_mnok)
  let spent=0
  const bars=funded.map(s=>{
    const x=spent;spent+=s.cost
    return '<rect x="'+(x/(r.budget||1)*790)+'" width="'+s.cost/(r.budget||1)*790+'" height="35" fill="#13867b" stroke="white"><title>'+fmt(s.cost)+' MNOK · '+fmt(s.per_mnok)+' weighted units / MNOK</title></rect>'
  }).join('')
  root.innerHTML=card('Held-out crash counts',bar('Serious',serious,all,'cases')+bar('Other',all-serious,all,'cases'))+
    card('Budget allocation · highest benefit per MNOK first','<svg viewBox="0 0 790 35" style="width:100%;background:#e4edee">'+bars+'</svg>Unallocated '+fmt(r.budget-spent)+' MNOK')
}
export function supplement(root,model,result){
  if(model==='install')installation(root,result)
  if(model==='solar')solar(root,result)
  if(model==='safety')safety(root,result)
}
