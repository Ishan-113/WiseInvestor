const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const nearby = path.join(__dirname, "nifty-paper.js");
const scriptPath = fs.existsSync(nearby) ? nearby : path.join(__dirname, "../../static/js/nifty-paper.js");
const script = fs.readFileSync(scriptPath, "utf8");
const flush = () => new Promise(setImmediate);
const response = (status, retryAfter = null, type = "basic") =>
    ({ status, type, headers: { get: () => retryAfter } });

function harness(results) {
    let timerId = 0;
    let requests = 0;
    let reloads = 0;
    let submit;
    let current = 0;
    let maxOutstanding = 0;
    const timers = new Map();
    const status = { textContent: "" };
    const form = {
        getAttribute: attr => attr === "action" ? "/nifty/" : null,
        addEventListener: (name, handler) => { assert.equal(name, "submit"); submit = handler; },
    };
    class FormData {
        constructor(actual) { assert.equal(actual, form); }
        set(key, value) { assert.deepEqual([key, value], ["action", "observe"]); }
    }
    const context = {
        document: { getElementById: id => id === "nifty-observe" ? form : status },
        FormData,
        fetch: async (url, options) => {
            assert.equal(url, "/nifty/");
            assert.equal(options.method, "POST");
            assert.equal(options.redirect, "manual");
            assert.equal(options.credentials, "same-origin");
            current++;
            maxOutstanding = Math.max(current, maxOutstanding);
            try {
                const result = results[requests++];
                if (result instanceof Error) throw result;
                return await result;
            } finally {
                current--;
            }
        },
        window: {
            setTimeout: (cb, delay) => {
                timers.set(++timerId, { cb, delay });
                return timerId;
            },
            clearTimeout: id => timers.delete(id),
            location: { reload: () => { reloads++; } },
        },
    };
    vm.runInNewContext(script, context);
    return {
        status, timers, get requests() { return requests; }, get reloads() { return reloads; },
        get maxOutstanding() { return maxOutstanding; },
        submit: () => submit(),
        async tick(delay) {
            assert.equal(timers.size, 1);
            const [[id, timer]] = timers.entries();
            assert.equal(timer.delay, delay);
            timers.delete(id);
            timer.cb();
            await flush();
        },
    };
}

test("network failure retries then reloads only after acknowledgement", async () => {
    const h = harness([new Error("offline"), response(204)]);
    await h.tick(13000);
    assert.match(h.status.textContent, /Retrying in 13s \(1\/3\)/);
    assert.equal(h.reloads, 0);
    await h.tick(13000);
    assert.equal(h.requests, 2);
    assert.equal(h.reloads, 1);
    assert.equal(h.timers.size, 0);
    assert.equal(h.maxOutstanding, 1);
});

test("HTTP 403 and opaque authentication redirects stop with visible status", async () => {
    for (const result of [response(403), response(401), response(0, null, "opaqueredirect"), response(302)]) {
        const h = harness([result]);
        await h.tick(13000);
        assert.match(h.status.textContent, /sign in again/);
        assert.equal(h.timers.size, 0);
        assert.equal(h.requests, 1);
        assert.equal(h.reloads, 0);
    }
});

test("429 honors Retry-After; 5xx uses bounded exponential retry", async () => {
    const h = harness([response(429, "20"), response(503), response(204)]);
    await h.tick(13000);
    assert.match(h.status.textContent, /20s/);
    await h.tick(20000);
    assert.match(h.status.textContent, /26s/);
    await h.tick(26000);
    assert.equal(h.reloads, 1);
    assert.equal(h.requests, 3);
    assert.equal(h.timers.size, 0);
    assert.equal(h.maxOutstanding, 1);
});

test("four failed requests exhaust three retries without tight loops", async () => {
    const h = harness([response(500), response(502), response(503), response(504)]);
    await h.tick(13000);
    await h.tick(13000);
    await h.tick(26000);
    await h.tick(52000);
    assert.match(h.status.textContent, /interrupted after retries/);
    assert.equal(h.requests, 4);
    assert.equal(h.reloads, 0);
    assert.equal(h.timers.size, 0);
});

test("long server backoff is not ignored; no premature retry", async () => {
    const h = harness([response(429, "120")]);
    await h.tick(13000);
    assert.match(h.status.textContent, /server backoff/);
    assert.equal(h.timers.size, 0);
    assert.equal(h.requests, 1);
});

test("operator Stop cancels pending retry and suppresses reload from in-flight poll", async () => {
    const h = harness([new Error("offline")]);
    await h.tick(13000);
    assert.equal(h.timers.size, 1);
    h.submit();
    assert.equal(h.timers.size, 0);
    assert.match(h.status.textContent, /Stopping/);

    let resolve;
    const pending = new Promise(r => { resolve = r; });
    const h2 = harness([pending]);
    await h2.tick(13000);
    assert.equal(h2.requests, 1);
    assert.equal(h2.timers.size, 0);
    h2.submit();
    resolve(response(204));
    await flush();
    assert.equal(h2.reloads, 0);
    assert.equal(h2.timers.size, 0);
});
