const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "../../static/js/workbench.js"), "utf8");
const start = source.indexOf("  const entryDefaults = new WeakMap();");
const end = source.indexOf("  // Hydrate initial instrument metadata", start);
assert.ok(start >= 0 && end > start);
const clock = 1000000;
const quote = (price = "123.4500", age = 1000, stale = false) =>
    ({last_price: price, timestamp: new Date(clock-age).toISOString(), stale});
function harness(mode="create", value="") {
    const input = {value, dispatchEvent: () => {}};
    const row = {querySelector: () => input};
    const context = {form: {dataset:{mode}}, Date: {now: () => clock, parse: Date.parse}, Event: class {}};
    vm.runInNewContext(source.slice(start,end) + "\nthis.api={prepareEntryDefault,noteManualEntry,applyEntryDefault};", context);
    const api = context.api;
    return {input, row,
      select: id => api.prepareEntryDefault(row,id),
      edit: val => {input.value=val; api.noteManualEntry(row);},
      apply: (id,q=quote(),current=true)=>api.applyEntryDefault(row,id,q,()=>current)};
}
test("fresh deliberate selection fills only Entry Min and updates unedited default on different stock", ()=>{
    const h=harness(); h.select("1"); assert.equal(h.apply("1"),true);
    assert.equal(h.input.value,"123.4500");
    h.select("1"); assert.equal(h.input.value,"123.4500");
    h.select("2"); assert.equal(h.input.value,"");
    assert.equal(h.apply("2",quote("98.5000")),true); assert.equal(h.input.value,"98.5000");
    h.select(""); assert.equal(h.input.value,"");
});
test("hydration, edit form and saved/manual values are preserved", ()=>{
    const initial=harness(); assert.equal(initial.apply("1"),false);
    const edit=harness("edit","10"); edit.select("1"); assert.equal(edit.apply("1"),false); assert.equal(edit.input.value,"10");
    const restored=harness("create","11"); restored.select("1"); assert.equal(restored.apply("1"),false);
    const manual=harness(); manual.select("1"); manual.edit("88"); assert.equal(manual.apply("1"),false);
    manual.edit(""); assert.equal(manual.apply("1"),false);
    manual.select("2"); assert.equal(manual.apply("2"),false);
});
test("stale, missing, future, invalid and late/wrong-symbol responses never autofill", ()=>{
    const h=harness(); h.select("1"); h.select("2");
    for (const q of [null,quote("123.45",120001),quote("123.45",-1),quote("123.45",0,true),quote("0"),quote("NaN"),quote("123.12345")]) {
        assert.equal(h.apply("2",q),false); assert.equal(h.input.value,"");
    }
    assert.equal(h.apply("1"),false); assert.equal(h.apply("2",quote(),false),false);
    assert.equal(h.apply("2"),true);
});
