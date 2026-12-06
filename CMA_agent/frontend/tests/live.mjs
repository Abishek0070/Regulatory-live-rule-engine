import {chromium} from 'playwright'
import {readFileSync,mkdirSync} from 'node:fs'
import {randomUUID} from 'node:crypto'
import assert from 'node:assert/strict'

const url='http://127.0.0.1:5173'
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe'})
const folder='../docs/screenshots/autonomous'
mkdirSync(folder,{recursive:true})
try{
 const page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'})
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 const shot=async name=>{await page.mouse.move(1,1);await page.screenshot({path:folder+'/'+name+'.png'})}
 await page.goto(url)
 await page.getByRole('heading',{name:'Operations overview'}).waitFor()
 assert.equal(await page.getByText('New mapping',{exact:true}).count(),0)
 for(const scenario of (process.env.CMA_VISUAL_ONLY?['insufficient','unsupported']:['full','partial','new','insufficient','unsupported','batch'])){
  const kind=['full','partial','new'].includes(scenario)?scenario:'full'
  const task=JSON.parse(readFileSync('../data/sample_inputs/verify_'+kind+'.json','utf8'))
  task.task_id='INTAKE-'+randomUUID();task.workflow_id='WF-'+randomUUID()
  const ob=task.payload.obligations[0]
  if(scenario==='insufficient') ob.source_evidence.quote+=' Missing clause.'
  if(scenario==='unsupported') ob.required_action='FLAG'
  if(scenario==='batch') task.payload.obligations.push({...structuredClone(ob),obligation_id:ob.obligation_id+'-B'})
  await page.goto(url+'/mapping')
  await page.locator('input[type=file]:enabled').waitFor()
  const submitted=page.waitForResponse(r=>r.url().endsWith('/api/console/tasks')&&r.request().method()==='POST',{timeout:180000})
  if(scenario==='partial'){
    const transfer=await page.evaluateHandle(raw=>{const d=new DataTransfer();d.items.add(new File([raw],'obligations.json',{type:'application/json'}));return d},JSON.stringify(task))
    await page.locator('.mapping-drop').dispatchEvent('drop',{dataTransfer:transfer})
  }else await page.getByLabel('RIA JSON file').setInputFiles({name:'obligations.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(task))})
  assert.ok((await submitted).ok(),'Orchestrator submission failed')
  await page.getByRole('heading',{name:/Mapping outcome/}).waitFor()
  assert.equal(new URL(page.url()).searchParams.get('task'),task.task_id)
  await page.locator('.demolabel',{hasText:'Local demonstration input'}).waitFor()
  const record=await (await page.request.get(url+'/api/console/tasks/'+task.task_id)).json()
  if(['unsupported','insufficient'].includes(scenario)){assert.equal(record.status,'REVIEW')}
  else{
   assert.equal(record.status,'COMPLETED',record.review_reason);assert.equal(record.result.obligations[0].classification,scenario==='batch'?'FULL':scenario.toUpperCase())
   assert.equal(record.result.approval.status,'PENDING')
   assert.equal(record.result.obligations.length,task.payload.obligations.length)
   if(scenario==='partial'){
     await page.getByText('Evidence and policy references',{exact:true}).click()
     await shot('report')
     await page.context().grantPermissions(['clipboard-read','clipboard-write'])
     await page.getByRole('button',{name:'Copy JSON'}).click()
     assert.deepEqual(JSON.parse(await page.evaluate(()=>navigator.clipboard.readText())),record.result)
     const download=page.waitForEvent('download')
     await page.getByRole('button',{name:'Download',exact:true}).click()
     assert.deepEqual(JSON.parse(readFileSync(await (await download).path(),'utf8')),record.result)
     assert.equal(new URL(page.url()).pathname,'/mapping')
     await page.getByText('Gemini policy analysis',{exact:true}).waitFor()
     await shot('execution')
   }
  }
  console.log('Verified',scenario,record.status)
 }
 for(const [path,name] of [['/mapping','inbox'],['/history','results'],['/review','review'],['/audit','audit'],['/status','status']]){
  await page.goto(url+path)
  await page.locator('main .card').first().waitFor()
  if(path==='/mapping'){await page.locator('.obligations article').first().waitFor()}
  if(path==='/audit'){await page.getByRole('button',{name:'Verify chain'}).click();await page.getByText(/^Verified/).waitFor()}
  if(path==='/history') await page.locator('tbody tr').first().waitFor()
  if(path==='/review') await page.locator('.reviewrow').first().waitFor()
  await shot(name)
 }
 await page.goto(url)
 await page.locator('tbody tr').first().waitFor()
 for(const [width,height] of [[1920,1080],[1440,900],[1366,768],[1024,768],[768,1024],[390,844]]){
  await page.setViewportSize({width,height})
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Overflow at '+width)
  await shot('overview-'+width)
 }
 await page.setViewportSize({width:1440,height:900})
 await page.getByLabel('Toggle theme').click()
 await shot('dark')
 assert.deepEqual(errors,[])
}finally{await browser.close()}
