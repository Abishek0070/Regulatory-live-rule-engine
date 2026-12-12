import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {motion, MotionConfig} from 'motion/react'
import {ArrowRight, Check, ChevronDown, CircleAlert, Clock3, FileCheck2, FileText, GitBranch, Layers3, LockKeyhole, RotateCw, ShieldCheck, Workflow} from 'lucide-react'
import ReaWorkspace from './ReaWorkspace'
import {Button} from './button'
import Traceability, {demoEvents, demoLogs, demoWorkflow} from './traceability'
import '@fontsource-variable/nunito'
import './style.css'

const agents = [
  {id: 'RIA', name: 'Regulatory intake', icon: FileText},
  {id: 'CMA', name: 'Compliance mapping', icon: GitBranch},
  {id: 'REA', name: 'Rule engineering', icon: Layers3},
]
const stages = {
  RIA: [['verification','Source verification'],['scan','Safety scan'],['parse','Document parsing'],['extract','Extraction and validation'],['storage','Artifact storage']],
  CMA: [['handoff','Handoff verification'],['embedding','BGE embedding'],['policy_retrieval','Policy retrieval'],['rule_retrieval','Rule retrieval'],['analysis','Compliance analysis']],
}
const terminal = new Set(['awaiting_approval','handoff_pending','ria_stopped','ria_completed','failed','completed','reviewed','approved'])
const names = {submitted:'Circular submitted',cached:'Reused verified extraction',queued:'Approved handoff queued',resumed:'Resumed from saved progress',storage:'Handoff storage',approved:'Handoff approved',
 awaiting_approval:'Awaiting human review',ria_completed:'RIA extraction completed',handoff_pending:'Handoff storage pending',ria_stopped:'Extraction stopped',completed:'Mapping completed',reviewed:'Mapping reviewed',failed:'Processing failed',
 ...Object.fromEntries([...stages.RIA,...stages.CMA])}
const empty = {workflow: {}, ria: null, handoff: null}
const pretty = value => value?.replaceAll('_',' ').toLowerCase()
const time = at => new Date(at.replace(' ', 'T') + 'Z').toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'})

async function api(path='', options) {
  const response = await fetch('/local-console/workflows' + path, {cache:'no-store', ...options})
  return readWorkflowResponse(response)
}

export async function readWorkflowResponse(response) {
  const isJson = response.headers.get('content-type')?.includes('application/json')
  let body = null
  if (isJson) {
    try { body = await response.json() }
    catch { if (response.ok) throw new Error('The workflow service returned incomplete JSON.') }
  }
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `Workflow service returned HTTP ${response.status}.`)
  if (!isJson) throw new Error('The workflow service returned a non-JSON response.')
  return body
}
const post = payload => ({method:'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)})

function Badge({state}) {
  return <span className="badge" data-state={state}><i/>{state}</span>
}

function Pipeline({agent, state, events}) {
  const active = events.filter(event => event.agent === agent)
  const last = active.at(-1)
  const index = stages[agent].findIndex(([id]) => id === last?.stage)
  const done = ['Completed','Awaiting review'].includes(state)
  const cached = active.some(event => event.stage === 'cached')
  return <ol className="pipeline" aria-label={agent + ' execution stages'}>
    {stages[agent].map(([id,label], i) => {
      const seen = active.some(event => event.stage === id)
      const status = state === 'Processing' && i === index ? 'active' : seen && (done || i < index) ? 'done' : seen && state === 'Failed' ? 'observed' : 'waiting'
      return <li key={id} data-status={status}>
        <span className="stage-icon">{status === 'done' ? <Check size={15}/> : status === 'active' ? <motion.span className="spinner" animate={{rotate:360}} transition={{duration:1,repeat:Infinity,ease:'linear'}}/> : <span className="stage-dot"/>}</span>
        <span>{label}{done && !seen && cached && i > 0 ? <small>Reused</small> : null}</span>
      </li>
    })}
  </ol>
}

function Obligation({item, mapped=false}) {
  return <details className="obligation">
    <summary><span>{item.statement}</span>{mapped && <span className="classification" data-tag={item.tag}>{item.tag}</span>}<ChevronDown size={17} className="disclosure"/></summary>
    <div className="obligation-body">
      {mapped ? <>
        <p>{item.rationale}</p>
        {!!item.gaps?.length && <><h4>Coverage gaps</h4><ul>{item.gaps.map((gap,i) => <li key={i}>{gap}</li>)}</ul></>}
        {!!item.evidence?.length && <><h4>Policy and rule evidence</h4>{item.evidence.map((e,i) => <div className="evidence" key={e.id+'-'+i}>
          <code>{e.id}</code>{e.system_id && <p>System · {e.system_id}</p>}<blockquote>{e.quote}</blockquote>
        </div>)}</>}
      </> : <>
        {(item.citations?.length ? item.citations : item.citation ? [item.citation] : []).map((c,i) => <div className="evidence" key={i}>
          <strong>Source evidence · Page {c.page}</strong><blockquote>{c.quote}</blockquote>
        </div>)}
      </>}
    </div>
  </details>
}

function RiaReview({ria, handoff, obligations, canApprove, busy, onApprove}) {
  const [selectedRef, setSelectedRef] = useState(null)
  const selected = obligations.find(item => item.obligation_id === selectedRef)
  const citations = selected?.citations?.length ? selected.citations
    : selected?.citation ? [selected.citation] : []
  const issue = ria.status === 'REVIEW_REQUIRED'
  const source = ria.source_url
  const sourceName = source ? source.split(/[/?]/).filter(Boolean).at(-1) : ''
  const regulator = handoff?.document?.regulator ?? ria.regulator
  return <div className="ria-review-grid">
    <section className="panel ria-obligations">
      <div className="section-heading"><h2>Extracted obligations</h2><span className="muted">{obligations.length} extracted</span></div>
      <div className="ria-table-scroll">
        <table className="ria-table">
          <thead><tr><th scope="col">Obligation</th><th scope="col">Classification</th><th scope="col">Evidence</th></tr></thead>
          <tbody>{obligations.map(item => {
            const citation = item.citations?.[0] ?? item.citation
            return <tr key={item.obligation_id} data-selected={item.obligation_id === selectedRef}>
              <td>{item.statement}</td>
              <td>{item.potential_change?.area ? <span className="ria-category">{pretty(item.potential_change.area)}</span> : '?'}</td>
              <td>{citation ? <button className="ria-evidence-link" aria-pressed={item.obligation_id === selectedRef}
                onClick={() => setSelectedRef(item.obligation_id)}><FileText size={15}/> Page {citation.page}</button> : '?'}</td>
            </tr>
          })}</tbody>
        </table>
        {!obligations.length && <p className="ria-empty muted">No obligations to review.</p>}
      </div>
      <div className="ria-review-footer">
        <div className={issue ? 'ria-validation warning' : 'ria-validation'}>
          <ShieldCheck size={17}/>
          <span>{issue ? 'Review required' : ria.status === 'completed' ? 'Validation passed' : pretty(ria.status)}
            {ria.review_reason ? ' ? ' + pretty(ria.review_reason) : ''}</span>
        </div>
        {canApprove && <Button onClick={onApprove} disabled={busy}>Approve & proceed to CMA <ArrowRight size={17}/></Button>}
      </div>
      {!!ria.validation_issues?.length && <ul className="validation-issues">
        {ria.validation_issues.map(issue => <li key={issue}>{issue}</li>)}
      </ul>}
    </section>
    <aside className="panel ria-evidence" aria-label="Source document and evidence">
      <h2>Source document</h2>
      {source?.startsWith('https://') && <a className="ria-source-link" href={source} target="_blank" rel="noreferrer">
        <FileText size={18}/><span>{sourceName}</span><ArrowRight size={15}/>
      </a>}
      {regulator && <p className="muted">Regulator ? {regulator}</p>}
      <div className="ria-excerpts" aria-live="polite">
        <h3>Evidence excerpts</h3>
        {citations.length ? citations.map((citation, index) => <div className="ria-excerpt" key={index}>
          <strong>Page {citation.page}</strong>
          <blockquote>{citation.quote}</blockquote>
        </div>) : <p className="muted">Select a page in the obligations table to inspect its source excerpt.</p>}
      </div>
    </aside>
  </div>
}

function RiaSteps({state, unlocked, hasResult}) {
  const current = unlocked ? 3 : hasResult ? 2 : state === 'Processing' ? 1 : 0
  return <ol className="ria-steps" aria-label="RIA workflow progress">
    {['Submit source', 'Extract and validate', 'Review evidence', 'Handoff to CMA'].map((label, index) =>
      <li key={label} data-step={index < current || unlocked ? 'done' : index === current ? 'current' : 'pending'}
        aria-current={index === current && !unlocked ? 'step' : undefined}>
        <span>{index < current || unlocked ? <Check size={13}/> : index + 1}</span>{label}
      </li>)}
  </ol>
}

function App() {
  const demo = new URLSearchParams(location.search).get('trace_demo') === '1'
  const [selected,setSelected] = useState(() => demo ? 'TRACE' : ['CMA','TRACE'].includes(sessionStorage.getItem('workflow-agent')) ? sessionStorage.getItem('workflow-agent') : 'RIA')
  const [rows,setRows] = useState([])
  const [key,setKey] = useState(() => new URLSearchParams(location.search).get('workflow') || '')
  const [view,setView] = useState(empty)
  const [events,setEvents] = useState([])
  const [traceEvents,setTraceEvents] = useState([])
  const [traceLogs,setTraceLogs] = useState([])
  const [error,setError] = useState('')
  const [busy,setBusy] = useState('')
  const [connecting,setConnecting] = useState(!demo)
  const [streamError,setStreamError] = useState(false)
  const [duplicate,setDuplicate] = useState(null)
  const current = useRef(key)
  current.current = key

  useEffect(() => {sessionStorage.setItem("workflow-agent",selected)},[selected])

  function choose(id) {
    if (id === current.current) return
    const url = new URL(location.href)
    if (id) url.searchParams.set('workflow',id)
    else url.searchParams.delete('workflow')
    history.replaceState(null,'',url)
    setDuplicate(null)
    setView(empty); setEvents([]); setTraceEvents([]); setTraceLogs([]); setError(''); setStreamError(false); setKey(id)
    setConnecting(Boolean(id))
  }

  async function load(id, signal) {
    const data = await api('/'+id, {signal})
    if (current.current === id && !signal?.aborted) setView(data)
  }

  async function findCorrelation(id) {
    try {
      const response = await fetch('/local-console/trace-search?correlation_id='+encodeURIComponent(id), {cache:'no-store'})
      if (!response.ok) throw new Error('Could not search traces.')
      const data = await response.json()
      if (data.workflows.length) choose(data.workflows[0])
      else setError('No workflow has that correlation ID.')
    } catch (e) {setError(e.message)}
  }

  useEffect(() => {
    if (demo) return
    const controller = new AbortController()
    api('', {signal:controller.signal}).then(data => {
      if (!controller.signal.aborted) setRows(data)
    }).catch(e => {if (!controller.signal.aborted) setError(e.message)})
      .finally(() => {if (!current.current && !controller.signal.aborted) setConnecting(false)})
    return () => controller.abort()
  },[demo])

  useEffect(() => {
    if (!key || demo) return
    const controller = new AbortController()
    const refresh = () => load(key, controller.signal).catch(e => {
      if (!controller.signal.aborted) setError(e.message)
    }).finally(() => {if (!controller.signal.aborted) setConnecting(false)})
    refresh()
    const stream = new EventSource('/local-console/workflows/'+key+'/events')
    stream.onopen = () => setStreamError(false)
    stream.onmessage = message => {
      if (controller.signal.aborted) return
      const event = JSON.parse(message.data)
      setEvents(previous => previous.some(e => e.id === event.id) ? previous : [...previous,event])
      if (terminal.has(event.stage)) refresh()
    }
    stream.onerror = () => {if (!controller.signal.aborted) setStreamError(true)}
    return () => {controller.abort(); stream.close()}
  },[key,demo])

  useEffect(() => {
    if (demo || selected !== 'TRACE' || !key) return
    const controller = new AbortController()
    fetch('/local-console/traces/'+key, {signal: controller.signal, cache:'no-store'})
      .then(response => {if (!response.ok) throw new Error('Could not load the trace.'); return response.json()})
      .then(data => {if (!controller.signal.aborted) {setTraceEvents(data.events); setTraceLogs(data.logs || [])}})
      .catch(e => {if (!controller.signal.aborted) setError(e.message)})
    return () => controller.abort()
  },[key,selected,events,demo])

  const workflow = view.workflow
  const cmaEvents = events.filter(event => event.agent === 'CMA')
  const lastCMA = cmaEvents.at(-1)
  const task = workflow.cma_result
  const mappings = task?.artifacts?.flatMap(a => a.parts.flatMap(p => p.data?.obligations ?? [])) ?? []
  const reviewed = cmaEvents.some(event => event.stage === 'reviewed' && event.detail === view.cma_checksum)
  const unlocked = ['APPROVED','CMA_DISPATCHED'].includes(workflow.state)
  const riaState = ['EXTRACTING','HANDOFF_PENDING'].includes(workflow.state) ? 'Processing'
    : workflow.state === 'AWAITING_APPROVAL' || view.ria?.status === 'REVIEW_REQUIRED' ? 'Awaiting review'
    : unlocked || workflow.state === 'RIA_COMPLETED' ? 'Completed' : ['RIA_STOPPED','RIA_ERROR','REJECTED'].includes(workflow.state) ? 'Failed' : 'Pending'
  const cmaState = task?.status?.state === 'completed' ? reviewed ? 'Completed' : 'Awaiting review'
    : lastCMA?.stage === 'failed' || ['failed','rejected','canceled'].includes(task?.status?.state) ? 'Failed'
    : unlocked && (lastCMA || busy === 'cma') ? 'Processing' : 'Pending'
  const lastRea = events.filter(event => event.agent === 'REA').at(-1)
  const reaState = busy === 'rea' ? 'Processing' : !lastRea ? 'Pending'
    : lastRea.stage === 'failed' ? 'Failed' : lastRea.stage === 'REA_COMPLETED' ? 'Completed' : 'Processing'
  const activeAgent = agents.find(agent => agent.id === selected) || agents[0]
  const obligations = view.ria?.obligations ?? view.handoff?.obligations ?? []

  async function act(type, action) {
    setBusy(type); setError('')
    try { await action() } catch (e) {setError(e.message)}
    finally {setBusy('')}
  }

  async function submitCircular(fields, reprocessFrom, retry=false) {
    const params = new URLSearchParams(fields)
    if (retry) params.set('retry_extraction','true')
    if (reprocessFrom) params.set('reprocess_from', reprocessFrom)
    const result = await api('?'+params, post({}))
    if (result.already_processed) {
      choose(result.id)
      setSelected('CMA')
      setDuplicate({id:result.id, fields})
      return
    }
    localStorage.setItem('ria-source:'+result.id,JSON.stringify({...fields,mode:reprocessFrom ? 'ria-cma' : fields.mode}))
    setDuplicate(null)
    setRows(previous => [{id:result.id,state:result.state},...previous.filter(row => row.id !== result.id)])
    choose(result.id)
    setSelected('RIA')
  }

  function submit(event) {
    event.preventDefault()
    const fields = Object.fromEntries(new FormData(event.currentTarget))
    act('submit', () => submitCircular(fields))
  }

  function retryExtraction() {
    act('retry-ria', async () => {
      let fields = JSON.parse(localStorage.getItem('ria-source:'+key) || 'null')
      if (!fields && view.ria?.source_url && view.ria?.regulator) {
        fields = {source_url:view.ria.source_url, regulator:view.ria.regulator,
          mode:workflow.state === 'RIA_COMPLETED' ? 'ria' : 'ria-cma'}
      }
      if (!fields) {
        const form = document.getElementById('circular-intake')
        if (!form.reportValidity()) return
        fields = Object.fromEntries(new FormData(form))
      }
      await submitCircular(fields, null, true)
    })
  }

  function sendToCMA(retry=false) {
    act('cma', async () => {
      await api('/'+key+(retry ? '/dispatch' : '/review'),
        post(retry ? {} : {approved:true,sha256:workflow.handoff_sha256}))
      await load(key)
      setSelected('CMA')
    })
  }

  return <div className="shell">
    <aside className="sidebar">
      <a className="brand" href="/" aria-label="Regulatory workspace home"><span className="brand-icon"><Workflow size={22}/></span><span>Rule Engine<small>Regulatory workspace</small></span></a>
      <nav aria-label="Agent workspace">
        {agents.map(({id,name,icon:Icon}) => {
          const state = id === 'RIA' ? riaState : id === 'CMA' ? cmaState : reaState
          return <button key={id} type="button" aria-label={id + " ? " + name} className="nav-item" aria-current={selected === id ? 'page' : undefined} onClick={() => setSelected(id)}>
            <Icon size={19}/><span><strong>{id}</strong><small>{name}</small></span>
            {id === 'RIA' || id === 'CMA' && unlocked || id === 'REA' && task?.rea_handoff ? <i className="nav-state" data-state={state} aria-label={state}/> : <LockKeyhole size={15} className="nav-lock"/>}
          </button>
        })}
        <button type="button" className="nav-item" aria-current={selected === 'TRACE' ? 'page' : undefined} onClick={() => setSelected('TRACE')}>
          <Clock3 size={19}/><span><strong>Traceability</strong><small>Workflow audit</small></span>
        </button>
      </nav>
    </aside>
    <div className="frame">
      <header className="topbar"><span><Layers3 size={17}/> Regulatory Live Rule Engine</span>
        <label className="workflow-select"><span>Workflow</span><select aria-label="Active workflow" value={key} disabled={Boolean(busy)} onChange={e => choose(e.target.value)}>
          <option value="">New circular</option>{key && !rows.some(r => r.id === key) && <option value={key}>{key.slice(0,8)}</option>}
          {rows.map(r => <option key={r.id} value={r.id}>{(r.job_id || r.id).slice(0,8)} · {r.id === key && workflow.state ? pretty(workflow.state) : pretty(r.state)}</option>)}
        </select></label>
      </header>
      <main className={selected === 'RIA' ? 'workspace ria-workspace' : 'workspace'}>
        <div className="page-heading"><div><span className="agent-code">{selected}</span><h1>{selected === 'RIA' ? 'Regulatory Integration Agent' : selected === 'TRACE' ? 'Logging and Traceability' : activeAgent.name}</h1></div>
          {selected !== 'TRACE' && <Badge state={selected === 'RIA' ? riaState : selected === 'CMA' ? cmaState : reaState}/>}
        </div>
        {error && <div className="alert" role="alert"><CircleAlert size={18}/>{error}<button onClick={() => key && act('reload', () => load(key))}>Reload</button></div>}
        {streamError && <p className="muted" role="status">Live connection interrupted. Reconnecting…</p>}
        {connecting && key && <p className="muted" role="status">Loading workflow…</p>}
        <motion.div key={selected} initial={{opacity:0,y:5}} animate={{opacity:1,y:0}} transition={{duration:.18}}>
        {selected === 'TRACE' ? <Traceability events={demo ? demoEvents : traceEvents} logs={demo ? demoLogs : traceLogs} workflowId={demo ? demoWorkflow : key}
          workflowState={demo ? 'CMA_DISPATCHED' : workflow.state}
          demo={demo} initialTab={new URLSearchParams(location.search).get('trace_tab') === 'logs' ? 'logs' : 'trace'}
          onSearch={choose} onCorrelationSearch={findCorrelation}/> : selected === 'RIA' ? <>
          <RiaSteps state={riaState} unlocked={unlocked} hasResult={Boolean(view.ria)}/>
          <section className="panel">
            <h2>Submit a circular</h2>
            <form id="circular-intake" className="intake" onSubmit={submit}>
              <label>Regulator<select name="regulator"><option>RBI</option><option>SEBI</option></select></label>
              <label>Workflow<select name="mode"><option value="ria">RIA only</option><option value="ria-cma">RIA and CMA</option></select></label>
              <label className="grow">Official circular URL<input name="source_url" type="url" maxLength={2048} required placeholder="https://…"/></label>
              <Button type="submit" disabled={Boolean(busy)}><FileCheck2 size={17}/>{busy === 'submit' ? 'Submitting…' : 'Start extraction'}</Button>
            </form>
          </section>
          {key && <section className="panel"><div className="section-heading"><h2>Execution pipeline</h2>
            <Button variant="outline" disabled={Boolean(busy) || !workflow.state || workflow.state === 'EXTRACTING'}
              onClick={retryExtraction}><RotateCw size={16}/>{busy === 'retry-ria' ? 'Retrying…' : 'Retry extraction'}</Button>
            </div><Pipeline agent="RIA" events={events} state={riaState}/></section>}
          {view.ria && <RiaReview key={key} ria={view.ria} handoff={view.handoff} obligations={obligations}
            canApprove={workflow.state === 'AWAITING_APPROVAL' && Boolean(view.handoff)}
            busy={Boolean(busy)} onApprove={() => sendToCMA()}/>}
        </> : selected === 'CMA' && unlocked ? <>
          <section className="panel"><h2>Execution pipeline</h2><Pipeline agent="CMA" events={events} state={cmaState}/>
            {lastCMA?.stage === 'failed' && <p className="alert"><CircleAlert size={18}/>{lastCMA.detail}</p>}
            {!task && (!lastCMA || lastCMA.stage === 'failed') &&
              <Button variant="outline" disabled={Boolean(busy)} onClick={() => sendToCMA(true)}><RotateCw size={16}/>Retry mapping</Button>}
          </section>
          {task && <section className="panel"><div className="section-heading"><h2>Obligation comparisons</h2><span className="muted">{mappings.length} mapped</span></div>
            {duplicate?.id === key && <div className="panel">
              <h3>Already processed</h3>
              <p className="muted">This PDF has a saved CMA mapping. Do you want to run extraction and mapping again?</p>
              <div className="actions">
                <Button variant="outline" disabled={Boolean(busy)} onClick={() => setDuplicate(null)}>Keep saved result</Button>
                <Button disabled={Boolean(busy)} onClick={() => act('reprocess', () =>
                  submitCircular(duplicate.fields, duplicate.id))}><RotateCw size={16}/>{busy === 'reprocess' ? 'Starting...' : 'Reprocess PDF'}</Button>
              </div>
            </div>}
            {mappings.map(item => <Obligation item={item} mapped key={item.obligation_id}/>)}
            {task.rea_handoff && <p className="validation"><ShieldCheck size={16}/> CMA mapping artifact saved</p>}
            {task.status.state === 'completed' && <div className="actions">
              <Button variant="outline" disabled={reviewed || Boolean(busy)} onClick={() => act('review-cma', () =>
                api('/'+key+'/cma-review',post({approved:true,sha256:view.cma_checksum})))}><Check size={17}/>{reviewed ? 'Reviewed' : 'Mark reviewed'}</Button>
            </div>}
          </section>}
        </> : selected === 'REA' && task?.rea_handoff ? <ReaWorkspace key={key} events={events} mappings={mappings} runCase={payload => api('/'+key+'/rea/test-case',post(payload))} generate={id => api('/'+key+'/rea/obligations/'+id,post({approved:true,sha256:view.cma_checksum}))}/> : <section className="panel locked">
          <span className="lock-icon"><LockKeyhole size={23}/></span>
          <h2>{selected} is locked</h2>
          <p>{workflow.state === 'RIA_COMPLETED' ? 'This submission is RIA-only.' : 'Approve the extracted RIA handoff to open compliance mapping.'}</p>
          {selected === 'CMA' && <Button variant="outline" onClick={() => setSelected('RIA')}>Go to RIA <ArrowRight size={16}/></Button>}
        </section>}
        {key && (selected === 'RIA' || selected === 'CMA' && unlocked) && <section className="panel log-panel">
          <details><summary><Clock3 size={17}/> Execution log <ChevronDown size={16}/></summary>
            {events.filter(e => e.agent === selected).length === 0 && <p className="muted">No recorded events for this agent.</p>}
            <ol>{events.filter(e => e.agent === selected).map(e => <li key={e.id}><time>{time(e.at)}</time>
              <span>{names[e.stage] || pretty(e.stage)}</span></li>)}</ol>
          </details>
        </section>}
        </motion.div>
      </main>
    </div>
  </div>
}

if (typeof document !== 'undefined') {
  createRoot(document.getElementById('root')).render(<MotionConfig reducedMotion="user"><App/></MotionConfig>)
}
