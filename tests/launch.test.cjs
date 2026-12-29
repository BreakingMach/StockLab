const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '../launch.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

async function exercise(respond) {
  let now = 0;
  let calls = 0;
  const destinations = [];
  const elements = Object.fromEntries(['status', 'progress', 'retry'].map(id => [
    id, { textContent: '', hidden: false, addEventListener() {} }
  ]));
  vm.runInNewContext(script, {
    AbortController,
    document: { getElementById: id => elements[id] },
    performance: { now: () => now },
    fetch: async (url, options) => {
      assert.equal(url, 'https://stocklab-qf07.onrender.com/health');
      assert.equal(options.credentials, 'omit');
      assert.equal(options.cache, 'no-store');
      return respond(++calls);
    },
    location: { replace: url => destinations.push(url) },
    setTimeout: (fn, delay) => {
      const timer = { cancelled: false };
      if (delay <= 4000) queueMicrotask(() => {
        if (!timer.cancelled) { now += delay; fn(); }
      });
      return timer;
    },
    clearTimeout: timer => { timer.cancelled = true; },
  });
  await new Promise(resolve => setImmediate(resolve));
  return { calls, destinations, elements, now };
}

test('gateway errors and loading pages do not open the terminal; ready JSON does', async () => {
  const result = await exercise(attempt => {
    if (attempt === 1) return { ok: false, status: 502 };
    if (attempt === 2) return { ok: true, json: async () => { throw new SyntaxError(); } };
    if (attempt === 3) return { ok: true, json: async () => ({ status: 'ok', model_loaded: false }) };
    return { ok: true, json: async () => ({ status: 'ok', model_loaded: true }) };
  });
  assert.equal(result.calls, 4);
  assert.deepEqual(result.destinations, ['https://stocklab-qf07.onrender.com/']);
});

test('network failures stop once the two-minute budget is exhausted', async () => {
  const result = await exercise(() => { throw new TypeError('network unavailable'); });
  assert.equal(result.destinations.length, 0);
  assert.equal(result.elements.retry.hidden, false);
  assert.equal(result.elements.progress.hidden, true);
  assert.match(result.elements.status.textContent, /longer than expected/);
  assert.equal(result.now, 120000);
  assert.equal(result.calls, 30);
});
