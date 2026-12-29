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
async function startup(href, organizations, {fail = false, meta = ''} = {}) {
  const location = new URL(href);
  const title = {textContent: ''};
  const mark = {hidden: false};
  const logo = {hidden: true, src: '', removeAttribute() { this.src = ''; }};
  const apple = {setAttribute() {}};
  const doc = {title: '', querySelector(s) {if(s.includes('wiseinvestor-api-base')) return {content: meta}; if(s.includes('apple-mobile')) return apple; return null;}, getElementById(id) {return {'splash-title': title, 'splash-mark': mark, 'splash-logo': logo}[id] || null;}};
  const calls = [];
  const context = vm.createContext({location, document:doc, window:{}, URL, encodeURIComponent, fetch:async (url, opts) => {calls.push({url:String(url), opts}); if(fail) throw Error('offline'); return {ok:true, json:async()=>({data:organizations})};}});
  for (const script of scripts) await vm.runInContext(script, context);
  await new Promise(resolve=>setImmediate(resolve));
  if (logo.src && logo.onload) logo.onload();
  return {title, mark, logo, doc, calls};
}
const alpha = {slug:'ainextech',name:'AiNextech',logo_url:'/api/v1/organizations/ainextech/landing-logo/?v=fresh'};
const rmb = {slug:'rmb',name:'RMB',logo_url:''};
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
