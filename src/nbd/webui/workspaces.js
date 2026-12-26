const $=s=>document.querySelector(s)
const workflows={winter:'vegvesen_winter',solar:'fusen',safety:'vegvesen',install:'fusen_install'}
const model=Object.hasOwn(workflows,location.hash.slice(1))?location.hash.slice(1):'winter'
window.onhashchange=()=>location.reload()
for(const a of document.querySelectorAll('nav a'))a.setAttribute('aria-current',a.hash==='#'+model)
$('#full').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('main').requestFullscreen()
$('#report').onclick=()=>{ $('#record').open=true; window.print() }
let raw, last, generation=0
$('#save').onclick=()=>{
  // Save original canonical bytes. JS round trips would erase integer/float distinctions.
  const url=URL.createObjectURL(new Blob([raw],{type:'application/json'}))
  const a=document.createElement('a')
  a.href=url
  a.download=model+'-'+last.id+'.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(url),3000)
}
function summary(r){
  if(model==='winter')return Object.fromEntries(r.runs.map(x=>[x.policy,{salt_kg:x.salt_kg,risk:x.risk,cost_NOK:x.nok,missed:x.missed}]))
  if(model==='safety')return {spend:r.spend,weighted_benefit:r.weighted_benefit,holdout_MAE:r.mae}
  if(model==='solar')return {size:r.size,NPV_NOK:r.npv,financial_sensitivity:r.npv_quantiles}
  return {before:r.before.makespan,after:r.after.makespan}
}
async function job(action,body={id:$('#jobId').value}){
  const response=await fetch('/api/jobs/'+action,{method:'POST',headers:{
    'Content-Type':'application/json','X-NBD-Token':$('#token').value,'X-Study-Token':$('#studyKey').value
  },body:JSON.stringify(body)})
  const data=await response.json()
  if(!response.ok)throw Error(data.error||response.statusText)
  return data
}
for(const [id,action] of Object.entries({jobCancel:'cancel',jobStatus:'status',jobMetrics:'metrics',jobExport:'download'})){
  $('#'+id).onclick=async()=>{
    try{
      const data=await job(action)
      if(data.packet){
        const a=document.createElement('a')
        a.href=URL.createObjectURL(new Blob([data.packet],{type:'application/json'}))
        a.download='private-study.json'
        a.click()
        setTimeout(()=>URL.revokeObjectURL(a.href),3000)
      }else $('#jobNote').textContent=JSON.stringify(data,null,2)
    }catch(e){$('#jobNote').textContent=e.message}
  }
}
async function queued(params,ticket){
  const {id}=await job('submit',{model,params,parent:last?.id})
  $('#jobId').value=id
  for(let attempt=0;attempt<600&&ticket===generation;attempt++){
    const s=await job('status',{id})
    $('#trial').textContent=id+' · '+s.state
    if(s.state==='complete')return (await job('download',{id})).packet
    if(!['queued','running'].includes(s.state))throw Error(s.error||s.state)
    await new Promise(resolve=>setTimeout(resolve,2000))
  }
  throw Error('Automatic polling stopped. Use the job ID to retrieve the result.')
}
async function execute(params){
  const ticket=++generation
  $('#save').disabled=$('#report').disabled=true
  $('#trial').textContent='Computing · previous charts are stale until this run completes'
  $('#extra').replaceChildren()
  const response=$('#asyncMode').checked?{ok:true,text:()=>queued(params,ticket)}:await fetch('/api/experiment',{method:'POST',headers:{'Content-Type':'application/json','X-NBD-Token':$('#token').value},
    body:JSON.stringify({model,params,parent:last?.id})})
  const bytes=await response.text()
  if(ticket!==generation)throw Error('Superseded by later inputs')
  const {result,record,error}=JSON.parse(bytes)
  if(!response.ok){$('#trial').textContent='Run withheld · previous values are stale';throw Error(error||response.statusText)}
  const {parameters,contract,...meta}=record
  const current={id:record.id,inputs:record.input_digest,metrics:summary(result)}
  $('#record pre').textContent=JSON.stringify({current,previous:last||null,meta,contract},null,2)
  $('#trial').textContent=record.id+' · '+record.classification+' · '+record.elapsed_s.toFixed(3)+' s'
  raw=bytes
  last=current
  $('#save').disabled=$('#report').disabled=false
  if(model==='solar')solarFlows(result)
  import("/engineering_views.js").then(({supplement})=>{if(ticket===generation)supplement($("#extra"),model,result)}).catch(()=>$("#extra").append("Additional diagrams unavailable. Use the experiment export."))
  import('/optional_views.js').then(({optionalViews})=>{if(ticket===generation)optionalViews($('#extra'),model,result)}).catch(()=>{})
  return result
}
function solarFlows(r){
  // Common thickness scale for all links. Storage includes losses and final inventory.
  const total=k=>r.series[k].reduce((a,b)=>a+b,0)
  const links=[['PV','Building',total('direct')],['PV','Storage',total('charge')],['PV','Export',total('exported')],
    ['Grid','Building',total('imported')],['Battery discharge','Building',total('discharge')]]
  const scale=205/Math.max(1,links.reduce((n,l)=>n+l[2],0))
  const layout=i=>{
    let y=25
    const positions={}
    for(const name of new Set(links.map(l=>l[i]))){
      const height=scale*links.filter(l=>l[i]===name).reduce((n,l)=>n+l[2],0)
      positions[name]={y,mid:y+height/2}
      y+=height+35
    }
    return positions
  }
  const left=layout(0),right=layout(1)
  const bands=links.map(([a,b,value],i)=>{
    const w=value*scale,y=left[a].y+w/2,z=right[b].y+w/2
    left[a].y+=w;right[b].y+=w
    return '<path fill="none" stroke="'+['#008378','#5574af','#db8c35','#6c94a7','#724891'][i]+'" opacity=".7" stroke-width="'+w+'" d="M175 '+y+' C395 '+y+' 405 '+z+' 625 '+z+'"><title>'+a+' → '+b+' · '+value.toFixed(1)+' kWh</title></path>'
  })
  const labels=(nodes,x,anchor)=>Object.entries(nodes).map(([k,n])=>'<text x="'+x+'" y="'+(n.mid+4)+'" text-anchor="'+anchor+'">'+k+'</text>').join('')
  $('#extra').innerHTML='<article class="card"><h3>Annual AC transfers · kWh</h3><svg viewBox="0 0 800 315">'+bands.join('')+labels(left,165,'end')+labels(right,635,'start')+'</svg>Hover for totals from rounded hourly data. Storage input and discharge are separate transfers. Their difference includes losses and final inventory.</article>'
}
$('#tools').ontoggle=async()=>{
  if(!$('#tools').open)return
  const items=await (await fetch('/api/capabilities')).json()
  const browser=['maplibregl','deck','THREE','echarts'].map(k=>k+' · '+(globalThis[k]?'host supplied':'native SVG / canvas'))
  $('#tools pre').textContent=browser.concat(items.map(r=>r.name+' · '+(r.detected?(r.version||'detected'):'absent')+(r.configured===false?' · service unset':'')+' · fallback '+r.fallback)).join('\n')
}
try{
  const {mount}=await import('/'+model+'_lab.js')
  mount($('#studio'),execute)
}catch(e){
  $('#studio').innerHTML='<a href="/labs#'+workflows[model]+'">Open existing workflow</a>'
  $('#trial').textContent=e.message
}

