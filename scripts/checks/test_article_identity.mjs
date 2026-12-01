import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const contract=readFileSync(new URL('lexical-contract.js',base),'utf8'),adapter=readFileSync(new URL('local-store.js',base),'utf8');
const storeKey='linktext.analyze.local.v2';
function result(text){return {sentences:[{sentence_id:1,sentence_body:text}],vocab_knowledge_points:[],grammar_knowledge_points:[]}}
function client(storage,fetch,locks){
  const context=vm.createContext({URL,console,fetch,...(locks?{navigator:{locks}}:{})});
  context.localStorage={getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)};
  vm.runInContext(`const location={origin:'http://localhost:5173'},apiBase=()=> 'http://localhost:8000',reviewUiLanguage=()=> 'English';let readingRequest=()=>{throw new Error('Unexpected server fallback')};${contract}\n${adapter}\nglobalThis.submit=body=>readingRequest('/analyze',{method:'POST',body:JSON.stringify(body)});globalThis.contentKey=articleContentKey;`,context);
  return context;
}
const body=(key,title='First title',text='Hallo Welt.',language='de')=>({request_key:key,title,text,content_language:language,level:'B1',reading_mode:'paragraph',ui_language:'English'});
let calls=0;const storage=new Map();
const api=async(url,options)=>{calls++;const request=JSON.parse(options.body);return {ok:true,json:async()=>result(request.text)}};
const tab=client(storage,api);
const first=await tab.submit(body('first'));
const reused=await tab.submit(body('second','Different title','  Hallo  Welt.  ','German'));
assert.equal(reused.text_id,first.text_id);assert.equal(reused.reused_article,true);assert.equal(reused.title,'First title');assert.equal(calls,1);assert.equal(JSON.parse(storage.get(storeKey)).length,1);
storage.set('linktext.analyze.sessions.v1',JSON.stringify({[first.text_id]:{status:'completed'}}));
await tab.submit({...body('third'),level:'A2',reading_mode:'line'});
assert.equal(JSON.parse(storage.get('linktext.analyze.sessions.v1'))[first.text_id].status,'completed');assert.equal(calls,1);
await assert.rejects(tab.submit(body('first','Bad reuse','Different source.')),/request identifier/);assert.equal(calls,1);
const otherLanguage=await tab.submit(body('en','English','Hallo Welt.','en'));assert.notEqual(otherLanguage.text_id,first.text_id);assert.equal(calls,2);
assert.equal(tab.contentKey('Cafe\u0301  am Fluss.\r\nHeute.','German'),tab.contentKey('Café am Fluss.\nHeute.','de'));
assert.notEqual(tab.contentKey('A.\nB.','de'),tab.contentKey('A. B.','de'));
assert.notEqual(tab.contentKey('Gift.','de'),tab.contentKey('gift.','de'));
// Historical copies are not deleted; a subsequent submission prefers the finished one.
const copies=JSON.parse(storage.get(storeKey)).filter(article=>article.content_language==='de');
copies.push({...copies[0],text_id:first.text_id+1,title:'Historical copy'});storage.set(storeKey,JSON.stringify(copies));
assert.equal((await tab.submit(body('legacy'))).text_id,first.text_id);assert.equal(JSON.parse(storage.get(storeKey)).length,2);
// Same-tab in-flight submissions share one model call, even with different request IDs.
let finish,pendingCalls=0;const pendingStorage=new Map();
const pendingTab=client(pendingStorage,async()=>{pendingCalls++;return new Promise(resolve=>finish=()=>resolve({ok:true,json:async()=>result('Hallo Welt.')}))});
const one=pendingTab.submit(body('one')),two=pendingTab.submit(body('two','Another title'));
assert.equal(pendingCalls,1);finish();const responses=await Promise.all([one,two]);assert.equal(responses[0].text_id,responses[1].text_id);assert.equal(JSON.parse(pendingStorage.get(storeKey)).length,1);
// Independent browser tabs serialize content creation through the shared Web Lock.
const crossStorage=new Map(),queues=new Map();let crossCalls=0;
const locks={request(name,fn){const previous=queues.get(name)||Promise.resolve();const work=previous.catch(()=>{}).then(fn);queues.set(name,work);return work}};
const crossApi=async()=>{crossCalls++;return {ok:true,json:async()=>result('Hallo Welt.')}};
const left=client(crossStorage,crossApi,locks),right=client(crossStorage,crossApi,locks);
const cross=await Promise.all([left.submit(body('left')),right.submit(body('right','Another title'))]);
assert.equal(cross[0].text_id,cross[1].text_id);assert.equal(crossCalls,1);assert.equal(JSON.parse(crossStorage.get(storeKey)).length,1);
// Failure releases the in-flight claim so a legitimate retry is possible.
let retryCalls=0;const retryStorage=new Map(),retryTab=client(retryStorage,async()=>{if(++retryCalls===1)throw new Error('Synthetic failure');return {ok:true,json:async()=>result('Hallo Welt.')}});
await assert.rejects(retryTab.submit(body('failed')),/Synthetic failure/);await retryTab.submit(body('retry'));assert.equal(JSON.parse(retryStorage.get(storeKey)).length,1);
// Reuse must navigate through the existing session loader, not reset its progress.
const flow=readFileSync(new URL('flow.js',base),'utf8');
const startPreview=flow.slice(flow.indexOf('async function startPreview('),flow.indexOf('function previewProgress('));
await vm.runInNewContext(`(async()=>{
let busy=false,analysisRequestSignature=null,analysisRequestKey=null,importedText='Hallo Welt.',importedTitle='Another title',opened=null;
const items=new Map(),$=id=>{if(!items.has(id))items.set(id,{value:'B1',classList:{add(){},remove(){}}});return items.get(id)};
function setBusy(value){busy=value}const mode=()=> 'paragraph',contentLanguage=()=> 'de',reviewUiLanguage=()=> 'English';
const readingRequest=async()=>({status:'completed',text_id:123,reused_article:true}),openSavedArticle=async id=>opened=id,toast=()=>{};
function resetLearning(){throw new Error('Existing progress was reset')}
${startPreview}
await startPreview();assert.equal(opened,123);assert.equal(busy,false);
})()`,{assert,crypto:{randomUUID:()=> 'request'}});
console.log('Article content identity, title-independent reuse, concurrent tabs, failure retry and session preservation checks passed');
