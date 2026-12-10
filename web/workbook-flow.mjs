import{chromium}from'playwright-core';import assert from'node:assert/strict';
const url=process.env.TEST_URL||'http://127.0.0.1:8066';const input=process.env.TEST_WORKBOOK;if(!input)throw Error('Set TEST_WORKBOOK to a controls-free, not-yet-imported synthetic workbook');
const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'/opt/google/chrome/chrome',headless:true,args:['--no-sandbox']});
try{
 const page=await browser.newPage({viewport:{width:1440,height:1050}});await page.goto(url);
 await page.getByRole('button',{name:'Financial Analyst',exact:true}).click();await page.getByRole('button',{name:'Financial data',exact:true}).click();
 await page.locator('input[type=file]').setInputFiles(input);await page.getByRole('button',{name:'Validate and stage'}).click();await page.getByRole('status').getByText(/Staged 24 input rows/).waitFor();
 const row=page.getByRole('row').filter({hasText:'NOVA INDUSTRIAL'});await row.getByText('draft',{exact:true}).waitFor();assert.equal(await row.getByRole('button').count(),0);console.log('PASS finance analyst staged workbook and could not approve it');
 await page.getByRole('button',{name:'Sign out'}).click();await page.getByRole('button',{name:'CFO reviewer'}).click();await page.getByRole('button',{name:'Financial data',exact:true}).click();await page.getByLabel('Review reason (required)').fill('Synthetic workbook reviewed');await row.getByRole('button',{name:'Approved',exact:true}).click();await row.getByRole('button',{name:'Analyze pack'}).waitFor();console.log('PASS distinct CFO account approved it');
 await page.getByRole('button',{name:'Sign out'}).click();await page.getByRole('button',{name:'Financial Analyst',exact:true}).click();await page.getByRole('button',{name:'Financial data',exact:true}).click();await row.getByRole('button',{name:'Analyze pack'}).click();await page.getByText('4,015,000',{exact:true}).waitFor();await page.getByText('EBITDA (proxy)',{exact:true}).waitFor();console.log('PASS approved workbook persisted after sign-out and computed from source rows');
}finally{await browser.close();}
