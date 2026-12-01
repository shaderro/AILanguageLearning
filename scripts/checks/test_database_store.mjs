import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/database-store.js',import.meta.url),'utf8');
async function run(user,storage,body){
  let counter=0;
  await vm.runInNewContext(`(async()=>{
  const localStorage={getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)},location={origin:'http://localhost:5173'};
  const apiBase=()=> 'http://localhost:8000',readLocalArticles=()=>[{text_id:999,raw_text:'A sentence',title:'Local'}];
  let readingRequest=async()=>({guest:true}),calls=[],state={status:'not_started',checkpoint:null,revision:0},offline=false;
  const response=(data,status=200)=>({ok:status<400,status,json:async()=>data});
  const fetch=async(url,options={})=>{
    calls.push({url,options});
    if(url.endsWith('/auth/me'))return user?response({user_id:user}):response({},401);
    if(offline)throw new Error('offline');
    if(url.endsWith('/local-import')){assert.equal(options.credentials,'include');const payload=JSON.parse(options.body);assert.equal(payload.study.status,'completed');state={status:'completed',checkpoint:null,revision:1};return response({article:{text_id:7,study_state:state}})}
    if(url.endsWith('/articles/7/study')){
      const payload=JSON.parse(options.body);
      if(state.status==='completed')return response(state);
      if(payload.status!=='completed'&&payload.revision!==state.revision)return response({detail:{message:'Conflict',study_state:state}},409);
      state={status:payload.status,checkpoint:payload.status==='completed'?null:payload.checkpoint,revision:state.revision+1};return response(state);
    }
    if(url.endsWith('/articles/7'))return response({text_id:7,study_state:state});
    if(url.endsWith('/articles'))return response({articles:[{text_id:7,study_state:state}]});
    if(url.endsWith('/analyze'))return response({text_id:8,study_state:{status:'not_started',checkpoint:null,revision:0}});
    throw new Error('Unexpected request '+url);
  };
  function toast(){}
  ${source}
  ${body}
  })()`,{assert,storage,user,URL,console,crypto:{randomUUID:()=>String(++counter)}});
}
const storage=new Map([['linktext.analyze.sessions.v1',JSON.stringify({999:{status:'completed',cardIndex:3}})]]);
await run(null,new Map(),`assert.deepEqual(await readingRequest('/articles'),{guest:true});assert.equal(calls.length,1);`);
await run(42,storage,`
  let article=await readingRequest('/articles/999');assert.equal(article.text_id,7);assert.equal(article.study_state.status,'completed');
  assert.equal(calls.filter(c=>c.url.endsWith('/local-import')).length,1);
  await queueDatabaseStudy(7,{status:'in_progress',view:'prepView',cardIndex:3});assert.equal(databaseStudyStates.get(7).status,'completed');
  assert.equal(calls.filter(c=>c.url.endsWith('/study')).length,0,'Replay does not write progress');
  const fresh=await readingRequest('/analyze',{method:'POST',body:'{}'});assert.equal(fresh.text_id,8);assert.equal(calls.at(-1).options.credentials,'include');
  // Save an unfinished cursor, then complete while another save is queued.
  state={status:'not_started',checkpoint:null,revision:0};databaseStudyStates.clear();databaseStudyAcks.clear();
  const first=queueDatabaseStudy(7,{status:'in_progress',view:'readingView',sentenceIndex:2});
  const second=queueDatabaseStudy(7,{status:'in_progress',view:'readingView',sentenceIndex:3});
  await Promise.all([first,second]);assert.equal(state.checkpoint.sentenceIndex,3);assert.equal(state.revision,2);
  await queueDatabaseStudy(7,{status:'completed'});assert.equal(state.status,'completed');assert.equal(state.checkpoint,null);
  assert.deepEqual(readPendingStudies(),{});
  // Persist a failed request locally, then replay it after reconnect/reload.
  state={status:'not_started',checkpoint:null,revision:0};databaseStudyStates.clear();databaseStudyAcks.clear();offline=true;
  await assert.rejects(queueDatabaseStudy(7,{status:'in_progress',view:'prepView',cardIndex:2}));
  assert.equal(readPendingStudies()[7].checkpoint.cardIndex,2);offline=false;
  readingAccountPromise=null;await initializeReadingAccount();assert.equal(state.checkpoint.cardIndex,2);assert.deepEqual(readPendingStudies(),{});
`);
await run(42,storage,`await readingRequest('/articles/999');assert.equal(calls.filter(c=>c.url.endsWith('/local-import')).length,0,'Reload does not repeat migration');`);
await run(43,storage,`await readingRequest('/articles');assert.equal(calls.filter(c=>c.url.endsWith('/local-import')).length,0,'Other accounts cannot claim an already attached local article');assert.deepEqual(databaseAliases,{});`);
console.log('Authenticated migration, guest fallback, revision queue, terminal completion and offline retry checks passed');
