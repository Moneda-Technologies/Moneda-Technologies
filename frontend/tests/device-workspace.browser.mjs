// Isolated rendered-browser regression. All API traffic is fulfilled locally;
// this never sends a login, notification decision, email or database request.
// Set MONEDA_PLAYWRIGHT_MODULE to an installed playwright-core ESM entrypoint.
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile, mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

if (!process.env.MONEDA_PLAYWRIGHT_MODULE) throw new Error('Set MONEDA_PLAYWRIGHT_MODULE to the installed playwright-core entrypoint.');
const { chromium } = await import(pathToFileURL(process.env.MONEDA_PLAYWRIGHT_MODULE).href);
const dist = resolve(dirname(fileURLToPath(import.meta.url)), '../dist');
const artifacts = await mkdtemp(join(tmpdir(), 'moneda-device-ui-'));
const server = createServer(async (req, res) => {
  try {
    const pathname = new URL(req.url, 'http://localhost').pathname;
    let file = resolve(dist, '.' + decodeURIComponent(pathname));
    if (!file.startsWith(dist + '\\') && !file.startsWith(dist + '/') && file !== dist) { res.writeHead(403).end(); return; }
    if (!extname(file)) file = join(dist, 'index.html');
    const bytes = await readFile(file);
    res.writeHead(200, { 'Content-Type': ({ '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.svg': 'image/svg+xml' })[extname(file)] || 'application/octet-stream',
      'Permissions-Policy': 'camera=(), microphone=(), geolocation=(self)' });
    res.end(bytes);
  } catch { res.writeHead(404).end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ headless: true });
const results = [];
try {
  for (const width of [1440, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const now = new Date().toISOString();
    let role = 'superadmin';
    let decisions = 0;
    const limitChanges = [];
    const users = [
      { _id: 'reviewer', name: 'Admin', role_id: 'superadmin', device_limit: 2, active: true, email: 'admin@example.invalid', device_counts: { active: 0, limit: 2 } },
      { _id: 'employee', name: 'Employee A', role_id: 'user', device_limit: 3, active: true, email: 'employee@example.invalid', device_counts: { active: 1, limit: 3 } },
      { _id: 'super2', name: 'Athul Nair', role_id: 'superadmin', device_limit: 5, active: true, email: 'athul@example.invalid', device_counts: { active: 3, limit: 5 } },
      { _id: 'manager', name: 'Sales Manager', role_id: 'manager', device_limit: 2, active: true, email: 'manager@example.invalid', device_counts: { active: 1, limit: 2 } },
    ];
    const devices = [
      { device_id: 'DVC-A', device_name: 'Chrome on Windows', device_display_name: 'Office Laptop', declared_device_type: 'Laptop', device_status: 'approved', active: true, public_ip: '8.8.8.8', sessions: [{ _id: 'session-a' }] },
      { device_id: 'DVC-B', device_name: 'Firefox on Windows', device_display_name: 'New Laptop', declared_device_type: 'Laptop', device_status: 'pending', active: false, public_ip: '1.1.1.1', approval_request_id: 'request-b', sessions: [] },
      { device_id: 'DVC-C', device_name: 'Safari on iOS', device_display_name: 'Old Phone', declared_device_type: 'Mobile phone', device_status: 'revoked', active: false, public_ip: null, sessions: [] },
    ].map(d => ({ ...d, browser_name: d.device_id === 'DVC-B' ? 'Firefox' : 'Chrome', os_name: 'Windows', registered_at: now, last_login_at: now,
      history: [], session_history: [], login_events: [{ login_timestamp: now, ip_address: '9.9.9.9' }], location: { label: 'Synthetic region' } }));
    devices[2].history.push({ action: 'DEVICE_LOGIN_ATTEMPT', timestamp: '2020-01-01T00:00:00Z', ip_address: '8.8.4.4', browser_name: 'Historical browser' });
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== base) { await route.abort(); return; }
      if (!url.pathname.startsWith('/api/')) { await route.continue(); return; }
      const path = url.pathname.replace('/api/v1', '');
      let data = {};
      if (path === '/config') data = { brand_name: 'Moneda Technologies', brand_logo_path: '/brand/image.png', demo_mode: false, master_currency: 'EUR' };
      else if (path === '/me') data = { csrf_token: 'synthetic-csrf', user: { _id: 'reviewer', name: 'Synthetic Reviewer', role_id: role, permissions: [] }, customers: [], device_access: { application_access: true }, application_access: true };
      else if (path === '/admin/users') data = { items: users, total: users.length, manager_options: [] };
      else if (path === '/admin/user-role-options') data = { items: [{ _id: 'superadmin', display_name: 'Superadmin' }, { _id: 'manager', display_name: 'Manager' }, { _id: 'user', display_name: 'User' }], total: 3 };
      else if (path === '/customers') data = { items: [], total: 0 };
      else if (path === '/device-management/policy') {
        const payload = route.request().postDataJSON();
        assert.equal(route.request().headers()['x-csrf-token'], 'synthetic-csrf');
        const user = users.find(user => user._id === payload.user_id);
        assert.ok(user && user._id !== 'reviewer');
        if (user.device_counts.active > payload.device_limit) assert.equal(payload.confirmed, true);
        user.device_limit = payload.device_limit; user.device_counts.limit = payload.device_limit;
        user.device_counts.active = Math.min(user.device_counts.active, payload.device_limit);
        limitChanges.push(payload); data = { user_id: user._id, device_limit: user.device_limit };
      }
      else if (path === '/device-management') data = { csrf_token: 'synthetic-csrf', can_view_gps: role === 'superadmin' || role === 'admin', items: devices, active_count: 1, limit: 1, current_session_id: 'current',
        policy: { minimum: 1, maximum: 5 }, user: { _id: role === 'superadmin' ? 'employee' : 'reviewer', name: 'Synthetic Employee', email: 'employee@example.invalid', device_limit: 1 },
        users: [{ _id: 'employee', name: 'Synthetic Employee', email: 'employee@example.invalid' }, { _id: 'reviewer', name: 'Synthetic Reviewer', email: 'reviewer@example.invalid' }] };
      else if (path.endsWith('/decision')) {
        assert.equal(route.request().method(), 'POST');
        assert.equal(route.request().headers()['x-csrf-token'], 'synthetic-csrf');
        const payload = route.request().postDataJSON();
        assert.equal(payload.action, 'approve'); assert.equal(payload.approval_id, 'request-b');
        decisions++; devices[0].active = false; devices[1].active = true; devices[1].device_status = 'approved';
      } else if (path === '/notifications') data = { items: [{ _id: 'notice-b', type: 'device_approval_required', title: 'New device approval required', message: 'Synthetic Employee', device_id: 'DVC-B', target_user_id: 'employee', read: false }], total: 1, unread: 1 };
      else if (path === '/exchange-rates') data = { base: 'EUR', rates: { EUR: 1, USD: 1.1, INR: 90 }, status: 'latest', fetched_at: now };
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ success: true, data, errors: [] }) });
    });
    await page.goto(`${base}/login-devices?user_id=employee`);
    await page.getByRole('heading', { name: '1 / 1 active devices' }).waitFor();
    assert.equal(await page.locator('[data-row]').count(), 1);
    await page.locator('#notification-button').click();
    await page.locator('[data-notification-id="notice-b"]').click();
    assert.equal(decisions, 0, 'Reviewing a notification/device must never decide access');
    const detail = page.getByRole('dialog', { name: 'Device access details' });
    await detail.waitFor();
    const bounds = await detail.boundingBox();
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width + 1);
    assert.match(await detail.innerText(), /New Laptop/);
    assert.match(await detail.innerText(), /employee@example.invalid/);
    await page.screenshot({ path: join(artifacts, `approval-${width}.png`), fullPage: true });
    await detail.getByRole('button', { name: 'Approve', exact: true }).click();
    assert.equal(decisions, 0, 'Decision requires the separate confirmation step');
    await page.getByRole('dialog', { name: 'Confirm device decision' }).getByRole('button', { name: 'Confirm approve' }).click();
    await page.waitForFunction(() => !document.querySelector('dialog[open]'));
    assert.equal(decisions, 1);
    await page.getByRole('button', { name: 'Active Devices', exact: true }).click();
    await page.locator('[data-row="DVC-B"]').waitFor();
    assert.equal(await page.locator('[data-row]').count(), 1);
    await page.getByRole('button', { name: 'Device History', exact: true }).click();
    assert.equal(await page.locator('[data-row]').count(), 3);
    await page.locator('input[name="ip"]').fill('9.9.9.9');
    assert.equal(await page.locator('[data-row]:visible').count(), 3, 'IP filter uses recorded event IP');
    await page.locator('input[name="ip"]').fill('8.8.8.8');
    assert.equal(await page.locator('[data-row]:visible').count(), 0, 'Current IP cannot be assigned to an older event');
    await page.locator('input[name="ip"]').fill('8.8.4.4');
    assert.equal(await page.locator('[data-row]:visible').count(), 1, 'Retained non-GPS history remains searchable after a location report expires');
    await page.locator('input[name="ip"]').fill('');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, 'Tables scroll within their container, not the entire page');
    await page.screenshot({ path: join(artifacts, `history-${width}.png`), fullPage: true });
    await page.getByRole('button', { name: 'Device Policy', exact: true }).click();
    await page.locator('form[data-limit]').waitFor();
    assert.equal(await page.locator('form[data-policy]').count(), 0, 'Role-default configuration is removed');
    await page.goto(`${base}/users`);
    await page.locator('[data-user-device-limit="employee"]').waitFor();
    assert.equal(await page.locator('[data-user-device-limit="reviewer"]').isDisabled(), true);
    assert.equal(await page.locator('[data-user-device-limit="super2"]').inputValue(), '5');
    await page.locator('[data-user-device-limit="employee"]').selectOption('4');
    await page.waitForFunction(() => document.querySelector('[data-user-device-limit="employee"]')?.disabled === false);
    assert.equal(limitChanges.length, 1);
    assert.match(await page.locator('tbody').innerText(), /1 \/ 4 active devices/);
    assert.ok(await page.locator('tbody tr').first().evaluate(el => el.getBoundingClientRect().height) < 160, 'User rows remain readable on narrow screens');
    await page.screenshot({ path: join(artifacts, `users-individual-limits-${width}.png`), fullPage: true, animations: 'disabled' });
    page.once('dialog', dialog => dialog.dismiss());
    await page.locator('[data-user-device-limit="super2"]').selectOption('1');
    assert.equal(limitChanges.length, 1, 'Cancelling a decrease sends no mutation');
    assert.equal(await page.locator('[data-user-device-limit="super2"]').inputValue(), '5');
    page.once('dialog', dialog => dialog.accept());
    await page.locator('[data-user-device-limit="super2"]').selectOption('1');
    await page.waitForFunction(() => document.querySelector('[data-user-device-limit="super2"]')?.disabled === false);
    assert.equal(limitChanges.length, 2);
    for (role of ['admin', 'user']) {
      if (role === 'admin') {
        await page.goto(`${base}/users`);
        await page.locator('[data-user-device-limit="employee"]').waitFor();
        assert.equal(await page.locator('[data-user-device-limit="employee"]').isDisabled(), true);
      }
      await page.goto(`${base}/my-devices`);
      await page.getByRole('heading', { name: '1 / 1 active devices' }).waitFor();
      await page.getByRole('button', { name: 'Device Policy', exact: true }).click();
      assert.equal(await page.locator('[data-policy], [data-limit]').count(), 0);
    }
    assert.deepEqual(errors, []);
    results.push({ width, active_history_separation: true, explicit_csrf_decision: true, historical_ip_filter: true, own_device_roles: ['admin', 'user'], page_errors: 0 });
    await context.close();
  }
  console.log(JSON.stringify({ passed: results.length, results, artifacts }, null, 2));
} finally {
  await browser.close();
  await new Promise(resolve => server.close(resolve));
}
