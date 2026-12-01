import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const root=new URL('../../frontend/my-web-ui/',import.meta.url);
const read=path=>readFileSync(new URL(path,root),'utf8');
const handlers={},stored=new Map(),nodes=new Map();let dialog;
const context=vm.createContext({URL,encodeURIComponent,location:{origin:'http://localhost:5173',pathname:'/analyze-text.html',search:'?text_id=123',reload(){}},
 localStorage:{setItem:(k,v)=>stored.set(k,v)},window:{addEventListener:(k,v)=>handlers[k]=v,removeEventListener:k=>delete handlers[k]},
 document:{getElementById:id=>nodes.get(id),body:{appendChild(el){dialog=el;nodes.set(el.id,el)}},addEventListener:(k,v)=>handlers[k]=v,
 createElement(tag){
   return {style:{},contentWindow:{},appendChild(el){this.frame=el},showModal(){this.open=true},close(){this.open=false},addEventListener(){}};
 }
 }});
vm.runInContext(read('public/analyze-text/account.js'),context);
vm.runInContext('openAnalyzeAccount()',context);
assert.ok(dialog.open);
assert.equal(dialog.frame.src,'/analyze-auth.html?return_to=%2Fanalyze-text.html%3Ftext_id%3D123');
assert.equal(stored.get('linktext.analyze.auth.return'),'/analyze-text.html?text_id=123');
handlers.message({origin:'https://untrusted.invalid',source:dialog.frame.contentWindow,data:{type:'linktext-account-close'}});
assert.ok(dialog.open);
handlers.message({origin:'http://localhost:5173',source:dialog.frame.contentWindow,data:{type:'linktext-account-close'}});
assert.equal(dialog.open,false);
for(const file of ['public/analyze-text.html','public/analyze-text/dashboard.js','public/analyze-text/flow.js'])assert.ok(!read(file).includes('href="/?page=article"'));
const entry=read('src/analyze-auth.jsx');
assert.ok(entry.includes('MagicLinkAuthModal'));assert.ok(entry.includes('ProfilePage'));assert.ok(!entry.includes('App.jsx'));
assert.ok(entry.includes("url.origin === location.origin && url.pathname === '/analyze-text.html'"));
assert.ok(read('src/modules/auth/components/AuthCallbackPage.jsx').includes("returnTo || '/'"));
assert.ok(read('dist/analyze-auth.html').includes('/assets/analyzeAuth-'));
console.log('Analyze Text embedded auth, return path, origin checks and built auth entry passed');
