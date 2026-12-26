import {mountFinance} from './finance.js'
const $=q=>document.querySelector(q), out=$('#out'), form=$('form')
const colors=['#087b73','#ce681c','#4767b8','#97498b','#658431','#af3e46']
const escapeText=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))
const title=s=>escapeText(s.replaceAll('_',' '))
const fmt=v=>v!==''&&v!=null&&Number.isFinite(+v)?Number(v).toLocaleString('en',{maximumFractionDigits:3}):escapeText(v)
const labs={
 vegvesen_winter:['Fleet','Molde · Winter service','Compare coverage, shift distance and material demand. Hopper deficits flag routes requiring replanning.',{n_segments:45,n_trucks:5,shift_km:260,speed_kmh:35,dose_g_m2:10,residual_g_m2:0,width_m:3.5,loss_fraction:0.2,hopper_kg:5000,seed:21,use_osm:false,fast:true},['salt_applied_kg','fleet_hours_optimised','hopper_deficit_kg','trucks_over_capacity']],
 storm:['Storm','Winter · Treatment policies','The same synthetic front drives three policies. Forecast errors are paired across policies. This experiment is independent of the fleet run.',{hours:24,trials:20,forecast_sigma_c:1,service_km:1,dose_g_m2:10,residual_g_m2:0,width_m:3.5,seed:21}],
 vegvesen:['Safety','Road safety · Investment portfolio','Change budget and effectiveness. The range holds the portfolio fixed and varies treatment effect. It is a scenario range.',{budget_mnok:60,measure_effect:0.30,effect_spread:0.10,seed:5},['avoided_accidents_5y_optimised','avoided_accidents_5y_low','avoided_accidents_5y_high','budget_remaining_mnok']],
 fusen:['Dispatch','FUSen · Battery dispatch','Compare PV alone with storage over the same window. Demand is synthetic. Savings apply only to the displayed period.',{start:'2023-06-01',days:14,lat:59.91,lon:10.75,kwp:400,cap_kwh:400,p_kw:200,eta:0.92,peak_tariff_nok_per_kw:90,wear_nok_per_kwh:0},['net_saving_nok_window','peak_reduction_kw','equivalent_full_cycles','wear_cost_nok']],
 finance:['Finance','FUSen · Lifecycle economics','Enter independent annual assumptions. Short dispatch windows are never annualised here.'],
 fusen_install:['Installation','FUSen · Installation measures','Synthetic sites and coded motion samples. Team payouts are hypothetical and subject to a rework guardrail.',{n_sites:6,budget_nok:25000,incentive_share:0.2,rework_guardrail_pct:3.5,labour_rate_nok_per_h:650,n_installers:8,hoist_cycle_min:2,panels_per_lift:2,seed:41},['modelled_saving_nok','net_benefit_nok','cycle_makespan_before_min','cycle_makespan_after_min']],
 hoist:['Crew replay','FUSen · Shared hoist','Isolate queueing with a constant panel time and one lift resource. Compare crew count against panels per lift.',{panels:48,minutes:5,crews:4,hoist_cycle_min:2,panels_per_lift:2}]
}
const bounds={hours:[1,168],trials:[1,500],panels:[1,500],days:[1,31],n_trucks:[1,30],n_segments:[2,200],n_sites:[1,50],crews:[1,30],n_installers:[2,60],panels_per_lift:[1,100],seed:[0,999999],lat:[-90,90],lon:[-180,180]}
const table=rows=>!rows.length?'':'<div class="scroll"><table><thead><tr>'+Object.keys(rows[0]).map(k=>'<th>'+title(k)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+Object.keys(rows[0]).map(k=>'<td>'+fmt(r[k])+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'
const panel=(heading,body)=>'<article><h2>'+escapeText(heading)+'</h2>'+body+'</article>'
const metrics=items=>'<article class="metrics">'+items.map(({key,value,unit})=>'<div><small>'+title(key)+'</small><strong>'+fmt(value)+'</strong>'+escapeText(unit)+'</div>').join('')+'</article>'
function trace(rows,keys,heading,x='time'){
 const values=rows.flatMap(r=>keys.map(k=>Number(r[k]))).filter(Number.isFinite)
 if(!values.length)return ''
 const lo=Math.min(0,...values),hi=Math.max(0,...values),Y=v=>180-155*(v-lo)/(hi-lo||1),X=i=>76+700*i/Math.max(1,rows.length-1)
 let svg='<svg viewBox="0 0 800 216" role="img" aria-label="'+escapeText(heading)+'">'
 for(let j=0;j<=4;j++){let v=lo+(hi-lo)*j/4
 svg+='<path stroke="#d8e4e6" d="M76 '+Y(v)+'h700"/><text x="68" text-anchor="end" y="'+(Y(v)+4)+'">'+fmt(v)+'</text>'}
 keys.forEach((key,j)=>{
 const color=colors[j%colors.length]
 svg+='<polyline stroke="'+color+'" fill="none" stroke-width="2" points="'+rows.map((r,i)=>X(i)+','+Y(+r[key])).join(' ')+'"/>'
 svg+=rows.map((r,i)=>'<circle r="3" fill="'+color+'" cx="'+X(i)+'" cy="'+Y(+r[key])+'"><title>'+escapeText(r[x]??i)+' · '+title(key)+' '+fmt(r[key])+'</title></circle>').join('')
 })
 return panel(heading,keys.map((k,j)=>'<b style="color:'+colors[j]+'">● '+title(k)+'</b>').join(' &nbsp; ')+svg+'<text x="76" y="205">'+escapeText(rows[0][x]??0)+'</text><text x="776" text-anchor="end" y="205">'+escapeText(rows.at(-1)[x]??rows.length-1)+'</text></svg>')
}
function gantt(rows,crew){
 const lane=crew?'crew':'truck_optimised',groups=[...new Set(rows.map(r=>r[lane]))],end=Math.max(...rows.map(r=>+r.finish_min))
 if(!(end>0))return '<div class="note">No feasible timeline available.</div>'
 const x=t=>85+690*t/end
 let svg='<svg viewBox="0 0 800 '+(groups.length*30+45)+'">'
 groups.forEach((id,i)=>{
 const y=i*30+8
 svg+='<text x="2" y="'+(y+15)+'">'+(crew?'Crew ':'Truck ')+escapeText(id)+'</text>'
 rows.filter(r=>r[lane]===id).forEach(r=>{
 const times=crew?[r.request_min,r.lift_start_min,r.install_start_min,r.finish_min]:[r.start_min,r.finish_min]
 times.slice(1).forEach((t,j)=>{svg+='<rect x="'+x(times[j])+'" y="'+y+'" width="'+Math.max(0,x(t)-x(times[j]))+'" height="20" stroke="white" stroke-width=".5" fill="'+(crew?[colors[1],colors[2],colors[0]][j]:+r.hopper_deficit_kg>0?colors[5]:r.priority==='A'?colors[0]:colors[2])+'"><title>'+fmt(times[j])+' – '+fmt(t)+' min · '+(crew?fmt(r.panels)+' panels':'stop '+fmt(r.stop_order)+' · '+fmt(r.salt_applied_kg)+' kg')+'</title></rect>'})
 })
 })
 for(let j=0;j<=5;j++)svg+='<text text-anchor="middle" x="'+x(j*end/5)+'" y="'+(groups.length*30+26)+'">'+fmt(j*end/5)+'</text>'
 return panel('Schedule · minutes', '<small>'+(crew?'Orange queue · blue hoist · green installation':'Green priority A · blue other · red hopper deficit')+'</small>'+svg+'</svg>')
}
function map(rows){
 const xs=rows.map(r=>+r.lon),ys=rows.map(r=>+r.lat),min=Math.min(...xs),top=Math.max(...ys)
 const scale=Math.min(700/((Math.max(...xs)-min)*Math.cos(top*Math.PI/180)||1),290/(top-Math.min(...ys)||1))
 const point=r=>[45+(+r.lon-min)*scale*Math.cos(top*Math.PI/180),22+(top-r.lat)*scale]
 let lines='',dots=''
 for(const truck of new Set(rows.map(r=>r.truck_optimised))){
 const group=rows.filter(r=>r.truck_optimised===truck).sort((a,b)=>a.stop_order-b.stop_order)
 const color=colors[+truck%colors.length]||'#999'
 lines+='<polyline fill="none" stroke="'+color+'" opacity=".55" stroke-width="2" points="'+group.map(point).join(' ')+'"/>'
 for(const r of group){const [x,y]=point(r)
 dots+='<circle cx="'+x+'" cy="'+y+'" r="'+(r.priority==='A'?6:4)+'" stroke="white" fill="'+color+'"><title>Truck '+fmt(truck)+' · stop '+fmt(r.stop_order)+' · '+fmt(r.finish_min)+' min · '+fmt(r.salt_applied_kg)+' kg</title></circle>'}
 }
 return panel('Stop sequence · north up','<small>Local coordinate sketch. Lines connect service points directly and omit depot legs. Hover for timing.</small><svg viewBox="0 0 800 335">'+lines+dots+'</svg>')
}
const previous=new Map()
function render(id,data){
 const {rows,run}=data
 let html='<p class="note">Unvalidated research scenario · '+escapeText(data.research_metadata?.id)+' · '+escapeText(data.research_metadata?.scope)+'</p>'
 if(run){
 html+='<div class="note">'+escapeText(run.data_source)+' · '+escapeText(run.claim_scope)+' · '+escapeText(run.run_id)+'</div>'
 if(!run.all_passed){out.innerHTML=html+panel('Result withheld',escapeText(run.refused||'Workflow gate failed')+table(run.checks||[]));return}
 const focus=run.kpis.filter(k=>labs[id][4].includes(k.key))
 html+=metrics(focus)
 const old=previous.get(id)
 if(old){
 const diff=focus.flatMap(k=>{
 const prior=old.kpis.find(t=>t.key===k.key)
 return prior?[{metric:k.key,previous:prior.value,current:k.value,delta:k.value-prior.value}]:[]})
 const changes=Object.entries(run.parameters).filter(([k,v])=>old.parameters[k]!==v).map(([k,v])=>k+' '+old.parameters[k]+' → '+v)
 html+=panel('Compared with '+old.run_id,'<p>'+escapeText(changes.join(' · ')||'Same parameters')+'</p><small>Descriptive differences only. Source snapshots may vary.</small>'+table(diff))}
 previous.set(id,run)
 }
 if(id==='storm'){
 html+=panel('Policy outcomes · trial zero and forecast percentiles',table(data.strategies))
 const keys=data.strategies.map(s=>s.strategy)
 const policies=keys.map(k=>rows.filter(r=>r.strategy===k))
 html+=trace(policies[0],['surface_c','forecast_c'],'Surface and next-hour forecast · °C','hour')
 for(const [metric,heading] of [['ice_mm','Ice · mm'],['salt_g_m2','Residual salt · g/m²'],['applied_g_m2','Treatment · g/m²']]){
 const wide=policies[0].map((r,i)=>Object.fromEntries([['hour',r.hour],...keys.map((k,j)=>[k,policies[j][i][metric]])]))
 html+=trace(wide,keys,heading,'hour')}
 html+=panel('Assumptions',data.assumptions.map(s=>'<p>'+escapeText(s)+'</p>').join(''))
 }else if(id==='hoist'){
 html+=metrics([{key:'completion',value:Math.max(...rows.map(r=>r.finish_min)),unit:'min'},{key:'total_queue',value:rows.reduce((n,r)=>n+r.queue_min,0),unit:'crew-min'}])+gantt(rows,true)
 }else if(id==='vegvesen_winter'){
 if(rows.some(r=>+r.hopper_deficit_kg>0))html+='<div class="note">Material capacity exceeded. Refill stops are absent from this schedule.</div>'
 if(rows.length&&rows[0].finish_min!=null)html+=map(rows)+gantt(rows,false)
 else html+='<p>Timeline unavailable for this assignment.</p>'
 }else if(id==='fusen'){
 html+=trace(rows,['baseline_import_kw','grid_import'],'Grid import · kW')+trace(rows,['load_kw','pv_kw'],'Building and roof · kW')+trace(rows,['soc'],'Stored energy · kWh')+trace(rows,['charge','discharge'],'Battery flows · kWh per hour')+trace(rows,['spot_raw','price'],'Raw and model prices · NOK/kWh')
 }else if(id==='vegvesen'){
 const ranked=[...rows].sort((a,b)=>b.eb_risk_5y-a.eb_risk_5y).map((r,i)=>({...r,rank:i+1}))
 html+=trace(ranked,['accidents_5y','model_expected_5y','eb_risk_5y'],'Five-year counts · segments ordered by fitted risk','rank')
 html+=panel('Selected stretches · effect scenarios',table(ranked.filter(r=>['True','1','1.0'].includes(r.selected)).map(r=>({rank:r.rank,segment:r.segment??r.segment_id,cost_mnok:r.measure_cost_mnok,low:r.benefit_low,central:r.benefit,high:r.benefit_high,benefit_per_mnok:r.benefit_per_mnok}))))
 }else if(id==='fusen_install'){
 html+=panel('Interventions · NOK',table(rows.map(r=>({measure:r.label,selected:r.selected,cost:r.cost_nok,modelled_saving:r.saving_nok,before_bonus:r.saving_nok-r.cost_nok}))))
 }
 if(run){
 if(data.simulation){
 const s=data.simulation
 html+=panel('Conditional avoided accidents · five years',table(s.rows)+'<p>Optimised higher in '+fmt(100*s.share_strictly_better)+'% of draws, tied in '+fmt(100*s.share_tied)+'%. Each treatment varies by the mean of one common and one segment-specific uniform shock within the configured spread. Both portfolios face identical shocks. Fitted risks are held fixed.</p>')
 }
 if(data.sizing?.length){
 const cells=data.sizing,powers=[...new Set(cells.map(c=>c.kw))],caps=[...new Set(cells.map(c=>c.kwh))]
 const net=cells.map(c=>c.net_nok),lo=Math.min(...net),hi=Math.max(...net)
 const matrix='<div class="scroll"><table><tr><th>kWh / kW</th>'+powers.map(p=>'<th>'+fmt(p)+'</th>').join('')+'</tr>'+caps.map(cap=>'<tr><th>'+fmt(cap)+'</th>'+powers.map(p=>{
 const c=cells.find(c=>c.kwh===cap&&c.kw===p)
 return '<td style="background:rgba(25,175,143,'+(.06+.47*(c.net_nok-lo)/(hi-lo||1))+')" title="Peak '+fmt(c.peak_kw)+' kW · Wear '+fmt(c.wear_nok)+' NOK">'+fmt(c.net_nok)+'</td>'
 }).join('')+'</tr>').join('')+'</table></div>'
 html+=panel('Window savings after wear · NOK',matrix+'<small>Darker cells have higher window savings. Capital costs excluded. Hover for peak and wear.</small>')
 }
 if(run.surface)html+=panel(run.surface.label,table(run.surface.rows))
 html+='<details><summary>All metrics and sources</summary>'+table(run.kpis)+'</details>'
 }
 html+='<details><summary>Inspect '+rows.length+' source rows</summary>'+table(rows)+'</details><button id="download">Export experiment JSON</button>'
 out.innerHTML=html
 $('#download').onclick=()=>{
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
 const a=document.createElement('a');a.href=url;a.download=id+'-'+(run?.run_id||Date.now())+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
}
let version=0
function openLab(){
 const id=Object.hasOwn(labs,location.hash.slice(1))?location.hash.slice(1):'vegvesen_winter'
 const [,heading,description,defaults]=labs[id]
 version++
 $('nav').innerHTML=Object.entries(labs).map(([key,[name]])=>'<button data-id="'+key+'" aria-pressed="'+(key===id)+'">'+name+'</button>').join('')
 $('nav').onclick=e=>{if(e.target.dataset.id)location.hash=e.target.dataset.id}
 $('h1').textContent=heading;$('#intro').textContent=description;out.innerHTML='';$('#status').textContent=''
 $('aside').hidden=!defaults
 if(!defaults){mountFinance(out);return}
 form.innerHTML=Object.entries(defaults).map(([key,v])=>{
 const range=bounds[key],type=typeof v==='boolean'?'checkbox':key==='start'?'date':'number'
 return '<label>'+title(key)+' <input name="'+key+'" type="'+type+'" '+(type==='checkbox'?(v?'checked':''):'required value="'+v+'"')+(type==='number'?(range?' step="1" min="'+range[0]+'" max="'+range[1]+'"':' step="any" min="0"'):'')+'></label>'
 }).join('')+(['fusen','vegvesen'].includes(id)?'<label><input type="checkbox" name="extended"> '+(id==='fusen'?'Solve capacity × power grid':'Draw 2,000 paired effects')+'</label>':'')+'<button>Run experiment</button>'
 form.oninput=()=>{$('#status').textContent='Inputs changed. Run to update results.';out.innerHTML='';version++;form.querySelector('button').disabled=false}
 form.onsubmit=async e=>{
 e.preventDefault()
 const ticket=++version,button=form.querySelector('button'),params={}
 for(const key of Object.keys(defaults)){const input=form.elements.namedItem(key);params[key]=input.type==='checkbox'?input.checked:input.type==='date'?input.value:input.valueAsNumber}
 button.disabled=true;out.innerHTML='';$('#status').textContent='Computing '+heading+'…'
 try{
 const response=await fetch('/api/labs',{method:'POST',headers:{'Content-Type':'application/json','X-NBD-Token':$('#token').value},body:JSON.stringify({demo:id,params,extended:!!form.elements.namedItem("extended")?.checked})})
 const data=await response.json()
 if(ticket!==version)return
 if(!response.ok)throw Error(data.error||response.statusText)
 render(id,{...data,inputs:params});$('#status').textContent=''
 }catch(error){if(ticket===version)$('#status').textContent=error.message}
 finally{button.disabled=false}
 }
}
window.addEventListener('hashchange',openLab)
openLab()
