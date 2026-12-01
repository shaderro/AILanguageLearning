// Home and Daily Review use backend-owned queues; article study globals are never
// replaced by a daily session. Only presentation (counts/labels) is derived here.
let dashboardData=null,dashboardEpoch=0,dailyEpoch=0,dailySession=null,dailyBusy=false;
let dailySelection=null,dailyError='',dailyStartMode='due',dailyCompletionSummary=null;

async function dashboardRequest(path,options={}){
  const token=localStorage.getItem('access_token');
  const response=await fetch(`${apiBase()}/api${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})}});
  const data=await response.json();
  if(!response.ok){const error=new Error(typeof data.detail==='string'?data.detail:'Unable to load your learning space. Please try again.');error.status=response.status;throw error}
  return data;
}
function dashboardGreeting(now=new Date()){
  const hour=now.getHours();return hour<12?'Good morning!':hour<18?'Good afternoon!':'Good evening!';
}
function completedReviewToday(completed,now=new Date()){
  if(!completed?.completed_at)return false;
  const date=new Date(completed.completed_at);
  return date.getFullYear()===now.getFullYear()&&date.getMonth()===now.getMonth()&&date.getDate()===now.getDate();
}
function dailyCardState(summary,now=new Date()){
  if(!summary)return {state:'signed-out',badge:'Sign in',headline:'Review what you’ve learned',detail:'Sign in to save and review your knowledge.',action:'Sign in',mode:null};
  const active=summary.active_session;
  if(active)return {state:'in-progress',badge:'In progress',headline:`${active.remaining_count} ${active.remaining_count===1?'item':'items'} left`,detail:`Current session · ${active.completed_count} / ${active.total_count} completed`,action:'Resume Session',mode:active.mode||'due'};
  if(summary.total_due>0){
    const count=summary.selected_count,completed=completedReviewToday(summary.last_completed_session,now);
    return {state:completed?'completed':'due',badge:completed?'Session completed':'Due',headline:`${count} ${count===1?'item':'items'}`,detail:`Next session · ${summary.total_due} due in queue`,action:completed?`Review Next ${count}`:'Start Session',mode:'due'};
  }
  const randomCount=Math.min(10,summary.random_available_count||0);
  return {state:'caught-up',badge:'Up to date',headline:'You’re all caught up!',detail:randomCount?'':'Read an article to build your review collection.',action:summary.can_start_random&&randomCount?`Review ${randomCount} Random ${randomCount===1?'Item':'Items'}`:null,mode:'random'};
}
function dailyReviewCardMarkup(summary,now){
  const state=dailyCardState(summary,now);
  const action=state.action?(state.mode?`<button class="primary dashboard-primary" onclick="startDailyReview('${state.mode}')">${escapeHtml(state.action)}</button>`:'<a class="primary dashboard-primary" href="/analyze-auth.html">Sign in</a>'):'';
  return `<section class="dashboard-daily-card" data-review-state="${state.state}" aria-labelledby="dailyReviewHeading"><header class="dashboard-section-heading"><h2 id="dailyReviewHeading">Daily review</h2><span class="dashboard-review-badge">${state.badge}</span></header><div class="dashboard-daily-body"><div class="dashboard-workload"><p class="dashboard-review-count">${escapeHtml(state.headline)}</p>${state.detail?`<p class="dashboard-review-detail">${escapeHtml(state.detail)}</p>`:''}</div>${action?`<div class="dashboard-review-action">${action}</div>`:''}</div></section>`;
}
function dashboardArticleCard(article,continuing=false){
  const id=Number(article.text_id);if(!Number.isSafeInteger(id)||id<=0)return '';
  if(continuing)return `<article class="library-card dashboard-continue-card"><h3>${escapeHtml(article.title)}</h3><div class="library-meta"><span class="library-badge">${escapeHtml(article.level||'')}</span><span>${Number(article.word_count)||0} words</span></div><p class="dashboard-article-stage">In progress · ${escapeHtml(article.stage||'Preview')}</p><p class="dashboard-article-preview">${escapeHtml(article.preview||'')}</p>${libraryCardActions(article,'in_progress')}</article>`;
  const recommended=article.visibility==='public';
  const meta=recommended?['Recommended',contentLanguageName(article.content_language),article.level,article.reading_minutes?`${article.reading_minutes} min`:null].filter(Boolean).join(' · '):'Your upload · Not started';
  return `<article class="dashboard-explore-card"><h3>${escapeHtml(article.title)}</h3><p>${escapeHtml(meta)}</p><button class="dashboard-text-action" onclick="openSavedArticle(${id},'start')">${recommended?'Start reading →':'Open article →'}</button></article>`;
}
function dashboardExploreArticles(data){
  const recommended=data.recommended_articles||[],uploads=data.uploaded_unread_articles||[];
  const ordered=[...recommended.slice(0,1),...uploads,...recommended.slice(1)],seen=new Set();
  return ordered.filter(article=>{if(seen.has(article.text_id))return false;seen.add(article.text_id);return true}).slice(0,3);
}
function dashboardSectionsMarkup(data){
  const continuing=(data.continue_articles||[data.continue_reading].filter(Boolean)).slice(0,2),explore=dashboardExploreArticles(data);
  const section=(title,action,body,id)=>`<section class="dashboard-section" aria-labelledby="${id}"><header class="dashboard-section-heading"><h2 id="${id}">${title}</h2><button class="dashboard-text-action" onclick="showLibrary()">${action}</button></header><div class="dashboard-article-grid">${body}</div></section>`;
  return (continuing.length?section('Continue reading','View all →',continuing.map(a=>dashboardArticleCard(a,true)).join(''),'continueReadingHeading'):'')+dailyReviewCardMarkup(data.daily_review)+(explore.length?section('Explore reading','Browse library →',explore.map(a=>dashboardArticleCard(a)).join(''),'exploreReadingHeading'):'');
}
function guestDashboard(rows){
  const articles=sortLibraryArticles(rows).filter(a=>a.status==='completed'||a.sentences?.length).map(article=>{
    const study=studySession(article.text_id);
    return {...article,stage:{prepView:'Preview',readingView:'Reading',quizView:'Review'}[study?.view]||'Preview',studyStatus:study?.status,
      reading_minutes:Math.max(1,Math.ceil((article.word_count||0)/180))};
  });
  return {daily_review:null,continue_articles:articles.filter(a=>a.studyStatus==='in_progress').slice(0,2),
    recommended_articles:articles.filter(a=>!a.studyStatus&&a.visibility==='public'),
    uploaded_unread_articles:articles.filter(a=>!a.studyStatus&&a.visibility!=='public')};
}
async function fetchDashboardData(){
  await initializeReadingAccount();await flushStudyWrites();await flushReviewWrites();
  const scope=currentLearningLanguage();
  if(readingDatabaseUser)return dashboardRequest(`/dashboard?content_language=${encodeURIComponent(scope)}`);
  const result=await readingRequest(`/articles?content_language=${encodeURIComponent(scope)}`);return guestDashboard(result.articles||[]);
}
function updateDashboardAccount(){
  const profile=readingAccountProfile,credits=$('dashboardCredits');
  credits.hidden=!profile||!Number.isFinite(profile.token_balance);
  if(!credits.hidden)credits.textContent=`${profile.token_balance.toLocaleString()} credits`;
  renderLearningLanguageControls();
}
async function showHome(){
  showView('homeView');const epoch=++dashboardEpoch;
  $('dashboardGreeting').textContent=dashboardGreeting();$('dashboardContent').setAttribute('aria-busy','true');
  if(dashboardData)$('dashboardContent').innerHTML=dashboardSectionsMarkup(dashboardData);
  else $('dashboardContent').innerHTML='<div class="dashboard-loading" role="status">Loading your learning space…</div>';
  $('dashboardContent').querySelectorAll('.dashboard-daily-card button').forEach(button=>button.disabled=true);
  try{
    const data=await fetchDashboardData();if(epoch!==dashboardEpoch||!document.querySelector('#homeView.active'))return;
    dashboardData=data;$('dashboardContent').innerHTML=dashboardSectionsMarkup(data);updateDashboardAccount();
  }catch(error){if(epoch===dashboardEpoch)$('dashboardContent').innerHTML=`<div class="stage-empty" role="alert"><h2>Your learning space is unavailable</h2><p>${escapeHtml(error.message)}</p><button class="softbtn" onclick="showHome()">Try again</button></div>`}
  finally{if(epoch===dashboardEpoch)$('dashboardContent').setAttribute('aria-busy','false')}
}
function dailyPendingKey(){return `linktext.daily.pending.v1:${readingDatabaseUser}`}
function readDailyPending(){try{return JSON.parse(localStorage.getItem(dailyPendingKey())||'{}')}catch{return {}}}
function currentDailyPending(){const item=dailySession?.current_item;return item?readDailyPending()[`${dailySession.id}:${item.id}`]:null}
function storeDailyPending(sessionId,itemId,rating){const all=readDailyPending(),key=`${sessionId}:${itemId}`;if(rating)all[key]={session_id:sessionId,item_id:itemId,rating};else delete all[key];localStorage.setItem(dailyPendingKey(),JSON.stringify(all))}
function clearAcknowledgedDailyPending(row){
  const pending=readDailyPending();
  for(const item of row.items||[]){
    // Item IDs survive legacy language splitting. Move an offline rating to its
    // current session instead of dropping it or scoring the same item twice.
    for(const entry of Object.values(pending))if(entry.item_id===item.id){
      storeDailyPending(entry.session_id,item.id,null);
      if(item.status!=='answered')storeDailyPending(row.id,item.id,entry.rating);
    }
    if(item.status==='answered')storeDailyPending(row.id,item.id,null);
  }
}
function dailyActive(){return !!document.querySelector('#dailyReviewView.active')}
function dailyLoading(){
  $('dailyReviewContent').innerHTML='<div class="stage-empty" role="status"><div class="spinner"></div><h2>Loading your review…</h2></div>';
  $('dailyReviewActions').innerHTML='<button class="back" onclick="showHome()">← Back to Home</button>';
}
async function openDailyReview(sessionId=null,mode='due'){
  showView('dailyReviewView');const epoch=++dailyEpoch;dailyStartMode=mode;dailySession=null;dailySelection=null;dailyError='';dailyCompletionSummary=null;dailyBusy=true;dailyLoading();
  try{
    await initializeReadingAccount();if(!readingDatabaseUser)throw new Error('Sign in to start Daily Review.');
    await flushReviewWrites();
    const result=sessionId?await dashboardRequest(`/review/daily/sessions/${encodeURIComponent(sessionId)}`):await dashboardRequest('/review/daily/sessions',{method:'POST',body:JSON.stringify({mode,ui_language:reviewUiLanguage(),content_language:currentLearningLanguage()})});
    if(epoch!==dailyEpoch||!dailyActive())return;
    const row=sessionId?result:result.session;
    if(!row){await showHome();return}
    if(row.content_language)await ensureArticleLearningLanguage(row.content_language);
    dailySession=row;dailyBusy=false;clearAcknowledgedDailyPending(row);
    history.replaceState(null,'',`${location.pathname}?daily_review=${encodeURIComponent(row.id)}`);
    if(row.status==='completed')await loadDailyCompletion(epoch);else renderDailyReview();
  }catch(error){if(epoch!==dailyEpoch)return;dailyBusy=false;$('dailyReviewContent').innerHTML=`<div class="stage-empty" role="alert"><h2>Your review is not ready</h2><p>${escapeHtml(error.message)}</p><button class="softbtn" id="retryDailyLoad">Try again</button></div>`;$('retryDailyLoad').onclick=()=>openDailyReview(sessionId,mode)}
}
function startDailyReview(mode='due'){return openDailyReview(null,mode)}
function renderDailyReview(){
  const row=dailySession,item=row?.current_item;if(!item||row.status==='completed')return;
  const q=item.question,point={de:q.title,titleSegments:q.title_segments,spans:[]},revealed=!!item.revealed_at;
  const answer=q.answer,correct=answer?.correct_answer,pending=currentDailyPending(),disabled=dailyBusy||!!pending;
  const source=q.source||{},context=source.sentence_body||'';
  let body=context?`<div class="example-box" lang="${escapeHtml(source.content_language||'und')}">${reviewContextMarkup(context,point)}</div>`:'';
  if(q.options?.length){
    const order=orderedQuizOptions({...q,question_id:`daily:${row.id}:${item.id}`});
    body+=`<div class="quiz-options" role="group" aria-label="Answer options">${order.map(({text,index},position)=>`<button class="answer${dailySelection===index?' selected':''}${revealed&&index===correct?' correct':''}${revealed&&dailySelection===index&&index!==correct?' wrong':''}" aria-pressed="${dailySelection===index}" ${disabled||revealed?'disabled':''} onclick="selectDailyAnswer(${index})">${String.fromCharCode(65+position)}. &nbsp;${escapeHtml(text)}</button>`).join('')}</div>`;
  }
  $('dailyReviewContent').innerHTML=reviewQuestionCardMarkup(`${row.completed_count+1} / ${row.total_count}`,(row.completed_count+1)/row.total_count*100,reviewQuestionMarkup(q.question,point),body,'Daily Review');
  if(revealed){
    const wrong=Number.isInteger(dailySelection)&&Number.isInteger(correct)&&dailySelection!==correct;
    const correctText=Number.isInteger(correct)?q.options[correct]:'';
    let explanation=String(answer?.explanation||'');
    const notes=(source.examples||[]).map(e=>e.context_explanation||e.explanation_context).filter(Boolean);
    explanation=[explanation,...new Set(notes)].filter(Boolean).join('\n');
    const explanationHtml=explanation.split(/\r?\n/).map(renderSimpleExample).join('<br>');
    $('dailyReviewContent').innerHTML+=reviewFeedbackMarkup(wrong?'Incorrect · Correct answer: ':correctText?'Correct answer: ':'Explanation',correctText,explanationHtml,wrong);
    $('dailyReviewActions').innerHTML=`<button class="back" onclick="showHome()">← Back to Home</button><div class="daily-rating-group" role="group" aria-label="How well did you remember?"><span>How well did you remember?</span><div>${[['forgot','Forgot'],['difficult','Difficult'],['remembered','Remembered']].map(([rating,label])=>`<button class="${rating==='remembered'?'primary':'softbtn'}${pending?.rating===rating?' daily-rating-pending':''}" ${disabled?'disabled':''} onclick="rateDailyRecall('${rating}')">${label}</button>`).join('')}</div></div>`;
  }else $('dailyReviewActions').innerHTML=`<button class="back" onclick="showHome()">← Back to Home</button><button class="primary" ${disabled?'disabled':''} onclick="revealDailyAnswer()">Show answer</button>`;
  if(dailyError)$('dailyReviewContent').innerHTML+=`<div class="inline-error" role="alert"><p>${escapeHtml(dailyError)}</p><button class="softbtn" id="retryDailyAction">Try again</button></div>`;
  const retry=$('retryDailyAction');if(retry)retry.onclick=()=>pending?rateDailyRecall(pending.rating):revealDailyAnswer();
  if(pending&&!dailyBusy&&!dailyError)$('dailyReviewContent').innerHTML+='<p class="daily-save-notice" role="status">Your last rating is waiting to sync. <button class="dashboard-text-action" onclick="retryPendingDailyRating()">Retry saving</button></p>';
}
function selectDailyAnswer(index){
  const item=dailySession?.current_item;if(dailyBusy||currentDailyPending()||!item||item.revealed_at||!Number.isInteger(index)||index<0||index>=item.question.options.length)return;
  dailySelection=index;return revealDailyAnswer();
}
async function revealDailyAnswer(){
  const row=dailySession,item=row?.current_item;if(dailyBusy||!item||item.revealed_at)return;
  const epoch=dailyEpoch;dailyBusy=true;dailyError='';renderDailyReview();
  try{
    const revealed=await dashboardRequest(`/review/daily/sessions/${row.id}/items/${item.id}/reveal`,{method:'POST'});
    if(epoch!==dailyEpoch||!dailyActive())return;dailySession.current_item=revealed;
  }catch(error){if(epoch===dailyEpoch)dailyError=error.message}
  finally{if(epoch===dailyEpoch){dailyBusy=false;renderDailyReview()}}
}
function retryPendingDailyRating(){const pending=currentDailyPending();if(pending)return rateDailyRecall(pending.rating)}
async function rateDailyRecall(rating){
  const row=dailySession,item=row?.current_item,pending=currentDailyPending();
  if(dailyBusy||!item?.revealed_at||!['forgot','difficult','remembered'].includes(rating)||(pending&&pending.rating!==rating))return;
  const epoch=dailyEpoch;dailyBusy=true;dailyError='';storeDailyPending(row.id,item.id,rating);renderDailyReview();
  try{
    const result=await dashboardRequest(`/review/daily/sessions/${row.id}/items/${item.id}/answer`,{method:'POST',body:JSON.stringify({rating})});
    storeDailyPending(row.id,item.id,null);
    if(epoch!==dailyEpoch||!dailyActive())return;
    dailySession=result.session;dailySelection=null;
    // Preserve the selected answer briefly; never advance before the save succeeds.
    const notice=document.createElement('p');notice.className='daily-save-notice';notice.textContent='Saved';notice.setAttribute('role','status');$('dailyReviewContent').appendChild(notice);
    setTimeout(async()=>{
      if(epoch!==dailyEpoch||!dailyActive())return;dailyBusy=false;
      if(dailySession.status==='completed')await loadDailyCompletion(epoch);else renderDailyReview();
    },1000);
  }catch(error){
    if(epoch!==dailyEpoch||!dailyActive())return;
    if(error.status===409){
      // Another tab may already have rated this item. Accept the saved result;
      // retrying a different rating must not create a second assessment.
      try{
        const saved=await dashboardRequest(`/review/daily/sessions/${row.id}`);
        if(epoch!==dailyEpoch||!dailyActive())return;
        if(saved.items.some(value=>value.id===item.id&&value.status==='answered')){
          dailySession=saved;dailySelection=null;dailyBusy=false;clearAcknowledgedDailyPending(saved);
          if(saved.status==='completed')await loadDailyCompletion(epoch);else renderDailyReview();
          return;
        }
      }catch(syncError){/* Keep the original pending rating for a later retry. */}
    }
    dailyBusy=false;dailyError=error.message;renderDailyReview();
  }
}
async function loadDailyCompletion(epoch=dailyEpoch){
  const row=dailySession;if(!row)return;
  try{
    const result=await dashboardRequest(`/review/daily/sessions/${row.id}/complete`,{method:'POST'});
    if(epoch!==dailyEpoch||!dailyActive())return;dailyCompletionSummary=result.summary;
    const counts={forgot:0,difficult:0,remembered:0};for(const item of row.items||[])if(item.rating in counts)counts[item.rating]++;
    const next=result.summary.total_due,random=Math.min(10,result.summary.random_available_count||0);
    const action=next?`<button class="primary" onclick="startDailyReview('due')">Review Next ${Math.min(10,next)}</button>`:result.summary.can_start_random?`<button class="primary" onclick="startDailyReview('random')">Review ${random} Random ${random===1?'Item':'Items'}</button>`:'';
    $('dailyReviewContent').innerHTML=`<div class="done-result daily-completion"><h2>${next?'Session complete.':'You’re all caught up!'}</h2><div class="completion-summary"><p class="score">${row.completed_count} / ${row.total_count} reviewed</p><p>${next?`${next} due ${next===1?'item remains':'items remain'} in your queue.`:'No knowledge points are currently due.'}</p><p class="meta">Remembered ${counts.remembered} · Difficult ${counts.difficult} · Forgot ${counts.forgot}</p></div><div class="actions completion-actions">${action}<button class="softbtn" onclick="showHome()">Done for today</button></div></div>`;
    $('dailyReviewActions').innerHTML='';
  }catch(error){if(epoch===dailyEpoch){$('dailyReviewContent').innerHTML=`<div class="stage-empty" role="alert"><h2>Session complete.</h2><p>${escapeHtml(error.message)}</p><button class="softbtn" onclick="loadDailyCompletion()">Reload summary</button></div>`;$('dailyReviewActions').innerHTML='<button class="back" onclick="showHome()">← Back to Home</button>'}}
}
// Navigation integration keeps article checkpoint handling in library-session.js.
const dashboardShowView=showView;
showView=function(id){
  if(id!=='homeView')dashboardEpoch++;
  if(id!=='dailyReviewView')dailyEpoch++;
  if(id!=='knowledgeView'&&$('knowledgeDialog').open)$('knowledgeDialog').close();
  if(id==='sourceView'&&learningLanguageReady)$('contentLanguage').value=currentLearningLanguage();
  if(id==='sourceView'&&typeof refreshUploadQuota==='function')refreshUploadQuota();
  const result=dashboardShowView(id),section=id==='homeView'||id==='dailyReviewView'?'home':id==='knowledgeView'?'knowledge':'reading';
  document.querySelectorAll('[data-main-nav]').forEach(button=>{const active=button.dataset.mainNav===section;button.classList.toggle('active',active);if(active)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current')});
  if(['homeView','libraryView','knowledgeView'].includes(id))history.replaceState(null,'',location.pathname+(id==='homeView'?'':id==='libraryView'?'?view=library':'?view=knowledge'));
  return result;
};
function initializeDashboard(){
  $('headerLanguage').onchange=async()=>{
    const code=$('headerLanguage').value;renderLearningLanguageControls();
    if(code==='__manage'){openLearningLanguageManager();return}
    try{await setLearningLanguage(code)}catch(error){toast(error.message)}
  };
  const params=new URLSearchParams(location.search);
  if(params.has('text_id')||params.has('sample'))return;
  if(params.has('daily_review'))openDailyReview(params.get('daily_review'));
  else if(params.get('view')==='library')showLibrary();else if(params.get('view')==='knowledge')showKnowledge();else showHome();
}
window.addEventListener('online',()=>{if(dailyActive()&&currentDailyPending())retryPendingDailyRating();else if(document.querySelector('#homeView.active'))showHome()});
initializeDashboard();
