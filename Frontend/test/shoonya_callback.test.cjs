const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');

function open(url, file = 'shoonya-callback.html') {
  const html = readFileSync(require('node:path').join(__dirname, '../web/' + file), 'utf8');
  assert.match(html, /name="referrer" content="no-referrer"/);
  const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
  const el = { message: {}, user: {}, code: { hidden: true, value: '' } };
  const clean = [];
  runInNewContext(script, {
    URL, location: new URL(url), history: { replaceState: (...args) => clean.push(args[2]) },
    document: { getElementById: id => el[id] },
  });
  return { ...el, clean };
}

test('local callback displays only the one-time code and clears the URL', () => {
  const page = open('http://127.0.0.1:5173/shoonya-callback.html?code=fake-001&extra=ignored#fragment');
  assert.equal(page.code.hidden, false);
  assert.equal(page.code.value, 'fake-001');
  assert.deepEqual(page.clean, ['/shoonya-callback.html']);
});

test('missing, duplicate, cancellation and nonlocal callbacks do not show a code', () => {
  for (const url of [
    'http://localhost:5173/shoonya-callback.html',
    'http://localhost:5173/shoonya-callback.html?code=one&code=two',
    'http://localhost:5173/shoonya-callback.html?code=one&error=access_denied',
    'https://example.com/shoonya-callback.html?code=one',
  ]) {
    const page = open(url);
    assert.equal(page.code.hidden, true);
    assert.equal(page.code.value, '');
    assert.deepEqual(page.clean, ['/shoonya-callback.html']);
  }
});

test('Dhan reads only tokenId on its local return page', () => {
  const base = 'http://127.0.0.1:5173/dhan-callback.html';
  const accepted = open(base + '?tokenId=fake-dhan-id', 'dhan-callback.html');
  assert.equal(accepted.code.hidden, false);
  assert.equal(accepted.code.value, 'fake-dhan-id');
  assert.deepEqual(accepted.clean, ['/dhan-callback.html']);
  for (const query of ['?code=wrong', '?tokenId=one&tokenId=two', '?tokenId=one&error=denied']) {
    const denied = open(base + query, 'dhan-callback.html');
    assert.equal(denied.code.hidden, true);
    assert.equal(denied.code.value, '');
  }
});


test('AliceBlue displays a local authCode and matched user ID, without retaining the query', () => {
  const base = 'http://127.0.0.1:5173/aliceblue-callback.html';
  const accepted = open(base + '?authCode=fake-alice-code&userId=FIXTURE-100', 'aliceblue-callback.html');
  assert.equal(accepted.code.hidden, false);
  assert.equal(accepted.code.value, 'fake-alice-code');
  assert.equal(accepted.user.textContent, 'Returned user ID: FIXTURE-100');
  assert.deepEqual(accepted.clean, ['/aliceblue-callback.html']);
  for (const query of ['?authCode=one', '?authCode=one&authCode=two&userId=FIXTURE-100', '?authCode=one&userId=one&userId=two', '?authCode=one&userId=fixture&error=denied']) {
    const denied = open(base + query, 'aliceblue-callback.html');
    assert.equal(denied.code.hidden, true);
    assert.equal(denied.code.value, '');
    assert.deepEqual(denied.clean, ['/aliceblue-callback.html']);
  }
  const nonLocal = open('https://example.test/aliceblue-callback.html?authCode=one&userId=fixture', 'aliceblue-callback.html');
  assert.equal(nonLocal.code.hidden, true);
});
