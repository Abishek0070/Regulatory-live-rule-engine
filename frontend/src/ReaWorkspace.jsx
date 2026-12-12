import React, {useEffect, useRef, useState} from 'react'
import {Check, ChevronDown, CircleAlert, ShieldCheck} from 'lucide-react'
import {Button} from './button'
import {statusLabels, strategies, assessments, progressStages, parseDetail, obligationEvents, stageFor, statusFor, parseCases, percent, sourceLabel, historicalStatuses} from './reaPresentation'

function Status({value}) {
  const state = value === 'HUMAN_APPROVED_DRAFT' || value === 'STOPPED' ? 'Completed'
    : value === 'TECHNICAL_FAILURE' ? 'Failed'
    : ['AWAITING_HUMAN_REVIEW','REVIEW_REQUIRED','GATE_REQUIRED'].includes(value) ? 'Awaiting review' : 'Processing'
  return <span className="badge" data-state={state}><i aria-hidden="true"/>{statusLabels[value] || 'Status unavailable'}</span>
}
function Metrics({items}) {
  return <dl className="rea-metrics">{items.map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{value ?? 'Not reported'}</dd></div>)}</dl>
}
function Evidence({items, empty}) {
  return items?.length ? items.map((item,index) => <div className="evidence" key={index}>
    <strong>{item.ref || item.evidence_id || item.id || item.rule_id || item.document_id || 'Reference'}</strong>
    {item.version != null && <span className="muted"> · Version {item.version}</span>}
    {item.page != null && <p className="muted">Page {item.page}</p>}
    {item.effective_from && <p className="muted">Effective from {item.effective_from}{item.effective_to ? ' to '+item.effective_to : ''}</p>}
    {item.quote && <blockquote>{item.quote}</blockquote>}
  </div>) : <p className="muted">{empty}</p>
}
function Progress({events, busy, status, redrafting}) {
  const visible = progressStages.filter(([id]) => id !== 'repair' || redrafting || events.some(e => stageFor(e) === 'repair'))
  const active = stageFor(events.filter(e => stageFor(e)).at(-1)) || (redrafting ? 'repair' : status === 'TESTING' ? 'execution' : status === 'BACKTESTING' ? 'backtest' : 'context')
  const attempt = events.filter(e => e.stage === 'RULE_REPAIR_STARTED').at(-1)
  const attemptNumber = parseDetail(attempt?.detail).attempt
  return <section className="panel"><h2>Execution pipeline</h2>
    <ol className="pipeline rea-pipeline" aria-label="REA execution stages">
      {visible.map(([id,label]) => {
        const seen = events.some(e => stageFor(e) === id)
        const current = busy && active === id
        const done = seen && !current
        return <li key={id} data-status={current ? 'active' : done ? 'done' : 'waiting'} aria-current={current ? 'step' : undefined}>
          <span className="stage-icon" aria-hidden="true">{done ? <Check size={15}/> : <span className="stage-dot"/>}</span>
          <span>{label}<small>{current ? 'In progress' : done ? 'Observed' : 'Pending'}</small></span>
        </li>
      })}
    </ol>
    <p className="muted" role="status" aria-live="polite">{busy ? (redrafting ? 'Revising the draft and rerunning automated checks.' : 'Engineering is in progress. Results will appear when available.') : statusLabels[status]}
      {Number.isInteger(attemptNumber) && attemptNumber > 1 ? ' Draft refinement attempt '+(attemptNumber-1)+'.' : ''}
    </p>
  </section>
}
export default function ReaWorkspace({mappings, generate, gateState, saveGate, review, readDraft, events=[]}) {
  const [selectedId, select] = useState(null)
  const [packages, setPackages] = useState({})
  const [loaded, setLoaded] = useState({})
  const [strategy, setStrategy] = useState('')
  const [instruction, setInstruction] = useState('')
  const [feedback, setFeedback] = useState('')
  const [rejecting, setRejecting] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [eventFloor, setEventFloor] = useState(0)
  const reader = useRef(readDraft)
  reader.current = readDraft
  const alive = useRef(true)
  const heading = useRef(null)
  const ids = mappings.map(item => item.obligation_id).join('|')
  useEffect(() => {alive.current = true; return () => {alive.current = false}}, [])
  useEffect(() => {
    let cancelled = false
    if (!reader.current) return
    setLoading(true)
    Promise.all(mappings.map(async item => {
      try {return [item.obligation_id, await reader.current(item.obligation_id), true]}
      catch {return [item.obligation_id, null, false]}
    })).then(rows => {
      if (cancelled) return
      setPackages(previous => ({...previous,...Object.fromEntries(rows.filter(([,value]) => value).map(([id,value]) => [id,value]))}))
      setLoaded(Object.fromEntries(rows.map(([id,,ok]) => [id,ok])))
      if (rows.some(([, ,ok]) => !ok)) setError('Some saved draft statuses could not be loaded. Refresh the page before starting or reviewing those obligations.')
    }).finally(() => {if (!cancelled) setLoading(false)})
    return () => {cancelled = true}
  }, [ids])
  const selected = mappings.find(item => item.obligation_id === selectedId)
  const draft = packages[selectedId]
  const selectedEvents = obligationEvents(events, selectedId, eventFloor)
  const status = busy ? (statusFor(selectedEvents.at(-1)) || (busy === 'redraft' ? 'REPAIRING' : 'ENGINEERING'))
    : draft?.status || (selected?.tag === 'NEW' ? 'READY' : 'GATE_REQUIRED')
  const report = draft?.report || {}
  const metrics = report.metrics || {}
  const backtest = report.backtesting
  const tests = parseCases(draft?.suite)
  const context = draft?.context || selected || {}
  const coverage = report.coverage || {}
  const coverageEntries = Object.entries(coverage)
  const attempts = [...(draft?.prior_attempts || []), ...(draft?.history || [])]
  const hasEngineering = Boolean(draft?.rule || draft?.suite || attempts.length)
  function choose(item) {
    select(item.obligation_id); setRejecting(false); setFeedback(''); setError('')
    setStrategy(item.tag === 'COVERED' ? 'REFINE_EXISTING' : item.tag === 'PARTIAL' ? 'GAP_ONLY' : '')
    setInstruction(''); setEventFloor(0)
    requestAnimationFrame(() => heading.current?.focus())
  }
  function remember(id, result) {
    setPackages(previous => ({...previous,[id]:result}))
    setLoaded(previous => ({...previous,[id]:true}))
  }
  async function start() {
    const id = selectedId
    setBusy('engineering'); setError(''); setEventFloor(Math.max(0,...events.map(e => Number(e.id) || 0)))
    try {
      if (selected.tag !== 'NEW') {
        const gate = await gateState()
        await saveGate({obligation_id:id,cma_checksum:gate.cma_checksum,strategy,human_instruction:strategy === 'STOP' ? '' : instruction})
      }
      const result = await generate(id)
      if (alive.current) remember(id,result)
    } catch {
      if (alive.current) setError('Engineering could not be completed. Refresh the saved status before trying again; no approval has been assumed.')
    } finally {if (alive.current) setBusy('')}
  }
  async function decide(approve) {
    if (!approve && !feedback.trim()) return
    const id = selectedId
    setBusy(approve ? 'approval' : 'redraft'); setError('')
    setEventFloor(Math.max(0,...events.map(e => Number(e.id) || 0)))
    try {
      const result = await review(id,{checksum:draft.checksum,approve,feedback:approve ? '' : feedback.trim()})
      if (alive.current) {remember(id,result);setFeedback('');setRejecting(false)}
    } catch {
      if (alive.current) setError('The review could not be completed. The draft may have changed. Refresh its saved status before submitting another decision.')
    } finally {if (alive.current) setBusy('')}
  }
  async function refresh() {
    if (!readDraft) return
    setLoading(true);setError('')
    try {const result = await readDraft(selectedId); if (alive.current) {remember(selectedId,result);setRejecting(false)}}
    catch {if (alive.current) setError('Saved draft could not be loaded. Please try again.')}
    finally {if (alive.current) setLoading(false)}
  }
  const canStart = !draft && loaded[selectedId] && !loading && !busy
  const savedProcessing = ['ENGINEERING','TESTING','BACKTESTING','REPAIRING'].includes(draft?.status)
  return <div className="rea-workspace">
    <section className="panel">
      <div className="section-heading"><h2>CMA obligations</h2><span className="muted">{mappings.length} obligations</span></div>
      <p className="muted">Choose an obligation to engineer or review its proposed draft.</p>
      {loading && <p role="status">Loading saved draft status...</p>}
      {!mappings.length && <p className="ria-empty muted">No CMA obligations are available yet.</p>}
      {mappings.map(item => {
        const saved = packages[item.obligation_id]
        const latest = statusFor(obligationEvents(events,item.obligation_id).at(-1))
        const itemStatus = saved?.status || latest || (loaded[item.obligation_id] ? item.tag === 'NEW' ? 'READY' : 'GATE_REQUIRED' : null)
        return <article className="obligation rea-obligation" key={item.obligation_id} data-selected={item.obligation_id === selectedId}>
          <div className="section-heading"><span className="classification" data-tag={item.tag}>{item.tag}</span><Status value={item.obligation_id === selectedId && busy ? status : itemStatus}/></div>
          <h3><button className="rea-obligation-title" disabled={!!busy} aria-pressed={selectedId === item.obligation_id} onClick={() => choose(item)}>{item.statement}</button></h3>
          <p className="muted rea-summary">{item.rationale || 'No additional CMA rationale provided.'}</p>
          {!!item.gaps?.length && <p className="muted">Gaps: {item.gaps.join('; ')}</p>}
          <p className="muted">{item.evidence?.length || 0} evidence references</p>
        </article>
      })}
    </section>
    {error && <div className="alert" role="alert"><CircleAlert size={18} aria-hidden="true"/><span>{error}</span></div>}
    {selected && <>
      <section className="panel">
        <div className="section-heading"><h2 ref={heading} tabIndex={-1}>CMA assessment: {assessments[selected.tag] || selected.tag}</h2><Status value={status}/></div>
        <p>{selected.statement}</p>
        {!!selected.gaps?.length && <div className="ria-excerpts"><h3>Identified gaps</h3><ul>{selected.gaps.map((gap,i) => <li key={i}>{gap}</li>)}</ul></div>}
        {!draft && <form className="rea-form" onSubmit={e => {e.preventDefault();if (canStart) start()}}>
          {selected.tag === 'NEW' ? <p className="muted">REA will engineer a new draft using the verified regulatory obligation and approved bank schema.</p>
            : <label htmlFor="rea-strategy">Engineering strategy<select id="rea-strategy" disabled={!!busy || loading} value={strategy} onChange={e => setStrategy(e.target.value)}>
              {(selected.tag === 'COVERED' ? ['REFINE_EXISTING','STOP'] : ['GAP_ONLY','COMPLETE_RULE']).map(value => <option key={value} value={value}>{strategies[value]}</option>)}
            </select></label>}
          {strategy === 'STOP' ? <p className="validation">The existing rule remains unchanged. No rule generation will be started.</p>
            : selected.tag !== 'NEW' && <label htmlFor="rea-instruction">Additional engineering instruction (optional)
              <textarea id="rea-instruction" rows={3} maxLength={4000} disabled={!!busy || loading} value={instruction} onChange={e => setInstruction(e.target.value)} aria-describedby="rea-instruction-help"/>
              <span id="rea-instruction-help" className="muted">Instructions may guide the draft but cannot override the verified regulatory obligation.</span>
            </label>}
          <div className="actions"><Button type="submit" disabled={!canStart}>{strategy === 'STOP' ? 'Confirm No Change Required' : 'Start Rule Engineering'}</Button></div>
        </form>}
        {readDraft && <div className="actions"><Button variant="outline" disabled={!!busy || loading} onClick={refresh}>Refresh Saved Status</Button></div>}
      </section>
      {(busy && busy !== 'approval' || selectedEvents.length > 0 || savedProcessing) && <Progress events={selectedEvents} busy={!!busy && busy !== 'approval' || savedProcessing} status={status} redrafting={busy === 'redraft' || draft?.status === 'REPAIRING'}/>}
      {busy === 'approval' && <p role="status">Recording draft approval...</p>}
      {!busy && draft?.status === 'HUMAN_APPROVED_DRAFT' && <section className="panel"><div className="validation"><ShieldCheck size={18} aria-hidden="true"/><h2>Draft Approved</h2></div><p>This rule has been approved as a disabled draft. No bank rule has been activated, replaced, or deployed.</p><p className="muted">REA is complete for this obligation.</p></section>}
      {!busy && ['STOPPED','REVIEW_REQUIRED','TECHNICAL_FAILURE','GATE_REQUIRED'].includes(draft?.status) && <section className="panel" role={draft.status === 'TECHNICAL_FAILURE' ? 'alert' : 'status'}>
        <h2>{statusLabels[draft.status]}</h2><p>{draft.status === 'STOPPED' ? 'No engineering is required. The existing bank rule remains unchanged.'
          : draft.status === 'REVIEW_REQUIRED' ? 'Automated engineering could not safely produce an acceptable draft. Human intervention is required; no further retry will start automatically.'
          : draft.status === 'GATE_REQUIRED' ? 'A current strategy decision is required. Refresh the workflow and verify the CMA assessment before continuing.'
          : 'Engineering stopped because of a technical problem. No approval has been recorded. Refresh the saved status or contact the workflow administrator.'}</p>
      </section>}
      {draft && hasEngineering && !busy && !savedProcessing && <>
        <section className="panel">
          <div className="section-heading"><h2>Draft explanation</h2><span className="badge">Disabled Draft</span></div>
          <p className="muted">{assessments[context.tag || selected.tag]} · {strategies[context.strategy] || 'New Rule'}</p>
          <p className="rea-explanation">{draft.english_explanation || 'No draft explanation has been provided.'}</p>
          {context.strategy && context.strategy !== 'STOP' && <div className="ria-excerpts"><h3>What changed and why</h3><p>{draft.refinement_rationale || 'A separate draft has been proposed. Review the explanation and rule below for its changes.'}</p></div>}
        </section>
        {report.dsl && <section className="panel"><div className="section-heading"><h2>Proposed Draft Rule</h2><span className="badge">Disabled Draft</span></div><pre className="rea-code" tabIndex={0} aria-label="Proposed PRISM draft"><code>{report.dsl}</code></pre></section>}
        <section className="panel"><h2>Automated Tests</h2>
          <Metrics items={[['Total tests',metrics.total],['Passed',metrics.passed],['Failed',metrics.failed],['Pass ratio',percent(metrics.ratio)],['Coverage',coverageEntries.length ? coverageEntries.filter(([,v]) => v === true).length+' / '+coverageEntries.length+' checks met' : 'Not reported'],['Critical tests','Not separately reported']]}/>
          {metrics.accepted != null && <p className="validation">{metrics.accepted ? <Check size={16} aria-hidden="true"/> : <CircleAlert size={16} aria-hidden="true"/>}{metrics.accepted ? 'Automated test acceptance passed' : 'Automated test acceptance not met'}</p>}
          {coverageEntries.length > 0 && <details className="obligation"><summary><span>Coverage checks</span><ChevronDown size={16} className="disclosure"/></summary><ul className="obligation-body">{coverageEntries.map(([key,value]) => <li key={key}>{key.replaceAll('_',' ')}: {value === true ? 'Met' : 'Not met'}</li>)}</ul></details>}
          {tests.map(test => {const result = report.tests?.find(row => row.id === test.id)
            return <details className="obligation" key={test.id}><summary><span>{test.scenario || test.id}</span><span className="badge">{result ? result.passed ? 'Passed' : 'Failed' : 'Not run'}</span><ChevronDown size={16} className="disclosure"/></summary>
              <div className="obligation-body"><p>{test.justification}</p><Metrics items={[['Expected decision',test.expected],['Actual decision',result?.actual?.expected],['Expected actions',test.actions?.map(a => a.action_type).join(', ') || 'None'],['Actual actions',result?.actual?.actions?.map(a => a.action_type).join(', ') || 'None']]}/>{result?.failure_reason && <p className="validation">{result.failure_reason}</p>}</div>
            </details>})}
          {!tests.length && <p className="muted">Independent test cases are not available yet.</p>}
          {!!report.validation?.length && <p className="validation"><CircleAlert size={16}/>{report.validation.length} rule validation issue(s) require correction.</p>}
        </section>
        <section className="panel"><h2>Historical Backtest</h2>
          {backtest ? <><p><span className="classification">{sourceLabel(backtest.source)}</span></p>
            <Metrics items={[['Historical execution',historicalStatuses(backtest).execution],['Quality evidence',historicalStatuses(backtest).quality],['Records evaluated',backtest.records_evaluated],['Matched records',backtest.applicable_matched],['Non-matching records',backtest.non_applicable],['Errors',backtest.data_validation_errors]]}/>
            <p className="muted">{backtest.execution_reason}</p>
            <p className="muted">{historicalStatuses(backtest).reason}</p>
            <p className="muted">Execution success is not proof of rule correctness. Synthetic/demo replay does not establish production accuracy.</p>
            {backtest.quality_metrics && <Metrics items={[['Trusted labelled records',backtest.quality_metrics.labelled_records],['Label coverage',percent(backtest.quality_metrics.label_coverage)],['Precision',percent(backtest.quality_metrics.precision)],['Recall',percent(backtest.quality_metrics.recall)],['True positives',backtest.quality_metrics.true_positives],['True negatives',backtest.quality_metrics.true_negatives],['False positives',backtest.quality_metrics.false_positives],['False negatives',backtest.quality_metrics.false_negatives],['Action agreement',percent(backtest.quality_metrics.action_agreement)]]}/>}
            <p className="muted">MATCH means the complete rule condition matched; it is not a separate applicability assessment.</p>
            {backtest.source?.identifier && <p className="source">Source: {backtest.source.identifier}{backtest.source.version ? ' · Version '+backtest.source.version : ''}</p>}
            {backtest.labelled_accuracy?.labelled_records > 0 && <p className="validation">Labelled accuracy: {percent(backtest.labelled_accuracy.ratio)} across {backtest.labelled_accuracy.labelled_records} labelled records.</p>}
            {backtest.reason && <p className="muted">{backtest.reason}</p>}
          </> : <p className="muted">Backtesting results are not available. It runs only after automated test acceptance.</p>}
        </section>
        <section className="panel"><details className="obligation"><summary><span>Evidence &amp; Traceability</span><ChevronDown size={16} className="disclosure"/></summary><div className="obligation-body">
          <h4>Regulatory evidence</h4><Evidence items={context.citations} empty="No regulatory references reported."/>
          <h4>CMA evidence</h4><Evidence items={context.evidence} empty="No CMA evidence references reported."/>
          <h4>Bank rule references</h4><Evidence items={draft.retrieved_references?.references} empty={selected.tag === 'NEW' ? 'New drafts use regulatory evidence and schema, not existing rules as a generation basis.' : 'No bank rule references reported.'}/>
        </div></details></section>
        <section className="panel"><details className="obligation"><summary><span>Engineering history</span><ChevronDown size={16} className="disclosure"/></summary><div className="obligation-body">
          <ol className="rea-history">{attempts.map((attempt,i) => <li key={i}><strong>{i === 0 ? 'Initial draft' : 'Draft generation '+(i+1)}</strong><p className="muted">Tests: {attempt.report?.metrics?.accepted ? 'Accepted' : 'Not accepted'} · Historical execution: {attempt.report?.backtesting ? historicalStatuses(attempt.report.backtesting).execution : 'Not run'} · Quality evidence: {attempt.report?.backtesting ? historicalStatuses(attempt.report.backtesting).quality : 'Not evaluated'}</p></li>)}</ol>
          {(draft.reviews || []).map((entry,i) => <div className="evidence" key={i}><strong>{entry.decision === 'REJECT' ? 'Changes requested' : 'Draft approved'}</strong>{entry.at && <p className="muted">{entry.at}</p>}{entry.feedback && <blockquote>{entry.feedback}</blockquote>}</div>)}
          {!attempts.length && !draft.reviews?.length && <p className="muted">No engineering history reported.</p>}
        </div></details></section>
        {draft.status === 'AWAITING_HUMAN_REVIEW' && <section className="panel">
          <h2>Human review</h2><p className="muted">Approval records this candidate as a disabled draft only.</p>
          {rejecting ? <form className="rea-form" onSubmit={e => {e.preventDefault();decide(false)}}>
            <label htmlFor="rea-feedback">Requested changes<textarea id="rea-feedback" autoFocus required rows={4} maxLength={4000} disabled={!!busy} value={feedback} onChange={e => setFeedback(e.target.value)} aria-describedby="rea-feedback-help"/><span id="rea-feedback-help" className="muted">Describe what should be corrected in the next draft.</span></label>
            <div className="actions"><Button type="submit" variant="outline" disabled={!!busy || !feedback.trim() || !draft.checksum}>Submit Changes &amp; Redraft</Button><Button variant="outline" disabled={!!busy} onClick={() => setRejecting(false)}>Cancel</Button></div>
          </form> : <div className="ria-review-footer"><div className="ria-validation"><ShieldCheck size={17} aria-hidden="true"/>Ready for reviewer decision</div><div className="actions">
            <Button disabled={!!busy || !draft.checksum} onClick={() => decide(true)}>Approve Draft</Button><Button variant="outline" disabled={!!busy || !draft.checksum} onClick={() => setRejecting(true)}>Reject &amp; Request Changes</Button>
          </div></div>}
        </section>}
        <section className="panel"><details className="obligation"><summary><span>Technical details</span><ChevronDown size={16} className="disclosure"/></summary><div className="obligation-body rea-identifiers">
          <Metrics items={[['Obligation ID',selectedId],['Final status',draft.status],['Prompt version',draft.prompt_version],['Frozen suite checksum',report.suite_hash]]}/>
          {!!draft.artifacts && <><h4>Draft artifacts</h4><ul>{Object.keys(draft.artifacts).filter(name => name === selectedId+'.dsl' || name === selectedId+'.json').map(name => <li key={name}>{name}</li>)}</ul></>}
        </div></details></section>
      </>}
    </>}
  </div>
}
