/* Live operations view. Every counter, split and decision is measured by the bank server from its own records. */
let liveBusy = false, lastLive = null, feedFrozen = false;
const pct = v => v === null || v === undefined ? '—' : Number(v).toFixed(1) + '%';
function operationsPage(){
  feedFrozen=false;
  return `${heading('The bank is moving. Watch the rules work.','Continuous synthetic payments through the real payment entry point, decided inside the bank by two execution engines under one regulatory enforcement layer.')}
  <div class="live-toolbar"><div><span class="live-beacon"></span><strong id="live-label">Connecting to traffic…</strong><span class="subtle" id="live-update"></span></div><div class="actions"><label class="subtle" for="traffic-rate">Target rate</label><select id="traffic-rate" aria-label="Traffic generation rate"><option value="1">1 / second</option><option value="3" selected>3 / second</option><option value="8">8 / second</option></select><button class="button small" id="stream-toggle">Start traffic</button></div></div>
  <div id="stream-error" class="strip warning" hidden></div>
  <div id="hold-strip" class="strip warning" hidden></div>
  <div id="enrollment-steps"></div>
  <div class="ops-stats five"><div class="ops-stat"><small>PAYMENT REQUESTS</small><strong id="ops-total">—</strong><span id="ops-rate">Measured traffic</span></div><div class="ops-stat"><small>SETTLED</small><strong id="ops-settled">—</strong><span>Posted to the bank ledger</span></div><div class="ops-stat danger-stat"><small>BLOCKED</small><strong id="ops-blocked">—</strong><span>Regulatory block · nothing posted</span></div><div class="ops-stat"><small>HELD</small><strong id="ops-held">—</strong><span>Regulatory or bank hold · no debit</span></div><div class="ops-stat"><small>DECLINED</small><strong id="ops-declined">—</strong><span>Bank check · insufficient balance</span></div></div>
  <section class="card canary-card" id="canary"><div class="card-head"><div><div class="eyebrow">CANARY DEPLOYMENT · TWO INDEPENDENT OPERATIONS</div><h2>Engine rollout and regulatory activation</h2><p class="subtle">Routing decides which engine runs a payment. The effective time and ARA's activation decide which rules both engines enforce. Measured from the bank's decisions for the installed release.</p></div></div><div id="canary-body"><p class="subtle">Appears once a signed PRISM deployment is installed.</p></div></section>
  <div class="ops-layout"><div class="ops-main"><section class="card flow-card"><div class="card-head"><div><h2>Transaction pulse</h2><p class="subtle">Last 60 seconds · actual decisions</p></div><div class="pulse-key"><span>● Received</span><span>● Blocked</span></div></div><div id="pulse-chart" class="pulse-chart"></div><div id="channel-mix" class="channel-mix"></div></section>
  <section class="card no-pad live-feed"><div class="card-head"><div><h2>Live transaction feed</h2><p class="subtle">Latest 35 requests · engine, rule version enforced, regulatory decision, bank result and applicable rule for each</p></div><button class="button small" id="freeze-feed">Freeze view</button></div><div id="ops-feed"><div class="empty">Waiting for the first payment…</div></div></section></div>
  <aside class="ops-side"><section class="card circular-card"><div class="eyebrow">CENTRAL REGULATORY ENFORCEMENT LAYER</div><h2 id="crel-title">Bank rules</h2><div id="crel-status"></div><p id="crel-description" class="subtle"></p><div id="engine-split"></div><p class="demo-note">Approval, activation and rollback are decided in PRISM (ARA). The bank verifies ARA's signed package and enforces it locally.</p></section>
  <section class="card impact-card"><div class="eyebrow">SAME LIVE OPERATIONS · TWO RULE VERSIONS</div><h2>Shadow testing impact</h2><div id="circular-impact"><p class="subtle">Appears once a signed PRISM deployment is installed.</p></div></section>
  <section class="card"><div class="eyebrow">WHERE THE RULE VERSIONS DIFFER</div><div id="affected-feed"><p class="subtle">Payments the new rules block (enforced or in shadow) appear here.</p></div></section></aside></div>`;
}
function liveTable(items){
 if(!items.length)return '<div class="empty">No payments yet. Start the traffic generator or test one payment.</div>';
 return `<div class="table-wrap"><table class="ops-table"><thead><tr><th>Time / payment</th><th>Amount · channel</th><th>Engine · rules enforced</th><th>Decision · bank result</th><th>Evidence</th></tr></thead><tbody>${items.map(t=>{const sh=t.shadow||{},fresh=t.enforced==='CANDIDATE'&&t.outcome==='BLOCK'&&sh.previous_outcome!=='BLOCK';
 const shadowDiff=t.enforced==='PREVIOUS'&&sh.candidate_outcome&&sh.candidate_outcome!==sh.previous_outcome;
 return `<tr class="${fresh?'newly-blocked':''}" data-receipt="${esc(t.request_key)}" tabindex="0" role="button" aria-label="Inspect ${esc(t.payment_id)}"><td><strong>${clock(t.updated_at)}</strong><small>${esc(t.payment_id.slice(-8))} · ${esc(t.debit_name||'—')}</small></td><td><div class="amount-cell"><span class="amount">${money(t.amount_paise)}</span><span class="channel ${esc((t.rail||'').toLowerCase())}">${esc(t.origin_channel||'—')}${t.rail?' · '+esc(t.rail):''}</span></div></td><td><strong>${esc(t.engine||'—')}</strong><br>${versionPill(t.enforced)}</td><td><div class="outcome-pair">${decisionPill(t.outcome)}${resultPill(t.status,t.outcome,t.bank_check)}</div></td><td class="evidence-cell">${fresh?`<strong>Blocked by the new rules</strong><small>${esc(matchedText(t))} · previous rules: ${esc(sh.previous_outcome||'—')}</small>`:shadowDiff?`<strong>Shadow: new rules would ${esc(sh.candidate_outcome)}</strong><small>Not enforced · previous rules decided (${esc(matchedText(t))})</small>`:`<span>${esc(t.reason)}</span><small>${esc(matchedText(t))}</small>`}</td></tr>`;}).join('')}</tbody></table></div>`;
}
function splitBars(c){
 if(!c.installed)return '';
 const m=c.measured;
 return `<div class="impact-row"><span>ARA authorized to ${esc(c.target_engine)}</span><strong>${c.authorized_percentage}%</strong></div><div class="impact-meter candidate"><i style="width:${c.routing_percentage}%"></i></div><div class="impact-row"><span>Measured on ${esc(c.target_engine)}</span><strong>${pct(m.target_percentage)}</strong></div><div class="impact-meter"><i style="width:${m.target_percentage||0}%"></i></div><p class="subtle">${num(m.target)} on ${esc(c.target_engine)} · ${num(m.current)} on ${esc(c.current_engine)} in command generation ${c.generation}</p>`;
}
const VERSIONS=['PREVIOUS','CANDIDATE','HOLD','BASELINE'];
function lane(engine, role, canary, c, now){
 const rows=canary.matrix.filter(r=>r.engine===engine);const total=rows.reduce((n,r)=>n+r.n,0);
 const by=v=>rows.filter(r=>r.enforced===v).reduce((n,r)=>n+r.n,0);const st=s=>rows.filter(r=>r.status===s).reduce((n,r)=>n+r.n,0);
 const sw=canary.switch[engine]||{};const start=Math.floor(now)-59;
 const cols=Array.from({length:60},(_,i)=>{const sec=start+i;const cells=canary.series.filter(x=>x.second===sec&&x.engine===engine);return cells;});
 const max=Math.max(1,...Array.from({length:60},(_,i)=>canary.series.filter(x=>x.second===start+i).reduce((n,x)=>n+x.n,0)));
 const retired=c.engines.find(e=>e.artifact===engine)?.retired;
 return `<div class="engine-lane"><h3><span>${esc(engine)} <small class="muted">${esc(role)}</small></span>${retired?pill('RETIRED','baseline'):c.engines.find(e=>e.artifact===engine)?.serving?pill('SERVING','active'):pill('IDLE','baseline')}</h3>
 <div class="lane-bars">${VERSIONS.map(v=>by(v)?`<i class="${v.toLowerCase()}" style="width:${by(v)/total*100}%" title="${v} ${by(v)}"></i>`:'').join('')}</div>
 <div class="lane-legend"><span><b>${num(total)}</b> decisions</span><span>previous rules <b>${num(by('PREVIOUS'))}</b></span><span>new rules <b>${num(by('CANDIDATE'))}</b></span><span>held <b>${num(by('HOLD'))}</b></span></div>
 <div class="lane-legend" style="margin-top:6px"><span>settled <b>${num(st('SETTLED'))}</b></span><span>blocked <b>${num(st('REJECTED_REGULATORY'))}</b></span><span>held <b>${num(st('HELD'))}</b></span><span>declined <b>${num(st('DECLINED'))}</b></span></div>
 <div class="lane-series" title="Last 60 s on ${esc(engine)}: blue previous rules, purple new rules, amber held">${cols.map(cells=>`<div class="col">${cells.map(x=>`<i class="${esc(String(x.enforced).toLowerCase())}" style="height:${x.n/max*60}px"></i>`).join('')}</div>`).join('')}</div>
 ${row('Last payment under previous rules',sw.last_previous?clock(sw.last_previous):'—')}${row('First payment under new rules',sw.first_candidate?clock(sw.first_candidate):'— (not yet)')}</div>`;
}
function paintCanary(data){
 const c=data.regulatory,canary=data.canary,el=$('canary-body');if(!el)return;
 if(!c.installed||!canary){el.innerHTML='<p class="subtle">Appears once a signed PRISM deployment is installed. Until then the bank enforces its established rules on one engine.</p>';return;}
 const now=data.at,effective=c.effective_at,before=now<effective;
 const activation={SHADOW:'not authorized yet: new rules run in shadow only',AUTHORIZED:'authorized by ARA, independently of routing',ACTIVE:'active: LIVE recorded by ARA',HOLD:'withheld: HOLD after the effective time',CANCELLED:'cancelled before the effective time'}[c.activation_status]||c.activation_status;
 const expect=before?'Before the effective time both engines enforce the previous rules, whatever the routing.':c.enforcing==='CANDIDATE'?'The effective time has passed and activation is authorized: both engines enforce the new rules.':c.enforcing==='HOLD'?'The effective time has passed without a usable activation: affected payments are held.':'Enforcing '+c.enforcing+'.';
 el.innerHTML=`<div class="timeline-strip"><div><small>Engine rollout (routing)</small><strong>${c.authorized_percentage}% authorized</strong><span class="subtle"> · measured ${pct(c.measured.target_percentage)} on ${esc(c.target_engine)}</span></div><div><small>Regulatory activation</small><strong>${esc(c.activation_status)}</strong><span class="subtle"> · ${esc(activation)}</span></div><div><small>Effective time</small><strong>${clock(effective)}</strong><div class="countdown">${esc(countdown(effective,now))}</div></div><div><small>Both engines enforce now</small><strong>${versionPill(c.enforcing)}</strong></div></div>
 <div class="strip">${esc(expect)} Release ${esc(canary.release_id)} · generation ${canary.generation}. Lease valid until ${clock(c.expires_at)} · offline deadline ${clock(c.offline_until)}.</div>
 <div class="canary-grid">${lane(c.current_engine,'current engine (old)',canary,c,now)}${c.engine_upgrade?lane(c.target_engine,'target engine (new)',canary,c,now):'<div class="engine-lane"><h3>No engine upgrade in this release</h3><p class="subtle">The release changes rules only; one engine serves every payment.</p></div>'}</div>`;
}
function paintOperations(data){
 if(!$('ops-total'))return;
 lastLive=data;
 const s=data.stream,t=data.totals,c=data.regulatory;
 $('live-label').textContent=s.running?'LIVE · Synthetic bank traffic':'PAUSED · Transaction generator';
 $('live-update').textContent='Updated '+clock(data.at)+' · '+num(s.generated)+' generated this session';
 $('stream-toggle').textContent=s.running?'Pause traffic':'Start traffic';
 if(document.activeElement!==$('traffic-rate'))$('traffic-rate').value=String(s.rate);
 $('stream-error').hidden=!s.error;$('stream-error').textContent=s.error||'';
 $('hold-strip').hidden=c.enforcing!=='HOLD';$('hold-strip').textContent=c.enforcing==='HOLD'?'Regulatory HOLD · '+(c.hold_reason||c.untrusted||'')+' Affected payments are held without debiting funds.':'';
 $('enrollment-steps').innerHTML=enrollmentSteps(c);paintChrome(c);
 const total=Object.values(t).reduce((a,b)=>a+b,0);
 $('ops-total').textContent=num(total);$('ops-settled').textContent=num(t.SETTLED);$('ops-blocked').textContent=num(t.REJECTED_REGULATORY);$('ops-held').textContent=num(t.HELD);$('ops-declined').textContent=num(t.DECLINED);
 const recent=data.pulse.filter(x=>x.second>data.at-10).reduce((n,x)=>n+x.count,0)/10;
 $('ops-rate').textContent=recent.toFixed(1)+' / sec observed';
 const end=Math.floor(data.at), max=Math.max(1,...data.pulse.map(x=>x.count));
 $('pulse-chart').innerHTML=Array.from({length:60},(_,i)=>{const p=data.pulse.find(x=>x.second===end-59+i)||{count:0,blocked:0};return `<div class="pulse-column" title="${p.count} decided · ${p.blocked} blocked"><div class="pulse-bar" style="height:${p.count/max*100}%"><span style="height:${p.count?p.blocked/p.count*100:0}%"></span></div></div>`;}).join('');
 $('channel-mix').innerHTML=data.channels.map(x=>`<span><b>${esc(x.channel)}</b> ${num(x.count)} <small>· ${num(x.blocked)} blocked</small></span>`).join('');
 if(!feedFrozen)$('ops-feed').innerHTML=liveTable(data.items);
 paintCanary(data);
 $('crel-title').textContent=c.installed?'PRISM release '+c.release_id:c.untrusted?'Stored deployment not verified':'Bank rules';
 $('crel-status').innerHTML=versionPill(c.enforcing)+(c.installed?' '+badge(c.state):'');
 $('crel-description').textContent=c.installed?`Effective ${time(c.effective_at)} · activation ${c.activation_status} · authorization ${c.authorization}${c.expired?' (command lease expired; usable offline until '+clock(c.offline_until)+')':''}. Last ARA contact ${time(data.link.last_contact)}${data.link.disconnected?' · network to ARA disconnected (demo)':''}.`:'No signed PRISM deployment is installed. The bank applies its established rules.';
 $('engine-split').innerHTML=splitBars(c);
 const impact=data.shadow_impact;
 if(impact){
  const n=impact.samples;
  $('circular-impact').innerHTML=`<p class="subtle">${num(n)} live operations evaluated under both rule versions for this release (${num(impact.incomplete)} incomplete, not compared).</p><div class="impact-row"><span>Previous rules would block</span><strong>${num(impact.previous_blocked)}</strong></div><div class="impact-meter"><i style="width:${n?impact.previous_blocked/n*100:0}%"></i></div><div class="impact-row"><span>New rules would block</span><strong>${num(impact.candidate_blocked)}</strong></div><div class="impact-meter candidate"><i style="width:${n?impact.candidate_blocked/n*100:0}%"></i></div><div class="actual-impact"><span>Outcome differs between the versions</span><strong>${num(impact.changed)}</strong></div><div class="actual-impact"><span>Shadow would block, but settled under the previous rules</span><strong>${num(impact.settled_despite_shadow_block)}</strong><small>Shadow evaluation never affects settlement</small></div><div class="actual-impact"><span>Enforced under the new rules · newly blocked</span><strong>${num(impact.enforced_new)} · ${num(impact.newly_blocked)}</strong></div><div class="actual-impact"><span>Held by the regulatory layer</span><strong>${num(impact.held_regulatory)}</strong></div>`;
  $('affected-feed').innerHTML=impact.affected.length?impact.affected.map(x=>`<button class="affected-item" data-receipt="${esc(x.request_key)}"><span>${money(x.amount_paise)}<small>${esc(x.payment_id.slice(-8))} · ${esc(x.engine||'—')} · ${clock(x.updated_at)}</small></span>${x.enforced==='CANDIDATE'?pill('NEW RULES BLOCKED','block'):pill('SHADOW BLOCK · '+(x.status==='SETTLED'?'SETTLED':x.status),'shadow')}</button>`).join(''):'<p class="subtle">No payment where the new rules block yet.</p>';
 }
}
async function refreshOperations(){
 if(liveBusy||state.view!=='overview'||!$('ops-total'))return;
 liveBusy=true;
 try{paintOperations(await api('/api/live'));}
 catch(error){if($('live-label'))$('live-label').textContent='Disconnected from the bank server · '+error.message;}
 finally{liveBusy=false;}
}
document.addEventListener('click',event=>safe(async()=>{
 const el=event.target.closest('button');if(!el)return;
 if(el.id==='stream-toggle'){await api('/api/live/control',{running:!lastLive.stream.running});await refreshOperations();}
 if(el.id==='freeze-feed'){feedFrozen=!feedFrozen;el.textContent=feedFrozen?'Resume view':'Freeze view';if(!feedFrozen)await refreshOperations();}
}));
document.addEventListener('change',event=>safe(async()=>{if(event.target.id==='traffic-rate'){await api('/api/live/control',{rate:Number(event.target.value)});await refreshOperations();}}));
setInterval(refreshOperations,1000);
