import {describe,it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {MemoryRouter} from 'react-router-dom'
import {TaskTable} from '../src/pages/Records'
import {parseTask} from '../src/pages/Mapping'
import {classificationCounts, type MappingOutcome} from '../src/pages/MappingAssessment'
import {Badge,State} from '../src/components/ui'
import {api} from '../src/services/api'
import sample from '../../data/sample_inputs/verify_full.json'
import oldRia from '../../data/ria_inputs/c1.json'
import v3Ria from '../../data/ria_inputs/ria_v3.json'
import oldSchema from '../../app/schemas/ria_input_v1_0.json'
import v3Schema from '../../app/schemas/ria_input_v3_0.json'
import Ajv from 'ajv/dist/2020'
import formats from 'ajv-formats'
import persistedAssessment from '../../docs/verification/multidomain_synthetic_v3_cma_result.json'
describe('console',()=>{
 it('requires contract-shaped manual form input',()=>{expect(parseTask('{"payload":{}}')).toBeNull();expect(()=>parseTask('{')).toThrow();const parsed=parseTask(JSON.stringify(sample));expect(parsed&&'payload' in parsed?parsed.payload.obligations[0].conditions[2].value:null).toBe(false)})
 it('renders tenant history empty state',()=>expect(renderToStaticMarkup(<MemoryRouter><TaskTable rows={[]}/></MemoryRouter>)).toContain('No mapping executions yet'))
 it('renders review and loading states',()=>{expect(renderToStaticMarkup(<Badge value="REVIEW"/>)).toContain('REVIEW');expect(renderToStaticMarkup(<State/>)).toContain('Loading workspace');expect(renderToStaticMarkup(<State error/>)).toContain('Unable to reach')})
 it('uses the scoped same-origin operator API with session cookies',()=>{expect(api.defaults.baseURL).toBe('/api/console');expect(api.defaults.withCredentials).toBe(true)})
 it('accepts the distinct RIA versions without cross-version fields',()=>{
  const old=formats(new Ajv({strict:false})).compile(oldSchema)
  const v3=formats(new Ajv({strict:false})).compile(v3Schema)
  expect(old(oldRia)).toBe(true)
  expect(v3(v3Ria)).toBe(true)
  expect(old(v3Ria)).toBe(false)
  expect(v3(oldRia)).toBe(false)
  const parsed=parseTask(JSON.stringify(v3Ria))
  expect(parsed&&'payload' in parsed).toBe(false)
 })
 it('derives the five summary values from a persisted CMA_RESULT',()=>{
  const obligations=persistedAssessment.obligations.map(item=>({
   obligation_id:item.obligation_id,obligation_description:item.obligation_description,
   classification:item.classification,
  })) as MappingOutcome[]
  expect(classificationCounts(obligations)).toEqual({TOTAL:4,FULL:1,PARTIAL:1,NEW:1,HUMAN_REVIEW:1})
 })
})
