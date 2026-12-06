import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const task = process.argv[2]
if (!task) throw new Error('Pass a completed task ID')
const origin = 'http://127.0.0.1:5173'
const browser = await chromium.launch({headless:true,
  executablePath:process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'})
try {
  const context=await browser.newContext({acceptDownloads:true,
    permissions:['clipboard-read','clipboard-write']})
  const page = await context.newPage()
  const errors=[]
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(origin + '/mapping?task=' + encodeURIComponent(task))
  await page.getByText('31 / 31 obligations processed').waitFor({timeout:30000})
  const first=page.locator('.mapping-obligation').first()
  await first.locator('summary').first().click()
  assert.match(await first.innerText(), /Local demonstration; RIA verification not asserted/)
  assert.match(await page.locator('body').innerText(), /Compared/)
  const downloadPromise=page.waitForEvent('download')
  await page.getByRole('button',{name:/Download/}).click()
  const download=await downloadPromise
  assert.ok(download.suggestedFilename().endsWith('.json'))
  const expected=(await (await page.request.get(origin+'/api/console/tasks/'+task)).json()).result
  assert.deepEqual(JSON.parse(readFileSync(await download.path(),'utf8')),expected)
  await page.getByRole('button',{name:/Copy JSON/}).click()
  assert.deepEqual(JSON.parse(await page.evaluate(()=>navigator.clipboard.readText())),expected)
  assert.deepEqual(errors,[])
  console.log(JSON.stringify({task_id:task,report_visible:true,local_demo_label:true,
    download:download.suggestedFilename(),copy_matches:true,page_errors:errors.length}))
} finally {
  await browser.close()
}
