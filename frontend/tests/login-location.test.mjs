import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

// Exercise the real collection helper with synthetic browser signals. No GPS,
// provider, fingerprint telemetry or authentication requests leave this test.
const source = await readFile(new URL('../src/auth/login-location.ts', import.meta.url), 'utf8');
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { collectLoginLocation, observeLocationPermission } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
const fingerprint = async () => 'a'.repeat(32);
function browser({ checked = true, error, coords, secure = true, supported = true, permission, permissionQuery } = {}) {
  const checkbox = { checked };
  const status = { textContent: '' };
  const calls = [];
  const help = { hidden: true };
  const retry = { hidden: true, disabled: false };
  const diagnostic = { hidden: true, textContent: '' };
  const section = { isConnected: true, querySelector: (selector) => selector.includes('consent') ? checkbox
    : selector.includes('help') ? help : selector.includes('retry') ? retry : selector.includes('diagnostic') ? diagnostic : status };
  globalThis.window = { isSecureContext: secure, setTimeout, clearTimeout };
  globalThis.document = {};
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: {
    userAgent: 'Synthetic browser',
    permissions: permissionQuery ? { query: permissionQuery } : permission ? { query: async () => permission } : undefined,
    geolocation: supported ? { getCurrentPosition: (ok, fail, options) => {
      calls.push(options);
      if (error) fail({ code: error });
      else ok({ coords: { latitude: 12, longitude: 77, accuracy: 15, ...coords }, timestamp: Date.now() });
    } } : undefined,
  } });
  return { section, checkbox, calls, status, help, retry, diagnostic };
}

test('unchecked consent makes no GPS request', async () => {
  const b = browser({ checked: false });
  await assert.rejects(collectLoginLocation(b.section, fingerprint), /consent/);
  assert.equal(b.calls.length, 0);
});
for (const [code, message] of [[1, /did not grant/], [2, /unavailable/], [3, /timed out/]]) {
  test(`GPS error ${code} blocks evidence submission`, async () => {
    const b = browser({ error: code });
    await assert.rejects(collectLoginLocation(b.section, fingerprint), message);
  });
}
for (const options of [{ secure: false }, { supported: false }]) {
  test(`missing secure GPS support ${JSON.stringify(options)}`, async () => {
    const b = browser(options);
    await assert.rejects(collectLoginLocation(b.section, fingerprint), /HTTPS|does not support/);
  });
}
for (const coords of [{ latitude: 91 }, { longitude: -181 }, { accuracy: 1001 }, { accuracy: NaN }]) {
  test(`invalid/low accuracy reading ${JSON.stringify(coords)}`, async () => {
    const b = browser({ coords });
    await assert.rejects(collectLoginLocation(b.section, fingerprint), /accurate GPS/);
  });
}
test('fresh collection on every attempt and exact geolocation options', async () => {
  const b = browser();
  for (let i = 0; i < 2; i++) {
    const report = await collectLoginLocation(b.section, fingerprint);
    assert.equal(report.location_consent, true);
    assert.equal(report.latitude, 12);
    assert.equal(report.accuracy_meters, 15);
    assert.equal(report.fingerprint, 'a'.repeat(32));
    assert.equal(report.consent_policy_version, '2026-11-27');
  }
  assert.equal(b.calls.length, 2);
  assert.deepEqual(b.calls[0], { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
});
test('fingerprint unavailable blocks login evidence', async () => {
  const b = browser();
  await assert.rejects(collectLoginLocation(b.section, async () => { throw Error('offline'); }), /identification is unavailable/);
});
test('withdrawing consent during collection cancels submission', async () => {
  const b = browser();
  await assert.rejects(collectLoginLocation(b.section, async () => {
    b.checkbox.checked = false;
    return 'a'.repeat(32);
  }), /consent/);
});

for (const state of ['prompt', 'granted']) {
  test(`${state}: native request starts synchronously in the explicit action`, async () => {
    const b = browser({ permission: { state } });
    await observeLocationPermission(b.section);
    const pending = collectLoginLocation(b.section, fingerprint);
    assert.equal(b.calls.length, 1);
    assert.equal(b.status.textContent, 'Requesting your device location...');
    await pending;
    assert.equal(b.status.textContent, 'Location verified. Continuing sign in...');
  });
}
test('an unresolved permission query cannot delay the native request', async () => {
  const b = browser({ permissionQuery: () => new Promise(() => {}) });
  void observeLocationPermission(b.section);
  const pending = collectLoginLocation(b.section, fingerprint);
  assert.equal(b.calls.length, 1);
  await pending;
});
test('denied: no repeated native requests, show instructions and Retry', async () => {
  const permission = { state: 'denied' };
  const b = browser({ permission });
  await observeLocationPermission(b.section);
  assert.equal(b.status.textContent, '');
  await assert.rejects(collectLoginLocation(b.section, fingerprint), /Location access is blocked/);
  assert.equal(b.calls.length, 0);
  assert.equal(b.help.hidden, false);
  assert.equal(b.retry.hidden, false);
  // PermissionStatus.state is live after the user changes Chrome settings.
  permission.state = 'prompt';
  await collectLoginLocation(b.section, fingerprint);
  assert.equal(b.calls.length, 1);
});
test('Permissions API unsupported still requests native GPS', async () => {
  const b = browser({ permissionQuery: async () => { throw new TypeError('unsupported'); } });
  await observeLocationPermission(b.section);
  await collectLoginLocation(b.section, fingerprint);
  assert.equal(b.calls.length, 1);
});
test('Ask plus native code 1 does not falsely claim site permission was permanently blocked', async () => {
  const b = browser({ permission: { state: 'prompt' }, error: 1 });
  await observeLocationPermission(b.section);
  await assert.rejects(collectLoginLocation(b.section, fingerprint), /OS Location services/);
  assert.equal(b.calls.length, 1);
});
test('Permissions-Policy denial is reported separately', async () => {
  const b = browser({ error: 1 });
  globalThis.document.permissionsPolicy = { allowsFeature: () => false };
  await assert.rejects(collectLoginLocation(b.section, fingerprint), /Permissions-Policy/);
  assert.equal(b.calls.length, 0);
  assert.match(b.diagnostic.textContent, /Page policy: blocked/);
});

test('legacy Chrome featurePolicy is diagnosed before a blocked request', async () => {
  const b = browser();
  globalThis.document.featurePolicy = { allowsFeature: () => false };
  await assert.rejects(collectLoginLocation(b.section, fingerprint), /Permissions-Policy/);
  assert.equal(b.calls.length, 0);
});
