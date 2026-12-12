// Presentation only: acceptance, lineage, limits and decisions remain server-owned.
export const statusLabels = {
  GATE_REQUIRED: 'Strategy Required', ENGINEERING: 'Engineering', TESTING: 'Testing',
  BACKTESTING: 'Backtesting', REPAIRING: 'Repairing Draft', AWAITING_HUMAN_REVIEW: 'Awaiting Review',
  HUMAN_APPROVED_DRAFT: 'Draft Approved', REVIEW_REQUIRED: 'Review Required',
  STOPPED: 'Stopped — No Change Required', TECHNICAL_FAILURE: 'Technical Failure', READY: 'Ready to Engineer',
}
export const strategies = {REFINE_EXISTING: 'Refine Existing Rule', STOP: 'Stop — No Change Required',
  GAP_ONLY: 'Fill Gap Only', COMPLETE_RULE: 'Generate Complete Rule'}
export const assessments = {COVERED: 'Covered', PARTIAL: 'Partially Covered', NEW: 'New Rule Required'}
export const progressStages = [
  ['context', 'Preparing context'], ['retrieval', 'Retrieving bank knowledge'],
  ['tests', 'Generating independent tests'], ['draft', 'Engineering draft'],
  ['validation', 'Validating PRISM rule'], ['execution', 'Running tests'],
  ['backtest', 'Historical backtesting'], ['repair', 'Repairing draft'], ['review', 'Awaiting human review'],
]
const eventStages = {OBLIGATION_STARTED:'context', CONTEXT_RETRIEVED:'retrieval', FEASIBILITY_ASSESSED:'tests',
  TEST_CASES_GENERATED:'tests', RULE_DRAFTED:'draft', RULE_REVISED:'draft', RULE_VALIDATED:'validation',
  TEST_STARTED:'execution', TEST_COMPLETED:'execution', COVERAGE_EVALUATED:'execution', RULE_TESTED:'execution',
  BACKTEST_STARTED:'backtest', BACKTEST_COMPLETED:'backtest', RULE_REPAIR_STARTED:'repair', AWAITING_HUMAN_REVIEW:'review'}
export function parseDetail(detail) {
  try { const value = typeof detail === 'string' ? JSON.parse(detail) : detail
    return value && typeof value === 'object' && !Array.isArray(value) ? value : {}
  } catch { return {} }
}
export function obligationEvents(events, id, after = 0) {
  return events.filter(e => e.agent === 'REA' && Number(e.id) > after && String(parseDetail(e.detail).obligation_id) === String(id))
}
export function stageFor(event) { return eventStages[event?.stage] }
export function statusFor(event) {
  if (statusLabels[event?.stage]) return event.stage
  if (event?.stage === 'OBLIGATION_STOPPED') return 'STOPPED'
  const stage = stageFor(event)
  return stage === 'backtest' ? 'BACKTESTING' : stage === 'execution' ? 'TESTING'
    : stage === 'repair' ? 'REPAIRING' : stage ? 'ENGINEERING' : null
}
export function parseCases(suite) {
  try {const value = typeof suite === 'string' ? JSON.parse(suite) : suite
    return Array.isArray(value?.cases) ? value.cases : []
  } catch {return []}
}
export const percent = value => typeof value === 'number' && Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : 'Not reported'
export function sourceLabel(source) {
  return source?.type === 'synthetic_demo' ? 'Synthetic / Demo Historical Data'
    : source?.type === 'real_historical' ? 'Historical Data'
    : 'Source type not specified'
}
export function historicalStatuses(report) {
  return {execution: report?.execution_status || 'Not reported (legacy)',
    quality: report?.quality_status || 'Not evaluated (legacy)',
    reason: report?.quality_reason || report?.reason || 'Legacy acceptance is not evidence of rule accuracy.'}
}
export function workflowStatus(events) {
  const event = events.filter(e => e.agent === 'REA' && (statusFor(e) || e.stage === 'failed')).at(-1)
  const status = statusFor(event)
  return event?.stage === 'failed' || status === 'TECHNICAL_FAILURE' ? 'Failed'
    : ['AWAITING_HUMAN_REVIEW','REVIEW_REQUIRED','GATE_REQUIRED'].includes(status) ? 'Awaiting review'
    : status === 'HUMAN_APPROVED_DRAFT' || status === 'STOPPED' ? 'Completed'
    : status ? 'Processing' : 'Pending'
}
