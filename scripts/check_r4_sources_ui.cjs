// Provider-free acceptance: own fresh R4 DB + real read-only SSI warehouse.
const {chromium}=require('../frontend/node_modules/playwright');
const {spawn,spawnSync}=require('node:child_process');
const {randomUUID,randomBytes}=require('node:crypto');
const fs=require('node:fs'),path=require('node:path'),net=require('node:net'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),backend=path.join(root,'backend');
const output=path.join(root,'output','r4_surrounding_20261008'),python=path.join(root,'.venv','Scripts','python.exe');
const database=path.join(root,'output','r4_live_20261008','local','source-ui-'+randomUUID()+'.sqlite3');
const environment={...process.env,R4_SOURCES_ENABLED:'true',R4_LOCAL_DATABASE:database,
  R4_BROWSER_PASSWORD:randomBytes(24).toString('hex'),PYTHONIOENCODING:'utf-8'};
const profile='config.settings_research_sources';
function django(args){
  const result=spawnSync(python,['manage.py',...args,'--settings='+profile],
    {cwd:backend,env:environment,encoding:'utf8',windowsHide:true});
  if(result.status!==0)throw new Error(result.stderr||result.stdout);
  return result.stdout.trim().split(/\r?\n/).at(-1);
}
async function privatePort(){const listener=net.createServer();await new Promise(r=>listener.listen(0,'127.0.0.1',r));
  const port=listener.address().port;await new Promise(r=>listener.close(r));return port;}
(async()=>{
  fs.mkdirSync(output,{recursive:true});fs.mkdirSync(path.dirname(database),{recursive:true});
  django(['migrate','--noinput']);
  django(['shell','-c',"import os; from django.contrib.auth import get_user_model; get_user_model().objects.create_superuser(id=1,username='r4-source-qa', password=os.environ['R4_BROWSER_PASSWORD'])"]);
  django(['provision_research_owner','r4-source-qa']);
  const port=await privatePort(),base='http://127.0.0.1:'+port;
  // A stray requests-based provider invocation fails even if a future factory regresses.
  const boot="import os, requests; from django.core.management import execute_from_command_line\ndef forbidden(*args, **kwargs): raise RuntimeError('Provider IO forbidden in source acceptance')\nrequests.sessions.Session.request=forbidden\nexecute_from_command_line(['manage.py','runserver','127.0.0.1:"+port+"','--noreload','--settings="+profile+"'])";
  const server=spawn(python,['-c',boot],{cwd:backend,env:environment,stdio:['ignore','ignore','ignore'],windowsHide:true});
  let browser,page;
  try{
    let ready=false;
    for(let i=0;i<100;i++){try{if((await fetch(base+'/api/v2/ai/research-capabilities')).ok){ready=true;break}}catch{}await new Promise(r=>setTimeout(r,100))}
    assert.equal(ready,true,'Owned source server did not start');
    browser=await chromium.launch({channel:'chrome',headless:true});
    page=await browser.newPage({viewport:{width:1100,height:1000}});const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.goto(base+'/research');await page.locator('#id_username').fill('r4-source-qa');
    await page.locator('#id_password').fill(environment.R4_BROWSER_PASSWORD);await page.locator('input[type=submit]').click();
    await page.waitForURL('**/research');await page.locator('#status').filter({hasText:'Đang tạm gác mô hình'}).waitFor();
    assert.equal(await page.locator('#start').isDisabled(),true);
    await page.locator('#source-as-of').fill('2026-10-08');
    const posted=page.waitForResponse(response=>response.url().endsWith('/research-preparations')&&response.request().method()==='POST');
    await page.locator('#prepare').click();const firstResponse=await posted;assert.equal(firstResponse.status(),201);
    const first=await firstResponse.json(),payload=firstResponse.request().postDataJSON();
    assert.equal(first.source_state,'ready');assert.equal(first.manifest.evidence.length,2);assert.equal(first.model_calls,0);
    await page.locator('#source-content').filter({hasText:'-2075375509000'}).waitFor();
    const replay=await page.evaluate(async payload=>{
      const response=await fetch('/api/v2/ai/research-preparations',{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]').value},body:JSON.stringify(payload)});
      return {status:response.status,body:await response.json()};
    },payload);
    assert.equal(replay.status,200);assert.equal(replay.body.duplicate,true);assert.equal(replay.body.content_hash,first.content_hash);
    await page.reload();await page.locator('#source-content').filter({hasText:'-2075375509000'}).waitFor();
    await page.locator('#source-history button').first().waitFor();
    // Controlled HTTP denial proves old snippets clear when reopening is denied.
    const getPath='**/research-preparations/'+first.manifest.preparation_id;
    await page.route(getPath,route=>route.fulfill({status:403,contentType:'application/json',body:'{"error_code":"source_forbidden"}'}));
    await page.locator('#source-history button').first().click();
    await page.locator('#source-status').filter({hasText:'Không mở được bộ nguồn'}).waitFor();
    assert.equal(await page.locator('#source-content').innerText(),'');await page.unroute(getPath);
    await page.locator('#source-as-of').fill('2026-03-26');await page.locator('#prepare').click();
    await page.locator('#source-status').filter({hasText:'chưa có bằng chứng đạt yêu cầu'}).waitFor();
    assert.equal((await page.locator('#source-content').innerText()).includes('-2075375509000'),false);
    await page.locator('#source-history button').filter({hasText:'Đã có bằng chứng'}).click();
    await page.locator('#source-content').filter({hasText:'-2075375509000'}).waitFor();
    const blocked=await page.evaluate(async payload=>{
      const response=await fetch('/api/v2/ai/research-jobs',{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]').value},body:JSON.stringify(payload)});
      return {status:response.status,body:await response.json()};
    },payload);
    assert.equal(blocked.status,503);assert.equal(blocked.body.error_code,'provider_deferred');
    const counts=JSON.parse(django(['shell','-c',"import json,sys; from django.conf import settings; from ai_chat.research_store.models import ResearchPreparation,ChatResearchRun,ResearchStepAttempt,ResearchReservation; print(json.dumps({'packages':ResearchPreparation.objects.count(),'jobs':ChatResearchRun.objects.count(),'attempts':ResearchStepAttempt.objects.count(),'reservations':ResearchReservation.objects.count(),'provider_config_loaded':bool(settings.RESEARCH_MODEL_CONFIG),'model_module_loaded':'ai_chat.infrastructure.research_model' in sys.modules}))"]));
    assert.deepEqual(counts,{packages:2,jobs:0,attempts:0,reservations:0,provider_config_loaded:false,model_module_loaded:false});
    assert.deepEqual(errors,[]);await page.screenshot({path:path.join(output,'sources-ui.png'),fullPage:true});
    fs.writeFileSync(path.join(output,'sources_browser_acceptance.json'),JSON.stringify({passed:true,database,base,counts,
      source_database_read_only:true,provider_calls:0,real_model_report_published:false,
      checks:['authenticated source preparation','exact real SSI value and document excerpt','idempotent replay',
        'reload and owner history','controlled denied-read clears old snippets','pre-publication-date remains empty',
        'reopen earlier source package','direct model job refused before admission','no browser errors']},null,2));
    fs.writeFileSync(path.join(output,'real_source_package.json'),JSON.stringify(first,null,2));
    console.log('Provider-free R4 browser acceptance passed: two source packages, zero model jobs/attempts.');
  }catch(error){if(page)await page.screenshot({path:path.join(output,'sources-ui-failure.png'),fullPage:true});throw error}
  finally{if(browser)await browser.close();server.kill()}
})().catch(error=>{console.error(String(error.message).replaceAll(environment.R4_BROWSER_PASSWORD,'[redacted]'));process.exitCode=1});
