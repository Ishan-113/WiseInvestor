const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
test('platform startup uses the approved scalable vane artwork', () => {
  assert.match(html, /brand\/intuvane-mark-dark\.svg/);
  assert.ok(fs.existsSync(path.join(__dirname, '../web/brand/intuvane-mark-dark.svg')));
});
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x => x[1]);
async function startup(href, organizations, {fail = false, meta = '', success = true, redirected = false, delayed = false} = {}) {
  const location = new URL(href);
  const title = {textContent: ''};
  const mark = {hidden: false};
  const logo = {hidden: true, src: '', removeAttribute() { this.src = ''; }};
  const apple = {setAttribute() {}};
  const doc = {title: '', querySelector(s) {if(s.includes('wiseinvestor-api-base')) return {content: meta}; if(s.includes('apple-mobile')) return apple; return null;}, getElementById(id) {return {'splash-title': title, 'splash-mark': mark, 'splash-logo': logo}[id] || null;}};
  const calls = [];
  let elapsed=0;
  const listeners = {};
  const window = {addEventListener:(name,fn)=>listeners[name]=fn};
  let release;
  const pending = new Promise(resolve=>release=resolve);
  const context = vm.createContext({performance:{now:()=>elapsed},location, document:doc, window, URL, encodeURIComponent, fetch:async (url, opts) => {calls.push({url:String(url), opts}); if(fail) throw Error('offline'); if(delayed) await pending; return {ok:true, redirected, json:async()=>({success,data:organizations})};}});
  const done=Promise.all(scripts.map(script=>vm.runInContext(script, context)));
  if(!delayed) await done;
  await new Promise(resolve=>setImmediate(resolve));
  if (logo.src && logo.onload) logo.onload();
  return {title, mark, logo, doc, calls, listeners, finish:async()=>{release();await done;}, expire:()=>{elapsed=60000;}, take: context.window.wiseInvestorTakeSplashOrganization, location};
}
const alpha = {id:1,slug:'ainextech',name:'AiNextech',logo_url:'/api/v1/organizations/ainextech/landing-logo/?v=fresh'};
const rmb = {id:2,slug:'rmb',name:'RMB',logo_url:''};
test('tenant startup uses exact current logo and display name',async()=>{
 const x=await startup('http://127.0.0.1:5173/p/ainextech/landing',[rmb,alpha]);
 assert.equal(x.mark.hidden,true); assert.equal(x.title.textContent,'AiNextech'); assert.equal(x.doc.title,'AiNextech');
 assert.equal(x.logo.src,'http://127.0.0.1:8000'+alpha.logo_url); assert.equal(x.logo.hidden,false);
 assert.equal(x.calls[0].url,'http://127.0.0.1:8000/api/v1/organizations/?slug=ainextech'); assert.equal(x.calls[0].opts.credentials,'omit');
});
test('no tenant logo never shows platform or different tenant mark',async()=>{
 const x=await startup('http://127.0.0.1:5173/#/p/rmb/login',[alpha,rmb]);
 assert.equal(x.mark.hidden,true); assert.equal(x.logo.hidden,true); assert.equal(x.logo.src,''); assert.equal(x.title.textContent,'RMB');
});
test('unknown or unavailable tenant stays neutral; root keeps platform mark',async()=>{
 const x=await startup('http://127.0.0.1:5173/p/unknown/landing',[alpha]); assert.equal(x.mark.hidden,true); assert.equal(x.logo.hidden,true);
 const y=await startup('http://127.0.0.1:5173/p/ainextech/landing',[],{fail:true}); assert.equal(y.mark.hidden,true); assert.equal(y.logo.hidden,true);
 const z=await startup('http://127.0.0.1:5173/',[alpha]); assert.equal(z.mark.hidden,false); assert.equal(z.calls.length,0); assert.equal(z.doc.title,'Intuvane');
});
test('production configuration resolves relative uploaded logo against the API origin',async()=>{
 const x=await startup('https://portal.example/p/ainextech/landing',[alpha],{meta:'https://api.example/api/v1'});
 assert.equal(x.logo.src,'https://api.example'+alpha.logo_url);
});

test('Flutter consumes just one matching startup record, never a second tenant', async () => {
 const x=await startup('http://127.0.0.1:5173/p/ainextech/login',[rmb,alpha]);
 const url=x.calls[0].url;
 assert.deepEqual(JSON.parse(x.take(url)),alpha);
 assert.equal(x.take(url),null);
 for (const other of [url.replace('ainextech','rmb'),url.replace(':8000',':8999'),url.replace('/api/v1','/api/v2')]) {
   const y=await startup('http://127.0.0.1:5173/p/ainextech/login',[alpha]);
   assert.equal(y.take(other),null);
   assert.equal(y.take(url),null);
 }
});
test('failed, missing, navigated or expired startup cannot supply tenant data', async () => {
 const page='https://portal.example/p/ainextech/landing';
 for (const x of [await startup(page,[alpha],{fail:true}),await startup(page,[rmb])]) {
   assert.equal(x.take(x.calls[0].url),null);
 }
 const x=await startup(page,[alpha]);
 x.location.pathname='/p/rmb/login';
 assert.equal(x.take(x.calls[0].url),null);
 const y=await startup(page,[alpha],{meta:'https://api.example/api/v1'});
 assert.deepEqual(JSON.parse(y.take('https://api.example/api/v1/organizations/?slug=ainextech')),alpha);
 const z=await startup(page,[alpha]);
 z.expire();
 assert.equal(z.take(z.calls[0].url),null);
});

test('pending read falls back immediately and cannot return a late result',async()=>{
 const x=await startup('https://portal.example/p/rmb/login',[rmb],{delayed:true});
 assert.equal(x.take(x.calls[0].url),null);
 await x.finish();
 assert.equal(x.take(x.calls[0].url),null);
 assert.equal(x.calls[0].opts.cache,'no-store');
});
test('no logo is valid, failed envelopes, redirects and malformed records are not',async()=>{
 const page='https://portal.example/p/rmb/login';
 const good=await startup(page,[rmb]);
 assert.deepEqual(JSON.parse(good.take(good.calls[0].url)),rmb);
 assert.equal(good.logo.hidden,true);
 for(const x of [await startup(page,[rmb],{success:false}),await startup(page,[rmb],{redirected:true}),
   await startup(page,[{...rmb,id:0}]),await startup(page,[{...rmb,name:''}])]){
   assert.equal(x.take(x.calls[0].url),null);
 }
});
test('navigation discards a pending response even after returning to the original URL',async()=>{
 for(const event of ['popstate','pagehide','hashchange']){
   const x=await startup('https://portal.example/p/ainextech/login',[alpha],{delayed:true});
   x.listeners[event]();
   await x.finish();
   assert.equal(x.take(x.calls[0].url),null);
   assert.equal(x.logo.src,'');
 }
});

test('fallback, expiry and tenant change cannot be painted over by stale branding',async()=>{
 const page='https://portal.example/p/ainextech/login';
 for(const reason of ['fallback','expired']){
   const x=await startup(page,[alpha],{delayed:true});
   if(reason==='expired')x.expire();
   else assert.equal(x.take(x.calls[0].url),null);
   x.doc.title='Fresh';
   await x.finish();
   assert.equal(x.doc.title,'Fresh');
   assert.equal(x.logo.src,'');
 }
 const x=await startup(page,[alpha]);
 x.location.pathname='/p/rmb/login';
 x.listeners.popstate();
 assert.equal(x.logo.hidden,true);
 assert.notEqual(x.doc.title,alpha.name);
 assert.notEqual(x.title.textContent,alpha.name);
});
