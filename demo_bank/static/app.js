/* Demo Bank pages (P7): migrated from the backup's Demo Bank and connected to the P6 bank API.
   Every figure, decision and receipt shown here comes from the bank server; nothing is computed for display only. */
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = paise => paise === null || paise === undefined ? '—' : new Intl.NumberFormat('en-IN', {style:'currency', currency:'INR', maximumFractionDigits:2}).format(paise / 100);
const num = n => Number(n || 0).toLocaleString('en-IN');
const time = t => t ? new Date(t * 1000).toLocaleString('en-IN') : '—';
const clock = t => t ? new Date(t * 1000).toLocaleTimeString('en-IN', {hour12:false}) : '—';
const short = h => h ? String(h).slice(0, 12) + '…' : '—';
const initials = name => String(name || '?').split(' ').map(x=>x[0]).slice(0,2).join('');
const labels = {overview:'Live operations',payments:'Test one payment',transactions:'Transactions',accounts:'Accounts',regulatory:'Regulatory engines',operations:'Banking operations'};
const COLORS = ['mint','blue','peach','purple'];
const state = {overview:null, accounts:[], view:'overview', account:localStorage.getItem('demo-bank-account') || '', page:1,
  filters:{search:'', status:'', outcome:'', engine:'', enforced:''}, pending:null, busy:false, revision:0,
  backtest:JSON.parse(sessionStorage.getItem('demo-bank-backtest') || 'null')};
let toastTimer;
function toast(message, error=false){const t=$('toast');t.textContent=message;t.className=error?'error':'';t.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,6500);}
async function api(path, body){
  const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Demo-Bank':'local-demo'},body:JSON.stringify(body)};
  const response=await fetch(path,options);let value;try{value=await response.json();}catch{throw new Error('The bank server returned an unreadable response.');}
  if(!response.ok){const detail=value.detail;throw new Error(typeof detail==='string'?detail:Array.isArray(detail)?detail.map(x=>x.loc.slice(1).join('.')+': '+x.msg).join('; '):'Request failed');}return value;
}
function pill(text, cls){return `<span class="pill ${esc(cls)}">${esc(text)}</span>`;}
function badge(value){value=String(value??'—');return pill(value.replaceAll('_',' '), value.toLowerCase().replaceAll(' ','-'));}
/* The five outcomes the bank distinguishes. The regulatory decision (CREL) and the bank's result are shown apart. */
function decisionPill(outcome){return {ALLOW:pill('ALLOWED','allowed'),ALERT:pill('ALLOWED · ALERT','alert'),BLOCK:pill('BLOCKED','block'),HOLD:pill('HELD · REGULATORY','hold')}[outcome]||badge(outcome);}
function resultPill(status, outcome, bankCheck){
  if(status==='SETTLED')return pill('SETTLED','settled');
  if(status==='REJECTED_REGULATORY')return pill('BLOCKED · NOT POSTED','block');
  if(status==='DECLINED')return pill('DECLINED · BANK','declined');
  if(status==='HELD')return outcome==='HOLD'?pill('HELD · REGULATORY','hold'):pill('HELD · BANK'+(bankCheck&&bankCheck.includes('frozen')?' (FROZEN)':''),'held-bank');
  return badge(status);
}
function versionPill(enforced){return {BASELINE:pill('BANK BASELINE','baseline'),PREVIOUS:pill('PREVIOUS RULES','previous'),CANDIDATE:pill('NEW RULES','candidate'),HOLD:pill('HOLD','hold')}[enforced]||'<span class="muted">—</span>';}
function color(id){let h=0;for(const c of String(id))h=(h*31+c.charCodeAt(0))>>>0;return COLORS[h%COLORS.length];}
function person(name, sub, id){return `<div class="person-cell"><span class="avatar ${color(id||name)}">${esc(initials(name))}</span><div>${esc(name)}<small>${esc(sub)}</small></div></div>`;}
function heading(title,subtitle,action=''){return `<div class="page-heading"><div><div class="eyebrow">DEMO BANK / PRISM SANDBOX</div><h1>${title}</h1><p>${subtitle}</p></div>${action}</div>`;}
function row(label,value){return `<div class="info-row"><span>${label}</span><strong>${value}</strong></div>`;}
function accountName(id){const a=state.accounts.find(x=>x.account_id===id);return a?a.display_name:id||'—';}
function matchedText(t){return (t.matched||[]).map(m=>m.rule_id+' v'+m.version).join(', ')||'no rule matched';}
function modeStrip(){const c=state.overview.regulatory;return `<div class="strip">${c.installed?'PRISM rules':'Bank baseline rules'} · every payment is decided inside the bank by its Central Regulatory Enforcement Layer (enforcing now: ${esc(c.enforcing)}). No payment or customer record is sent to ARA.</div>`;}

/* The enrollment, recovery and authorization states, kept apart (revision 10): recovery completing does not by itself
   authorize payments; a standing refusal or an unmet obligation still holds them. */
function enrollmentState(c){
  const e=c.enrollment||{}, held=(c.obligations?.held||[]), standing=c.standing_refusals||[];
  const enrolled=e.enrolled?{ok:true,title:'Enrolled · '+e.enrolled.mode,text:e.enrolled.mode==='ARA_RECORD'?'Verified against ARA\'s signed instance record':'Standalone (bank baseline only)'}:
    {ok:false,title:'Not enrolled',text:e.not_enrolled||'Every operation is held until explicit enrollment'};
  const recovery=e.journal_problem?{cls:'no',title:'Journal problem',text:e.journal_problem}:
    e.recovery?{cls:'wait',title:'Recovery required',text:e.recovery.reason+' · waiting for ARA\'s signed record (nonce '+short(e.recovery.nonce)+')'}:
    e.recovered?{cls:'ok',title:'Recovery complete',text:'Applied ARA record '+short(e.recovered.record_sha256)+' at '+time(e.recovered.applied_at)}:
    {cls:'ok',title:'No recovery needed',text:'State matches the enforcement journal'};
  const blockers=[];
  if(c.enforcing==='HOLD')blockers.push(c.hold_reason||'Regulatory HOLD');
  standing.forEach(s=>blockers.push('Standing ARA refusal for release '+s.release_id));
  held.forEach(o=>blockers.push('Unmet obligation '+o.obligation_id+' (release '+o.evidence.release_id+' cancelled)'));
  const resume=blockers.length?{cls:'no',title:'Payments held',text:[...new Set(blockers)].join(' · ')}:{cls:'ok',title:'Payments authorized',text:'Enforcing '+c.enforcing};
  return {enrolled,recovery,resume};
}
function enrollmentSteps(c){const s=enrollmentState(c);return `<div class="state-steps"><div class="${s.enrolled.ok?'ok':'no'}"><small class="subtle">1 · ENROLLMENT</small><strong>${esc(s.enrolled.title)}</strong><span class="subtle">${esc(s.enrolled.text)}</span></div><div class="${s.recovery.cls}"><small class="subtle">2 · ENFORCEMENT-STATE RECOVERY</small><strong>${esc(s.recovery.title)}</strong><span class="subtle">${esc(s.recovery.text)}</span></div><div class="${s.resume.cls}"><small class="subtle">3 · AUTHORIZATION TO SETTLE PAYMENTS</small><strong>${esc(s.resume.title)}</strong><span class="subtle">${esc(s.resume.text)}</span></div></div>`;}

function transactionTable(items){
 if(!items.length)return '<div class="empty">No transactions match these filters.</div>';
 return `<div class="table-wrap"><table><thead><tr><th>Payment</th><th>Channel</th><th>Amount</th><th>Engine · rules enforced</th><th>Regulatory decision</th><th>Bank result</th><th>Applicable rule</th><th>Updated</th></tr></thead><tbody>${items.map(t=>
 `<tr data-receipt="${esc(t.request_key)}" tabindex="0" role="button" aria-label="View payment ${esc(t.payment_id)}"><td>${person(t.beneficiary?accountName(t.beneficiary):'Instruction incomplete', (t.debit_name||'—')+' · '+t.payment_id.slice(-8), t.beneficiary)}</td><td>${esc(t.origin_channel||'—')}${t.rail?' · '+esc(t.rail):''}${t.transaction_scope==='INTERNATIONAL'?' · INTL':''}</td><td class="amount">${money(t.amount_paise)}</td><td><strong>${esc(t.engine||'—')}</strong><br>${versionPill(t.enforced)}</td><td>${decisionPill(t.outcome)}</td><td>${resultPill(t.status,t.outcome,t.bank_check)}</td><td class="muted">${esc(matchedText(t))}</td><td class="muted">${time(t.updated_at)}</td></tr>`).join('')}</tbody></table></div>`;
}

async function overview(){return operationsPage();}
function payments(){
 const usable=state.accounts;const active=usable.find(a=>a.account_id===state.account)||usable[0];
 const options=usable.map(a=>`<option value="${esc(a.account_id)}" ${a.account_id===active?.account_id?'selected':''}>${esc(a.display_name)} · ${money(a.balance_paise)}${a.pan_verified?'':' · PAN NOT VERIFIED'}${a.frozen?' · FROZEN':''}</option>`).join('');
 return `${heading('Test one payment.','Send a payment through the bank\'s real payment entry point and inspect the decision.')}${modeStrip()}<div class="payment-layout"><section class="card"><div class="card-head"><h2>Payment details</h2><span class="pill good">Sandbox transfer</span></div><form id="payment-form">
 <div class="field"><label for="sender">Pay from</label><select name="debit_account_id" id="sender">${options}</select></div>
 <div class="field"><label for="recipient">Pay to</label><select name="beneficiary" id="recipient"><option value="ext:synthetic-payee">External payee (bank clearing account)</option><option value="ext:overseas-supplier">Overseas supplier (bank clearing account)</option>${usable.filter(a=>a.account_id!==active?.account_id).map(a=>`<option value="${esc(a.account_id)}">${esc(a.display_name)} · ${esc(a.account_id)}</option>`).join('')}</select></div>
 <div class="field"><label for="amount">Amount in INR</label><input id="amount" name="amount_inr" class="money-input" type="number" inputmode="decimal" min="0.01" max="10000000" step="0.01" placeholder="0.00" required><div class="help">The receipt shows the engine, the rule version enforced, the regulatory decision and the ledger effect.</div></div>
 <div class="chips">${[999,49999.99,75000,75000.01,100000.01].map(n=>`<button class="chip" type="button" data-amount="${n.toFixed(2)}">${money(Math.round(n*100))}</button>`).join('')}</div>
 <div class="two-fields"><div class="field"><label for="channel">Origin channel</label><select id="channel" name="origin_channel">${['MOBILE','INTERNET','BRANCH','ATM','API'].map(x=>`<option>${x}</option>`).join('')}</select></div><div class="field"><label for="rail">Rail</label><select id="rail" name="rail">${['UPI','IMPS','NEFT','RTGS','SWIFT','INTERNAL','CASH'].map(x=>`<option>${x}</option>`).join('')}</select></div></div>
 <div class="two-fields"><div class="field"><label for="scope">Scope</label><select id="scope" name="transaction_scope"><option>DOMESTIC</option><option>INTERNATIONAL</option></select></div><div class="field"><label for="currency">Beneficiary currency</label><select id="currency" name="currency"><option>INR</option><option>USD</option><option>EUR</option></select></div></div>
 <div class="two-fields"><div class="field"><label for="screening">Sanctions screening result</label><select id="screening" name="screening_result"><option>CLEAR</option><option>HIT</option><option>PENDING</option><option>NOT_STARTED</option><option value="">Not supplied yet (incomplete input)</option></select></div><div class="field"><label class="check-label"><input type="checkbox" name="new_payee"> New payee</label></div></div>
 <div class="divider"></div><button class="button primary wide" type="submit">Evaluate &amp; send payment &nbsp; ↗</button></form></section>
 <div class="strip" style="margin-top:18px">A local demonstration. Thresholds are the synthetic bank's rules, not RBI or NPCI limits. A retry of a HELD payment uses the same request key and is evaluated again under the rules in force then.</div></div>`;
}
async function transactions(){
 const f=state.filters;const query=new URLSearchParams({page:state.page,limit:15});Object.entries(f).forEach(([k,v])=>{if(v)query.set(k,v);});
 const data=await api('/api/transactions?'+query);
 const select=(name,label,values)=>`<select name="${name}" aria-label="${label}"><option value="">${label}</option>${values.map(([v,t])=>`<option value="${v}" ${f[name]===v?'selected':''}>${t}</option>`).join('')}</select>`;
 return `${heading('The transaction ledger.','Search every payment request. Open a row for its receipt: engine, rules, decision and ledger effect.',`<a class="button" href="/api/export/transactions.csv">↓ &nbsp; Export CSV</a>`)}<form id="filter-form" class="toolbar"><input class="search-input" name="search" placeholder="Search by name, account, request key or payment ID" aria-label="Search transactions" value="${esc(f.search)}">
 ${select('status','All bank results',[['SETTLED','Settled'],['REJECTED_REGULATORY','Blocked'],['HELD','Held'],['DECLINED','Declined']])}
 ${select('outcome','All regulatory decisions',[['ALLOW','Allowed'],['ALERT','Allowed with alert'],['BLOCK','Blocked'],['HOLD','Held (regulatory)']])}
 ${select('engine','Both engines',[['engine-v1','engine-v1'],['engine-v2','engine-v2']])}
 ${select('enforced','Any rule version',[['BASELINE','Bank baseline'],['PREVIOUS','Previous rules'],['CANDIDATE','New rules'],['HOLD','HOLD']])}
 <button class="button primary">Search</button></form><section class="card no-pad">${transactionTable(data.items)}<div class="pagination"><span>${num(data.total)} matching payment requests · Page ${data.page} of ${data.pages}</span><div class="actions"><button class="button small" data-page="${data.page-1}" ${data.page===1?'disabled':''}>← Previous</button><button class="button small" data-page="${data.page+1}" ${data.page>=data.pages?'disabled':''}>Next →</button></div></div></section>`;
}
function accounts(){return `${heading('Accounts with a story.','Fictional customers and merchants with persistent balances. Freezing an account is the bank\'s own hold, not a regulatory decision.')}<div class="account-grid">${state.accounts.map(a=>`<section class="card account-card">${person(a.display_name,a.account_id+' · '+a.product,a.account_id)}<div class="eyebrow">AVAILABLE BALANCE</div><div class="money">${money(a.balance_paise)}</div>${row('Customer segment',esc(a.segment))}${row('KYC',esc(a.kyc_status))}${row('PAN verification',a.pan_verified?'Verified':'Not verified')}${row('Status',a.frozen?pill('FROZEN · BANK HOLD','held-bank'):pill('ACTIVE','active'))}<div class="actions"><button class="button small" data-account="${esc(a.account_id)}">Pay from this account ↗</button><button class="button small ${a.frozen?'':'danger'}" data-freeze="${esc(a.account_id)}" data-frozen="${a.frozen?'0':'1'}">${a.frozen?'Unfreeze':'Freeze account'}</button></div></section>`).join('')}</div>`;}
function ruleList(rules){return rules.length?rules.map(r=>`<div class="rule-evidence"><strong>${esc(r.rule_id)} v${esc(r.version)} · ${esc(r.name)}</strong><span>${esc(r.source)} · sha ${esc(short(r.sha256))}${r.priority!==undefined&&r.priority!==null?' · priority '+esc(r.priority)+' (carried, not ordering: D15)':''}</span></div>`).join(''):'<p class="subtle">No rules.</p>';}
function countdown(target, now){if(!target)return '—';const s=Math.round(target-now);if(s<=0)return 'in effect since '+clock(target);const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=s%60;return (h?h+'h ':'')+(m?m+'m ':'')+x+'s';}
async function regulatory(){
 const [c,journal,adjustments]=await Promise.all([api('/api/regulatory'),api('/api/regulatory/journal'),api('/api/demo/adjustments')]);const l=c.link,r=c.rules;
 const engines=c.engines.map(e=>`<tr><td><strong>${esc(e.artifact)}</strong><small class="muted"> ${esc(e.implementation)}</small></td><td>${esc(e.role||'idle')}</td><td>${e.retired?badge('RETIRED'):e.serving?pill('SERVING','active'):badge('IDLE')}${e.fault?' '+pill('FAULT '+e.fault,'block'):''}</td><td>${e.compatible===undefined?'—':e.compatible?'Yes':'No'}</td><td>${e.test_failures??'—'}</td><td><select data-fault="${esc(e.artifact)}" aria-label="Fault injection for ${esc(e.artifact)}"><option value="">No fault</option><option value="error" ${e.fault==='error'?'selected':''}>Inject errors</option><option value="wrong" ${e.fault==='wrong'?'selected':''}>Inject wrong results</option></select></td></tr>`).join('');
 const s=c.shadow,h=c.health,m=c.measured,bt=state.backtest&&state.backtest.release_id===c.release_id?state.backtest:null,ret=c.retirement,est=c.established,cf=c.conflict;
 const pkg=c.installed?`${row('Release',esc(c.release_id))}${row('Command generation',c.generation)}${row('Release state',badge(c.state))}${row('Regulatory activation',badge(c.activation_status))}${row('Effective time',time(c.effective_at)+' · '+countdown(c.effective_at,c.now))}${row('Command lease',(c.expired?'EXPIRED · ':'valid until ')+time(c.expires_at))}${row('Offline deadline',time(c.offline_until)+' (approved grace '+c.offline_grace_seconds+' s)')}${row('Signed authorization',esc(c.authorization)+(c.revoked?' · ARA refused: '+esc(c.revoked.reason||c.revoked):''))}${row('Operation scope · HOLD permitted',esc((c.operation_scope||[]).join(', '))+' · '+(c.hold_permitted?'yes':'no'))}${row('Clock skew at install',c.clock_skew_seconds+' s')}`:`<p class="subtle">${c.untrusted?esc(c.untrusted):'No signed deployment installed. The bank enforces its established rules.'}</p>`;
 const conflict=cf?`<section class="card" style="margin-bottom:18px"><div class="card-head"><h2>Baseline mismatch · release ${esc(cf.release_id)}</h2>${badge('REFUSED')}</div><p class="subtle">The release's previous rules are not the rules this bank enforces, so its package was refused. From ${time(cf.effective_at)} affected operations are held.</p>${row('Rules only in the release',esc((cf.added||[]).join(', ')||'—'))}${row('Bank rules missing from the release',esc((cf.removed||[]).join(', ')||'—'))}${row('Rules that differ',esc((cf.changed||[]).join(', ')||'—'))}${c.adoptable?`<button class="button primary" id="adopt-baseline">Adopt the release's verified previous rules as the bank baseline</button>`:'<p class="subtle">Baseline adoption is not available for this instance.</p>'}</section>`:'';
 const e=c.enrollment||{},o=c.obligations||{};
 const enrollCard=`<section class="card" style="margin-top:18px"><div class="card-head"><div><h2>Enrollment, recovery and authorization</h2><p class="subtle">Three separate questions. A recovered instance may still be held by a standing refusal or an unmet obligation.</p></div>${e.enrolled?'':'<button class="button primary" id="enroll">Enroll this instance</button>'}</div>${enrollmentSteps(c)}
 ${row('Enforcement journal',num(e.journal?.length)+' entries · head '+esc(short(e.journal?.head))+(e.journal?.problem?' · '+esc(e.journal.problem):''))}${row('ARA instance record applied',esc(short(e.record_sha256)))}
 ${row('Standing refusals',(c.standing_refusals||[]).map(x=>esc(x.release_id)+' · '+esc(short(x.refusal_sha256))).join('<br>')||'none')}
 ${row('Outstanding obligations',(o.outstanding||[]).map(x=>esc(x.obligation_id)+' · '+esc(x.operation)+' · deadline '+time(x.deadline)+' · previous rules '+esc(x.previous_satisfies)+' · release '+esc(x.release_id)).join('<br>')||'none')}
 ${row('Held now by obligations',(o.held||[]).map(x=>esc(x.obligation_id)+' · '+esc(x.verdict)).join('<br>')||'none')}${row('Met by rules in force',(o.met||[]).map(x=>esc(x.obligation_id)+' · '+esc(x.verdict)).join('<br>')||'none')}
 <details><summary>Journal (${journal.journal.length} entries, append-only, hash-linked)</summary>${journal.journal.map(j=>`<div class="journal-entry">#${j.seq} ${esc(j.kind)} · ${esc(j.ref)} · ${esc(short(j.entry_hash))}</div>`).join('')}</details></section>`;
 const link=`<section class="card"><div class="card-head"><h2>Connection to ARA</h2>${l.disconnected?pill('DISCONNECTED (DEMO)','disconnected'):badge(l.configured?(l.error?'ERROR':'CONNECTED'):'NOT CONFIGURED')}</div>${row('ARA',esc(l.url))}${row('Instance',esc(c.instance_id)+' · tenant '+esc(c.tenant))}${row('Pinned ARA key',c.pinned_key?'configured':'missing')}${row('Ingestor credential',l.token_configured?'configured on server':'missing')}${row('Last contact',time(l.last_contact))}${row('Last successful sync',time(l.last_sync))}${l.waiting?row('Followed release',esc(l.waiting.release_id)+' · not deployable yet ('+esc(l.waiting.detail)+'); renewing '+esc(l.renewing)):''}${l.last_report?row('Last report',`gen ${l.last_report.generation} #${l.last_report.sequence} · ${l.last_report.accepted?'accepted ('+esc(l.last_report.ara_state)+')':'rejected: '+esc(l.last_report.detail)}`):''}${l.refusal?row('Last refusal answer',(l.refusal.verified?'signed, verified: ':'not verified: ')+esc(l.refusal.detail||l.refusal.reason||'')):''}${l.error?`<div class="strip warning">${esc(l.error)}</div>`:''}<form id="release-form" class="toolbar"><input class="search-input" name="release_id" aria-label="ARA release ID" placeholder="ARA release ID" value="${esc(l.release_id)}"><button class="button primary">Use release</button></form><div class="actions"><button class="button" id="sync-now">Sync now</button><button class="button ${l.disconnected?'primary':'danger'}" id="link-toggle" data-connected="${l.disconnected?'1':'0'}">${l.disconnected?'Reconnect to ARA':'Disconnect from ARA (simulate outage)'}</button></div><p class="subtle">Only signed packages and records come from ARA; only measured counters go back. Payments never leave the bank.</p></section>`;
 return `${heading('Two engines. One regulatory layer.','The bank verifies ARA\'s signed package, picks the rule version once per operation, and routes each operation to one of its two engines.')}${conflict}
 <div class="form-grid"><section class="card"><div class="card-head"><h2>Enforcement now</h2>${versionPill(c.enforcing)}</div>${pkg}${c.hold_reason?`<div class="strip warning">${esc(c.hold_reason)}</div>`:''}${row('Established rules',esc(est.source)+(est.release_id?' · '+esc(est.release_id):''))}${row('In force (hash)',Object.entries(c.in_force||{}).map(([k,v])=>esc(k)+' '+esc(short(v))).join('<br>')||'none (held)')}</section>${link}</div>
 ${enrollCard}
 <section class="card no-pad" style="margin-top:18px"><div class="card-head"><div><h2>Execution engines</h2><p class="subtle">${c.installed?`ARA authorized <strong>${c.authorized_percentage}%</strong> to ${esc(c.target_engine)} · routing now ${c.routing_percentage}% · measured <strong>${m.target_percentage===null?'—':m.target_percentage+'%'}</strong> of ${num(m.routed)} operations in this generation (${num(m.target)} on ${esc(c.target_engine)}, ${num(m.current)} on ${esc(c.current_engine)}) · lifetime for this release: ${Object.entries(c.release_traffic).map(([k,v])=>esc(k||'held before routing')+' '+num(v)).join(', ')||'none'}`:'No routing until a PRISM deployment is installed.'}</p></div></div><div class="table-wrap"><table><thead><tr><th>Engine</th><th>Plan role</th><th>Status</th><th>Compatible</th><th>Signed test failures</th><th>Demo fault</th></tr></thead><tbody>${engines}</tbody></table></div></section>
 ${c.installed?`<div class="form-grid" style="margin-top:18px"><section class="card"><h2>Live shadow test · measured</h2><p class="subtle">The rules not being enforced run beside every complete operation. They never affect settlement.</p>${row('Shadow samples',num(s.shadow_samples))}${row('Outcome differences',num(s.shadow_differences))}${row('New rules would decide',Object.entries(s.candidate_outcomes).filter(([,v])=>v).map(([k,v])=>k+' '+num(v)).join(' · ')||'—')}${row('Evaluation errors',num(s.shadow_errors))}${row('Correctness failures (vs reference)',num(s.shadow_correctness_failures))}${row('Incomplete inputs (not compared)',num(s.shadow_incomplete))}${row('Shadow p95',(s.p95_ms??'—')+' ms')}${row('Evidence window',num(s.window?.samples)+' samples since '+time(s.window?.started_at))}${row('Enforced this generation',Object.entries(c.enforced_counts).map(([k,v])=>k+' '+num(v)).join(' · '))}</section>
 <section class="card"><h2>${esc(c.target_engine)} health</h2>${row('Engine errors',num(h.engine_errors))}${row('Mismatches vs reference',num(h.baseline_mismatches))}${row('p95',(h.p95_ms??'—')+' ms')}${ret&&ret.retired?`<div class="divider"></div><h3>${esc(ret.artifact)} retired</h3><p class="subtle">The migration completed and ${esc(ret.artifact)} no longer runs bank operations; ${esc(c.target_engine)} serves all traffic.</p>`:ret?`<div class="divider"></div><h3>Retire ${esc(ret.artifact)}</h3>${ret.blockers.length?`<p class="subtle">Not yet safe:</p><ul class="subtle">${ret.blockers.map(b=>`<li>${esc(b)}</li>`).join('')}</ul>`:'<p class="subtle">Migration complete and verified. Retirement is safe.</p>'}<button class="button danger" data-retire="${esc(ret.artifact)}" ${ret.blockers.length?'disabled':''}>Retire ${esc(ret.artifact)}</button>`:''}</section></div>
 <section class="card" style="margin-top:18px"><div class="card-head"><div><h2>Historical backtest</h2><p class="subtle">A separate operation: replays the bank's recorded payments through both rule versions on one engine. It never changes live shadow evidence.</p></div><div class="actions"><button class="button" data-backtest="engine-v1">Backtest on engine-v1</button><button class="button" data-backtest="engine-v2">Backtest on engine-v2</button></div></div>${bt?`${row('Run',time(bt.ran_at)+' · '+esc(bt.engine)+' · release '+esc(bt.release_id)+' gen '+bt.generation)}${row('Records evaluated',num(bt.evaluated)+' of '+num(bt.records)+' · '+num(bt.incomplete)+' incomplete'+(bt.errors?' · '+num(bt.errors)+' errors':''))}${row('Previous rules',Object.entries(bt.previous).map(([k,v])=>k+' '+num(v)).join(' · '))}${row('New rules',Object.entries(bt.candidate).map(([k,v])=>k+' '+num(v)).join(' · '))}${row('Outcome differences · newly blocked',num(bt.differences)+' · '+num(bt.newly_blocked))}${row('Elapsed',bt.elapsed_ms+' ms')}`:'<p class="subtle">No backtest run in this browser session.</p>'}</section>`:''}
 <div class="form-grid" style="margin-top:18px">${Object.entries(r.sets).map(([name,rules])=>`<section class="card"><div class="card-head"><h2>${name==='candidate'?'New (candidate) rules':name==='previous'?'Previous rules':'Established bank rules'}</h2>${(name==='candidate'&&r.enforcing==='CANDIDATE')||(name==='previous'&&r.enforcing==='PREVIOUS')||(name==='established'&&r.enforcing==='BASELINE')?pill('ENFORCED','active'):r.enforcing==='HOLD'?pill('HELD','hold'):pill(name==='candidate'?'SHADOW':'NOT ENFORCED','shadow')}</div>${ruleList(rules)}</section>`).join('')}</div>
 <section class="card" style="margin-top:18px"><div class="actions"><button class="button" id="ledger-check">Verify ledger balances</button><a class="button" href="/api/export/policy.json">↓ Enforced rules (JSON)</a></div><div id="ledger-result" class="subtle" style="margin-top:12px"></div>${adjustments.adjustments.length?`<details><summary>Labelled reset adjustments (${adjustments.adjustments.length})</summary>${adjustments.adjustments.map(a=>`<div class="journal-entry">${esc(a.adjustment_id)} · ${esc(a.kind)} · ${esc(a.label)} · ${num(a.entries)} entries · moved ${money(a.moved_paise)} · net ${money(a.net_paise)} · ${time(a.created_at)}</div>`).join('')}</details>`:''}</section>
 <section class="card" style="margin-top:18px"><h2>Open decisions</h2>${Object.entries(c.open_decisions).map(([k,v])=>row(esc(k),esc(v))).join('')}</section>`;
}
async function operations(){
 const data=await api('/api/operations');
 return `${heading('Banking operations under PRISM.','Which bank operations the Central Regulatory Enforcement Layer enforces today, and which exist in the bank database only.')}
 <div class="strip warning">Only operations marked ACTIVE run through the enforcement layer. DATABASE ONLY means the tables, views and field contract exist in the bank database (P3), but no Demo Bank service runs the operation through CREL, so no ARA package can bind it and the bank refuses one that tries. These are on the implementation roadmap, not implemented regulatory enforcement.</div>
 <section class="card no-pad"><div class="table-wrap"><table class="scope-table"><thead><tr><th>Capability</th><th>Operation</th><th>Status</th><th>Kind</th><th>Enforcement point</th></tr></thead><tbody>${data.operations.map(o=>`<tr><td><strong>${esc(o.capability)}</strong></td><td>${esc(o.operation)}</td><td>${o.status==='ACTIVE'?pill('ACTIVE ENFORCEMENT','active'):pill('DATABASE ONLY · ROADMAP','database_only')}</td><td>${esc(o.kind||'PAYMENT')}</td><td class="subtle">${esc(o.point||o.note)}</td></tr>`).join('')}</tbody></table></div></section>
 ${Object.entries(data.provisional||{}).map(([k,v])=>`<div class="strip warning" style="margin-top:18px"><strong>${esc(k)} · ${pill('PROVISIONAL','held')}</strong> ${esc(v)}</div>`).join('')}`;
}
async function render(){
 const revision=++state.revision;const hash=location.hash.slice(1);state.view=labels[hash]?hash:'overview';
 document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.dataset.view===state.view));$('crumb').textContent=labels[state.view];
 const [o,accountsData,regulatoryStatus]=await Promise.all([api('/api/overview'),api('/api/accounts'),api('/api/regulatory')]);if(revision!==state.revision)return;
 state.overview={...o,regulatory:regulatoryStatus};state.accounts=accountsData;paintChrome(regulatoryStatus);
 const views={overview,payments,transactions,accounts,regulatory,operations};const html=await views[state.view]();if(revision===state.revision){$('content').innerHTML=html;if(state.view==='overview')await refreshOperations();}
}
function paintChrome(c){
 $('side-mode').textContent=c.installed?'PRISM · '+c.enforcing:'Bank rules · '+c.enforcing;
 const s=enrollmentState(c);const top=$('top-enrollment');
 top.textContent=!c.enrollment?.enrolled?'NOT ENROLLED':c.enrollment.recovery?'RECOVERY REQUIRED':s.resume.cls==='ok'?'ENROLLED · PAYMENTS AUTHORIZED':'ENROLLED · PAYMENTS HELD';
 top.className='pill '+(!c.enrollment?.enrolled||c.enrollment.recovery?'hold':s.resume.cls==='ok'?'active':'hold');
}
async function safe(fn){try{await fn();}catch(error){toast(error.message,true);}}
async function receipt(key){
 const t=await api('/api/payments/'+encodeURIComponent(key));const p=t.payment||{};const settled=t.status==='SETTLED',held=t.status==='HELD';
 const symbol=settled?'✓':held?'Ⅱ':'×',cls=settled?'good':held?'warn':'bad';
 const title={SETTLED:'Payment settled',REJECTED_REGULATORY:'Payment blocked by regulation',HELD:t.outcome==='HOLD'?'Payment held by the regulatory layer':'Payment held by the bank',DECLINED:'Payment declined by the bank'}[t.status]||t.status;
 const ledger=t.ledger.length?t.ledger.map(e=>esc(e.account_id)+' '+(e.delta_paise>0?'+':'')+money(e.delta_paise)).join('<br>'):'No posting · no money moved';
 const shadow=t.shadow||{};
 $('receipt-content').innerHTML=`<div class="receipt-status"><span class="receipt-symbol ${cls}">${symbol}</span><h2 id="receipt-title">${esc(title)}</h2>${p.debit_account_id?`<div class="receipt-amount">${money(p.amount_paise)}</div>`:''}<div class="actions" style="justify-content:center">${decisionPill(t.outcome)} ${resultPill(t.status,t.outcome,t.bank_check)}</div><p>${esc(t.reason)}${t.bank_check?' · '+esc(t.bank_check):''}</p></div>
 ${p.debit_account_id?`${row('From',esc(p.debit_name||'—')+' · '+esc(p.debit_account_id))}${row('To',esc(p.beneficiary_name||p.beneficiary||'—'))}${row('Channel · rail · scope',esc([p.origin_channel,p.rail,p.transaction_scope].filter(Boolean).join(' · ')||'—'))}${row('Screening',esc(p.screening_result||'not supplied'))}`:row('Instruction','Not stored while held: the bank keeps only its fingerprint, and the resubmitted instruction (same request key) is evaluated again')}
 ${row('Executed on (engine)',esc(t.engine||'none (held before routing)'))}${row('Rule version enforced',versionPill(t.hold?'HOLD':t.mode==='BASELINE'?'BASELINE':t.enforced))}${row('Regulatory decision',decisionPill(t.outcome)+(t.hold?' · '+esc(t.hold.level)+' hold':''))}${row('Release · generation',esc(t.release_id||'none')+(t.generation?' · gen '+t.generation:'')+(t.release_state?' · '+esc(t.release_state):''))}
 ${row('Applicable rule',esc((t.matched||[]).map(m=>m.rule_id+' v'+m.version).join(', ')||'no rule matched'))}${row('Ledger effect',ledger)}
 ${shadow.candidate_outcome?row('Shadow (not enforced)','new rules '+esc(shadow.candidate_outcome)+(shadow.previous_outcome?' · previous rules '+esc(shadow.previous_outcome):'')):''}${t.incomplete_fields?row('Incomplete input',esc(Object.entries(t.incomplete_fields).map(([k,v])=>k+' '+v).join('; '))):''}
 ${(t.alerts||[]).map(a=>`<div class="rule-evidence"><strong>Alert · ${esc(a.rule_id)} v${esc(a.rule_version)} · ${esc(a.action_type)}</strong><span>${esc(JSON.stringify(a.parameters))}</span></div>`).join('')}
 ${(t.obligations||[]).map(o=>`<div class="rule-evidence"><strong>Obligation ${esc(o.obligation_id)} · ${esc(o.verdict)}</strong><span>deadline ${time(o.deadline)} · release ${esc(o.evidence?.release_id)}</span></div>`).join('')}
 ${(t.rules||[]).length?`<details><summary>Rules in the enforced set (${t.rules.length})</summary>${t.rules.map(x=>`<div class="journal-entry">${esc(x.rule_id)} v${esc(x.version)} · ${esc(x.source)}</div>`).join('')}</details>`:''}
 <div class="receipt-code">${esc(t.payment_id)} · request ${esc(t.request_key)}<br>attempt ${t.attempts} · decided ${time(t.decided_at)}</div>`;
 if(!$('receipt-dialog').open)$('receipt-dialog').showModal();
}
async function busy(el,fn){if(state.busy)return;state.busy=true;el.disabled=true;try{await fn();}finally{state.busy=false;el.disabled=false;}}
document.addEventListener('click',event=>safe(async()=>{
 const el=event.target.closest('button,a,tr[data-receipt]');if(!el||el.disabled)return;
 if(el.dataset.account){state.account=el.dataset.account;localStorage.setItem('demo-bank-account',state.account);if(state.view==='payments')await render();else location.hash='payments';return;}
 if(el.dataset.amount){$('amount').value=el.dataset.amount;return;}
 if(el.dataset.receipt){await receipt(el.dataset.receipt);return;}
 if(el.dataset.page){state.page=Number(el.dataset.page);await render();return;}
 if(el.classList.contains('dialog-close')){el.closest('dialog').close();return;}
 if(el.id==='refresh'){await render();toast('Workspace refreshed.');return;}
 if(el.dataset.freeze)return busy(el,async()=>{const r=await api('/api/accounts/'+encodeURIComponent(el.dataset.freeze)+'/freeze',{frozen:el.dataset.frozen==='1'});toast(r.account_id+(r.frozen?' frozen: its payments are held by the bank.':' unfrozen.'));await render();});
 if(el.id==='ledger-check'){const r=await api('/api/ledger/check');$('ledger-result').textContent=r.balanced?`✓ Every account reconciles with its opening, its postings and ${r.reset_adjustments} labelled reset adjustment(s). Every transfer and adjustment is balanced.`:'Ledger mismatch detected: '+JSON.stringify(r);return;}
 if(el.id==='sync-now')return busy(el,async()=>{const l=await api('/api/regulatory/sync',{});toast(l.error?l.error:'Synchronized with ARA.',!!l.error);await render();});
 if(el.id==='link-toggle')return busy(el,async()=>{const l=await api('/api/regulatory/connection',{connected:el.dataset.connected==='1'});toast(l.disconnected?'Network to ARA disconnected. The installed authorization stays in force until its offline deadline.':'Reconnected. The next sync contacts ARA.');await render();});
 if(el.id==='enroll'){if(!confirm('Enroll this bank instance? Enrollment happens once; with a pinned ARA key it is verified against ARA\'s signed record of the instance.'))return;return busy(el,async()=>{const r=await api('/api/regulatory/enroll',{});toast('Enrolled ('+r.mode+').');await render();});}
 if(el.id==='adopt-baseline'){if(!confirm('Replace the bank baseline with the release\'s verified previous rules? Only allowed before the first deployment.'))return;return busy(el,async()=>{const r=await api('/api/regulatory/adopt-baseline',{});toast('Baseline adopted from release '+r.release_id+'.');await render();});}
 if(el.dataset.backtest)return busy(el,async()=>{const b=await api('/api/backtest',{artifact:el.dataset.backtest});state.backtest=b;sessionStorage.setItem('demo-bank-backtest',JSON.stringify(b));toast(num(b.evaluated)+' recorded payments replayed on '+b.engine+'.');await render();});
 if(el.dataset.retire){if(!confirm('Retire '+el.dataset.retire+'? It will no longer serve any operation.'))return;return busy(el,async()=>{await api('/api/engines/retire',{artifact:el.dataset.retire});toast(el.dataset.retire+' retired.');await render();});}
 if(el.id==='reset-confirm')return busy(el,async()=>{const r=await api('/api/demo/reset',{});$('reset-content').innerHTML=`<h2 id="reset-title">Demo reset complete</h2>${row('Labelled adjustment',esc(r.adjustment_id||'none needed'))}${row('Accounts restored',num(r.accounts_restored))}${row('Moved',money(r.moved_paise))}${row('Faults cleared',esc(r.faults_cleared.join(', ')||'none'))}${row('Link status cleared',esc(r.link_cleared.join(', ')||'nothing'))}${row('Ledger reconciles',r.ledger.balanced?'yes':'NO')}<p class="subtle">Preserved: ${esc(r.preserved.join('; '))}.</p><button class="button primary" id="reset-done">Done</button>`;});
 if(el.id==='reset-done'){$('reset-dialog').close();localStorage.removeItem('demo-bank-account');await render();return;}
}));
document.addEventListener('keydown',event=>{if(event.target.matches('tr[data-receipt]')&&(event.key==='Enter'||event.key===' ')){event.preventDefault();safe(()=>receipt(event.target.dataset.receipt));}});
document.addEventListener('change',event=>safe(async()=>{
 if(event.target.dataset.fault){await api('/api/engines/fault',{artifact:event.target.dataset.fault,fault:event.target.value||null});toast(event.target.value?'Demonstration fault injected into '+event.target.dataset.fault+'.':'Fault cleared.');await render();}
 if(event.target.id==='sender'){state.account=event.target.value;localStorage.setItem('demo-bank-account',state.account);}
}));
document.addEventListener('submit',event=>{
 event.preventDefault();safe(async()=>{
   const form=event.target;const data=new FormData(form);
   if(form.id==='filter-form'){for(const k of Object.keys(state.filters))state.filters[k]=String(data.get(k)||'');state.page=1;await render();return;}
   if(state.busy)return;state.busy=true;const button=form.querySelector('button[type="submit"],button:not([type])');if(button)button.disabled=true;
   try{
     if(form.id==='release-form'){await api('/api/regulatory/release',{release_id:String(data.get('release_id')).trim()});toast('Release configured. The bank pulls its signed package on the next sync.');await render();}
     if(form.id==='payment-form'){
       const values={debit_account_id:data.get('debit_account_id'),beneficiary:data.get('beneficiary'),amount_inr:data.get('amount_inr'),origin_channel:data.get('origin_channel'),rail:data.get('rail'),transaction_scope:data.get('transaction_scope'),currency:data.get('currency'),screening_result:data.get('screening_result')||null,new_payee:data.get('new_payee')==='on'};
       // One request key per instruction: resubmitting the same instruction (for example a HELD payment) retries it.
       const intent=JSON.stringify({...values,screening_result:undefined});if(state.pending?.intent!==intent)state.pending={intent,key:'ui-'+crypto.randomUUID().replaceAll('-','')};
       const result=await api('/api/payments',{...values,request_key:state.pending.key});
       if(result.status!=='HELD')state.pending=null;
       state.account=String(values.debit_account_id);await render();await receipt(result.request_key);
     }
   }finally{state.busy=false;if(button)button.disabled=false;}
 });
});
for(const id of ['receipt-dialog','reset-dialog'])$(id).addEventListener('click',event=>{if(event.target===$(id)){const r=event.target.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)event.target.close();}});
window.addEventListener('hashchange',()=>safe(render));
render().catch(error=>{$('content').innerHTML=`<div class="error-panel"><h2>Unable to load the bank</h2><p>${esc(error.message)}</p><p>Start the Demo Bank server and refresh this page.</p></div>`;});
$('reset-demo').onclick=()=>{
 $('reset-content').innerHTML=`<h2 id="reset-title">Reset the demonstration?</h2><p class="subtle">Live traffic stops. Every account returns to its opening balance through one labelled, balanced reset adjustment. Injected engine faults and the link's transient status are cleared.</p><div class="strip">Kept, never deleted: enrollment and the enforcement journal; the enforcement state (installed package, signed refusals, outstanding obligations, counters); every decision, alert and request key; payments and ledger postings; ARA's release history and reports.</div><div class="actions"><button class="button danger" id="reset-confirm">Reset demo</button><button class="button dialog-close">Cancel</button></div>`;
 $('reset-dialog').showModal();
};
