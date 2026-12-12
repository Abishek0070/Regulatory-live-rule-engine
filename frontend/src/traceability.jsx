import React, {useEffect, useState} from 'react'

export const demoWorkflow = '11111111-1111-4111-8111-111111111111'
const at = second => `2026-01-15T10:00:${String(second).padStart(2, '0')}Z`
export const demoEvents = [
  ['Orchestrator', 'workflow_submitted', 'pending', 0, null],
  ['RIA', 'document_received', 'pending', 1, null],
  ['RIA', 'verify_completed', 'success', 3, 210],
  ['RIA', 'scan_completed', 'success', 5, 430],
  ['RIA', 'parse_completed', 'success', 8, 1320],
  ['RIA', 'obligations_extracted', 'success', 13, 4220],
  ['Orchestrator', 'human_review_requested', 'review', 14, null],
  ['Orchestrator', 'human_approved', 'success', 20, null],
  ['Orchestrator', 'cma_dispatched', 'pending', 21, null],
  ['CMA', 'approved_handoff_received', 'success', 22, null],
  ['CMA', 'bank_retrieval_failed', 'failed', 23, 120],
  ['CMA', 'bank_retrieval_retry', 'retry', 24, null],
  ['CMA', 'obligation_classified_full', 'success', 26, 800],
  ['CMA', 'obligation_classified_partial', 'success', 27, 760],
  ['CMA', 'obligation_classified_new', 'success', 28, 650],
  ['CMA', 'mapping_completed', 'success', 29, 3070],
  ['Orchestrator', 'workflow_completed', 'success', 30, null],
].map(([agent, event, status, second, duration_ms], index) => ({
  id: index + 1, workflow_id: demoWorkflow, correlation_id: demoWorkflow,
  task_id: index === 12 ? '22222222-2222-4222-8222-222222222222' : null,
  agent, event, status, at: at(second), duration_ms,
  error: index === 10 ? 'OperationalError' : null,
  evidence_refs: index === 12 ? ['clause:POLICY:v1:control-7'] : [],
  metadata: index === 11 ? {retry_attempt: 1, reason_code: 'BANK_TEMPORARY'} : {},
  detail: null,
}))
export const demoLogs = demoEvents.map(item => ({
  id: item.id, timestamp: item.at,
  severity: item.status === 'failed' ? 'ERROR' : item.status === 'retry' ? 'WARNING' :
    item.event === 'parse_completed' ? 'DEBUG' : 'INFO',
  service: item.agent, event: item.event, workflow_id: item.workflow_id,
  correlation_id: item.correlation_id, task_id: item.task_id, status: item.status,
  duration_ms: item.duration_ms, error: item.error, evidence_refs: item.evidence_refs,
  metadata: item.metadata,
}))

const label = value => String(value ?? '').replaceAll('_', ' ')
const validId = value => /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value)
const dateValue = value => {
  if (typeof value !== 'string') return NaN
  return Date.parse(value.replace(' ', 'T') + (!/(Z|[+-]\d\d:\d\d)$/.test(value) ? 'Z' : ''))
}
const displayTime = value => Number.isFinite(dateValue(value)) ? new Date(dateValue(value)).toLocaleString() : 'Time unavailable'
const duration = ms => ms == null || !Number.isFinite(ms) ? null : ms < 1000 ? `${Math.round(ms)} ms` :
  ms < 60000 ? `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s` : `${Math.floor(ms / 60000)}m ${Math.round(ms % 60000 / 1000)}s`

export function discoverAgents(events = [], logs = []) {
  return [...new Set([...events.map(item => item?.agent), ...logs.map(item => item?.service)]
    .filter(item => typeof item === 'string' && item.length > 0))]
}

export function buildAgentGroups(events = [], logs = [], workflowState = '') {
  const ordered = events.map((item, index) => ({...item, _order: index + 1}))
  const agents = discoverAgents(events, logs)
  const groups = agents.map(name => {
    const items = ordered.filter(item => item.agent === name)
    const last = items.at(-1)
    const failures = items.filter(item => item.status === 'failed')
    const retries = items.filter(item => item.status === 'retry')
    const lastFailure = failures.at(-1)
    const lastFailureIndex = lastFailure ? items.indexOf(lastFailure) : -1
    const recovered = lastFailureIndex >= 0 && items.slice(lastFailureIndex + 1).some(item => item.status === 'success')
    const finalStatus = last?.status === 'retry' ? 'pending' : last?.status || 'pending'
    const status = lastFailure && !recovered ? 'failed' : finalStatus
    const start = dateValue(items[0]?.at)
    const end = dateValue(last?.at)
    const elapsed = items.length > 1 && Number.isFinite(start) && Number.isFinite(end)
      ? Math.max(0, end - start) : last?.duration_ms ?? null
    const summary = status === 'failed' ? `Failed at ${label(lastFailure?.event)}` :
      failures.length || retries.length ? `${failures.length} failure(s), ${retries.length} retry event(s); ${recovered ? 'recovered' : 'inspect events'}` :
      status === 'success' ? 'Completed successfully' : status === 'review' ? 'Awaiting review' : 'In progress'
    return {name, events: items, status, duration: elapsed, summary,
      failures: failures.length, retries: retries.length}
  })
  const final = ordered.at(-1)
  const terminalSuccess = ['COMPLETED', 'RIA_COMPLETED'].includes(workflowState) ||
    final?.event === 'workflow_completed' && final.status === 'success'
  const failed = ['RIA_STOPPED', 'RIA_ERROR', 'REJECTED', 'FAILED', 'CMA_ERROR'].includes(workflowState) ||
    (!terminalSuccess && groups.some(group => group.status === 'failed'))
  const overall = terminalSuccess ? 'success' : failed ? 'failed' :
    workflowState === 'AWAITING_APPROVAL' || final?.status === 'review' ? 'review' : 'pending'
  const firstAt = dateValue(ordered[0]?.at)
  const lastAt = dateValue(final?.at)
  const totalDuration = Number.isFinite(firstAt) && Number.isFinite(lastAt) ? Math.max(0, lastAt - firstAt) : null
  return {groups, overall, totalDuration}
}

function Metadata({value}) {
  const entries = Object.entries(value || {})
  return entries.map(([key, item]) => <React.Fragment key={key}>
    <dt>{label(key)}</dt><dd>{String(item)}</dd>
  </React.Fragment>)
}

export default function Traceability({events = [], logs = [], workflowId = '', demo = false,
                                      workflowState = '', onSearch, onCorrelationSearch, initialTab = 'trace'}) {
  const [tab, setTab] = useState(initialTab)
  const [query, setQuery] = useState('')
  const [correlation, setCorrelation] = useState('')
  const [agent, setAgent] = useState('all')
  const [status, setStatus] = useState('all')
  const [level, setLevel] = useState('all')
  const [searchError, setSearchError] = useState('')
  const [expanded, setExpanded] = useState({})
  const [limit, setLimit] = useState({})
  useEffect(() => { setExpanded({}); setLimit({}); setAgent('all') }, [workflowId])
  const {groups, overall, totalDuration} = buildAgentGroups(events, logs, workflowState)
  const agents = discoverAgents(events, logs)
  const active = overall === 'success' ? null :
    [...groups].reverse().find(group => group.events.length && ['pending', 'review'].includes(group.status))?.name
  const visibleGroups = groups.filter(group => agent === 'all' || group.name === agent)
  const visibleLogs = logs.filter(item =>
    (level === 'all' || item.severity === level) &&
    (agent === 'all' || item.service === agent) &&
    (!query || item.workflow_id?.toLowerCase().includes(query.toLowerCase())) &&
    (!correlation || item.correlation_id?.toLowerCase().includes(correlation.toLowerCase())))

  function search(event) {
    event.preventDefault()
    if (!validId(query)) { setSearchError('Enter a valid workflow ID.'); return }
    setSearchError('')
    onSearch?.(query)
  }
  function findCorrelation() {
    if (!validId(correlation)) { setSearchError('Enter a valid correlation ID.'); return }
    setSearchError('')
    onCorrelationSearch?.(correlation)
  }

  return <section className="trace-view" aria-label="Logging and traceability">
    {demo && <div className="trace-demo" role="status"><strong>Synthetic demo mode</strong> · Sample events only. No database or live workflow is used.</div>}
    <div className="trace-tabs" role="tablist" aria-label="Logging and traceability views">
      <button type="button" role="tab" aria-selected={tab === 'trace'} onClick={() => setTab('trace')}>Traceability</button>
      <button type="button" role="tab" aria-selected={tab === 'logs'} onClick={() => setTab('logs')}>Logs</button>
    </div>
    {tab === 'trace' && <section className="panel trace-overview" aria-label="Workflow summary">
      <div className="section-heading"><h2>Workflow at a glance</h2><span className="muted">{workflowId ? workflowId.slice(0, 8) : 'No workflow selected'}</span></div>
      <div className="trace-summary-grid">{[
        ['Overall', overall], ['Agents', groups.length], ['Total events', events.length],
        ['Total duration', duration(totalDuration) || '—'],
      ].map(([name, value]) => <div className="trace-summary-item" data-status={value} key={name}>
        <span>{name}</span><strong>{typeof value === 'string' ? label(value) : value}</strong>
      </div>)}</div>
      {agent !== 'all' && (() => {
        const group = groups.find(item => item.name === agent)
        return group && <p className="trace-selection"><strong>{group.name}: {label(group.status)}</strong> · {group.events.length} events · {group.summary}</p>
      })()}
    </section>}
    <div className="panel trace-filter-panel">
      <h2>{tab === 'logs' ? 'Filter logs' : 'Find a trace'}</h2>
      <form className="trace-controls" onSubmit={search}>
        <label>Workflow ID<input aria-label="Workflow ID search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Paste a workflow UUID"/></label>
        <button className="button button-outline" type="submit" disabled={demo}>Search workflow</button>
        <label>Correlation ID<input aria-label="Correlation ID search" value={correlation} onChange={e => setCorrelation(e.target.value)} placeholder="Filter correlation ID"/></label>
        <button className="button button-outline" type="button" onClick={findCorrelation} disabled={demo}>Find correlation</button>
        <label>Agent<select aria-label="Agent filter" value={agent} onChange={e => setAgent(e.target.value)}>
          <option value="all">All agents</option>{agents.map(name => <option value={name} key={name}>{name}</option>)}
        </select></label>
        {tab === 'trace' ? <label>Status<select aria-label="Status filter" value={status} onChange={e => setStatus(e.target.value)}><option value="all">All statuses</option><option>pending</option><option>success</option><option>review</option><option>retry</option><option>failed</option></select></label>
          : <label>Log level<select aria-label="Log level filter" value={level} onChange={e => setLevel(e.target.value)}><option value="all">All levels</option><option>DEBUG</option><option>INFO</option><option>WARNING</option><option>ERROR</option></select></label>}
      </form>
      {searchError && <p className="alert" role="alert">{searchError}</p>}
      {workflowId && <p className="muted">Workflow: <code>{workflowId}</code></p>}
    </div>
    {tab === 'trace' ? <div role="tabpanel" aria-label="Traceability timeline">
      <section className="panel trace-stage-panel">
        <div className="section-heading trace-stage-heading"><div><h2>Agents in workflow order</h2><p className="muted">Each card shows the recorded events for that agent. Event numbers preserve the full workflow order.</p></div>
          <div className="trace-stage-actions"><button type="button" className="button button-outline" onClick={() => setExpanded(Object.fromEntries(groups.map(group => [group.name, true])))}>Expand all</button>
            <button type="button" className="button button-outline" onClick={() => setExpanded(Object.fromEntries(groups.map(group => [group.name, false])))}>Collapse all</button></div></div>
        {!visibleGroups.length && <p className="muted">No agents or trace events match these filters.</p>}
        <div className="trace-stages">{visibleGroups.map(group => {
          const rows = group.events.filter(item => (status === 'all' || item.status === status) &&
            (!correlation || item.correlation_id?.toLowerCase().includes(correlation.toLowerCase())))
          const open = expanded[group.name] ?? (group.status === 'failed' || group.name === active || agent === group.name)
          const shown = rows.slice(0, limit[group.name] || 12)
          return <section className="trace-stage" data-status={group.status} key={group.name}>
            <button type="button" className="trace-stage-toggle" aria-expanded={open} onClick={() => setExpanded(current => ({...current, [group.name]: !open}))}>
              <span className="trace-stage-chevron" aria-hidden="true">{open ? '▾' : '▸'}</span>
              <span className="trace-stage-name">{group.name}</span>
              <span className="classification trace-stage-status" data-status={group.status}>{label(group.status)}</span>
              <span className="trace-stage-count">{group.events.length} {group.events.length === 1 ? 'event' : 'events'}</span>
              {group.duration != null && <span className="trace-stage-duration">{duration(group.duration)}</span>}
              <span className="trace-stage-summary">{group.summary}</span>
            </button>
            {open && <div className="trace-stage-body">{!rows.length && <p className="muted">No events for this agent match the filters.</p>}
              <ol className="trace-timeline">{shown.map(item => <li key={item.id ?? item._order} data-status={item.status}>
                <span className="trace-dot" aria-hidden="true"/>
                <div className="trace-entry"><div className="trace-title"><strong>#{item._order} {label(item.event)}</strong><span className="classification">{item.status}</span></div>
                  <p><time dateTime={item.at}>{displayTime(item.at)}</time>{item.duration_ms != null && <> · {duration(item.duration_ms)}</>}</p>
                  <details><summary>Sanitized details</summary><dl>
                    <dt>Workflow</dt><dd>{item.workflow_id}</dd><dt>Correlation</dt><dd>{item.correlation_id}</dd>
                    {item.task_id && <><dt>Task</dt><dd>{item.task_id}</dd></>}
                    {item.error && <><dt>Error</dt><dd>{item.error}</dd></>}
                    {!!item.evidence_refs?.length && <><dt>Evidence references</dt><dd>{item.evidence_refs.join(', ')}</dd></>}
                    <Metadata value={item.metadata}/>
                  </dl></details>
                </div>
              </li>)}</ol>
              {rows.length > shown.length && <button type="button" className="button button-outline trace-more" onClick={() => setLimit(current => ({...current, [group.name]: (current[group.name] || 12) + 12}))}>Show 12 more events ({rows.length - shown.length} remaining)</button>}
            </div>}
          </section>
        })}</div>
      </section>
    </div> : <div className="panel" role="tabpanel" aria-label="Structured logs">
      <div className="section-heading"><h2>Structured logs</h2><span className="muted">{visibleLogs.length} entries</span></div>
      <p className="muted">Sanitized operational fields from workflow log records. Open a row for identifiers, duration and error details.</p>
      {!visibleLogs.length && <p className="muted">No logs match these filters.</p>}
      <ol className="trace-logs">{visibleLogs.map(item => <li key={item.id} data-level={item.severity}>
        <details><summary><time dateTime={item.timestamp}>{displayTime(item.timestamp)}</time>
          <strong className="trace-level">{item.severity}</strong><span>{item.service}</span>
          <span className="trace-log-event">{label(item.event)}</span><span className="classification">{item.status}</span></summary>
          <dl><dt>Workflow ID</dt><dd>{item.workflow_id}</dd><dt>Correlation ID</dt><dd>{item.correlation_id}</dd>
            {item.task_id && <><dt>Task ID</dt><dd>{item.task_id}</dd></>}
            {item.duration_ms != null && <><dt>Duration</dt><dd>{duration(item.duration_ms)}</dd></>}
            {item.error && <><dt>Sanitized error</dt><dd>{item.error}</dd></>}
            {!!item.evidence_refs?.length && <><dt>Evidence references</dt><dd>{item.evidence_refs.join(', ')}</dd></>}
            <Metadata value={item.metadata}/>
          </dl>
        </details>
      </li>)}</ol>
    </div>}
  </section>
}
