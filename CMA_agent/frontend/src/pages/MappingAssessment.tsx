import {useState} from 'react'
import {Copy, Download, FileText, ShieldCheck} from 'lucide-react'
import {Badge, Button} from '../components/ui'
import {download, type Row} from '../services/api'

type SourceRef = {source_id?: string; source_version?: string | number; coverage_id?: string; policy_id?: string; version?: string | number; section?: string}
type Evidence = {source_type?: string; source_key?: Record<string, unknown>; excerpt?: string; verification_state?: string}
export type MappingOutcome = {
 obligation_id: string
 obligation_description: string
 classification: string
 human_review_reason?: string
 comparison_blockers?: string[]
 comparison_status?: string
 matched_policies?: SourceRef[]
 matched_controls?: SourceRef[]
 matched_rules?: SourceRef[]
 existing_rule?: {rule_id: string; version: number} | null
 rule_requirements?: {conditions?: {field: string; operator: string; value: unknown}[]; required_action?: string; effective_date?: string}
 identified_gaps?: {gap_type?: string; description?: string; concept?: string; field?: string; required?: unknown; existing?: unknown; required_value?: unknown; existing_value?: unknown}[]
 regulatory_source?: {regulator?: string; document_reference?: string; document_id?: string; clause_id?: string; claimed_sha256?: string | null}
 source_evidence?: {ref?: string; page?: number; quote?: string; start?: number; end?: number} | null
 evidence?: {regulatory_clause?: string; comparison_method?: string}
 retrieved_evidence?: Evidence[]
 comparison_evidence?: unknown[]
 normalized_requirement?: unknown
 retrieval_completeness?: {declared_scope?: string; completeness_status?: string; reason?: string}
 rea_compatibility?: {rule_needed?: string; dsl_status?: string; proposal_status?: string; reason?: string}
}
export type MappingResult = {
 schema_version?: string
 message_id?: string
 workflow_id?: string
 correlation_id?: string
 obligations?: MappingOutcome[]
 approval?: {status: string}
}
export type AssessmentRecord = {
 status: string
 local_import: boolean
 incoming?: {workflow_id?: string; payload: {regulator: string; obligations: unknown[]}; ria_input?: {
  schema_version?: string; job_id?: string; document?: {regulator?: string; source_url?: string}; obligations?: unknown[]
 }}
 result?: MappingResult
 review_reason?: string
}
export type Progress = {
 running: boolean; total: number; received: number; normalized: number; normalization_failed: number
 retrieved: number; compared: number; comparison_eligible: number; comparison_blocked: number
 comparison_inconclusive: number; comparison_blockers: Record<string, number>
 completed: number; review: number; failed: number; current_stage: string | null
 current_obligation: number | null; persisted_status: string; duration_ms: number | null
 events: {node: string; status: string; obligation_index?: number; ms?: number;
  normalized?: boolean; eligible?: boolean; attempted?: boolean; completed?: boolean;
  blockers?: string[]; retrieval_status?: string; classification?: string}[]
}

export const CLASSIFICATIONS = ['TOTAL', 'FULL', 'PARTIAL', 'NEW', 'HUMAN_REVIEW'] as const
export function classificationCounts(obligations: MappingOutcome[] | undefined) {
 const counts: Record<(typeof CLASSIFICATIONS)[number], number> =
  {TOTAL: obligations?.length ?? 0, FULL: 0, PARTIAL: 0, NEW: 0, HUMAN_REVIEW: 0}
 for (const item of obligations || []) {
  if (item.classification in counts && item.classification !== 'TOTAL') {
   counts[item.classification as keyof typeof counts] += 1
  }
 }
 return counts
}

const reasonLabels: Record<string, string> = {
 UNSUPPORTED_NORMALIZATION: 'The requirement needs a clearer structured interpretation.',
 UNSUPPORTED_REQUIREMENT_TYPE: 'This requirement is outside the proven comparison scope.',
 EXECUTABLE_PROOF_UNAVAILABLE: 'Executable rule coverage needs further verification.',
 RETRIEVAL_COMPLETENESS_UNPROVEN: 'The applicable bank inventory is not proven complete.',
 NORMALIZATION_GROUNDING_INVALID: 'The interpretation could not be grounded in the source.',
}
export function outcomeReason(item: MappingOutcome) {
 if (item.classification === 'FULL') return 'Applicable coverage is supported by matched evidence.'
 if (item.classification === 'PARTIAL') return 'Existing coverage has a specific gap.'
 if (item.classification === 'NEW') return 'No applicable coverage in the verified inventory.'
 const reason = item.human_review_reason
 if (reason && reason !== 'Comparison eligibility is being checked') return reason
 return item.comparison_blockers?.map(code => reasonLabels[code]).find(Boolean)
  || 'A reviewer must resolve the remaining evidence or applicability questions.'
}

function format(value: unknown) {
 if (value == null) return 'Unavailable'
 if (typeof value === 'object') return JSON.stringify(value, null, 2)
 return String(value)
}

function ReferenceList({title, items}: {title: string; items?: SourceRef[]}) {
 if (!items?.length) return null
 return <div className="assessment-reference"><h4>{title}</h4><ul>{items.map((ref, index) => <li key={ref.coverage_id || ref.source_id || index}>
  <strong>{ref.source_id || ref.policy_id || 'Source'}</strong>
  {ref.source_version || ref.version ? <span>Version {ref.source_version || ref.version}</span> : null}
  {ref.section ? <span>Section {ref.section}</span> : null}
  {ref.coverage_id ? <small>Coverage reference: {ref.coverage_id}</small> : null}
 </li>)}</ul></div>
}

function ObligationCard({item, index, approval}: {item: MappingOutcome; index: number; approval?: string}) {
 const refs = item.regulatory_source
 const citation = item.source_evidence
 const evidence = item.retrieved_evidence || []
 const gaps = item.identified_gaps || []
 return <details className={'assessment-obligation outcome-' + item.classification.toLowerCase()}>
  <summary><div className="assessment-obligation-intro"><span className="assessment-number">Obligation {index + 1}</span>
   <strong>{item.obligation_description}</strong><small>{outcomeReason(item)}</small></div><Badge value={item.classification}/></summary>
  <div className="assessment-obligation-body">
   <div className="assessment-section"><h4>Complete obligation</h4><p>{item.obligation_description}</p>
    <small>Obligation ID: {item.obligation_id}</small></div>
   <div className="assessment-section"><h4>Matched bank coverage</h4>
    <ReferenceList title="Policies" items={item.matched_policies}/>
    <ReferenceList title="Controls" items={item.matched_controls}/>
    <ReferenceList title="Rules" items={item.matched_rules}/>
    {!item.matched_policies?.length && !item.matched_controls?.length && !item.matched_rules?.length &&
     <p className="assessment-muted">No applicable policy, control or rule has been confirmed.</p>}
    {item.existing_rule && <p><strong>Existing rule:</strong> {item.existing_rule.rule_id}, version {item.existing_rule.version}</p>}
    {item.rule_requirements && <div><strong>Required rule conditions</strong><ul>{item.rule_requirements.conditions?.map((condition, n) =>
     <li key={n}>{condition.field} {condition.operator} {format(condition.value)}</li>)}</ul>
     {item.rule_requirements.required_action && <p>Required action: {item.rule_requirements.required_action}</p>}</div>}
    {item.rea_compatibility && <p><strong>Rule proposal:</strong> {item.rea_compatibility.proposal_status === 'NOT_GENERATED'
     ? 'No proposal generated; owner review is required.' : format(item.rea_compatibility.proposal_status)}</p>}
   </div>
   <div className="assessment-section"><h4>Evidence references</h4>
    {refs?.regulator && <p>{refs.regulator}{refs.document_reference ? <> · <a href={refs.document_reference} target="_blank" rel="noreferrer">Regulatory document</a></> : null}</p>}
    {refs?.document_id && <p>Document {refs.document_id}{refs.clause_id ? ` · Clause ${refs.clause_id}` : ''}</p>}
    {citation?.ref && <p>Source {citation.ref}{citation.page ? ` · Page ${citation.page}` : ''}</p>}
    {citation?.start != null && citation?.end != null && <p>Source offsets: {citation.start}–{citation.end}</p>}
    {citation?.quote && <blockquote>{citation.quote}</blockquote>}
    {item.evidence?.regulatory_clause && <p>Regulatory clause: {item.evidence.regulatory_clause}</p>}
    {evidence.length ? <div className="assessment-evidence-list">{evidence.map((source, n) => <div key={n}>
     <strong>{source.source_type || 'Bank source'} · {format(source.source_key)}</strong>
     <p>{source.excerpt}</p><small>{source.verification_state || 'Candidate evidence'}</small>
    </div>)}</div> : <p className="assessment-muted">No retrieved evidence references were returned.</p>}
    {Boolean(item.comparison_evidence?.length) && <details className="assessment-inline-details">
     <summary>Structured comparison evidence · {item.comparison_evidence?.length}</summary>
     <pre>{JSON.stringify(item.comparison_evidence, null, 2)}</pre>
    </details>}
   </div>
   <div className="assessment-section"><h4>Coverage gaps</h4>
    {gaps.length ? <ul className="assessment-gaps">{gaps.map((gap, n) => <li key={n}>
     <strong>{(gap.gap_type || gap.field || 'Gap').replaceAll('_', ' ')}</strong>
     {gap.description && <p>{gap.description}</p>}
     {(gap.required !== undefined || gap.required_value !== undefined) && <p>Required: {format(gap.required ?? gap.required_value)}</p>}
     {(gap.existing !== undefined || gap.existing_value !== undefined) && <p>Existing: {format(gap.existing ?? gap.existing_value)}</p>}
    </li>)}</ul> : <p className="assessment-muted">No specific coverage gap recorded.</p>}
    {item.classification === 'HUMAN_REVIEW' && <p><strong>Review reason:</strong> {outcomeReason(item)}</p>}
    {item.comparison_blockers?.length ? <p><strong>Comparison blockers:</strong> {item.comparison_blockers.join(', ').replaceAll('_', ' ')}</p> : null}
   </div>
   <div className="assessment-section assessment-approval"><ShieldCheck size={18}/><span>Owner approval: <strong>{approval || 'Unavailable'}</strong></span><span>REA handoff: Unconfirmed</span></div>
  </div>
 </details>
}

const stageLabels: Record<string, string> = {
 normalize_stage: 'Normalize obligation', validate_provenance: 'Check source provenance',
 retrieve: 'Retrieve bank evidence', inspect_registry: 'Inspect rule registry',
 assess: 'Assess evidence', comparison_eligibility: 'Check comparison eligibility',
 compare_stage: 'Compare applicable coverage', classify: 'Classify obligation',
 obligation_result: 'Persist obligation result',
}

export default function MappingAssessment({id, record, progress, row}: {id: string; record: AssessmentRecord; progress?: Progress; row?: Row}) {
 const [copied, setCopied] = useState(false)
 const result = record.result
 const obligations = result?.obligations
 const counts = classificationCounts(obligations)
 const source = record.incoming?.ria_input
 const total = progress?.total || obligations?.length || source?.obligations?.length || record.incoming?.payload.obligations.length || row?.obligation_count || 0
 const completed = obligations?.length ?? progress?.completed ?? 0
 const percentage = total ? Math.min(100, Math.round(completed / total * 100)) : 0
 const running = Boolean(progress?.running || record.status === 'RECEIVED' || record.status === 'PROCESSING')
 const failed = record.status === 'FAILED'
 const review = record.status === 'REVIEW'
 const name = source?.document?.regulator || record.incoming?.payload.regulator || row?.regulator || 'Compliance assessment'
 const synthetic = obligations?.some(item => item.retrieval_completeness?.declared_scope?.startsWith('SYNTHETIC_DEVELOPMENT_ONLY:'))
 return <div className="assessment-layout">
  <section className={'card assessment-header ' + (failed ? 'assessment-failed' : review ? 'assessment-review' : '')} aria-live="polite">
   <div className="assessment-header-top"><div><small>{record.local_import ? 'Local demonstration' : 'Orchestrator assessment'}</small>
    <h2>{name}</h2></div><Badge value={record.status}/></div>
   <div className="assessment-progress-copy"><strong>{completed} of {total} obligations processed</strong><span>{percentage}% complete</span></div>
   <progress value={completed} max={total || 1} aria-label="Obligation processing progress"/>
   <p className="assessment-subtle">{failed ? 'Processing failed. Review the technical details below.' :
    running ? 'Assessment in progress. Results appear as they are saved.' : review ?
    'Assessment complete. Some obligations need human review.' : 'Assessment complete.'}
    {progress?.duration_ms != null ? ` · ${(progress.duration_ms / 1000).toFixed(1)} seconds` : ''}</p>
   {synthetic && <p className="assessment-synthetic">Synthetic Development Knowledge Base · Fictional bank evidence for local evaluation only.</p>}
  </section>

  <section className="assessment-summary" aria-label="Classification summary">
   {CLASSIFICATIONS.map(label => <div className={'assessment-stat stat-' + label.toLowerCase()} key={label}>
    <small>{label.replace('_', ' ')}</small><strong>{label === 'TOTAL' ? total : obligations ? counts[label] : '—'}</strong>
   </div>)}
  </section>

  <section className="assessment-results"><div className="assessment-section-head"><h2>Obligation results</h2>
   <p>{obligations ? `${obligations.length} assessed` : 'Awaiting assessment results'}</p></div>
   {obligations?.length ? obligations.map((item, index) => <ObligationCard key={item.obligation_id} item={item}
    index={index} approval={result?.approval?.status}/>) : <div className="card assessment-placeholder">
    {failed ? record.review_reason || 'The assessment could not be completed.' : 'Results will appear when processing finishes.'}</div>}
  </section>

  <details className="card assessment-accordion"><summary><FileText size={18}/>Technical Processing Details</summary>
   <div className="assessment-accordion-body">
    <p>Actual LangGraph events and timing for this assessment.</p>
    {progress ? <><div className="assessment-diagnostics">
     {[['Received', progress.received], ['Normalized', progress.normalized], ['Normalization review', progress.normalization_failed],
       ['Retrieved', progress.retrieved], ['Eligible', progress.comparison_eligible], ['Compared', progress.compared],
       ['Inconclusive', progress.comparison_inconclusive], ['Failed', progress.failed]].map(([label, value]) =>
       <span key={label}>{label}: <strong>{value}</strong></span>)}
    </div>
    {Object.entries(progress.comparison_blockers || {}).map(([reason, count]) => <p key={reason}>{reason.replaceAll('_', ' ')}: {count}</p>)}
    <ol className="assessment-event-list">{progress.events.map((event, index) => <li key={index}>
     <span>{event.obligation_index ? `Obligation ${event.obligation_index} · ` : ''}{stageLabels[event.node] || event.node}</span>
     <small>{event.status}{event.ms != null ? ` · ${event.ms} ms` : ''}
      {event.blockers?.length ? ` · ${event.blockers.join(', ')}` : ''}</small>
    </li>)}</ol></> : <p>Processing details are loading.</p>}
   </div>
  </details>

  <details className="card assessment-accordion"><summary><FileText size={18}/>Technical Metadata</summary>
   <div className="assessment-accordion-body assessment-metadata">
    <dl><dt>Task ID</dt><dd>{id}</dd><dt>Workflow ID</dt><dd>{record.incoming?.workflow_id || result?.workflow_id || 'Unavailable'}</dd>
     <dt>Message ID</dt><dd>{result?.message_id || 'Unavailable'}</dd><dt>Schema version</dt><dd>{result?.schema_version || source?.schema_version || 'Unavailable'}</dd>
     <dt>Source job ID</dt><dd>{source?.job_id || 'Unavailable'}</dd><dt>Source URL</dt><dd>{source?.document?.source_url || 'Unavailable'}</dd></dl>
    {result && <><div className="assessment-export"><h3>CMA_RESULT JSON</h3><div className="actions">
     <Button onClick={() => navigator.clipboard.writeText(JSON.stringify(result, null, 2)).then(() => setCopied(true), () => setCopied(false))}>
      <Copy size={15}/>{copied ? 'Copied' : 'Copy JSON'}</Button>
     <Button onClick={() => download(result, id)}><Download size={15}/>Download JSON</Button>
    </div></div><pre>{JSON.stringify(result, null, 2)}</pre></>}
    {record.incoming && <><h3 className="assessment-source-title">Original submitted input</h3>
     <pre>{JSON.stringify(record.incoming.ria_input || record.incoming.payload, null, 2)}</pre></>}
   </div>
  </details>
 </div>
}
