// Real browser acceptance against a fresh R4-only database and private port.
const {chromium} = require('../frontend/node_modules/playwright');
const {spawn, spawnSync} = require('node:child_process');
const {randomUUID, randomBytes} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const assert = require('node:assert/strict');

const root=path.resolve(__dirname,'..'), backend=path.join(root,'backend');
const output=path.join(root,'output','r4_continuation_20261008');
const python=path.join(root,'.venv','Scripts','python.exe');
const db=path.join(output,'local','ui-test-'+randomUUID()+'.sqlite3');
const environment={...process.env,R4_LOCAL_ENABLED:'true',R4_LOCAL_FIXTURES:'true',R4_LOCAL_DATABASE:db,
                   R4_BROWSER_PASSWORD:randomBytes(24).toString('hex')};
function django(args){
  const result=spawnSync(python,['manage.py',...args,'--settings=config.settings_research_local'],
      {cwd:backend,env:environment,encoding:'utf8',windowsHide:true});
  if(result.status!==0)throw new Error(result.stderr||result.stdout);
  return result.stdout;
}
async function privatePort(){
  const listener=net.createServer();
  await new Promise(resolve=>listener.listen(0,'127.0.0.1',resolve));
  const port=listener.address().port;
  await new Promise(resolve=>listener.close(resolve));return port;
}
(async()=>{
  fs.mkdirSync(path.dirname(db),{recursive:true});
  django(['migrate','--noinput']);
  django(['shell','-c',"import os; from django.contrib.auth import get_user_model; get_user_model().objects.create_superuser('r4-qa', password=os.environ['R4_BROWSER_PASSWORD'])"]);
  django(['provision_research_owner','r4-qa']);
  const port=await privatePort(), base='http://127.0.0.1:'+port;
  const server=spawn(python,['manage.py','runserver','127.0.0.1:'+port,'--noreload','--settings=config.settings_research_local'],
                     {cwd:backend,env:environment,stdio:['ignore','ignore','ignore'],windowsHide:true});
  let browser,page;
  try{
    for(let attempt=0;attempt<80;attempt++){
      try{if((await fetch(base+'/api/v2/ai/research-capabilities')).ok)break;}catch{}
      await new Promise(resolve=>setTimeout(resolve,100));
    }
    browser=await chromium.launch({channel:'chrome',headless:true});
    page=await browser.newPage({viewport:{width:1100,height:900}});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.goto(base+'/research');
    await page.locator('#id_username').fill('r4-qa');
    await page.locator('#id_password').fill(environment.R4_BROWSER_PASSWORD);
    await page.locator('input[type=submit]').click();
    await page.waitForURL('**/research');
    await page.getByRole('button',{name:'Tạo báo cáo thử'}).click();
    await page.locator('#job').filter({hasText:'Mã nghiên cứu:'}).waitFor();
    django(['research_fixture_worker']);
    await page.locator('#status').filter({hasText:'Đã hoàn tất'}).waitFor();
    await page.locator('#report').filter({hasText:'123.456789'}).waitFor();
    const completed=await page.locator('#job').innerText();
    await page.reload();
    await page.locator('#report').filter({hasText:'123.456789'}).waitFor();
    assert.equal(await page.locator('#job').innerText(),completed);
    await page.screenshot({path:path.join(output,'r4-ui-completed.png'),fullPage:true});
    await page.getByRole('button',{name:'Tạo báo cáo thử'}).click();
    await page.getByRole('button',{name:'Yêu cầu hủy',exact:true}).click();
    await page.locator('#status').filter({hasText:'Đã yêu cầu hủy'}).waitFor();
    django(['research_fixture_worker']);
    await page.locator('#status').filter({hasText:'Đã hủy'}).waitFor();
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(output,'browser_acceptance.json'),JSON.stringify({
        passed:true,checks:['authenticated admission','202 job polling','worker completion','reload restores artifact','cancel then recovery','no browser errors'],
        database:db,base,knowledge_connected:false},null,2));
    console.log('R4 browser acceptance passed: admission, completion, reload and cancellation.');
  }catch(error){
    if(page)await page.screenshot({path:path.join(output,'r4-ui-failure.png'),fullPage:true});
    fs.writeFileSync(path.join(output,'browser_failure.log'),error.message);
    throw error;
  }finally{
    if(browser)await browser.close();
    server.kill();
  }
})().catch(error=>{console.error(error.message);process.exitCode=1});
