import React,{useState} from 'react'
import {motion,useReducedMotion} from 'motion/react'
import {ArrowLeft,ArrowRight,Play,Plus} from 'lucide-react'
import {Button} from './button'

export default function ReaWorkspace({mappings,generate,runCase}) {
  const [selected,select]=useState(null)
  const [draft,setDraft]=useState(null)
  const [loading,setLoading]=useState(false)
  const [page,setPage]=useState('draft')
  const [cases,setCases]=useState([])
  const [results,setResults]=useState({})
  const [running,setRunning]=useState(false)
  const [active,setActive]=useState(-1)
  const [error,setError]=useState('')
  const reduce=useReducedMotion()

  async function choose(item) {
    select(item);setDraft(null);setError('');setLoading(true)
    try {setDraft(await generate(item.obligation_id))}
    catch (err) {setError(err.message)}
    finally {setLoading(false)}
  }
  const original=draft?.suite ? JSON.parse(draft.suite).cases : []
  const canRun=draft?.status==='PROPOSED_DRAFT'
  function proceed() {
    setCases(original.map(test=>({...test,fixture:JSON.stringify(test.fixture,null,2),expected:JSON.stringify(test.expected,null,2)})))
    setResults({});setError('');setPage('tests')
  }
  function change(index,key,value) {
    setCases(previous=>previous.map((test,i)=>i===index?{...test,[key]:value}:test))
    setResults({})
    setError('')
  }
  async function execute() {
    let parsed
    try {parsed=cases.map(test=>({...test,fixture:JSON.parse(test.fixture),expected:JSON.parse(test.expected)}))}
    catch {setError('Enter valid JSON for each input and expected result.');return}
    setResults({});setError('');setRunning(true)
    try {
      for (const [index,caseData] of parsed.entries()) {
        setActive(index)
        try {
          const result=await runCase({rule:draft.rule,original_cases:original,case:caseData})
          setResults(previous=>({...previous,[index]:result}))
        } catch(err) {
          setResults(previous=>({...previous,[index]:{error:err.message}}))
        }
      }
    } finally {setActive(-1);setRunning(false)}
  }
  return <motion.div key={page} initial={reduce?false:{opacity:0,y:5}} animate={{opacity:1,y:0}} transition={{duration:.18}}>
    {page==='draft'?<>
      <section className="panel"><h2>Choose an obligation</h2>
        {mappings.filter(r=>r.tag!=='COVERED').map(r=><button key={r.obligation_id} className="rea-choice" disabled={loading} aria-pressed={selected?.obligation_id===r.obligation_id} onClick={()=>choose(r)}><span className="rea-tag">{r.tag}</span><span>{r.statement}</span><ArrowRight size={16}/></button>)}
      </section>
      {selected && <section className="panel rea-draft"><h2>Draft rule</h2>
        {loading && <p role="status">Drafting rule…</p>}
        {draft?.report?.dsl && <pre>{draft.report.dsl}</pre>}
        {draft?.report?.reason && <p>{draft.report.reason}</p>}
        {(error || draft?.report?.error) && <p role="alert">{error || draft.report.error}</p>}
        {original.length>0 && <Button onClick={proceed}>Proceed to test cases <ArrowRight size={16}/></Button>}
      </section>}
    </>:<section className="panel rea-draft">
      <div className="section-heading"><h2>Test cases</h2><Button variant="outline" disabled={running} onClick={()=>setPage('draft')}><ArrowLeft size={16}/> Back to rule</Button></div>
      <p>{selected.statement}</p>
      {!canRun && <p>{draft.report?.tests?.length ? 'Results from rule validation' : 'This draft has no supported executable rule.'}</p>}
      {error && <p role="alert">{error}</p>}
      {cases.map((test,index)=>{
        const result=canRun?results[index]:draft.report?.tests?.find(r=>r.id===test.id)
        const status=active===index?'Running':result?.error?'Error':result?result.passed?'Passed':'Failed':'Ready'
        return <motion.article layout={reduce?false:'position'} className="rea-case" key={index} data-status={status}>
          <div className="section-heading"><h3>Case {index+1}</h3><span role="status">{status}</span></div>
          <label>Scenario<input value={test.scenario} disabled={!canRun||running} onChange={e=>change(index,'scenario',e.target.value)}/></label>
          <div className="rea-case-inputs">
            <label>Input JSON<textarea value={test.fixture} disabled={!canRun||running} onChange={e=>change(index,'fixture',e.target.value)}/></label>
            <label>Expected JSON<textarea value={test.expected} disabled={!canRun||running} onChange={e=>change(index,'expected',e.target.value)}/></label>
          </div>
          {result && <motion.div initial={reduce?false:{opacity:0}} animate={{opacity:1}}><strong>Actual</strong><pre>{result.error || JSON.stringify(result.actual,null,2)}</pre></motion.div>}
        </motion.article>
      })}
      {canRun && <div className="actions">
        <Button variant="outline" disabled={running} onClick={()=>setCases(previous=>[...previous,{id:crypto.randomUUID(),scenario:'',justification:'User-defined test',fixture:'{}',expected:'{\n  "decision": "APPLICABLE",\n  "outputs": {}\n}'}])}><Plus size={16}/> Add test case</Button>
        <Button disabled={running||cases.some(test=>!test.scenario.trim())} onClick={execute}><Play size={16}/> {running?'Running tests…':'Run tests'}</Button>
      </div>}
    </section>}
  </motion.div>
}
