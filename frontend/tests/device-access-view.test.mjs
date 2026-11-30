import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

const source = await readFile(new URL('../src/utils/device-access-view.ts', import.meta.url), 'utf8');
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { deviceAccessView } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);

test('denial shows one actionable explanation and the recorded reason', () => {
  const view = deviceAccessView({ device_status: 'denied', application_access: false, denial_reason: 'Declined from the Moneda approval link.' });
  assert.equal(view.heading, 'Device access denied');
  assert.match(view.message, /reinstate/);
  assert.equal(view.message.split('Recorded reason:').length - 1, 1);
  assert.match(view.message, /Declined from/);
});
test('revocation stays separate from pending approval', () => {
  const view = deviceAccessView({ device_status: 'revoked', application_access: false, revoke_reason: 'Security review' });
  assert.equal(view.heading, 'Device access revoked');
  assert.match(view.message, /Security review/);
});
test('new employee is pending, without false rejection text', () => {
  const view = deviceAccessView({ device_status: 'pending', application_access: false });
  assert.match(view.message, /waiting/);
  assert.doesNotMatch(view.message, /declined|revoked/);
});
test('reinstated device still needs approval', () => {
  assert.match(deviceAccessView({ device_status: 'pending', application_access: false, reinstated_at: 'today' }).message, /reinstated.*waiting/);
});
test('missing binding explains safe recovery without pretending to be approved', () => {
  assert.equal(deviceAccessView({ device_status: 'pending', application_access: false, access_reason: 'device_not_found' }).heading, 'Device registration unavailable');
});
test('missing rejection reason is disclosed honestly', () => {
  assert.match(deviceAccessView({ device_status: 'denied', application_access: false }).message, /No decision reason was recorded/);
});
