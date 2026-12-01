// Authenticated accounts use database articles; guests keep the local adapter.
const guestReadingRequest=readingRequest;
let readingDatabaseUser=null,readingAccountPromise=null,readingAccountProfile=null;
const databaseStudyStates=new Map(),databaseStudyAcks=new Map(),databaseStudyQueues=new Map();
let databaseAliases={};
function databasePendingKey(){return `linktext.study.pending.v1:${readingDatabaseUser}`}
function readPendingStudies(){try{return JSON.parse(localStorage.getItem(databasePendingKey())||'{}')}catch{return {}}}
function savePendingStudy(id,value){const pending=readPendingStudies();if(value)pending[id]=value;else delete pending[id];localStorage.setItem(databasePendingKey(),JSON.stringify(pending))}
async function databaseRequest(path,options={}){
  const token=localStorage.getItem('access_token');
  const response=await fetch(`${apiBase()}/api/v2/german-reading${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})}});
  const data=await response.json();
  if(!response.ok){const error=new Error(typeof data.detail==='string'?data.detail:data.detail?.message||'Unable to save reading data');error.status=response.status;error.studyState=data.detail?.study_state;throw error}
  return data;
}
function cacheDatabaseStudy(id,state){
  if(!state)return;
  id=Number(id);const previous=databaseStudyAcks.get(id);
  if(previous&&previous.revision>state.revision)return;
  databaseStudyAcks.set(id,state);
  if(state.status==='completed'){databaseStudyStates.set(id,{...state,checkpoint:null});savePendingStudy(id,null)}
  else if(!readPendingStudies()[id])databaseStudyStates.set(id,state);
}
function queueDatabaseStudy(id,state){
  id=Number(id);
  const ack=databaseStudyAcks.get(id)||{revision:0};
  if(ack.status==='completed'){cacheDatabaseStudy(id,ack);return Promise.resolve(ack)}
  const pending={status:state.status,checkpoint:state.status==='completed'?null:state,revision:ack.revision,token:crypto.randomUUID()};
  databaseStudyStates.set(id,{...pending});savePendingStudy(id,pending);
  const account=readingDatabaseUser;
  const previous=databaseStudyQueues.get(id)||Promise.resolve();
  const job=previous.catch(()=>{}).then(async()=>{
    if(account!==readingDatabaseUser)return;
    const latestAck=databaseStudyAcks.get(id)||{revision:pending.revision};
    if(latestAck.status==='completed')return latestAck;
    try{
      const result=await databaseRequest(`/articles/${id}/study`,{method:'PUT',keepalive:true,body:JSON.stringify({...pending,revision:latestAck.revision})});
      databaseStudyAcks.set(id,result);
      const latest=readPendingStudies()[id];
      if(result.status==='completed'||latest?.token===pending.token){savePendingStudy(id,null);databaseStudyStates.set(id,result)}
      return result;
    }catch(error){
      if(error.studyState){
        const latest=readPendingStudies()[id];
        if(latest?.status==='completed'&&latest.token!==pending.token&&error.studyState.status!=='completed')databaseStudyAcks.set(id,error.studyState);
        else{savePendingStudy(id,null);cacheDatabaseStudy(id,error.studyState)}
      }
      if(typeof toast==='function')toast(error.studyState?'Progress changed in another session. Reopen the article to continue.':'Progress is saved locally and will sync when the connection returns.');
      throw error;
    }
  });
  databaseStudyQueues.set(id,job);job.catch(()=>{});return job;
}
async function flushStudyWrites(){await Promise.allSettled([...databaseStudyQueues.values()])}
async function initializeReadingAccount(){
  if(readingAccountPromise)return readingAccountPromise;
  readingAccountPromise=(async()=>{
    const token=localStorage.getItem('access_token');
    const response=await fetch(`${apiBase()}/api/auth/me`,{credentials:'include',headers:token?{Authorization:`Bearer ${token}`}:{}});
    if(response.status===401){if(typeof initializeLearningLanguages==='function')await initializeLearningLanguages(null);return}
    if(!response.ok)throw new Error('Unable to load your account. Please retry.');
    const account=await response.json();readingAccountProfile=account;readingDatabaseUser=account.user_id;
    if(!readingDatabaseUser)throw new Error('Invalid account response');
    if(typeof initializeLearningLanguages==='function')await initializeLearningLanguages(account);
    let source=localStorage.getItem('linktext.analyze.source.v1');
    if(!source){source=crypto.randomUUID();localStorage.setItem('linktext.analyze.source.v1',source)}
    const registryKey='linktext.analyze.imports.v1',registry=JSON.parse(localStorage.getItem(registryKey)||'{}');
    const sessions=JSON.parse(localStorage.getItem('linktext.analyze.sessions.v1')||'{}');
    for(const article of readLocalArticles()){
      const key=`${source}:${article.text_id}`,record=registry[key];
      // A local article is attached to its first account, never to another account.
      if(record&&record.user_id!==readingDatabaseUser)continue;
      if(record){databaseAliases[article.text_id]=record.text_id;continue}
      let imported;
      try{imported=await databaseRequest('/local-import',{method:'POST',body:JSON.stringify({source_key:key,article,study:sessions[article.text_id]||null})})}
      catch(error){if(error.status===429){if(typeof toast==='function')toast('Daily upload limit reached. Remaining local articles are kept on this device.');break}throw error}
      registry[key]={user_id:readingDatabaseUser,text_id:imported.article.text_id};
      localStorage.setItem(registryKey,JSON.stringify(registry));
      databaseAliases[article.text_id]=imported.article.text_id;
      cacheDatabaseStudy(imported.article.text_id,imported.article.study_state);
    }
    // Retry unacknowledged writes against their original revision, never silently
    // replace a newer checkpoint made on another device.
    for(const [id,pending] of Object.entries(readPendingStudies())){
      try{const result=await databaseRequest(`/articles/${id}/study`,{method:'PUT',body:JSON.stringify(pending)});savePendingStudy(id,null);cacheDatabaseStudy(id,result)}
      catch(error){if(error.studyState){savePendingStudy(id,null);cacheDatabaseStudy(id,error.studyState)}else throw error}
    }
  })().catch(error=>{readingAccountPromise=null;throw error});
  return readingAccountPromise;
}
readingRequest=async function(path,options={}){
  await initializeReadingAccount();
  if(!readingDatabaseUser)return guestReadingRequest(path,options);
  const url=new URL(path,location.origin),match=url.pathname.match(/^\/articles\/(\d+)(.*)$/);
  if(match&&databaseAliases[match[1]])url.pathname=`/articles/${databaseAliases[match[1]]}${match[2]}`;
  const result=await databaseRequest(url.pathname+url.search,options);
  if(result.articles)for(const article of result.articles)cacheDatabaseStudy(article.text_id,article.study_state);
  if(result.text_id&&result.study_state)cacheDatabaseStudy(result.text_id,result.study_state);
  return result;
};
