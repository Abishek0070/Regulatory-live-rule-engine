import React, {useState} from 'react'

export const demoWorkflow = '11111111-1111-4111-8111-111111111111'
const at = (second) => `2026-01-15T10:00:${String(second).padStart(2, '0')}Z`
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
  evidence_refs: index === 12 ? ['clause:POLICY:v1:control-7'] : [], detail: null,
}))
export const demoLogs = demoEvents.map(item => ({
  id: item.id, timestamp: item.at,
  severity: item.status === 'failed' ? 'ERROR' : item.status === 'retry' ? 'WARNING' :
    item.event === 'parse_completed' ? 'DEBUG' : 'INFO',
  service: item.agent, event: item.event, workflow_id: item.workflow_id,
  correlation_id: item.correlation_id, task_id: item.task_id, status: item.status,
  duration_ms: item.duration_ms, error: item.error, evidence_refs: item.evidence_refs,
}))

const label = value => value.replaceAll('_', ' ')
const validId = value => /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value)

export default function Traceability({events = [], logs = [], workflowId = '', demo = false,
                                      onSearch, onCorrelationSearch, initialTab = 'trace'}) {
  const [tab, setTab] = useState(initialTab)
  const [query, setQuery] = useState('')
  const [correlation, setCorrelation] = useState('')
  const [agent, setAgent] = useState('all')
  const [status, setStatus] = useState('all')
  const [level, setLevel] = useState('all')
  const [searchError, setSearchError] = useState('')
  const rows = events.filter(item =>
    (agent === 'all' || item.agent === agent) &&
    (status === 'all' || item.status === status) &&
    (!correlation || item.correlation_id?.toLowerCase().includes(correlation.toLowerCase())))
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
    <div className="panel">
      <h2>{tab === 'logs' ? 'Filter logs' : 'Find a trace'}</h2>
      <form className="trace-controls" onSubmit={search}>
        <label>Workflow ID<input aria-label="Workflow ID search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Paste a workflow UUID"/></label>
        <button className="button button-outline" type="submit" disabled={demo}>Search workflow</button>
        <label>Correlation ID<input aria-label="Correlation ID search" value={correlation} onChange={e => setCorrelation(e.target.value)} placeholder="Filter correlation ID"/></label>
        <button className="button button-outline" type="button" onClick={findCorrelation} disabled={demo}>Find correlation</button>
        <label>Agent<select aria-label="Agent filter" value={agent} onChange={e => setAgent(e.target.value)}><option value="all">All agents</option><option>Orchestrator</option><option>RIA</option><option>CMA</option></select></label>
        {tab === 'trace' ? <label>Status<select aria-label="Status filter" value={status} onChange={e => setStatus(e.target.value)}><option value="all">All statuses</option><option>pending</option><option>success</option><option>review</option><option>retry</option><option>failed</option></select></label>
          : <label>Log level<select aria-label="Log level filter" value={level} onChange={e => setLevel(e.target.value)}><option value="all">All levels</option><option>DEBUG</option><option>INFO</option><option>WARNING</option><option>ERROR</option></select></label>}
      </form>
      {searchError && <p className="alert" role="alert">{searchError}</p>}
      {workflowId && <p className="muted">Workflow: <code>{workflowId}</code></p>}
    </div>
    {tab === 'trace' ? <div className="panel" role="tabpanel" aria-label="Traceability timeline">
      <div className="section-heading"><h2>Workflow timeline</h2><span className="muted">{rows.length} events</span></div>
      {!rows.length && <p className="muted">No trace events match these filters.</p>}
      <ol className="trace-timeline">{rows.map(item => <li key={item.id} data-status={item.status}>
        <span className="trace-dot" aria-hidden="true"/>
        <div className="trace-entry"><div className="trace-title"><strong>{label(item.event)}</strong><span className="classification">{item.status}</span></div>
          <p>{item.agent} · <time dateTime={item.at}>{new Date(item.at.replace(' ', 'T') + (item.at.includes('Z') ? '' : 'Z')).toLocaleString()}</time>
            {item.duration_ms != null && <> · {item.duration_ms} ms</>}</p>
          <details><summary>Sanitized details</summary><dl>
            <dt>Workflow</dt><dd>{item.workflow_id}</dd>
            <dt>Correlation</dt><dd>{item.correlation_id}</dd>
            {item.task_id && <><dt>Task</dt><dd>{item.task_id}</dd></>}
            {item.error && <><dt>Error</dt><dd>{item.error}</dd></>}
            {!!item.evidence_refs?.length && <><dt>Evidence references</dt><dd>{item.evidence_refs.join(', ')}</dd></>}
          </dl></details>
        </div>
      </li>)}</ol>
    </div> : <div className="panel" role="tabpanel" aria-label="Structured logs">
      <div className="section-heading"><h2>Structured logs</h2><span className="muted">{visibleLogs.length} entries</span></div>
      <p className="muted">Sanitized operational fields from the workflow log records. Open a row for identifiers, duration and error details.</p>
      {!visibleLogs.length && <p className="muted">No logs match these filters.</p>}
      <ol className="trace-logs">{visibleLogs.map(item => <li key={item.id} data-level={item.severity}>
        <details><summary><time dateTime={item.timestamp}>{new Date(item.timestamp).toLocaleString()}</time>
          <strong className="trace-level">{item.severity}</strong><span>{item.service}</span>
          <span className="trace-log-event">{label(item.event)}</span><span className="classification">{item.status}</span></summary>
          <dl><dt>Workflow ID</dt><dd>{item.workflow_id}</dd>
            <dt>Correlation ID</dt><dd>{item.correlation_id}</dd>
            {item.task_id && <><dt>Task ID</dt><dd>{item.task_id}</dd></>}
            {item.duration_ms != null && <><dt>Duration</dt><dd>{item.duration_ms} ms</dd></>}
            {item.error && <><dt>Sanitized error</dt><dd>{item.error}</dd></>}
            {!!item.evidence_refs?.length && <><dt>Evidence references</dt><dd>{item.evidence_refs.join(', ')}</dd></>}
          </dl>
        </details>
      </li>)}</ol>
    </div>}
  </section>
}
