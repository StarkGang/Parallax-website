/* Regression lock for the toast frame.
 *
 * The frame is a fixed rectangle in the bottom-right corner of every page,
 * mounted whether or not a toast is showing. Twice now the corner went dead
 * because that rectangle took the pointer: the developer credit at 1388,965
 * and the registration "Review & save configuration" button were both
 * unreachable while the browser reported the frame as the element at their
 * centre. These assertions are cheap and they fail loudly instead.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('./ToastStack.css', import.meta.url), 'utf8')
  .replace(/\/\*[\s\S]*?\*\//g, '');
const jsx = readFileSync(new URL('./ToastStack.jsx', import.meta.url), 'utf8');

const ruleBody = (selector) => {
  const start = css.indexOf(`${selector} {`);
  assert.notEqual(start, -1, `${selector} rule missing`);
  const open = css.indexOf('{', start);
  return css.slice(open + 1, css.indexOf('}', open));
};

test('the toast frame never takes the pointer', () => {
  assert.match(ruleBody('.tst'), /pointer-events:\s*none/);
});

test('the cards do take the pointer', () => {
  assert.match(ruleBody('.tst-toast'), /pointer-events:\s*auto/);
});

test('an empty stack reserves no box', () => {
  assert.match(jsx, /stack\.length === 0 \? 0/);
});

test('the frame is checked at runtime in dev', () => {
  assert.match(jsx, /pointer-events is/);
});
