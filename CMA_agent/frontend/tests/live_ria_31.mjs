import {chromium} from 'playwright'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'

const origin = 'http://127.0.0.1:5173'
const source = JSON.parse(readFileSync('../data/ria_inputs/ria_v3.json', 'utf8'))
assert.equal(source.schema_version, '3.0')
assert.equal(source.obligations.length, 31)
const browser = await chromium.launch({headless:true,
  executablePath:process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'})
try {
  const page = await browser.newPage({viewport:{width:1440,height:900}})
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(origin + '/mapping')
  await page.getByText('No active mapping execution').waitFor({timeout:30000})
  await page.locator('input[aria-label="RIA JSON file"]').setInputFiles('../data/ria_inputs/ria_v3.json')
  let receipt
  for (let attempt = 0; attempt < 600; attempt++) {
    const inbox = await (await page.request.get(origin + '/api/console/tasks?inbox=true')).json()
    if (inbox.total === 1) {
      receipt = inbox.items[0]
      if (receipt.status !== 'RECEIVED' && receipt.status !== 'PROCESSING') break
    }
    await new Promise(resolve => setTimeout(resolve, 1000))
  }
  assert.ok(receipt?.task_id, 'No submitted task appeared in the tenant inbox')
  const detailResponse = await page.request.get(origin + '/api/console/tasks/' + receipt.task_id)
  assert.equal(detailResponse.status(), 200)
  const detail = await detailResponse.json()
  const progress = await (await page.request.get(origin + '/api/console/progress/' + receipt.task_id)).json()
  const history = await (await page.request.get(origin + '/api/console/tasks?inbox=true')).json()
  assert.equal(history.total, 1)
  assert.equal(detail.result.obligations.length, 31)
  assert.deepEqual(detail.result.obligations.map(item => item.obligation_id),
    source.obligations.map(item => item.obligation_id))
  assert.equal(detail.result.approval.status, 'PENDING')
  await page.reload()
  await page.getByText('31 / 31 obligations processed').waitFor({timeout:30000})
  assert.deepEqual(errors, [])
  const labels = Object.groupBy(detail.result.obligations, item => item.classification)
  const blockers = {}
  for (const item of detail.result.obligations) {
    for (const blocker of item.comparison_blockers || []) {
      blockers[blocker] = (blockers[blocker] || 0) + 1
    }
  }
  process.stdout.write(JSON.stringify({task_id:receipt.task_id,status:detail.status,
    received:progress.received,normalized:progress.normalized,
    normalization_review:progress.normalization_failed,retrieved:progress.retrieved,
    eligible:progress.comparison_eligible,compared:progress.compared,
    blocked:progress.comparison_blocked,completed:progress.completed,
    review:progress.review,failed:progress.failed,
    labels:Object.fromEntries(Object.entries(labels).map(([key,values])=>[key,values.length])),
    blockers,approval:detail.result.approval.status,
    events:progress.events.length,history:history.total},null,2)+'\n')
} finally {
  await browser.close()
}
