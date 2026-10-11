// Provider-free browser acceptance for the isolated R4 multi-objective source UI.
const {chromium}=require('../frontend/node_modules/playwright');
const {spawn,spawnSync}=require('node:child_process');
const {randomUUID,randomBytes}=require('node:crypto');
const fs=require('node:fs'),path=require('node:path'),net=require('node:net'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),backend=path.join(root,'backend');
const output=path.join(root,'output','r4_foundation_model_independent_20261011');
const local=path.join(root,'output','r4_live_20261008','local');
const python=path.join(root,'.venv','Scripts','python.exe');
const modeIndex=process.argv.indexOf('--mode');
const mode=modeIndex<0?'real':process.argv[modeIndex+1];
if(!['real','synthetic'].includes(mode))throw new Error('Use --mode real or --mode synthetic');
const database=path.join(local,'foundation-ui-'+mode+'-'+randomUUID()+'.sqlite3');
const username='r4-foundation-ui';
const password=randomBytes(24).toString('hex');
const serverLog=path.join(output,'ui_server_'+mode+'.log');
const environment={...process.env,R4_SOURCES_ENABLED:'true',R4_LOCAL_DATABASE:database,
  R4_BROWSER_PASSWORD:password,PYTHONIOENCODING:'utf-8'};
const profile='config.settings_research_sources';

function django(args){
  const result=spawnSync(python,['manage.py',...args,'--settings='+profile],
    {cwd:backend,env:environment,encoding:'utf8',windowsHide:true,timeout:120000});
  if(result.status!==0)throw new Error((result.stderr||result.stdout||'Django command failed').replaceAll(password,'[redacted]'));
  return result.stdout.trim().split(/\r?\n/).at(-1);
}
async function privatePort(){
  const listener=net.createServer();
  await new Promise(resolve=>listener.listen(0,'127.0.0.1',resolve));
  const port=listener.address().port;
  await new Promise(resolve=>listener.close(resolve));
  return port;
}
async function stopOwned(child){
  if(!child||child.exitCode!==null)return;
  await new Promise(resolve=>{
    const timer=setTimeout(resolve,5000);
    child.once('exit',()=>{clearTimeout(timer);resolve()});
    child.kill();
  });
}

(async()=>{
  fs.mkdirSync(output,{recursive:true});
  fs.mkdirSync(local,{recursive:true});
  assert.equal(path.dirname(database),local,'R4 settings guard requires an isolated UUID DB under its approved root');
  django(['migrate','--noinput']);
  django(['shell','-c',"import os; from django.contrib.auth import get_user_model; get_user_model().objects.create_superuser(id=1,username='"+username+"',password=os.environ['R4_BROWSER_PASSWORD'])"]);
  django(['provision_research_owner',username]);

  let controlledPackage=null,controlledPackagePath=null;
  if(mode==='synthetic'){
    const controlledPython=[
      'import json',
      'from django.utils import timezone',
      'from ai_chat.tests_research_multitarget import v2_request, source_for, schema_validator, V2_SCHEMA_PATH',
      'from ai_chat.domain.research_preparation import ResearchPreparationSnapshot',
      'from ai_chat.domain.research_preparation_request import canonical_preparation_request_hash',
      'from ai_chat.application.research.preparation import prepare_evidence',
      'from ai_chat.research_store.views import preparation_response',
      'request=v2_request(("net_revenue",),("ABC","SSI"),request_id="ui-controlled-gap",idempotency_key="ui-controlled-gap")',
      'authority,_,source=source_for([])',
      'snapshot=prepare_evidence(request,authority,source,clock=timezone.now)',
      'serialized=snapshot.to_dict()',
      'roundtrip=ResearchPreparationSnapshot.from_dict(serialized)',
      'assert roundtrip.to_dict()==serialized',
      'response=json.loads(preparation_response(snapshot).content)',
      '_,validator=schema_validator(V2_SCHEMA_PATH,"preparation_response")',
      'validator.validate(response)',
      'assert snapshot.source_state=="empty" and len(snapshot.requirements)==4 and len(snapshot.missing_obligations)==4 and not snapshot.evidence',
      'assert snapshot.request_hash==canonical_preparation_request_hash(request)',
      'assert roundtrip.content_hash==snapshot.content_hash==response["content_hash"]',
      'assert response["schema_version"]=="research-preparation-response/v2" and response["manifest"]["schema_version"]=="research-preparation/v2"',
      'assert response["source_state"]=="empty" and response["manifest"]["missing_obligations"]==list(snapshot.missing_obligations)',
      'history_item={"preparation_id":snapshot.preparation_id,"question":request.question,"as_of":request.as_of.isoformat(),"source_state":snapshot.source_state,"prepared_at":snapshot.prepared_at.isoformat(),"expired":snapshot.expires_at<=timezone.now()}',
      'proof={"request_hash":snapshot.request_hash,"content_hash":snapshot.content_hash,"source_state":snapshot.source_state,"requirement_ids":[item.obligation_id for item in snapshot.requirements],"missing_obligations":list(snapshot.missing_obligations),"evidence_count":len(snapshot.evidence),"snapshot_roundtrip":roundtrip.to_dict()==serialized,"response_schema_valid":True}',
      'print(json.dumps({"response":response,"history_item":history_item,"proof":proof},separators=(",",":")))'
    ].join('\n');
    controlledPackage=JSON.parse(django(['shell','-c',controlledPython]));
    controlledPackagePath=path.join(output,'ui_controlled_two_entity_package_synthetic.json');
    fs.writeFileSync(controlledPackagePath,JSON.stringify({
      source_mode:'synthetic MemoryWarehouse, source_for([]); not live-source acceptance',
      constructed_by:'prepare_evidence(v2_request(objectives=(net_revenue,), entities=(ABC, SSI)), authority, source_for([]), clock=timezone.now)',
      ...controlledPackage
    },null,2));
  }

  const port=await privatePort(),base='http://127.0.0.1:'+port;
  // The source profile fixes model configuration to {}. Requests-based provider I/O fails closed too.
  const syntheticSetup=mode==='synthetic'?
    "\nimport os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','"+profile+"')\nimport django; django.setup()\nfrom ai_chat.tests_research_multitarget import OBJECTIVE_ORDER, rows_for, source_for\nfrom ai_chat.application.research import live as live_module\n_, _, synthetic_source = source_for(rows_for(OBJECTIVE_ORDER[:3], ('SSI',)))\nlive_module.live_source_services = lambda authority, settings: synthetic_source\n":"";
  const boot="import requests; from django.core.management import execute_from_command_line\ndef forbidden(*args, **kwargs): raise RuntimeError('Provider IO forbidden in R4 source UI acceptance')\nrequests.sessions.Session.request=forbidden"+
    syntheticSetup+"\nexecute_from_command_line(['manage.py','runserver','127.0.0.1:"+port+"','--noreload','--settings="+profile+"'])";
  fs.writeFileSync(serverLog,'');
  const server=spawn(python,['-u','-c',boot],{cwd:backend,env:environment,stdio:['ignore','pipe','pipe'],windowsHide:true});
  server.stdout.on('data',chunk=>fs.appendFileSync(serverLog,chunk));
  server.stderr.on('data',chunk=>fs.appendFileSync(serverLog,chunk));
  let browser,page;
  try{
    browser=await chromium.launch({channel:'chrome',headless:true});
    page=await browser.newPage({viewport:{width:1150,height:1050}});
    let ready=false,lastReadyStatus='no response';
    for(let i=0;i<100;i++){
      try{
        const response=await page.goto(base+'/research',{waitUntil:'domcontentloaded',timeout:2000});
        lastReadyStatus=response?'HTTP '+response.status()+' at '+page.url():'document loaded';
        if(response&&response.status()<500){ready=true;break}
      }catch(error){lastReadyStatus=error.message}
      if(server.exitCode!==null){lastReadyStatus='server exited '+server.exitCode;break}
      await new Promise(resolve=>setTimeout(resolve,100));
    }
    assert.equal(ready,true,'Owned source server did not become ready ('+lastReadyStatus+'); log: '+fs.readFileSync(serverLog,'utf8').slice(-1500));
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.locator('#id_username').fill(username);
    await page.locator('#id_password').fill(password);
    await page.locator('input[type=submit]').click();
    await page.waitForURL('**/research');
    await page.locator('#status').filter({hasText:'Đang tạm gác mô hình'}).waitFor();
    assert.equal(await page.locator('#start').isDisabled(),true);
    await page.locator('#prepare').waitFor({state:'visible'});

    let apiPosts=0;
    page.on('request',request=>{
      if(request.url().endsWith('/api/v2/ai/research-preparations')&&request.method()==='POST')apiPosts++;
    });
    await page.locator('#prepare').click();
    await page.locator('#source-status').filter({hasText:'Chọn từ một đến ba mục tiêu'}).waitFor();
    assert.equal(apiPosts,0,'No-selection validation must not create a preparation request');
    await page.evaluate(()=>{
      const inputs=[...document.querySelectorAll('.source-objective')];
      inputs.forEach((input,index)=>{input.disabled=false;input.checked=index<4});
      document.querySelector('#source-form').requestSubmit();
    });
    await page.locator('#source-status').filter({hasText:'Chọn từ một đến ba mục tiêu'}).waitFor();
    assert.equal(apiPosts,0,'Four-objective validation must not create a preparation request');
    await page.evaluate(()=>{
      for(const input of document.querySelectorAll('.source-objective')){
        input.checked=false;input.disabled=false;input.dispatchEvent(new Event('change',{bubbles:true}));
      }
    });

    const objectives=['dividends_paid','repayments_of_borrowings','net_revenue'];
    for(const objective of objectives)await page.locator('.source-objective[value="'+objective+'"]').check();
    await page.locator('#source-as-of').fill('2026-10-08');
    const retryPath=url=>url.pathname==='/api/v2/ai/research-preparations';
    const retryPayloads=[],lostResponses=[];
    let failFirstAttempt=true;
    const failThenContinue=async route=>{
      if(route.request().method()==='POST'){
        retryPayloads.push(route.request().postDataJSON());
        if(failFirstAttempt){
          failFirstAttempt=false;
          const forwarded=await route.fetch();
          lostResponses.push({status:forwarded.status(),body:await forwarded.json()});
          await route.abort('failed');
          return;
        }
      }
      await route.continue();
    };
    await page.route(retryPath,failThenContinue);
    await page.locator('#prepare').click();
    await page.locator('#source-status').filter({hasText:'Không chuẩn bị được bộ nguồn'}).waitFor();
    const pending=await page.evaluate(()=>{
      const key=Object.keys(localStorage).find(key=>key.endsWith('-pending'));
      return key?{key,value:JSON.parse(localStorage.getItem(key))}:null;
    });
    assert(pending,'Failed first submission must retain its exact retry request');
    assert.equal(retryPayloads.length,1);
    assert.equal(retryPayloads[0].request_id,pending.value.request_id);
    assert.equal(retryPayloads[0].idempotency_key,pending.value.idempotency_key);
    assert.equal(lostResponses.length,1);
    if(mode==='real'&&lostResponses[0].status===503&&lostResponses[0].body.error_code==='dependency_error'){
      const receipt={status:'NOT_RUN',reason:'live read-only warehouse dependency unavailable',
        source_mode:'real warehouse',http_status:lostResponses[0].status,error_code:lostResponses[0].body.error_code,
        database,database_created_only:true,database_is_not_default:true,provider_calls:0,server_log:serverLog};
      fs.writeFileSync(path.join(output,'ui_acceptance_real.json'),JSON.stringify(receipt,null,2));
      const unavailable=new Error('Real-source UI acceptance NOT_RUN: HTTP 503 dependency_error; isolated server and database were cleaned up.');
      unavailable.exitCode=2;throw unavailable;
    }
    assert.equal(lostResponses[0].status,201,'The first request must be saved before its response is lost');
    const posted=page.waitForResponse(response=>response.url().endsWith('/research-preparations')&&response.request().method()==='POST');
    await page.locator('#prepare').click();
    const firstResponse=await posted;
    await page.unroute(retryPath,failThenContinue);
    assert.equal(retryPayloads.length,2);
    assert.equal(retryPayloads[1].request_id,pending.value.request_id);
    assert.equal(retryPayloads[1].idempotency_key,pending.value.idempotency_key);
    if(firstResponse.status()!==200){
      const failureBody=await firstResponse.json().catch(()=>({}));
      if(mode==='real'&&firstResponse.status()===503&&failureBody.error_code==='dependency_error'){
        const receipt={status:'NOT_RUN',reason:'live read-only warehouse dependency unavailable',
          source_mode:'real warehouse',http_status:firstResponse.status(),error_code:failureBody.error_code,
          database,database_created_only:true,database_is_not_default:true,provider_calls:0,server_log:serverLog};
        fs.writeFileSync(path.join(output,'ui_acceptance_real.json'),JSON.stringify(receipt,null,2));
        const unavailable=new Error('Real-source UI acceptance NOT_RUN: HTTP 503 dependency_error; isolated server and database were cleaned up.');
        unavailable.exitCode=2;throw unavailable;
      }
      assert.fail('Preparation retry returned HTTP '+firstResponse.status()+': '+JSON.stringify(failureBody));
    }
    assert.equal(firstResponse.status(),200,'A retry after the lost response must replay the saved package');
    const first=await firstResponse.json(),payload=firstResponse.request().postDataJSON();
    assert.equal(first.duplicate,true);
    assert.equal(first.content_hash,lostResponses[0].body.content_hash);
    assert.equal(payload.schema_version,'research-preparation-request/v2');
    assert.deepEqual([...payload.objective_ids].sort(),[...objectives].sort());
    assert.equal(first.schema_version,'research-preparation-response/v2');
    assert.equal(first.manifest.schema_version,'research-preparation/v2');
    assert.equal(first.source_state,'partial');
    assert.equal(first.model_calls,0);
    assert.equal(first.manifest.requirements.length,6);
    assert.deepEqual(new Set(first.manifest.missing_obligations),new Set([
      'metric:SSI:net_revenue','excerpt:SSI:net_revenue']));
    assert(first.manifest.evidence.length>=4,'Expected admitted value/excerpt evidence for dividends and repayments');
    await page.locator('#source-content').filter({hasText:'Doanh thu thuần · SSI: thiếu giá trị và trích đoạn'}).waitFor();
    await page.locator('#source-content').filter({hasText:'Cổ tức đã trả'}).waitFor();
    await page.locator('#source-content').filter({hasText:'Trả nợ vay'}).waitFor();

    const replay=await page.evaluate(async payload=>{
      const csrf=document.querySelector('[name=csrfmiddlewaretoken]').value;
      const response=await fetch('/api/v2/ai/research-preparations',{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify(payload)});
      return {status:response.status,body:await response.json()};
    },payload);
    assert.equal(replay.status,200);
    assert.equal(replay.body.duplicate,true);
    assert.equal(replay.body.content_hash,first.content_hash);

    const preparationId=first.manifest.preparation_id;
    await page.reload();
    await page.locator('#source-content').filter({hasText:'Doanh thu thuần · SSI: thiếu giá trị và trích đoạn'}).waitFor();
    for(const objective of objectives)assert.equal(await page.locator('.source-objective[value="'+objective+'"]').isChecked(),true);
    const historyButton=page.locator('#source-history button').first();
    await historyButton.waitFor();
    const deniedPath='**/api/v2/ai/research-preparations/'+preparationId;
    await page.route(deniedPath,route=>route.fulfill({status:403,contentType:'application/json',body:'{"error_code":"source_forbidden"}'}));
    await historyButton.click();
    await page.locator('#source-status').filter({hasText:'Không mở được bộ nguồn'}).waitFor();
    assert.equal(await page.locator('#source-content').innerText(),'');
    await page.unroute(deniedPath);
    await historyButton.click();
    await page.locator('#source-content').filter({hasText:'Doanh thu thuần · SSI: thiếu giá trị và trích đoạn'}).waitFor();
    await page.screenshot({path:path.join(output,'foundation-source-ui-'+mode+'.png'),fullPage:true});

    const legacyRequest={schema_version:'research-request/v1',request_id:'ui-v1-restore',idempotency_key:'ui-v1-restore',
      question:'Tóm tắt cổ tức đã trả và trích đoạn nguồn.',entity_ids:['SSI'],as_of:'2026-10-08',
      period_start:'2025-01-01',period_end:'2025-12-31',answer_kind:'factual_memo',horizon_months:null,
      locale:'vi',timezone:'Asia/Ho_Chi_Minh'};
    const legacy=await page.evaluate(async payload=>{
      const csrf=document.querySelector('[name=csrfmiddlewaretoken]').value;
      const response=await fetch('/api/v2/ai/research-preparations',{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify(payload)});
      return {status:response.status,body:await response.json()};
    },legacyRequest);
    assert.equal(legacy.status,201);
    assert.equal(legacy.body.schema_version,'research-preparation-response/v1');
    await page.locator('#refresh-history').click();
    const legacyHistoryButton=page.locator('#source-history button').filter({hasText:'Tóm tắt cổ tức đã trả'});
    await legacyHistoryButton.waitFor();
    await legacyHistoryButton.click();
    await page.locator('#source-content').filter({hasText:'Cổ tức đã trả'}).waitFor();
    assert.equal(await page.locator('.source-objective[value="dividends_paid"]').isChecked(),true);
    for(const objective of ['repayments_of_borrowings','margin_lending','net_revenue','total_assets'])
      assert.equal(await page.locator('.source-objective[value="'+objective+'"]').isChecked(),false,
        'Restoring a v1 question should select only its matching objective');

    assert(controlledPackage&&controlledPackage.response&&controlledPackage.history_item&&controlledPackage.proof,
      'The controlled UI case must be a compiled, round-tripped domain package');
    const syntheticPackage=controlledPackage.response;
    const syntheticId=syntheticPackage.manifest.preparation_id;
    assert.equal(syntheticPackage.source_state,'empty','No evidence and all four roots missing must render as empty');
    assert.equal(syntheticPackage.manifest.evidence.length,0);
    assert.equal(syntheticPackage.manifest.requirements.length,4);
    assert.equal(syntheticPackage.manifest.missing_obligations.length,4);
    assert.equal(controlledPackage.proof.content_hash,syntheticPackage.content_hash);
    const syntheticUrl='/api/v2/ai/research-preparations/'+syntheticId;
    const syntheticHistory=url=>url.pathname==='/api/v2/ai/research-preparations'&&url.searchParams.get('limit')==='10';
    const syntheticDetail=url=>url.pathname===syntheticUrl;
    await page.route(syntheticHistory,route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({
      schema_version:'research-preparation-history/v1',items:[controlledPackage.history_item],next_cursor:null})}));
    await page.route(syntheticDetail,route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(syntheticPackage)}));
    await page.locator('#refresh-history').click();
    const syntheticHistoryButton=page.locator('#source-history button').first();
    await syntheticHistoryButton.waitFor();
    await syntheticHistoryButton.click();
    await page.locator('#source-content').filter({hasText:'Doanh thu thuần · SSI: thiếu giá trị và trích đoạn'}).waitFor();
    await page.locator('#source-content').filter({hasText:'Doanh thu thuần · ABC: thiếu giá trị và trích đoạn'}).waitFor();
    assert.match(await page.locator('#source-content').innerText(),/Chưa có bằng chứng/,
      'The valid no-evidence package should display empty coverage rather than partial');
    await page.screenshot({path:path.join(output,'foundation-two-entity-synthetic.png'),fullPage:true});
    await page.unroute(syntheticHistory);
    await page.unroute(syntheticDetail);

    const blocked=await page.evaluate(async()=>{
      const csrf=document.querySelector('[name=csrfmiddlewaretoken]').value,id=crypto.randomUUID();
      const response=await fetch('/api/v2/ai/research-jobs',{method:'POST',credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify({
          schema_version:'research-request/v1',request_id:id,idempotency_key:id,
          question:'Tóm tắt cổ tức đã trả và trích đoạn nguồn.',entity_ids:['SSI'],as_of:'2026-10-08',
          period_start:'2025-01-01',period_end:'2025-12-31',answer_kind:'factual_memo',horizon_months:null,
          locale:'vi',timezone:'Asia/Ho_Chi_Minh'})});
      return {status:response.status,body:await response.json()};
    });
    assert.equal(blocked.status,503);
    assert.equal(blocked.body.error_code,'provider_deferred');

    const counts=JSON.parse(django(['shell','-c',
      "import json,sys; from django.conf import settings; from ai_chat.research_store.models import ResearchPreparation,ChatResearchRun,ResearchReservation,ResearchStepAttempt,ResearchCheckpoint,ResearchOutbox,ResearchUsage,ResearchEvent,PublishedResearchArtifact,ResearchSettlement,ResearchProviderGate; print(json.dumps({'packages':ResearchPreparation.objects.count(),'jobs':ChatResearchRun.objects.count(),'reservations':ResearchReservation.objects.count(),'attempts':ResearchStepAttempt.objects.count(),'checkpoints':ResearchCheckpoint.objects.count(),'outbox':ResearchOutbox.objects.count(),'usage':ResearchUsage.objects.count(),'events':ResearchEvent.objects.count(),'artifacts':PublishedResearchArtifact.objects.count(),'settlements':ResearchSettlement.objects.count(),'provider_gates':ResearchProviderGate.objects.count(),'provider_config_loaded':bool(settings.RESEARCH_MODEL_CONFIG),'model_module_loaded':'ai_chat.infrastructure.research_model' in sys.modules}))"]));
    assert.deepEqual(counts,{packages:2,jobs:0,reservations:0,attempts:0,checkpoints:0,outbox:0,usage:0,events:0,
      artifacts:0,settlements:0,provider_gates:0,provider_config_loaded:false,model_module_loaded:false});
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(output,'ui_acceptance_'+mode+'.json'),JSON.stringify({
      passed:true,
      database,
      database_created_only:true,
      database_is_not_default:true,
      base,
      mode,
      source_profile:'config.settings_research_sources',
      warehouse_connection:mode==='real'?'read-only':'not-connected; synthetic MemoryWarehouse only',
      controlled_synthetic_package:controlledPackage?{
        proof_file:controlledPackagePath,
        source_state:controlledPackage.proof.source_state,
        evidence_count:controlledPackage.proof.evidence_count,
        requirements:controlledPackage.proof.requirement_ids.length,
        missing_obligations:controlledPackage.proof.missing_obligations.length,
        snapshot_roundtrip:controlledPackage.proof.snapshot_roundtrip,
        response_schema_valid:controlledPackage.proof.response_schema_valid,
        request_hash:controlledPackage.proof.request_hash,
        content_hash:controlledPackage.proof.content_hash
      }:null,
      source_database_path_note:'Fresh UUID database created only under the authorized local source-test directory; the default R4 database was not used.',
      provider_calls:0,
      counts,
      checks:['three selected objectives in v2 request','partial result preserves two objective-specific revenue gaps',
        'value and excerpt evidence displayed for accepted objectives','replay returns the same content hash',
        'no-selection and four-objective submissions are rejected before API calls',
        'first request is committed before its response is lost; retry reuses request_id/idempotency_key and returns the same content hash',
        'reload restores objective selection and saved package','denied open clears previously rendered evidence',
        'v1 history restore maps its legacy question to the matching objective',
        'controlled synthetic two-entity gap rendering displays both SSI and ABC (not live-source acceptance)',
        'subsequent authorized reopen restores the package','direct v1 model job is refused before admission',
        'no model job effects or provider configuration load','no browser errors']
    },null,2));
    console.log('R4 multi-objective source UI acceptance passed; provider calls: 0.');
  }catch(error){
    if(page)await page.screenshot({path:path.join(output,'foundation-source-ui-failure-'+mode+'.png'),fullPage:true});
    throw error;
  }finally{
    if(browser)await browser.close();
    await stopOwned(server);
  }
})().catch(error=>{
  console.error(String(error.message).replaceAll(password,'[redacted]'));
  process.exitCode=error.exitCode||1;
});
