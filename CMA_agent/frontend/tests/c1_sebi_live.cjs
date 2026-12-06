const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const task = process.argv[2];
  if (!task) throw new Error('Pass the persisted task ID');
  const browser = await chromium.launch({headless:true,
    executablePath:'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:900}});
    const errors=[];
    page.on('pageerror', error=>errors.push(error.message));
    await page.goto(`http://127.0.0.1:5173/mapping?task=${task}`, {waitUntil:'networkidle'});
    await page.waitForFunction(() => document.body.textContent?.includes('DEV-C1-SEBI-FULL-DEMAT'),
                               {timeout:30000});
    const body = await page.locator('body').textContent();
    for (const text of ['Synthetic Development Knowledge Base',
                        'DEV-C1-SEBI-FULL-DEMAT', 'DEV-C1-SEBI-PARTIAL-ASBA',
                        'DEV-C1-SEBI-NEW-NOTE-FEATURE', 'DEV-C1-SEBI-REVIEW-AMBIGUOUS',
                        'FULL', 'PARTIAL', 'NEW', 'HUMAN_REVIEW']) {
      if (!body.includes(text)) throw new Error(`Missing UI evidence: ${text}`);
    }
    const persisted = JSON.parse(fs.readFileSync(path.join(__dirname,
      '../../docs/verification/c1_sebi_synthetic_v3_cma_result.json'), 'utf8'));
    const downloadButton = page.getByRole('button', {name:'Download'}).first();
    const [download] = await Promise.all([page.waitForEvent('download'), downloadButton.click()]);
    const downloaded = JSON.parse(fs.readFileSync(await download.path(), 'utf8'));
    if (JSON.stringify(downloaded) !== JSON.stringify(persisted))
      throw new Error('Downloaded JSON differs from persisted CMA_RESULT');
    if (errors.length) throw new Error(`Browser page errors: ${errors.join('; ')}`);
    console.log(JSON.stringify({url:page.url(),syntheticLabel:true,obligations:4,
      downloadedJsonMatchesPersisted:true,pageErrors:0}));
  } finally { await browser.close(); }
})().catch(error=>{console.error(error.message);process.exitCode=1;});
