// Server-owned review schedules. Reading only reports visible knowledge and
// explicit article answers; previews and background analysis never enroll items.
const reviewSyncJobs=new Map(),readingEncountered=new Set();
let readingExposureObserver=null,reviewSyncNotice=false;
function reviewOutboxKey(account=readingDatabaseUser){return `linktext.review.pending.v1:${account}`}
function readReviewOutbox(account=readingDatabaseUser){try{return JSON.parse(localStorage.getItem(reviewOutboxKey(account))||'{}')}catch{return {}}}
function writeReviewOutbox(account,entries){localStorage.setItem(reviewOutboxKey(account),JSON.stringify(entries))}
function queueReviewWrite(key,path,payload){
  const account=readingDatabaseUser;if(!account)return;
  const entries=readReviewOutbox(account);if(!entries[key])entries[key]={path,payload};writeReviewOutbox(account,entries);
  flushReviewWrites();
}
function flushReviewWrites(){
  const account=readingDatabaseUser;if(!account)return Promise.resolve();
  if(reviewSyncJobs.has(account))return reviewSyncJobs.get(account);
  let failed=false;
  const job=Promise.resolve().then(async()=>{
    while(account===readingDatabaseUser){
      const [key,entry]=Object.entries(readReviewOutbox(account))[0]||[];if(!key)return;
      try{
        await databaseRequest(entry.path,{method:'POST',keepalive:true,body:JSON.stringify(entry.payload)});
        const entries=readReviewOutbox(account);delete entries[key];writeReviewOutbox(account,entries);reviewSyncNotice=false;
      }catch(error){
        if([400,403,404,409,422].includes(error.status)){
          // One deleted/stale article must not block every later valid answer.
          // Preserve rejected evidence separately; never retry it as a new event.
          const rejectedKey=`linktext.review.rejected.v1:${account}`;
          let rejected={};try{rejected=JSON.parse(localStorage.getItem(rejectedKey)||'{}')}catch{}
          rejected[key]={...entry,status:error.status};localStorage.setItem(rejectedKey,JSON.stringify(rejected));
          const entries=readReviewOutbox(account);delete entries[key];writeReviewOutbox(account,entries);
          toast('A review could not be synced. Reopen its article to check the current content.');
          continue;
        }
        failed=true;
        if(!reviewSyncNotice){toast('Your review is saved on this device and will sync when the connection returns.');reviewSyncNotice=true}
        return;
      }
    }
  }).finally(()=>{reviewSyncJobs.delete(account);if(!failed&&account===readingDatabaseUser&&Object.keys(readReviewOutbox(account)).length)return flushReviewWrites()});
  reviewSyncJobs.set(account,job);return job;
}
const memoryInitializeReadingAccount=initializeReadingAccount;
initializeReadingAccount=async function(...args){
  const result=await memoryInitializeReadingAccount(...args);flushReviewWrites();return result;
};
// The entry article may already have started initializing before this script
// loaded. Flush that path too, including a refresh straight into Review/Knowledge.
readingAccountPromise?.then(flushReviewWrites,()=>{});
function recordVisibleKnowledge(articleId,sentence,point){
  const pointId=Number(point?.persistedId);if(!articleId||!sentence||!Number.isSafeInteger(pointId)||pointId<=0)return;
  const key=`exposure:${readingDatabaseUser||'guest'}:${articleId}:${pointId}`;
  if(readingEncountered.has(key))return;readingEncountered.add(key);
  if(!readingDatabaseUser){
    // Preserve actual guest encounters for an eventual account import. Older
    // local articles without this evidence do not gain inferred exposure dates.
    try{const rows=readLocalArticles(),article=rows.find(a=>Number(a.text_id)===Number(articleId));if(article){
      article.reading_exposures=article.reading_exposures||[];
      if(!article.reading_exposures.some(e=>e.knowledge_point_id===pointId))article.reading_exposures.push({knowledge_point_id:pointId,sentence_id:sentence.id,at:Date.now()});
      writeLocalArticles(rows);
    }}catch(error){readingEncountered.delete(key);toast('Unable to save this reading encounter on this device.')}
    return;
  }
  queueReviewWrite(key,`/articles/${articleId}/exposures`,{sentence_id:sentence.id,knowledge_point_ids:[pointId]});
}
function observeReadingExposure(){
  readingExposureObserver?.disconnect();readingExposureObserver=null;
  if(isDemo||!persistedArticleId||document.visibilityState==='hidden'||!document.querySelector('#readingView.active'))return;
  const sentence=sentences[sentenceIndex],point=points[currentPoints()[activePointOffset]];
  if(!sentence||!point)return;
  const card=document.querySelector('#readingView .knowledge-pause');if(!card)return;
  const articleId=persistedArticleId;
  const record=()=>recordVisibleKnowledge(articleId,sentence,point);
  if(typeof IntersectionObserver==='function'){
    const observer=new IntersectionObserver(entries=>{
      if(entries.some(e=>e.isIntersecting)&&document.visibilityState!=='hidden'&&document.querySelector('#readingView.active')){record();observer.disconnect()}
    });readingExposureObserver=observer;observer.observe(card);
  }else{const rect=card.getBoundingClientRect();if(rect.bottom>0&&rect.top<window.innerHeight)record()}
}
const memoryRenderReading=renderReading;
renderReading=function(...args){const result=memoryRenderReading(...args);observeReadingExposure();flushReviewWrites();return result};
const memoryChooseAnswer=chooseAnswer;
chooseAnswer=function(index,event){
  const question=currentQuizQuestion(),phase=quizPhase,articleId=persistedArticleId;
  const wasConfirmed=question&&confirmedAnswers.has(question.question_id);
  const result=memoryChooseAnswer(index,event);
  if(!readingDatabaseUser||isDemo||!question||wasConfirmed||!['active','mistakeReview'].includes(phase)||!confirmedAnswers.has(question.question_id))return result;
  const match=String(question.question_id).match(/^rq:(\d+)$/);if(!match)return result;
  const attemptId=crypto.randomUUID();
  queueReviewWrite(`answer:${attemptId}`,`/articles/${articleId}/review/answers`,{question_id:Number(match[1]),selected_answer:index,attempt_id:attemptId});
  return result;
};
function reviewDateLabel(value){return value?new Intl.DateTimeFormat(document.documentElement.lang||'en',{dateStyle:'medium',timeStyle:'short'}).format(new Date(value)):'—'}
const memoryOpenKnowledge=openKnowledge;
openKnowledge=function(...args){
  const result=memoryOpenKnowledge(...args),point=knowledgeRows.find(p=>p.id===args[0]),memory=point?.review_memory;
  if(memory){const section=document.createElement('section');section.className='knowledge-explanation';section.setAttribute('aria-label','Review schedule');
    const labels={new:'New',learning:'Learning',review:'Review',relearning:'Relearning'};
    section.innerHTML=`<h3>Review · ${escapeHtml(labels[memory.review_state]||memory.review_state)}</h3><p>Last reviewed: ${escapeHtml(reviewDateLabel(memory.last_reviewed_at))}</p><p>Next review: ${escapeHtml(reviewDateLabel(memory.next_review_at))}</p>`;
    document.querySelector('#knowledgeDetails .knowledge-detail-body')?.appendChild(section);
  }return result;
};
window.addEventListener('online',flushReviewWrites);
document.addEventListener('visibilitychange',()=>{observeReadingExposure();if(document.visibilityState!=='hidden')flushReviewWrites()});
window.addEventListener('pagehide',flushReviewWrites);
