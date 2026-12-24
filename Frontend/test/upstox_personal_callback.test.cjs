const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {runInNewContext}=require('node:vm');
const html=readFileSync(require('node:path').join(__dirname,'../web/upstox-personal-callback.html'),'utf8');
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const state='A'.repeat(43);
function open(url){const el={message:{},fields:{hidden:true},code:{},state:{}};const clean=[];runInNewContext(script,{URL,location:new URL(url),history:{replaceState:(_a,_b,c)=>clean.push(c)},document:{getElementById:id=>el[id]}});return {...el,clean};}
test('local callback exposes exactly one code and matching state, then scrubs the URL',()=>{const x=open(`http://127.0.0.1:5173/upstox-personal-callback.html?code=fake-code&state=${state}`);assert.equal(x.fields.hidden,false);assert.equal(x.code.value,'fake-code');assert.equal(x.state.value,state);assert.deepEqual(x.clean,['/upstox-personal-callback.html']);assert.match(html,/name="referrer" content="no-referrer"/);});
test('invalid state, duplicate value, error, nonlocal origin and missing code stay hidden',()=>{for(const url of [`http://127.0.0.1:5173/upstox-personal-callback.html?code=a&state=bad`,`http://127.0.0.1:5173/upstox-personal-callback.html?code=a&code=b&state=${state}`,`http://127.0.0.1:5173/upstox-personal-callback.html?code=a&state=${state}&error=denied`,`https://example.test/upstox-personal-callback.html?code=a&state=${state}`,`http://127.0.0.1:5173/upstox-personal-callback.html?state=${state}`]){const x=open(url);assert.equal(x.fields.hidden,true);assert.equal(x.code.value,undefined);assert.deepEqual(x.clean,['/upstox-personal-callback.html']);}});
