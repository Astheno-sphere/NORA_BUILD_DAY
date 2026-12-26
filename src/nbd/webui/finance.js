// Independent planning scenarios. Never infer annual revenue from short dispatch windows.
export function mountFinance(root) {
  const fields = [
    ['cap', 'Installed cost · NOK', 800000, 0, 1e10],
    ['gross', 'First full year benefit · NOK', 120000, 0, 1e10],
    ['opex', 'Annual operating cost · NOK', 9000, 0, 1e10],
    ['loss', 'Annual benefit degradation · %', 2, 0, 100],
    ['rate', 'Discount rate · %', 6, 0, 100],
    ['life', 'Study horizon · years', 15, 1, 50, 1],
    ['year', 'Replacement year · 0 disables', 10, 0, 50, 1],
    ['replace', 'Replacement cost · NOK', 180000, 0, 1e10]
  ];
  root.innerHTML = `<style>
    .nbd-finance {padding:1rem;border:1px solid #8799aa66;border-radius:8px;min-width:0}
    .nbd-finance .nf-grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,165px),1fr));gap:12px}
    .nbd-finance label,.nbd-finance small {display:block;font-size:12px}
    .nbd-finance input {box-sizing:border-box;width:100%;margin-top:5px;padding:7px;color:inherit;background:transparent;border:1px solid #8694a6;border-radius:4px}
    .nbd-finance strong {display:block;margin:6px 0;font-size:18px;font-variant-numeric:tabular-nums}
    .nbd-finance article {padding:10px 0;border-top:1px solid #8799aa66}
    .nbd-finance svg {width:100%;height:auto;display:block}
    .nbd-finance section {margin-top:18px}
    .nbd-finance table {width:100%;font-size:12px;text-align:right;font-variant-numeric:tabular-nums}
    .nbd-finance th,.nbd-finance td {padding:5px}
  </style>
  <div class="nbd-finance">
    <h3>Battery investment scenario</h3>
    <p>Illustrative assumptions in constant NOK. Enter an independent full year of expected benefits. No values are taken from the dispatch sample.</p>
    <div class="nf-grid">${fields.map(([key,label,value,min,max,step]) =>
      `<label>${label}<input type="number" name="${key}" min="${min}" max="${max}" step="${step || 'any'}" value="${value}" required></label>`).join('')}</div>
    <section aria-live="polite"></section>
    <small>Benefits decline geometrically. Replacement is paid at year end and restores first-year benefits the following year. Taxes, financing, salvage and inflation are excluded. Sensitivities vary only gross benefit. IRR is shown only for one cash-flow sign change.</small>
  </div>`;
  const out = root.querySelector('.nbd-finance section');
  const controls = [...root.querySelectorAll('.nbd-finance input')];
  const fmt = x => Math.round(x).toLocaleString('en-GB');
  function render() {
    if (controls.some(c => !c.validity.valid)) {
      out.textContent = 'Check the highlighted field limits and complete every assumption.';
      return;
    }
    const {cap,gross,opex,loss,rate,life,year,replace} =
      Object.fromEntries(controls.map(c => [c.name,c.valueAsNumber]));
    function scenario(scale) {
      const cash = [-cap], curve = [-cap];
      for (let y=1; y<=life; y++) {
        const age = year && y>year ? y-year-1 : y-1;
        const net = gross*scale*(1-loss/100)**age - opex - (y===year ? replace : 0);
        cash.push(net);
        curve.push(curve[y-1]+net/(1+rate/100)**y);
      }
      return {cash,curve,npv:curve[life]};
    }
    const low = scenario(.8), base = scenario(1), high = scenario(1.2);
    const {cash,curve} = base;
    const signs = cash.filter(v => v!==0).map(Math.sign);
    let irr = 'Unavailable';
    if (cap>0 && signs.filter((s,i) => i && s!==signs[i-1]).length===1) {
      const value = r => cash.reduce((a,v,i) => a+v/(1+r)**i,0);
      let a = -.99999, b = 1;
      while (value(b)>0 && b<1e12) b*=2;
      if (value(a)>=0 && value(b)<=0) {
        for (let i=0;i<100;i++) {
          const mid=(a+b)/2;
          if (value(mid)>0) a=mid;
          else b=mid;
        }
        irr = (100*(a+b)/2).toFixed(2)+'%';
      }
    }
    const payback = curve.findIndex((v,i) => v>=0 && curve.slice(i).every(n => n>=0));
    const min = Math.min(0,...low.curve), max = Math.max(0,...high.curve);
    const x = i => 92+504*i/life;
    const y = v => 20+160*(max-v)/(max-min || 1);
    const lines = [[low,'#d58c35','−20%'],[base,'#159f95','Base'],[high,'#628ee8','+20%']];
    out.innerHTML = `<div class="nf-grid">
      <article>NPV · NOK<strong>${fmt(base.npv)}</strong></article>
      <article>IRR<strong>${irr}</strong></article>
      <article>Sustained discounted payback<strong>${payback<0 ? 'Beyond horizon' : 'Year '+payback}</strong></article>
    </div>
    ${year>life ? '<p>Replacement falls outside the study horizon.</p>' : ''}
    <h4>Cumulative discounted cash flow · thousand NOK</h4>
    <svg viewBox="0 0 616 215" role="img" aria-label="Discounted cash flow by year for low, base and high benefit scenarios. Exact values in the table below.">
      ${[...new Set([min,0,max])].map(v => `<line x1="92" x2="596" y1="${y(v)}" y2="${y(v)}" stroke="currentColor" opacity="${v===0?.55:.15}"/>
        <text x="86" y="${y(v)+4}" text-anchor="end" fill="currentColor" font-size="11">${fmt(v/1000)}</text>`).join('')}
      ${lines.map(([s,color,label])=>`<polyline stroke="${color}" stroke-width="${s===base?3:2}" fill="none" points="${s.curve.map((v,i)=>x(i)+','+y(v)).join(' ')}"><title>${label}</title></polyline>`).join('')}
      ${curve.map((_,i)=>i===life || i%Math.ceil(life/6)===0 ? `<text x="${x(i)}" y="201" text-anchor="middle" fill="currentColor" font-size="12">${i}</text>` : '').join('')}
    </svg>
    <div class="nf-grid">${lines.map(([s,color,label])=>`<article style="border-top:3px solid ${color}">${label} benefit · NPV<strong>${fmt(s.npv)} NOK</strong></article>`).join('')}</div>
    <details><summary>Yearly cash flows and cumulative NPV · NOK</summary>
    <div style="overflow:auto"><table><thead><tr><th>Year</th><th>Base net</th><th>−20%</th><th>Base</th><th>+20%</th></tr></thead>
    <tbody>${cash.map((v,i)=>`<tr><th>${i}</th><td>${fmt(v)}</td>${lines.map(([s])=>`<td>${fmt(s.curve[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>`;
  }
  controls.forEach(c => c.addEventListener('input',render));
  render();
}
