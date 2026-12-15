// Real Chromium layout/action checks against isolated synthetic API contracts.
import {createServer} from 'vite';
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const folder=await mkdtemp(path.join(tmpdir(),'moneda-quote-allocation-ui-'));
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
  await call('Page.navigate',{url:`http://127.0.0.1:${port}/tests/quote-allocation-browser.html`});
  await wait('Boolean(window.fixtureReady)');
  const click = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  const show = async (role, mode, failure = false, empty = false) => {
    await evaluate(`window.showQuote(${JSON.stringify(role)}, ${JSON.stringify(mode)}, ${failure}, ${empty})`);
    if (role !== 'user') await click('#quote-allocation-tab');
  };
  const text = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)})?.textContent`);
  const type = (selector, value) => evaluate(`(()=>{const input=document.querySelector(${JSON.stringify(selector)});input.value=${JSON.stringify(value)};input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  const previewValue = (expected) => wait(`document.querySelector('[data-incentive-value]')?.textContent.includes(${JSON.stringify(expected)})`);

  await show('user', 'EDITABLE');
  assert.equal(await evaluate("Boolean(document.querySelector('#quote-allocation-tab'))"), false);
  assert.equal(await evaluate("window.requests.some(r=>r.path.includes('incentive-allocation'))"), false);
  assert.match(await text('.document-items-table'), /Synthetic Blanket/);
  await show('admin', 'EDITABLE');
  await wait("Boolean(document.querySelector('[data-employee] option[value=manager]'))");
  assert.match(await text('[data-status]'), /Editable/);
  assert.match(await text('[data-save-order-rates]'), /Save Quotation Rates/);
  assert.match(await text('[data-employee]'), /Demo Manager/);
  assert.match(await text('.quote-configured-section'), /Configured \/ Quotation Rates \(This Quotation\)/);
  assert.match(await text('.quote-configured-section'), /INACTIVE — QUOTATION STAGE/);
  assert.match(await text('.quote-configured-section'), /indicative.*not accrued or payable/i);
  assert.match(await text('.quote-configured-table tbody'), /Demo Employee.*100\.00.*2\.00.*Total \(Demo Employee\)/s);
  assert.match(await text('.quote-configured-table tbody'), /Demo Manager.*100\.00.*1\.00.*Total \(Demo Manager\)/s);
  assert.equal(await evaluate("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]').value"), "2.00");
  await type('[data-order-rate-user=employee][data-order-rate-category=blankets]', '3');
  await evaluate("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]').dispatchEvent(new Event('change',{bubbles:true}))");
  await wait("document.querySelector('[data-hypothetical-total]')?.textContent.includes('47.00')");
  assert.equal(await evaluate("document.querySelectorAll('[data-recipient]').length"), 1);
  await click('[data-save-order-rates]');
  await wait("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]')?.value==='3.00'");
  assert.equal(await evaluate("window.requests.some(r=>r.path.endsWith('/order-rates') && r.method==='POST')"), true);
  await wait("document.querySelector('[data-order-rate-status]')?.textContent === 'Quotation rates saved'");
  await click('[data-reset-order-user=employee]');
  await wait("document.querySelector('[data-hypothetical-total]')?.textContent.includes('46.00')");
  await click('[data-save-order-rates]');
  await wait("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]')?.value==='2.00'");
  await wait("document.querySelector('[data-page-projection]')?.textContent.includes('46.00')");
  assert.doesNotMatch(await text('[data-employee]'), /Inactive Employee|Demo Admin/);
  assert.equal(await evaluate("window.requests.some(r => r.path.endsWith('/admin/users'))"), false);
  for (let page = 2; page <= 5; page++) {
    await click('[data-employee-next]');
    await wait(`document.querySelector('[data-employee-status]')?.textContent.includes('Page ${page} of 5')`);
  }
  assert.match(await text('[data-employee]'), /Employee 104/);
  await click('[data-employee-prev]');
  await wait("document.querySelector('[data-employee-status]')?.textContent.includes('Page 4 of 5')");
  await type('[data-employee-search]', 'employee 104');
  await wait("Boolean(document.querySelector('[data-employee] option[value=person-104]'))");
  assert.doesNotMatch(await text('[data-employee]'), /Demo Manager/);
  await evaluate("document.querySelector('[data-employee-search]').focus()");
  await type('[data-employee-search]', 'Demo Manager');
  await wait("Boolean(document.querySelector('[data-employee] option[value=manager]'))");
  assert.equal(await evaluate("document.activeElement.matches('[data-employee-search]')"), true);
  assert.match(await text('.quote-allocation-history'), /R1/);
  await click('#quote-details-tab');
  assert.equal(await evaluate("document.querySelector('#quote-details-panel').hidden"), false);
  assert.equal(await evaluate("Boolean(document.querySelector('[data-quotation-current-pdf]'))"), true);
  await click('#quote-allocation-tab');
  await evaluate("const pick=document.querySelector('[data-employee]'); pick.value='manager'; pick.dispatchEvent(new Event('change'))");
  await click('[data-add]');
  assert.equal(await evaluate("document.querySelector('[data-recipient=manager] input[data-rate=blankets]').value"), '1');
  assert.equal(await evaluate("document.querySelector('[data-recipient=manager] input[data-rate=mpacks]').value"), '1.5');
  assert.equal(await evaluate("document.querySelector('[data-recipient=manager] input[data-rate=chemicals]').value"), '0');
  await previewValue('3.00');
  assert.equal(await evaluate("document.querySelectorAll('[data-employee] option[value=manager]').length"), 0);
  await type('[data-recipient="manager"] input', '0');
  await previewValue('2.00');
  await type('[data-recipient="employee"] input', '2.13');
  assert.match(await text('[data-preview-status]'), /0.5%/);
  assert.equal(await evaluate("document.querySelector('[data-save]').disabled"), true);
  await evaluate('window.slowPreview=true');
  await type('[data-recipient="employee"] input', '3');
  await sleep(350);
  await type('[data-recipient="employee"] input', '4');
  await previewValue('4.00');
  await sleep(600);
  assert.match(await text('[data-incentive-value]'), /4.00/);
  await click('[data-recipient="manager"] [data-remove]');
  await wait("!document.querySelector('[data-recipient=manager]') && !document.querySelector('[data-save]').disabled");
  await evaluate("document.querySelector('[data-save]').click(); document.querySelector('[data-save]').click()");
  await wait("document.querySelectorAll('dialog[open]').length===1");
  await click('dialog [data-accept]');
  await wait("document.querySelector('.quote-allocation-history')?.textContent.includes('R4')");
  const saves = await evaluate("window.requests.filter(r=>r.method==='POST' && r.path.endsWith('/incentive-allocation'))");
  assert.equal(saves.length, 1);
  assert.equal(saves[0].data.revision, 3);
  assert.ok(saves[0].data.request_id);
  assert.deepEqual(saves[0].data.recipients, [{ user_id: 'employee', rates: { blankets: '4' } }]);
  assert.match(await text('.quote-allocation-history'), /2% → Blanket: 4%/);
  await click('[data-confirm]');
  await click('dialog [data-accept]');
  await wait("document.querySelector('.quote-allocation-history')?.textContent.includes('Confirmed by Demo Admin')");
  assert.match(await text('[data-status]'), /Editable/);
  await click('[data-reset]');
  await previewValue('2.00');
  await evaluate('window.failSave=true');
  await click('[data-save]');
  await click('dialog [data-accept]');
  await wait("Boolean(document.querySelector('[data-reload]'))");
  assert.match(await text('[role=alert]'), /Reload the latest allocation/);
  await click('[data-reload]');
  await previewValue('4.00');
  await evaluate('window.failPreview=true');
  await type('[data-recipient="employee"] input', '5');
  await wait("document.querySelector('[data-preview-status]').textContent.includes('Preview unavailable')");
  assert.equal(await evaluate("document.querySelector('[data-save]').disabled"), true);

  await show('superadmin', 'LOCKED');
  await wait("document.querySelector('[data-status=LOCKED]')");
  assert.equal(await evaluate("Boolean(document.querySelector('[data-save], [data-confirm], [data-rate]'))"), false);
  assert.match(await text('[data-recipient=former]'), /Former Employee/);
  assert.match(await text('.quote-allocation-history'), /Former Employee/);
  assert.equal(await evaluate("window.requests.some(r => r.path.endsWith('/employees'))"), false);
  assert.match(await text('.quote-allocation-progress'), /Payment Confirmation/);
  assert.match(await text('.quote-allocation-note'), /Locked on/);
  await show('superadmin', 'VOIDED');
  await wait("document.querySelector('[data-status=VOIDED]')");
  assert.match(await text('.quote-allocation-note'), /Order Cancelled.*Demo Admin/);
  assert.equal(await evaluate("Boolean(document.querySelector('[data-save], [data-confirm], [data-reset]'))"), false);
  assert.match(await text('[data-recipient=former]'), /Former Employee/);
  assert.match(await text('.quote-allocation-history'), /Former Employee/);
  assert.match(await text('.quote-allocation-history'), /former-no-lines\s*No calculated lines/);
  assert.equal(await evaluate("window.requests.some(r => r.path.endsWith('/employees'))"), false);
  await show('superadmin', 'EDITABLE', true);
  await wait("Boolean(document.querySelector('[data-retry]'))");
  assert.match(await text('[role=alert]'), /Allocation service unavailable/);
  await evaluate('window.failLoad=false');
  await click('[data-retry]');
  await wait("Boolean(document.querySelector('[data-save]'))");
  await show('superadmin', 'EDITABLE', false, true);
  assert.match(await text('[data-incentive-value]'), /—/);
  assert.match(await text('.quote-allocation-empty'), /No recipients/);
  await wait("document.querySelector('.quote-configured-table tbody')?.textContent.includes('Demo Employee')");
  assert.equal(await evaluate("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]').value"), "2.00");
  assert.equal(await evaluate("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=mpacks]').value"), "2.00");
  assert.equal(await evaluate("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=chemicals]').value"), "0.00");
  assert.match(await text('.quote-allocation-history'), /No revisions saved/);

  await type('[data-order-rate-user=employee][data-order-rate-category=blankets]', '3');
  await evaluate("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]').dispatchEvent(new Event('change',{bubbles:true}))");
  await wait("document.querySelector('[data-hypothetical-total]')?.textContent.includes('47.00')");
  assert.equal(await evaluate("document.querySelectorAll('[data-recipient]').length"), 0);
  await click('[data-save-order-rates]');
  await wait("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]')?.value==='3.00'");
  await evaluate("window.showQuote('admin','EDITABLE',false,true,'q2')");
  await click('#quote-allocation-tab');
  await wait("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]')?.value==='2.00'");
  await evaluate("window.showQuote('admin','EDITABLE',false,true,'q1')");
  await click('#quote-allocation-tab');
  await wait("document.querySelector('[data-order-rate-user=employee][data-order-rate-category=blankets]')?.value==='3.00'");
  await evaluate("const selected=document.querySelector('[data-employee]');selected.value='employee';selected.dispatchEvent(new Event('change'))");
  await click('[data-add]');
  assert.equal(await evaluate("document.querySelector('[data-recipient=employee] input[data-rate=blankets]').value"), "3");

  await evaluate("window.showQuote('admin','EDITABLE',false,true,'q1',true)");
  await click('#quote-allocation-tab');
  await wait("document.querySelector('[data-save-order-rates]')?.textContent === 'Save Order Rates'");
  assert.match(await text('.quote-configured-table thead'), /Rate \(This Order\)/);
  await click('[data-reset-order-all]');
  await wait("!document.querySelector('[data-save-order-rates]')?.disabled");
  await click('[data-save-order-rates]');
  await wait("document.querySelector('[data-order-rate-status]')?.textContent === 'Order rates saved'");
  await evaluate("window.showQuote('admin','EDITABLE',false,true,'q1')");
  await click('#quote-allocation-tab');
  await wait("Boolean(document.querySelector('.quote-configured-table'))");
  await call("Emulation.setPageScaleFactor", {pageScaleFactor: 1});
  for (const [width, height] of [[1366, 768], [1920, 1080], [390, 844]]) {
    await call("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile: width === 390});
    assert.equal(await evaluate('innerWidth'), width);
    await click('#quote-details-tab');
    const layout = await evaluate(`(() => {
      const table = document.querySelector('.quotation-items-detail table');
      const rows = [...table.tBodies[0].rows];
      const headers = [...table.tHead.rows[0].cells];
      const aligned = rows.map(row => [...row.cells].map((cell, index) => {
        const bounds = cell.getBoundingClientRect();
        const heading = headers[index].getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(cell);
        const content = range.getBoundingClientRect();
        return bounds.left === heading.left && bounds.right === heading.right &&
          [cell, headers[index]].every(node => (index < 2 ? ["left", "start"] : ["right"]).includes(getComputedStyle(node).textAlign)) &&
          content.right <= bounds.right && content.left >= bounds.left;
      }));
      const total = document.querySelector('.quotation-grand-total strong');
      const config = rows[0].cells[1];
      const range = document.createRange();
      range.selectNodeContents(config);
      return {aligned, configRects: range.getClientRects().length, total: total.textContent, scroll: document.documentElement.scrollWidth, width: innerWidth, ok:
        range.getClientRects().length > 1 &&
        parseFloat(getComputedStyle(total).fontSize) >= 24 &&
        parseFloat(getComputedStyle(total).fontSize) > parseFloat(getComputedStyle(rows[0].cells[5].firstElementChild).fontSize) &&
        total.textContent.includes('100.00') &&
        document.documentElement.scrollWidth <= innerWidth};
    })()`);
    assert.equal(layout.ok, true, `quotation table and total at ${width}px: ${JSON.stringify(layout)}`);
    await evaluate("document.querySelector('.quotation-items-detail').scrollIntoView()");
    let shot = await call("Page.captureScreenshot", {format: "png"});
    await writeFile(path.join(folder, `quotation-${width}x${height}.png`), Buffer.from(shot.data, "base64"));
    await click('#quote-allocation-tab');
    const footerLayout = await evaluate(`(() => {
      const footer = document.querySelector('.quote-allocation-footer');
      const bounds = footer.getBoundingClientRect();
      const buttons = [...footer.children].map(button => button.getBoundingClientRect());
      return {width: innerWidth, display: getComputedStyle(footer).display, bounds: bounds.toJSON(), buttons: buttons.map(button => button.toJSON()), ok: footer.firstElementChild.textContent === 'Restore Default Recipients' &&
        buttons.length === 3 && buttons.every(button => button.height === buttons[0].height &&
          button.left >= bounds.left && button.right <= bounds.right) &&
        (innerWidth <= 540 ? buttons[0].bottom <= buttons[1].top && buttons[1].bottom <= buttons[2].top :
          buttons.every(button => button.top === buttons[0].top))};
    })()`);
    assert.equal(footerLayout.ok, true, JSON.stringify(footerLayout));
    await evaluate("document.querySelector('.quote-allocation-footer').scrollIntoView({block: 'center'})");
    shot = await call("Page.captureScreenshot", {format: "png"});
    await writeFile(path.join(folder, `footer-${width}x${height}.png`), Buffer.from(shot.data, "base64"));
    assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'), true, `overflow at ${width}px`);
  }
  for (const onOrder of [false, true]) {
    await evaluate(`window.showQuote('superadmin','EDITABLE',false,true,'${onOrder ? "q-order" : "q1"}',${onOrder})`);
    await click('#quote-allocation-tab');
    await wait("document.querySelector('[data-combined-projection]')?.textContent.includes('48.00')");
    const section = '[aria-label="Customer commission"]';
    assert.match(await text(".customer-commission-recipient"), /Synthetic Press Company.*Synthetic Named Bearer/);
    assert.match(await text(section), /Blanket.*EUR 60.00.*1.00%.*EUR 0.60.*Underpacking.*3.50%.*EUR 1.40/);
    assert.match(await text(section), /EUR 2.00/);
    await call("Emulation.setDeviceMetricsOverride", {width: 1366, height: 768, deviceScaleFactor: 1, mobile: false});
    await evaluate(`document.querySelector('${section}').closest('section').scrollIntoView({block:'center'})`);
    const shot = await call("Page.captureScreenshot", {format: "png"});
    await writeFile(path.join(folder, onOrder ? "order-customer-commission.png" : "quotation-customer-commission.png"), Buffer.from(shot.data, "base64"));
  }
  await evaluate("window.showCustomerEditor()");
  const rateValues = await evaluate(`['blankets', 'mpacks', 'chemicals'].map(
    key => document.querySelector('[name=customer_rate_' + key + ']').value)`);
  assert.deepEqual(rateValues, ['1', '3.5', '0']);
  await evaluate("document.querySelector('[name=customer_rate_blankets]').closest('fieldset').scrollIntoView({block:'center'})");
  const editorShot = await call("Page.captureScreenshot", {format: "png"});
  await writeFile(path.join(folder, "customer-category-rates.png"), Buffer.from(editorShot.data, "base64"));
  console.log('Screenshots:', folder);
  assert.deepEqual(exceptions, []);
  console.log('Quotation allocation Chromium smoke and workflow assertions passed.');
} finally {
  if (socket?.readyState === WebSocket.OPEN) socket.close();
  browser.kill();
  await server.close();
}
