import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';
const source = await readFile(new URL('../src/utils/commission-display.ts', import.meta.url), 'utf8');
const output = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText;
const {exactMoney,reasonLabel,financialLabel,reviewMoney} = await import(`data:text/javascript;base64,${Buffer.from(output).toString('base64')}`);
test('exact large amounts retain every digit without floating point',()=> assert.equal(exactMoney('123456789012345678901234567890.01','EUR'),'EUR 123,456,789,012,345,678,901,234,567,890.01'));
test('signed amounts and original fractional precision remain visible',()=> {assert.equal(exactMoney('-0.01','USD'),'USD -0.01');assert.equal(exactMoney('12.3450','EUR'),'EUR 12.3450');});
test('uncertain numeric observations are never called exact',()=> {for(const value of [12.3,null,undefined,'NaN','1e3'])assert.equal(exactMoney(value),'Unverified precision');});
test('currency remains explicit and separate',()=> {assert.equal(exactMoney('1','EUR'),'EUR 1.00');assert.equal(exactMoney('1','USD'),'USD 1.00');});
test('customer payout denial is explained without changing eligibility',()=> assert.match(reasonLabel('CUSTOMER_BENEFICIARY_UNVERIFIED'),/blocked.*verified/));
test('financial labels preserve partial states and recovery',()=> {assert.equal(financialLabel('PARTIALLY_SETTLED'),'Partially settled');assert.equal(financialLabel('RECOVERY_OBLIGATION'),'Recovery obligation');});

test('review balances never render missing evidence as zero',()=> {for(const value of [null,undefined,'NaN',true]) assert.equal(reviewMoney(value),'Review required');});
test('explicit zero and valid observed balances retain their values',()=> {assert.equal(reviewMoney(0),'EUR 0.00');assert.equal(reviewMoney('12.50','EUR'),'EUR 12.50');});
test('quarantine overrides a numeric observation for banking display',()=> assert.equal(reviewMoney('12.50','EUR',true),'Review required'));
