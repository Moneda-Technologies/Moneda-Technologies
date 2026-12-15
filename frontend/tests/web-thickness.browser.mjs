// Real Chromium layout/action checks against isolated synthetic API contracts.
import {createServer} from 'vite';
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const folder=await mkdtemp(path.join(tmpdir(),'moneda-web-thickness-'));
const executable=process.env.COMMISSION_TEST_CHROME || path.join(process.env.LOCALAPPDATA,'ms-playwright/chromium-1254/chrome-win64/chrome.exe');
const source = `
from conftest import app, authenticated
from flask import Response, request
from pathlib import Path
from app.services.seed import sync_blanket_catalog
from app.communication.email import RecordingEmailProvider
from werkzeug.serving import make_server

fixture = app.__wrapped__()
application = next(fixture)
application.extensions["email_provider"] = RecordingEmailProvider()
client = authenticated.__wrapped__(application.test_client())
store = application.extensions["store"]
for model in ("g3", "g8"):
    key = f"mtech_web_x_press_{model}"
    row = store.find_one("products", {"_id": key})
    pricing = dict(row["pricing"], price=None, variant_prices={})
    pricing.pop("manage_by_thickness")
    store.update_one("products", {"_id": key}, {"pricing": pricing, "pricing_status": "pending"})

def adapter(environ, start_response):
    if environ["PATH_INFO"] == "/api/test/migrate-legacy-thickness" and environ["REQUEST_METHOD"] == "POST":
        sync_blanket_catalog(store, Path(application.config["DATA_DIRECTORY"]))
        return Response(status=204)(environ, start_response)
    with application.request_context(environ):
        response = client.open(request.full_path, method=request.method,
                               data=request.get_data(), content_type=request.content_type)
    return response(environ, start_response)
server = make_server("127.0.0.1", 0, adapter)
print(server.server_port, flush=True)
server.serve_forever()
`;
const backend = spawn(process.env.PYTHON || "python", ["-c", source], {
  cwd: "../backend/tests", windowsHide: true, stdio: ["ignore", "pipe", "inherit"],
});
const backendPort = await new Promise((resolve, reject) => {
  backend.stdout.once("data", data => resolve(Number(String(data).trim())));
  backend.once("error", reject);
  backend.once("exit", code => reject(new Error(`Isolated API exited with code ${code}`)));
});
assert.ok(backendPort);
const server = await createServer({
  root: path.resolve('.'),
  server: {host: '127.0.0.1', port: 0, strictPort: false, proxy: {"/api": `http://127.0.0.1:${backendPort}`}},
});
await server.listen();
const port=server.httpServer.address().port;
const browser=spawn(executable,['--headless=new','--disable-gpu','--no-first-run','--disable-background-networking','--disable-component-update','--disable-sync','--remote-debugging-port=0',`--user-data-dir=${folder}`,'about:blank'],{windowsHide:true,stdio:'ignore'});
let socket; const pending=new Map(); let sequence=0; const exceptions=[]; let acceptConfirmation=true;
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
  await call('Emulation.setDeviceMetricsOverride', {width: 1600, height: 900, deviceScaleFactor: 1, mobile: false});
  await call('Emulation.setPageScaleFactor', {pageScaleFactor: 1});
  const url = `http://127.0.0.1:${port}/tests/web-thickness-browser.html?account_type=DEALER&category=blankets`;
  const screenshot = async (name, count) => {
    const clip = await evaluate(`(() => {
      const rows = [...document.querySelectorAll('[data-edit-price^=mtech_web_x_press]')].map(button => button.closest('tr'));
      if (rows.length !== ${count}) throw Error('Unexpected screenshot row count');
      rows[0].scrollIntoView({block: 'center'});
      const first = rows[0].getBoundingClientRect();
      const last = rows.at(-1).getBoundingClientRect();
      return {x: first.left + scrollX, y: first.top + scrollY, width: first.width, height: last.bottom - first.top, scale: 1};
    })()`);
    const image = await call('Page.captureScreenshot', {format: 'png', clip, captureBeyondViewport: true});
    await writeFile(path.join(folder, name), Buffer.from(image.data, 'base64'));
  };
  await call('Page.navigate', {url});
  await wait("document.querySelectorAll('[data-edit-price^=mtech_web_x_press]').length === 2");
  await screenshot('before-legacy.png', 2);
  assert.equal((await fetch(`http://127.0.0.1:${port}/api/test/migrate-legacy-thickness`, {method:'POST'})).status, 204);
  await call('Page.reload');
  await wait("Boolean(document.querySelector('[data-edit-price^=mtech_web_x_press]'))");
  const rows = () => evaluate(`[...document.querySelectorAll('[data-edit-price^=mtech_web_x_press]')]
    .map(button => [button.dataset.editPrice, button.closest('tr').textContent])`);
  const expected = [
    ['g3:109:1.7', '109', '1.70', '70.00'], ['g3:110:1.96', '110', '1.96', '70.00'],
    ['g8:109:1.93', '109', '1.93', '79.00'], ['g8:110:1.96', '110', '1.96', '79.00'],
  ];
  const initial = await rows();
  assert.equal(initial.length, 4);
  for (const [suffix, article, thickness, price] of expected) {
    const row = initial.find(([id]) => id.endsWith(suffix));
    assert.ok(row?.[1].includes(`Art. ${article}`) && row[1].includes(`\u00b7 ${thickness} mm`) && row[1].includes(`\u20ac${price}`));
  }
  const click = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  const set = (selector, value) => evaluate(`(() => {
    const control = document.querySelector(${JSON.stringify(selector)});
    control.value = ${JSON.stringify(value)};
    control.dispatchEvent(new Event('input', {bubbles:true}));
    control.dispatchEvent(new Event('change', {bubbles:true}));
  })()`);
  assert.equal(await evaluate("document.querySelectorAll('[data-price-history^=mtech_web_x_press]').length"), 4);
  await screenshot('after-configured.png', 4);
  const cases = [['mtech_web_x_press_g3:109:1.7', '73.00'], ['mtech_web_x_press_g8:109:1.93', '84.00']];
  for (const [targetId, price] of cases) {
    const before = await rows();
    await click(`[data-edit-price="${targetId}"]`);
    await set('dialog input[name=price_eur]', price);
    await click('dialog button[type=submit]');
    await wait(`document.querySelector('[data-edit-price="${targetId}"]')?.closest('tr').textContent.includes('\u20ac${price}')`);
    assert.deepEqual((await rows()).filter(([id]) => id !== targetId), before.filter(([id]) => id !== targetId));
    for (const [id] of before) {
      await click(`[data-price-history="${id}"]`);
      const edit = cases.slice(0, cases.findIndex(([key]) => key === targetId) + 1).find(([key]) => key === id);
      if (edit) {
        await wait(`document.querySelector('dialog[open] .price-history-table')?.textContent.includes('${edit[1]}')`);
        assert.equal(await evaluate("document.querySelectorAll('dialog[open] .price-history-table tbody tr').length"), 1);
      } else {
        await wait("document.querySelector('dialog[open]')?.textContent.includes('No price changes yet')");
      }
      await evaluate("document.querySelector('dialog[open]').close()");
    }
  }
  await screenshot('after-independent-edits.png', 4);
  await evaluate("window.showCalculator()");
  await set('.subcategory-select', 'all');
  for (const [model, checks] of [['g3', [['1.7','73.00'],['1.96','70.00']]], ['g8', [['1.93','84.00'],['1.96','79.00']]]]) {
    await set('.product-combobox', `Web X Press ${model.toUpperCase()}`);
    await wait(`Boolean(document.querySelector('[data-product-id=mtech_web_x_press_${model}]'))`);
    await evaluate(`document.querySelector('[data-product-id=mtech_web_x_press_${model}]')
      .dispatchEvent(new MouseEvent("mousedown", {bubbles:true, cancelable:true}))`);
    await click('[data-configure-product]');
    await set('[name=format_type]', 'cut_format');
    await set('[name=width]', '1600');
    await set('[name=length]', '625');
    for (const [thickness, price] of checks) {
      await set('[name=thickness_mm]', thickness);
      await wait(`window.previewResults.some(result => result.model.endsWith('${model}') &&
        Number(result.thickness) === Number('${thickness}') && result.rate === Number('${price}'))`);
      await wait(`document.querySelector('.live-price-total')?.textContent.includes('${price}')`);
    }
  }
  assert.deepEqual(exceptions, []);
  console.log('Screenshots:', folder);
  console.log('Chromium price-list rows, isolated edit/history and calculator workflow passed.');
} finally {
  if (socket?.readyState === WebSocket.OPEN) socket.close();
  browser.kill();
  await server.close();
  backend.kill();
}
