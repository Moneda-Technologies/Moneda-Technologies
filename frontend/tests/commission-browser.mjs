// Real Chromium layout/action checks against isolated synthetic API contracts.
import {createServer} from 'vite';
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const folder=await mkdtemp(path.join(tmpdir(),'moneda-commission-ui-'));
const executable=process.env.COMMISSION_TEST_CHROME || path.join(process.env.LOCALAPPDATA,'ms-playwright/chromium-1254/chrome-win64/chrome.exe');
const server=await createServer({root:path.resolve('.'),server:{host:'127.0.0.1',port:0,strictPort:false}});
await server.listen();
const port=server.httpServer.address().port;
const browser=spawn(executable,['--headless=new','--disable-gpu','--no-first-run','--disable-background-networking','--disable-component-update','--disable-sync','--remote-debugging-port=0',`--user-data-dir=${folder}`,'about:blank'],{windowsHide:true,stdio:'ignore'});
let socket; const pending=new Map(); let sequence=0; const exceptions=[]; let acceptConfirmation=false;
try {
  let debuggingPort;
  for(let i=0;i<150;i++){try{debuggingPort=(await readFile(path.join(folder,'DevToolsActivePort'),'utf8')).split('\n')[0];break;}catch{await sleep(100);}}
  assert.ok(debuggingPort,'Chromium debugging endpoint started');
  const target=await (await fetch(`http://127.0.0.1:${debuggingPort}/json/new?about:blank`,{method:'PUT'})).json();
  socket=new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject;});
  socket.onmessage=event=>{const msg=JSON.parse(event.data);if(msg.id){const waiter=pending.get(msg.id);pending.delete(msg.id);msg.error?waiter.reject(new Error(JSON.stringify(msg.error))):waiter.resolve(msg.result);}else if(msg.method==='Runtime.exceptionThrown')exceptions.push(msg.params.exceptionDetails.text);else if(msg.method==='Page.javascriptDialogOpening')void call('Page.handleJavaScriptDialog',{accept:acceptConfirmation});};
  const call=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});
  const evaluate=async expression=>{const result=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(result.exceptionDetails)throw new Error(JSON.stringify(result.exceptionDetails));return result.result.value;};
  const wait=async expression=>{for(let i=0;i<200;i++){if(await evaluate(expression))return;await sleep(100);}throw new Error(`Timeout: ${expression}`);};
  await call('Runtime.enable');await call('Page.enable');
  await call('Network.enable');
  await call('Network.setBlockedURLs',{urls:['https://*','http://calculator.*']});
  await call('Page.navigate',{url:`http://127.0.0.1:${port}/tests/commission-browser.html`});
  await wait('Boolean(window.fixtureReady)');
  let checks=0;
  for(const width of [1440,768,390]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:width===390});
    for(const view of ['overview','allocations','settlements','rules']){
      await evaluate(`window.showCommission('${view}')`);
      await sleep(100);
      const overflow=await evaluate('({width:innerWidth,scroll:document.documentElement.scrollWidth})');
      assert.ok(overflow.scroll<=overflow.width+1,`${view} overflow at ${width}: ${JSON.stringify(overflow)}`); checks++;
      if(view==='overview'){
        const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});
        await writeFile(path.join(folder,`overview-${width}.png`),Buffer.from(shot.data,'base64'));
      }
    }
  }
  await evaluate("window.showCommission('allocations')");
  await evaluate("document.querySelector('[data-entry]').click()");
  await wait("Boolean(document.querySelector('dialog')?.textContent.includes('Financial audit trail'))"); checks++;
  await evaluate("document.querySelector('[data-approve]').click()");
  await wait("Boolean(document.querySelector('dialog form'))");
  await evaluate("document.querySelector('dialog [name=amount]').value='1.00';document.querySelector('dialog [type=checkbox]').checked=true;document.querySelector('dialog form').requestSubmit()");
  await wait("window.requests.some(r=>r.path.endsWith('/authorize-action'))");
  assert.equal(await evaluate("window.requests.filter(r=>r.path.endsWith('/approve')).length"),0);checks++;
  acceptConfirmation=true;
  await evaluate("document.querySelector('dialog form').requestSubmit()");
  await wait("window.requests.some(r=>r.path.endsWith('/approve')&&r.method==='POST')");
  const approved=await evaluate("window.requests.find(r=>r.path.endsWith('/approve')&&r.method==='POST').body");
  assert.equal(approved.authorization_token,'synthetic-action-token');assert.equal(approved.amount_decimal,'1.00'); assert.deepEqual(approved.accrual_entry_ids,['synthetic-accrual']); checks++;
  await wait("!document.querySelector('dialog')");
  await evaluate("window.showCommission('settlements')");
  await evaluate("document.querySelector('[data-settlement]').click()");
  await wait("Boolean(document.querySelector('dialog form'))");
  await evaluate("document.querySelector('dialog [name=payment_reference]').value='SYNTHETIC-REF';document.querySelector('dialog [name=payment_method]').value='Manual confirmed transfer';document.querySelector('dialog [name=payment_date]').value='2026-12-01';document.querySelector('dialog [type=checkbox]').checked=true;document.querySelector('dialog form').requestSubmit()");
  await wait("window.requests.some(r=>r.path.endsWith('/record-payment'))");
  const payment=await evaluate("window.requests.find(r=>r.path.endsWith('/record-payment')).body");
  assert.equal(payment.payment_reference,'SYNTHETIC-REF');assert.equal(payment.amount_decimal,undefined);assert.ok(payment.state_token);checks++;
  await wait("!document.querySelector('dialog')");
  await evaluate("window.showCommission('allocations')");
  await evaluate("window.changedFacts=true;document.querySelector('[data-approval]').click()");
  await wait("Boolean(document.querySelector('dialog form'))");
  assert.ok(await evaluate("document.querySelector('dialog').textContent.includes('Facts changed since')"));checks++;
  await evaluate("document.querySelector('dialog').close();window.changedFacts=false");
  await evaluate("window.showCommission('allocations','user')");
  assert.equal(await evaluate("document.querySelectorAll('[data-approval]').length"),0);checks++;
  await evaluate("window.showCommission('allocations')");
  await evaluate("window.failPosts=true;document.querySelector('[data-approval]').click()");
  await wait("Boolean(document.querySelector('dialog form'))");
  await evaluate("document.querySelector('dialog [name=amount]').value='1';document.querySelector('dialog [type=checkbox]').checked=true;document.querySelector('dialog form').requestSubmit()");
  await wait("Boolean(document.querySelector('[data-action-error]')?.textContent.includes('Synthetic stale transaction rejected'))");
  assert.ok(await evaluate("Boolean(document.querySelector('dialog [type=submit]').disabled)"));checks++;
  acceptConfirmation=false;
  await evaluate("document.querySelector('dialog').close();window.failPosts=false;window.showCommission('rules')");
  await wait("Boolean(document.querySelector('[data-settings=employee-test]'))");
  assert.ok(await evaluate("document.body.textContent.includes('Primary Manager, Second Manager')"));checks++;
  assert.equal(await evaluate("Boolean(document.querySelector('[data-add-incentive-rule]'))"),false);checks++;
  await evaluate("document.querySelector('[data-next]').click()");
  await wait("Boolean(document.querySelector('[data-settings=employee-extra]'))");checks++;
  await evaluate("document.querySelector('[data-settings=employee-extra]').click()");
  await wait("Boolean(document.querySelector('[data-slot=second_manager]'))");
  await evaluate("document.querySelector('[data-slot=second_manager]').click()");
  assert.ok(await evaluate("document.querySelector('dialog').textContent.includes('No manager is assigned')"));checks++;
  await evaluate("document.querySelector('dialog').close();const search=document.querySelector('[data-search]');search.value='employee@example.test';search.dispatchEvent(new Event('input',{bubbles:true}))");
  await wait("window.requests.some(r=>r.search.includes('employee%40example.test')) && Boolean(document.querySelector('[data-settings=employee-test]'))");checks++;
  await evaluate("document.querySelector('[data-settings=employee-test]').click()");
  await wait("Boolean(document.querySelector('[data-slot=creator]'))");
  assert.ok(await evaluate("document.querySelector('dialog').textContent.includes('Regional Sales')"));checks++;
  assert.ok(await evaluate("!document.querySelector('dialog [name=net]') && !document.querySelector('dialog [data-projected]')"));checks++;
  assert.ok(await evaluate("document.querySelector('[data-category=chemicals]').textContent.includes('Not configured') && document.querySelector('[data-category=chemicals] [data-setting=rate]').parentElement.hidden"));checks++;
  const captureEditor=async name=>{
    const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    await writeFile(path.join(folder,`${name}.png`),Buffer.from(shot.data,'base64'));
  };
  const assertEditorFits=async width=>{
    const metrics=await evaluate(`(()=>{
      const modal=document.querySelector('.employee-settings-modal');
      const body=modal.querySelector('.modal-body');
      const footer=modal.querySelector('.employee-settings-footer');
      const tabs=modal.querySelector('.employee-settings-tabs');
      const rect=modal.getBoundingClientRect();
      return {width:innerWidth,left:rect.left,right:rect.right,outer:modal.scrollWidth,client:modal.clientWidth,body:body.scrollWidth,bodyClient:body.clientWidth,
        viewportLeft:visualViewport.offsetLeft,viewportRight:visualViewport.offsetLeft+visualViewport.width,
        footer:footer.getBoundingClientRect().bottom,tabs:tabs.getBoundingClientRect().top,height:visualViewport.height+visualViewport.offsetTop,
        button:footer.querySelector('[data-save]').getBoundingClientRect().height};
    })()`);
    assert.ok(metrics.left>=metrics.viewportLeft-1 && metrics.right<=metrics.viewportRight+1 &&
      metrics.outer<=metrics.client+1 && metrics.body<=metrics.bodyClient+1 && metrics.footer<=metrics.height && metrics.tabs>=0 && metrics.button>0,
      `Employee settings overflow at ${width}: ${JSON.stringify(metrics)}`);
    checks++;
  };
  for(const width of [390,1366,1920]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:width===390?844:width===1366?768:1080,deviceScaleFactor:1,mobile:width===390});
    await call('Emulation.setPageScaleFactor',{pageScaleFactor:1});
    await evaluate("window.scrollTo(0,0);document.activeElement?.blur()");
    await sleep(240);
    await assertEditorFits(width);
    if(width===390){
      await captureEditor('employee-incentive-mobile');
      await evaluate("document.querySelector('.employee-settings-modal .modal-body').scrollTop=350");
      await assertEditorFits(width);
      await captureEditor('employee-incentive-mobile-rates');
      await evaluate("document.querySelector('.employee-settings-modal .modal-body').scrollTop=0");
    }
  }
  for(const [slot, name, recipient] of [['creator','creator','Synthetic Employee'],['manager','manager','Primary Manager'],['second_manager','second-manager','Second Manager']]){
    await evaluate(`document.querySelector('[data-slot=${slot}]').click()`);
    assert.ok(await evaluate(`document.querySelector('dialog form').textContent.includes('${recipient}')`));checks++;
    await captureEditor(`employee-incentive-${name}`);
  }
  await evaluate("(()=>{window.delaySegment=true;const segment=document.querySelector('dialog [name=client_type]');segment.value='DEALER';segment.dispatchEvent(new Event('change',{bubbles:true}))})()");
  assert.ok(await evaluate("document.querySelector('dialog [data-save]').disabled"));checks++;
  await wait("document.querySelector('dialog [data-category=mpacks]').textContent.includes('1.5%')");
  await evaluate("window.delaySegment=false");
  await evaluate("(()=>{const rate=document.querySelector('dialog [data-setting=rate]');rate.value='3.5';return rate.checkValidity()})()").then(valid=>assert.equal(valid,false));checks++;
  await evaluate("(()=>{const rate=document.querySelector('dialog [data-setting=rate]');rate.value='2.5';rate.dispatchEvent(new Event('input',{bubbles:true}));})()");
  assert.ok(await evaluate("!document.querySelector('dialog [data-save]').disabled"));checks++;
  await evaluate("document.querySelector('dialog [data-save]').click()");
  await wait("window.savedSettings?.recipient_id==='manager-two' && document.querySelector('dialog [data-category=blankets]').textContent.includes('2.5%')");checks++;
  assert.equal(await evaluate("window.savedSettings.client_type"),"DEALER");checks++;
  await evaluate("window.directoryRequestsBeforeClose=window.requests.filter(r=>r.path.endsWith('/commission-employees')).length;document.querySelector('dialog [data-cancel]').click()");
  await wait("window.requests.filter(r=>r.path.endsWith('/commission-employees')).length>window.directoryRequestsBeforeClose && Boolean(document.querySelector('[data-settings=employee-test]'))");
  await evaluate("document.querySelector('[data-settings=employee-test]').click()");
  await wait("Boolean(document.querySelector('dialog [data-setting=status]'))");
  await evaluate("(()=>{const status=document.querySelector('dialog [data-setting=status]');status.value='DISABLED';status.dispatchEvent(new Event('input',{bubbles:true}));document.querySelector('dialog [data-cancel]').click()})()");
  assert.equal(await evaluate("window.requests.filter(r=>r.path.includes('commission-employees')&&r.method==='PUT').length"),1);checks++;
  await evaluate("document.querySelector('[data-advanced]').click()");
  await wait("Boolean(document.querySelector('[data-add-incentive-rule]'))");
  await evaluate("document.querySelector('[data-add-incentive-rule]').click()");
  await wait("Boolean(document.querySelector('dialog form'))");
  await evaluate("document.querySelector('dialog [name=user_id]').value='employee-test';document.querySelector('dialog [name=rate]').value='3.3'");
  assert.equal(await evaluate("document.querySelector('dialog [name=rate]').checkValidity()"),false);checks++;
  await evaluate("document.querySelector('dialog [name=rate]').value='3.5';document.querySelector('dialog form').requestSubmit()");
  assert.equal(await evaluate("window.requests.filter(r=>r.path.endsWith('incentive-configuration')&&r.method==='PUT').length"),0);checks++;
  acceptConfirmation=true;
  await evaluate("document.querySelector('dialog form').requestSubmit()");
  await wait("window.requests.some(r=>r.path.endsWith('incentive-configuration')&&r.method==='PUT')");
  const config=await evaluate("window.requests.find(r=>r.path.endsWith('incentive-configuration')&&r.method==='PUT').body");
  assert.equal(config.configurations[0].rate,3.5);assert.equal(config.configurations[0].scope,'person');checks++;
  await wait("!document.querySelector('dialog')");
  await evaluate("window.showCommission('allocations')");
  await evaluate("document.querySelector('[name=search]').value='empty';document.querySelector('[data-filters]').requestSubmit()");
  await wait("document.body.textContent.includes('No matching allocations')");checks++;
  await evaluate("window.failReports=true;window.showCommission('overview')");
  assert.ok(await evaluate("document.body.textContent.includes('Current financial information is unavailable')"));checks++;
  await evaluate("window.failReports=false;document.querySelector('[data-retry]').click()");
  await wait("Boolean(document.querySelector('[data-entry]'))");checks++;
  await evaluate("document.querySelector('[data-entry=\"customer-accrual\"]').click()");
  await wait("Boolean(document.querySelector('dialog')?.textContent.includes('Customer payout is blocked'))");
  assert.equal(await evaluate("document.querySelectorAll('dialog [data-approve]').length"),0);checks++;
  const bounds=await evaluate("(()=>{const r=document.querySelector('dialog').getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:innerHeight,width:r.width,viewport:innerWidth}})()");
  assert.ok(bounds.top>=0&&bounds.bottom<=bounds.height+1&&bounds.width<=bounds.viewport);checks++;
  await evaluate("document.querySelector('dialog').close()");
  await wait("!document.querySelector('dialog')");
  await evaluate("document.querySelector('[data-entry=\"synthetic-accrual\"]').click()");
  await wait("Boolean(document.querySelector('[data-reverse]'))");
  await evaluate("document.querySelector('[data-reverse]').click()");
  await wait("Boolean(document.querySelector('dialog form'))");
  await evaluate("document.querySelector('dialog [name=amount]').value='1.00';document.querySelector('dialog [name=reason]').value='Synthetic verified correction';document.querySelector('dialog [type=checkbox]').checked=true;document.querySelector('dialog form').requestSubmit()");
  await wait("window.requests.some(r=>r.path.endsWith('/commission-reversals')&&r.method==='POST')");checks++;
  await wait("!document.querySelector('dialog')");
  await evaluate("window.showCommission('settlements')");
  await evaluate("document.querySelector('[data-settlement]').click()");
  await wait("Boolean(document.querySelector('dialog form'))");
  await evaluate("const op=document.querySelector('dialog [name=operation]');op.value='cancel';op.dispatchEvent(new Event('change'));document.querySelector('dialog [name=reason]').value='Unpaid synthetic reservation';document.querySelector('dialog [type=checkbox]').checked=true;document.querySelector('dialog form').requestSubmit()");
  await wait("window.requests.some(r=>r.path.endsWith('/synthetic-settlement/cancel'))");
  const cancellation=await evaluate("window.requests.find(r=>r.path.endsWith('/synthetic-settlement/cancel')).body");
  assert.equal(cancellation.reason,'Unpaid synthetic reservation');assert.equal(cancellation.payment_reference,undefined);checks++;
  assert.deepEqual(exceptions,[]);
  console.log(`${checks} Chromium responsive/action checks passed. Screenshots: ${folder}`);
}finally{socket?.close();browser.kill();await server.close();}
