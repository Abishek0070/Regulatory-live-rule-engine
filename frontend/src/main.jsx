import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {motion, MotionConfig} from 'motion/react'
import {ArrowRight, Check, ChevronDown, CircleAlert, Clock3, FileCheck2, FileText, GitBranch, Layers3, ListChecks, LockKeyhole, RotateCw, ShieldCheck, Workflow} from 'lucide-react'
import {Button} from './button'
import './style.css'

const agents = [
  {id: 'RIA', name: 'Regulatory intake', icon: FileText},
  {id: 'CMA', name: 'Compliance mapping', icon: GitBranch},
  {id: 'REA', name: 'Rule evaluation', icon: ListChecks},
  {id: 'ARA', name: 'Audit and reporting', icon: ShieldCheck},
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
const text = value => Array.isArray(value) ? value.join(', ') : value
const pretty = value => value?.replaceAll('_',' ').toLowerCase()
const time = at => new Date(at.replace(' ', 'T') + 'Z').toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'})

async function api(path='', options) {
  const response = await fetch('/local-console/workflows' + path, {cache:'no-store', ...options})
  const body = await response.json()
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'The request could not be completed.')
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
        <dl>{[['Conditions',item.conditions],['Exceptions',item.exceptions],['Deadline',item.deadline]].map(([label,value]) =>
          <div key={label}><dt>{label}</dt><dd>{text(value) || '—'}</dd></div>)}</dl>
        {(item.citations?.length ? item.citations : item.citation ? [item.citation] : []).map((c,i) => <div className="evidence" key={i}>
          <strong>Source evidence · Page {c.page}</strong><blockquote>{c.quote}</blockquote>
        </div>)}
      </>}
    </div>
  </details>
}

function App() {
  const [selected,setSelected] = useState(() => sessionStorage.getItem("workflow-agent") || "RIA")
  const [rows,setRows] = useState([])
  const [key,setKey] = useState(() => new URLSearchParams(location.search).get('workflow') || '')
  const [view,setView] = useState(empty)
  const [events,setEvents] = useState([])
  const [error,setError] = useState('')
  const [busy,setBusy] = useState('')
  const [connecting,setConnecting] = useState(true)
  const [streamError,setStreamError] = useState(false)
  const current = useRef(key)
  current.current = key

  useEffect(() => {sessionStorage.setItem("workflow-agent",selected)},[selected])

  function choose(id) {
    if (id === current.current) return
    const url = new URL(location.href)
    if (id) url.searchParams.set('workflow',id)
    else url.searchParams.delete('workflow')
    history.replaceState(null,'',url)
    setView(empty); setEvents([]); setError(''); setStreamError(false); setKey(id)
    setConnecting(Boolean(id))
  }

  async function load(id, signal) {
    const data = await api('/'+id, {signal})
    if (current.current === id && !signal?.aborted) setView(data)
  }

  useEffect(() => {
    const controller = new AbortController()
    api('', {signal:controller.signal}).then(data => {
      if (!controller.signal.aborted) setRows(data)
    }).catch(e => {if (!controller.signal.aborted) setError(e.message)})
      .finally(() => {if (!current.current && !controller.signal.aborted) setConnecting(false)})
    return () => controller.abort()
  },[])

  useEffect(() => {
    if (!key) return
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
  },[key])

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
  const activeAgent = agents.find(agent => agent.id === selected) || agents[0]
  const obligations = view.ria?.obligations ?? view.handoff?.obligations ?? []

  async function act(type, action) {
    setBusy(type); setError('')
    try { await action() } catch (e) {setError(e.message)}
    finally {setBusy('')}
  }

  function submit(event) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    act('submit', async () => {
      const result = await api('?'+new URLSearchParams(fields), post({}))
      setRows(previous => [{id:result.id,state:result.state},...previous])
      choose(result.id)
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
          const state = id === 'RIA' ? riaState : id === 'CMA' ? cmaState : 'Pending'
          return <button key={id} type="button" aria-label={id + " ? " + name} className="nav-item" aria-current={selected === id ? 'page' : undefined} onClick={() => setSelected(id)}>
            <Icon size={19}/><span><strong>{id}</strong><small>{name}</small></span>
            {id === 'RIA' || id === 'CMA' && unlocked ? <i className="nav-state" data-state={state} aria-label={state}/> : <LockKeyhole size={15} className="nav-lock"/>}
          </button>
        })}
      </nav>
    </aside>
    <div className="frame">
      <header className="topbar"><span><Layers3 size={17}/> Regulatory Live Rule Engine</span>
        <label className="workflow-select"><span>Workflow</span><select aria-label="Active workflow" value={key} disabled={Boolean(busy)} onChange={e => choose(e.target.value)}>
          <option value="">New circular</option>{key && !rows.some(r => r.id === key) && <option value={key}>{key.slice(0,8)}</option>}
          {rows.map(r => <option key={r.id} value={r.id}>{(r.job_id || r.id).slice(0,8)} · {r.id === key && workflow.state ? pretty(workflow.state) : pretty(r.state)}</option>)}
        </select></label>
      </header>
      <main className="workspace">
        <div className="page-heading"><div><span className="agent-code">{selected}</span><h1>{activeAgent.name}</h1></div>
          <Badge state={selected === 'RIA' ? riaState : selected === 'CMA' ? cmaState : 'Pending'}/>
        </div>
        {error && <div className="alert" role="alert"><CircleAlert size={18}/>{error}<button onClick={() => key && act('reload', () => load(key))}>Reload</button></div>}
        {streamError && <p className="muted" role="status">Live connection interrupted. Reconnecting…</p>}
        {connecting && key && <p className="muted" role="status">Loading workflow…</p>}
        <motion.div key={selected} initial={{opacity:0,y:5}} animate={{opacity:1,y:0}} transition={{duration:.18}}>
        {selected === 'RIA' ? <>
          <section className="panel">
            <h2>Submit a circular</h2>
            <form className="intake" onSubmit={submit}>
              <label>Regulator<select name="regulator"><option>RBI</option><option>SEBI</option></select></label>
              <label>Workflow<select name="mode"><option value="ria">RIA only</option><option value="ria-cma">RIA and CMA</option></select></label>
              <label className="grow">Official circular URL<input name="source_url" type="url" maxLength={2048} required placeholder="https://…"/></label>
              <Button type="submit" disabled={Boolean(busy)}><FileCheck2 size={17}/>{busy === 'submit' ? 'Submitting…' : 'Start extraction'}</Button>
            </form>
          </section>
          {key && <section className="panel"><h2>Execution pipeline</h2><Pipeline agent="RIA" events={events} state={riaState}/></section>}
          {view.ria && <section className="panel">
            <div className="section-heading"><h2>Extracted obligations</h2><span className="muted">{obligations.length} obligations</span></div>
            {view.ria.source_url && <p className="source">{view.ria.source_url}</p>}
            <p className="validation"><ShieldCheck size={16}/> {view.ria.review_reason ? 'Review required · '+pretty(view.ria.review_reason) : 'Validation · '+pretty(view.ria.status)}</p>
            {!!view.ria.validation_issues?.length && <ul className="validation-issues">
              {view.ria.validation_issues.map(issue => <li key={issue}>{issue}</li>)}
            </ul>}
            {obligations.map(item => <Obligation key={item.obligation_id} item={item}/>)}
            {workflow.state === 'AWAITING_APPROVAL' && view.handoff && <div className="actions">
              <Button onClick={() => sendToCMA()} disabled={Boolean(busy)}>Approve & proceed to CMA <ArrowRight size={17}/></Button>
            </div>}
          </section>}
        </> : selected === 'CMA' && unlocked ? <>
          <section className="panel"><h2>Execution pipeline</h2><Pipeline agent="CMA" events={events} state={cmaState}/>
            {lastCMA?.stage === 'failed' && <p className="alert"><CircleAlert size={18}/>{lastCMA.detail}</p>}
            {!task && (!lastCMA || lastCMA.stage === 'failed') &&
              <Button variant="outline" disabled={Boolean(busy)} onClick={() => sendToCMA(true)}><RotateCw size={16}/>Retry mapping</Button>}
          </section>
          {task && <section className="panel"><div className="section-heading"><h2>Obligation comparisons</h2><span className="muted">{mappings.length} mapped</span></div>
            {mappings.map(item => <Obligation item={item} mapped key={item.obligation_id}/>)}
            {task.rea_handoff && <p className="validation"><ShieldCheck size={16}/> REA handoff saved in <code>{task.rea_handoff.bucket}</code></p>}
            {task.status.state === 'completed' && <div className="actions">
              <Button variant="outline" disabled={reviewed || Boolean(busy)} onClick={() => act('review-cma', () =>
                api('/'+key+'/cma-review',post({approved:true,sha256:view.cma_checksum})))}><Check size={17}/>{reviewed ? 'Reviewed' : 'Mark reviewed'}</Button>
              <Button disabled>Proceed to REA <LockKeyhole size={15}/></Button>
            </div>}
          </section>}
        </> : <section className="panel locked">
          <span className="lock-icon"><LockKeyhole size={23}/></span>
          <h2>{selected} is locked</h2>
          <p>{selected === 'CMA' ? workflow.state === 'RIA_COMPLETED' ? 'This submission is RIA-only.' : 'Approve the extracted RIA handoff to open compliance mapping.' : 'This agent is reserved for a future workflow stage.'}</p>
          {selected === 'CMA' && <Button variant="outline" onClick={() => setSelected('RIA')}>Go to RIA <ArrowRight size={16}/></Button>}
        </section>}
        {key && (selected === 'RIA' || selected === 'CMA' && unlocked) && <section className="panel log-panel">
          <details><summary><Clock3 size={17}/> Execution log <ChevronDown size={16}/></summary>
            {events.filter(e => e.agent === selected).length === 0 && <p className="muted">No recorded events for this agent.</p>}
            <ol>{events.filter(e => e.agent === selected).map(e => <li key={e.id}><time>{time(e.at)}</time>
              <span>{names[e.stage] || pretty(e.stage)}{e.detail && e.stage !== 'reviewed' ? ' · '+e.detail : ''}</span></li>)}</ol>
          </details>
        </section>}
        </motion.div>
      </main>
    </div>
  </div>
}

createRoot(document.getElementById('root')).render(<MotionConfig reducedMotion="user"><App/></MotionConfig>)
