import {useMemo, useRef, useState} from 'react'
import {useSearchParams} from 'react-router-dom'
import {useQueryClient} from '@tanstack/react-query'
import Ajv from 'ajv/dist/2020'
import formats from 'ajv-formats'
import axios from 'axios'
import {UploadCloud} from 'lucide-react'
import {Head, State} from '../components/ui'
import {api, useData, date, type Summary, type Page, type Row} from '../services/api'
import {type Input} from './Operations'
import MappingAssessment, {type AssessmentRecord, type Progress} from './MappingAssessment'

type RiaTask = {
 schema_version: string
 job_id: string
 document: {regulator: string; source_url: string}
 obligations: {obligation_id: string; statement: string}[]
}
export function parseTask(raw: string): Input | RiaTask | null {
 const data = JSON.parse(raw)
 if (data?.job_id && data?.document && Array.isArray(data?.obligations)) return data
 return data?.workflow_id && data?.task_id && data?.payload?.obligations?.length ? data : null
}

function ImportPanel({onBegin, onStart, onFinish}: {
 onBegin: (input: Input | RiaTask) => void
 onStart: (id: string) => void
 onFinish: () => void
}) {
 const schemas = useData<{schema: object; ria_schemas: Record<string, object>}>('/inputs')
 const validator = useMemo(() => schemas.data
  ? formats(new Ajv({strict: false, allErrors: true})).compile(schemas.data.schema)
  : null, [schemas.data])
 const riaValidators = useMemo(() => schemas.data
  ? Object.fromEntries(Object.entries(schemas.data.ria_schemas).map(([version, definition]) => [
    version, formats(new Ajv({strict: false, allErrors: true})).compile(definition),
   ]))
  : null, [schemas.data])
 const lock = useRef(false)
 const [busy, setBusy] = useState(false)
 const [drag, setDrag] = useState(false)
 const [error, setError] = useState('')

 async function submit(files: FileList | null) {
  if (!files?.length || lock.current || !validator) return
  lock.current = true
  setBusy(true)
  setError('')
  try {
   if (files.length !== 1) throw Error('Choose one JSON file at a time.')
   const file = files[0]
   if (file.size > 65536) throw Error('Maximum file size is 64 KiB.')
   const task = parseTask(await file.text())
   const ria = Boolean(task && 'job_id' in task)
   const version = task && 'schema_version' in task ? task.schema_version : undefined
   if (ria && !riaValidators?.[String(version)]) {
    throw Error('Unsupported RIA schema version: ' + String(version))
   }
   const selected = ria ? riaValidators?.[String(version)] : validator
   if (!task || !selected?.(task)) {
    throw Error('RIA input could not be validated. ' +
     (selected?.errors?.[0]?.message || 'Check the task and obligation fields.'))
   }
   onBegin(task)
   const response = await api.post<{task_id: string}>('/tasks', task)
   onStart(response.data.task_id)
  } catch (failure) {
   const detail = axios.isAxiosError(failure) ? failure.response?.data?.detail : undefined
   setError(typeof detail === 'string' ? detail
    : failure instanceof Error ? failure.message : 'Unable to read this file.')
  } finally {
   lock.current = false
   setBusy(false)
   onFinish()
  }
 }

 return <div className="mapping-import-body">
  <p>Import a regulatory JSON file through the signed local Orchestrator path.</p>
  <label className={'mapping-drop ' + (drag ? 'dragging' : '')}
   onDragOver={event => {event.preventDefault(); setDrag(true)}}
   onDragLeave={() => setDrag(false)}
   onDrop={event => {event.preventDefault(); setDrag(false); void submit(event.dataTransfer.files)}}>
   <UploadCloud size={32}/>
   <strong>{busy ? 'Submitting and processing obligations' : 'Drop RIA JSON here or choose a file'}</strong>
   <small>One JSON file · up to 64 KiB</small>
   <input aria-label="RIA JSON file" type="file" accept=".json,application/json"
    disabled={busy || !validator}
    onChange={event => {void submit(event.currentTarget.files); event.currentTarget.value = ''}}/>
  </label>
  {schemas.isError && <p role="alert">The input schema is unavailable.</p>}
  {error && <p role="alert" className="error">{error}</p>}
 </div>
}

function Workflow({id, row}: {id: string; row?: Row}) {
 const detail = useData<AssessmentRecord>('/tasks/' + encodeURIComponent(id), 3000)
 const trace = useData<Progress>('/progress/' + encodeURIComponent(id), 1000)
 if (!detail.data) return <State error={detail.isError}/>
 return <MappingAssessment id={id} record={detail.data} progress={trace.data} row={row}/>
}

export default function Mapping() {
 const mode = useData<Summary>('/overview')
 const [page, setPage] = useState(1)
 const [params, setParams] = useSearchParams()
 const [preview, setPreview] = useState<RiaTask | Input | null>(null)
 const [submitting, setSubmitting] = useState(false)
 const [startedAt, setStartedAt] = useState(0)
 const inbox = useData<Page>('/tasks?inbox=true&page=' + page, 3000)
 const cache = useQueryClient()
 const items = inbox.data?.items || []
 const selected = params.get('task') || (submitting
  ? items.find(item => item.received_at && Date.parse(item.received_at) >= startedAt - 2000)?.task_id
  : items[0]?.task_id) || ''
 const selectedRow = items.find(item => item.task_id === selected)
 const isRia = preview && 'job_id' in preview
 return <div className="mapping-workspace">
  <Head title="Compliance Mapping" description="Follow regulatory obligations from intake through assessment and owner review."/>
  {mode.data?.developer && <details className="card assessment-accordion mapping-import" key={selected ? 'selected' : 'empty'} open={!selected}>
   <summary><UploadCloud size={18}/>Import local JSON</summary><ImportPanel
   onBegin={task => {setPreview(task); setStartedAt(Date.now()); setSubmitting(true); setParams({}); setPage(1)}}
   onStart={id => {setParams({task: id}); setPage(1)}}
   onFinish={() => {setSubmitting(false); void cache.invalidateQueries()}}/></details>}
  {submitting && preview && <section className="card pad mapping-identity" role="status">
   <small>Local demo · Processing</small>
   <h2>{isRia ? preview.document.regulator : preview.payload.regulator}</h2>
   <p>Schema {isRia ? preview.schema_version : '1.0'} · {isRia ? preview.obligations.length : preview.payload.obligations.length} obligations</p>
   <p>Waiting for the signed Orchestrator submission to finish. The backend runs each stage.</p>
  </section>}
  {!selected && inbox.isError && <State error/>}
  {!selected && inbox.isLoading && <State/>}
  {!selected && !submitting && !inbox.isLoading && !inbox.isError && <section className="card pad mapping-empty">
   <h2>No active mapping execution</h2>
   <p>Upload a RIA JSON file to begin a local demonstration.</p>
  </section>}
  {selected && <section className="card pad mapping-picker"><label className="field">Mapping execution
   <select value={selected} onChange={event => setParams({task: event.target.value})}>
    {selected && !items.some(item => item.task_id === selected) && <option value={selected}>Current assessment</option>}
    {items.map(item => <option key={item.task_id} value={item.task_id}>
     {item.regulator || item.source || 'Mapping'} · {item.obligation_count || 0} obligations · {item.status} · {date(item.received_at)}
    </option>)}
   </select></label>
   {inbox.data && inbox.data.total > 10 && <div className="pager">
    <button disabled={page === 1} onClick={() => {setPage(page - 1); setParams({})}}>Previous</button>
    Page {page}
    <button disabled={page * 10 >= inbox.data.total} onClick={() => {setPage(page + 1); setParams({})}}>Next</button>
   </div>}
  </section>}
  {selected && <Workflow key={selected} id={selected} row={selectedRow}/>}
 </div>
}
