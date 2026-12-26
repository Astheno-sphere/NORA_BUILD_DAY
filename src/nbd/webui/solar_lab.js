export function mount(root, execute) {
  const defaults = {
    Calendar:{year:2023,seed:41}, Roof:{latitude:59.91,longitude:10.75,elevation_m:50,area_m2:2400,obstruction:.08,tilt:25,azimuth:180,module_W:430,efficiency:.21,kWp:300,ac_kW:250,inverter_eff:.97,temp_coeff:-.004,shade:.04,soil:.02,wiring:.02,mismatch:.01,pv_fade:.005},
    Battery:{kWh:400,kW:150,C_rate:.5,reserve:.1,DoD:.85,eta:.94,forecast_sigma:.1,calendar_fade:.015,cycle_fade:.00005,replace_soh:.75},
    Economics:{import_fee:.35,export_factor:.9,peak_NOK_kW:90,pv_NOK_kWp:9000,battery_NOK_kWh:3000,power_NOK_kW:700,opex_fraction:.015,replacement_fraction:.65,discount:.06,life_years:20,price_sigma:.2,tariff_sigma:.1,capex_sigma:.1,load_growth:0,load_sigma:0,solar_sigma:0}
  };
  root.innerHTML = `<style>
  .solar-lab {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:16px}
  .solar-lab form {max-height:78vh;overflow:auto}
  .solar-lab label {display:flex;justify-content:space-between;padding:4px}
  .solar-lab input[type=number] {width:100px}
  .solar-lab output {min-width:0;grid-column:span 1}
  .solar-lab canvas,.solar-lab input[type=range] {width:100%}
  .solar-lab summary {cursor:pointer;padding:10px;border-bottom:1px solid #849bad66}
  .solar-lab article {padding:8px 0;font-variant-numeric:tabular-nums}
  </style><h2>FUSen · Annual design study</h2>
  <div class="solar-lab"><form>
  🔴 MANUAL: illustrative defaults. Confirm permission to transmit site data to this server. Use full-year hourly CSV with time (UTC offset), load_kw and optional spot, temp_c, wind_ms, snow_fraction, poa_wm2, pv_observed_kw, hourly import_fee and monthly peak_NOK_kW repeated each hour.
  <p><input type="file" accept=".csv"></p>Rates are fractions. Angles in degrees.
  ${Object.entries(defaults).map(([group,items])=>`<details ${group==='Battery'?'open':''}><summary>${group}</summary>${Object.entries(items).map(([name,v])=>`<label>${name}<input name="${name}" type="number" step="any" value="${v}" required></label>`).join('')}</details>`).join('')}
  <button type="submit">Evaluate annual scenarios</button></form>
  <output>Untested screening model · Select a file or run synthetic assumptions.</output></div>`;
  const form=root.querySelector('.solar-lab form'), out=root.querySelector('.solar-lab output');
  const fmt=v=>v==null?'—':v.toLocaleString('en-GB',{maximumFractionDigits:3});
  form.onsubmit=async event=>{
    event.preventDefault();
    const p=Object.fromEntries(new FormData(form));
    const file=form.querySelector('[type=file]').files[0];
    out.textContent='Computing…'; form.querySelector('button').disabled=true;
    try {
      if(file) p.csv=await file.text();
      const r=await execute(p), s=r.series;
      const metrics={NPV_NOK:r.npv,IRR_pct:r.irr_pct,payback_year:r.discounted_payback_year,LCOS_NOK_kWh:r.lcos_NOK_kWh,...r.totals};
      out.innerHTML=`<b>${r.evidence} · untested</b><p>CSV fields · ${r.customer_columns.join(', ')||'none'}. Other inputs modelled. Grid-only baseline. PV-only charging heuristic.</p>
      <p>Actual kWp / kWh / kW · ${r.size.map(fmt).join(' / ')}</p>
      <p>NPV P10 / P50 / P90 · ${r.npv_quantiles.map(fmt).join(' / ')} NOK · spot, demand rate and cell cost risk on one physical path</p>
      <details><summary>Monthly bills · NOK · energy and peak only</summary><table>
      <tr><th>Month</th><th>Grid only</th><th>Project</th><th>NOK/kW</th></tr>
      ${r.monthly_bills.map(b=>'<tr>'+[b.month,b.baseline_nok,b.project_nok,b.peak_NOK_kW].map(x=>'<td>'+fmt(x)+'</td>').join('')+'</tr>').join('')}</table></details>
      <details><summary>Yearly redispatch · minimum SOC reset</summary><table><tr><th>Year</th><th>Start kWh</th><th>Discharged kWh</th><th>Cycles</th><th>End SOH before replacement</th></tr>
      ${r.annual_ledger.map((a,i)=>'<tr>'+[i+1,a.capacity,a.shifted,a.cycles,a.end_health].map(x=>'<td>'+fmt(x)+'</td>').join('')+'</tr>').join('')}</table></details>
      ${r.pv_comparison?'<p>Observed PV · MAE '+fmt(r.pv_comparison.mae_kw)+' kW · bias '+fmt(r.pv_comparison.bias_kw)+' kW</p>':''}
      <select aria-label="Chart">${['Dispatch','PV heatmap','Irradiance heatmap','Load duration','Battery health','NPV frequency','NPV sensitivity','Energy flows'].map(x=>'<option>'+x+'</option>').join('')}</select>
      <canvas width="800" height="320"></canvas><input type="range" min="0" max="${r.time.length-1}" value="0"><article></article>
      <details open><summary>Annual performance</summary>${Object.entries(metrics).map(([k,v])=>`<label>${k}<b>${fmt(v)}</b></label>`).join('')}</details>
      <details><summary>Design grid · ranked by downside NPV</summary>kWp / kWh / kW → P10 NPV (NOK)
      ${r.surface.slice().sort((a,b)=>b.npv_quantiles[0]-a.npv_quantiles[0]).map(x=>`<p>${x.size.map(fmt).join(' / ')} → ${fmt(x.npv_quantiles[0])}</p>`).join('')}</details>`;
      const c=out.querySelector('canvas'), g=c.getContext('2d'), seek=out.querySelector('input'), view=out.querySelector('select');
      function draw(){
        const i=+seek.value, mode=view.selectedIndex;
        g.fillStyle='#102236'; g.fillRect(0,0,800,320);
        g.fillStyle='#eff8ff';g.font='20px sans-serif';
        out.querySelector('article').textContent=r.time[i]+' · '+['pv','load','imported','charge','discharge','soc'].map(k=>k+' '+fmt(s[k][i])+' kWh').join(' · ');
        if(mode===1||mode===2){
          const a=mode===1?s.pv:s.irradiance, max=Math.max(...a);
          g.fillText('Hourly index · 24 h rows from January 1 · 0–'+fmt(max)+(mode===1?' kWh':' W/m²'),12,26);
          a.forEach((v,j)=>{g.fillStyle='hsl(170,65%,'+(8+68*v/(max||1))+'%)';g.fillRect(20+2*Math.floor(j/24),40+11*(j%24),2,11)});
          c.onclick=e=>{seek.value=24*Math.floor((800*e.offsetX/c.clientWidth-20)/2)+Math.floor((320*e.offsetY/c.clientHeight-40)/11);draw()};
          return;
        }
        c.onclick=null;
        if(mode===6){
          g.fillText('NPV NOK · −20% / +20% input change',20,30);
          Object.entries(r.sensitivity).forEach(([k,v],j)=>g.fillText(k+'    '+v.map(fmt).join('   /   '),20,90+j*66));
          return;
        }
        if(mode===7){
          g.fillText('Annual energy · kWh',20,30);
          ['direct','exported','charge','discharge','imported'].forEach((k,j)=>g.fillText(k+'    '+fmt(s[k].reduce((a,b)=>a+b,0)),20,80+45*j));
          return;
        }
        let lines, title;
        if(mode===5){
          const lo=Math.min(...r.samples), hi=Math.max(...r.samples), bins=Array(20).fill(0);
          r.samples.forEach(v=>bins[Math.min(19,Math.floor(20*(v-lo)/(hi-lo||1)))]++);
          lines=[bins];title='NPV NOK '+fmt(lo)+' → '+fmt(hi)+' · count';
        } else if(mode===4){lines=[r.health];title='SOH fraction · years 0–'+(r.health.length-1)}
        else if(mode===3){lines=[s.load,s.imported].map(a=>a.slice().sort((x,y)=>y-x));title='Load / import · descending hourly kW'}
        else {lines=[s.pv,s.load,s.soc].map(a=>a.slice(i,i+168));title='PV / load / SOC · kWh · next '+lines[0].length+' hours'}
        const max=Math.max(...lines.flat());
        g.fillText(title+' · 0–'+fmt(max),15,30);
        lines.forEach((a,j)=>{
          g.strokeStyle=['#35dab9','#ffbc55','#bfa2ff'][j];g.lineWidth=3;g.beginPath();
          a.forEach((v,k)=>g.lineTo(14+770*k/(a.length-1||1),300-240*v/(max||1)));g.stroke();
        });
      }
      seek.oninput=view.onchange=draw;draw();
    } catch(e){out.textContent=e.message} finally {form.querySelector('button').disabled=false}
  };
}

