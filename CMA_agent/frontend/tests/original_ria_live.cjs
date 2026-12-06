const {chromium} = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const [name, task] = process.argv.slice(2);
  if (!['c1', 'ria_v3'].includes(name) || !task) throw new Error('Pass c1|ria_v3 and task ID');
  const root = path.resolve(__dirname, '../..');
  const persisted = JSON.parse(fs.readFileSync(path.join(root, 'docs/verification',
    `${name}_cma_result.json`), 'utf8'));
  const browser = await chromium.launch({headless:true,
    executablePath:'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:900},acceptDownloads:true});
    const errors=[];
    page.on('pageerror', error=>errors.push(error.message));
    await page.goto(`http://127.0.0.1:5173/mapping?task=${task}`, {waitUntil:'networkidle'});
    await page.waitForFunction(expected => document.querySelectorAll('.mapping-obligation').length === expected,
                               persisted.obligations.length, {timeout:30000});
    const actualCount = await page.locator('.mapping-obligation').count();
    if (actualCount !== persisted.obligations.length) throw new Error('Obligation count mismatch');
    await page.getByText('Synthetic Development Knowledge Base').first().waitFor();
    const body = await page.locator('body').textContent();
    for (const item of persisted.obligations) {
      if (!body.includes(item.obligation_id) || !body.includes(item.obligation_description))
        throw new Error(`Missing rendered obligation ${item.obligation_id}`);
    }
    for (const [index,item] of persisted.obligations.entries()) {
      if (item.classification === 'HUMAN_REVIEW') continue;
      const card = page.locator('.mapping-obligation').nth(index);
      await card.locator('summary').first().click();
      const detail = await card.innerText();
      for (const reference of [...item.matched_policies,...item.matched_controls,...item.matched_rules]) {
        if (!detail.includes(reference.source_id))
          throw new Error(`Matched source missing in ${item.obligation_id}`);
      }
      for (const gap of item.identified_gaps) {
        if (!detail.includes(gap.gap_type))
          throw new Error(`Coverage gap missing in ${item.obligation_id}`);
      }
      if (item.classification === 'NEW' &&
          !detail.includes(item.retrieval_completeness.declared_scope))
        throw new Error(`NEW inventory scope missing in ${item.obligation_id}`);
    }
    if (!body.includes('PENDING')) throw new Error('Owner approval not pending');
    const [download] = await Promise.all([
      page.waitForEvent('download'), page.getByRole('button', {name:'Download'}).first().click(),
    ]);
    const downloaded = JSON.parse(fs.readFileSync(await download.path(), 'utf8'));
    if (JSON.stringify(downloaded) !== JSON.stringify(persisted))
      throw new Error('Downloaded report differs from persisted CMA_RESULT');
    if (errors.length) throw new Error(`Page errors: ${errors.join('; ')}`);
    await page.evaluate(() => window.scrollTo(0,0));
    await page.screenshot({path:path.join(root, 'docs/verification', `${name}_mapping.png`),
                           fullPage:false});
    console.log(JSON.stringify({name, task, rendered:actualCount, syntheticLabel:true,
      jsonDownloadMatches:true, approval:'PENDING', pageErrors:0}));
  } finally { await browser.close(); }
})().catch(error=>{console.error(error.message);process.exitCode=1;});
