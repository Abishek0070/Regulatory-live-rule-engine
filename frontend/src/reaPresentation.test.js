import test from 'node:test'
import assert from 'node:assert/strict'
import {obligationEvents, parseDetail, parseCases, stageFor, statusFor, sourceLabel, percent, workflowStatus, historicalStatuses} from './reaPresentation.js'

test('progress excludes other obligations, agents and previous attempts', () => {
  const events = [
    {id:1,agent:'REA',stage:'RULE_DRAFTED',detail:'{"obligation_id":"a"}'},
    {id:2,agent:'REA',stage:'RULE_REPAIR_STARTED',detail:'{"obligation_id":"a","attempt":2}'},
    {id:3,agent:'REA',stage:'TEST_STARTED',detail:'{"obligation_id":"b"}'},
    {id:4,agent:'CMA',detail:'{"obligation_id":"a"}'},
  ]
  const scoped = obligationEvents(events,'a',1)
  assert.equal(scoped.length,1)
  assert.equal(stageFor(scoped[0]),'repair')
  assert.equal(statusFor(scoped[0]),'REPAIRING')
  assert.equal(parseDetail(scoped[0].detail).attempt,2)
})
test('review and approval are distinct; completion alone is not approval', () => {
  assert.equal(workflowStatus([{agent:'REA',stage:'AWAITING_HUMAN_REVIEW'}]),'Awaiting review')
  assert.equal(workflowStatus([{agent:'REA',stage:'HUMAN_APPROVED_DRAFT'}]),'Completed')
  assert.equal(workflowStatus([{agent:'REA',stage:'REA_COMPLETED'}]),'Pending')
  assert.equal(statusFor({stage:'OBLIGATION_STOPPED'}),'STOPPED')
  assert.equal(workflowStatus([{agent:'REA',stage:'TECHNICAL_FAILURE'}]),'Failed')
})
test('malformed optional data fails safely and metrics are not fabricated', () => {
  assert.deepEqual(parseDetail('invalid'),{})
  assert.deepEqual(parseCases('invalid'),[])
  assert.deepEqual(parseCases('{"cases":[{"id":"a"}]}'),[{id:'a'}])
  assert.equal(percent(undefined),'Not reported')
  assert.equal(percent(.75),'75.0%')
})
test('synthetic data is explicitly labelled without inferring historical origin', () => {
  assert.equal(sourceLabel({type:'synthetic_demo'}),'Synthetic / Demo Historical Data')
  assert.equal(sourceLabel({type:'real_historical'}),'Historical Data')
  assert.equal(sourceLabel({type:'bank_history'}),'Source type not specified')
})
test('execution and quality are distinct even when legacy acceptance is true', () => {
  const current = historicalStatuses({execution_status:'PASS',quality_status:'INSUFFICIENT_EVIDENCE',quality_reason:'Labels missing'})
  assert.equal(current.execution,'PASS')
  assert.equal(current.quality,'INSUFFICIENT_EVIDENCE')
  assert.equal(current.reason,'Labels missing')
  const legacy = historicalStatuses({accepted:true})
  assert.equal(legacy.execution,'Not reported (legacy)')
  assert.equal(legacy.quality,'Not evaluated (legacy)')
  assert.match(legacy.reason,/not evidence/)
  assert.equal(historicalStatuses({execution_status:'PASS',quality_status:'NOT_EVALUATED'}).quality,'NOT_EVALUATED')
  assert.equal(percent(null),'Not reported')
})
