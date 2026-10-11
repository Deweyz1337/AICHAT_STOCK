// Verify the authenticated real-source UI while its provider quota gate is held.
const {chromium}=require('../frontend/node_modules/playwright');
const {spawn,spawnSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),net=require('node:net'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),backend=path.join(root,'backend');
const output=path.join(root,'output','r4_live_20261008');
const python=path.join(root,'.venv','Scripts','python.exe');
const account=JSON.parse(fs.readFileSync(path.join(output,'local','account.json'),'utf8'));
const environment={...process.env,R4_LIVE_ENABLED:'true'};
function countJobs(){
  const result=spawnSync(python,['manage.py','shell','--settings=config.settings_research_live','-c',
    'from ai_chat.research_store.models import ChatResearchRun; print(ChatResearchRun.objects.count())'],
    {cwd:backend,env:environment,encoding:'utf8',windowsHide:true});
  if(result.status!==0)throw new Error('Could not read the dedicated R4 state');
  return Number(result.stdout.trim().split(/\r?\n/).at(-1));
}
async function privatePort(){
  const listener=net.createServer();await new Promise(resolve=>listener.listen(0,'127.0.0.1',resolve));
  const port=listener.address().port;await new Promise(resolve=>listener.close(resolve));return port;
}
(async()=>{
  const before=countJobs(),port=await privatePort(),base='http://127.0.0.1:'+port;
  const server=spawn(python,['manage.py','runserver','127.0.0.1:'+port,'--noreload','--settings=config.settings_research_live'],
    {cwd:backend,env:environment,stdio:['ignore','ignore','ignore'],windowsHide:true});
  let browser;
  try{
    for(let attempt=0;attempt<80;attempt++){
      try{if((await fetch(base+'/api/v2/ai/research-capabilities')).ok)break;}catch{}
      await new Promise(resolve=>setTimeout(resolve,100));
    }
    browser=await chromium.launch({channel:'chrome',headless:true});
    const page=await browser.newPage({viewport:{width:1100,height:900}}),errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.goto(base+'/research');
    await page.locator('#id_username').fill(account.username);
    await page.locator('#id_password').fill(account.password);
    await page.locator('input[type=submit]').click();await page.waitForURL('**/research');
    await page.locator('#status').filter({hasText:'Mô hình tạm hết hạn mức'}).waitFor();
    assert.equal(await page.locator('#start').isDisabled(),true);
    const result=await page.evaluate(async()=>{
      const csrf=document.querySelector('[name=csrfmiddlewaretoken]').value;
      const id=crypto.randomUUID();
      const response=await fetch('/api/v2/ai/research-jobs',{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify({
          schema_version:'research-request/v1',request_id:id,idempotency_key:id,
          question:'Tóm tắt cổ tức đã trả và trích đoạn nguồn.',entity_ids:['SSI'],as_of:'2026-10-08',
          period_start:'2025-01-01',period_end:'2025-12-31',answer_kind:'factual_memo',horizon_months:null,
          locale:'vi',timezone:'Asia/Ho_Chi_Minh'})});
      return {status:response.status,body:await response.json()};
    });
    assert.equal(result.status,503);assert.equal(result.body.error_code,'provider_quota_exhausted');
    await page.reload();await page.locator('#status').filter({hasText:'Mô hình tạm hết hạn mức'}).waitFor();
    await page.screenshot({path:path.join(output,'live-ui-quota-held.png'),fullPage:true});
    assert.deepEqual(errors,[]);assert.equal(countJobs(),before);
    fs.writeFileSync(path.join(output,'live_browser_acceptance.json'),JSON.stringify({passed:true,
      checks:['authenticated real-source page','quota hold disables admission','direct POST refused before creating a run',
              'reload retains the gate','no browser errors'],provider_calls:0,live_research_success:false,base},null,2));
    console.log('R4 real-source browser gate passed; no model call or new run.');
  }finally{if(browser)await browser.close();server.kill();}
})().catch(error=>{console.error(String(error.message).replaceAll(account.password,'[redacted]'));process.exitCode=1});
