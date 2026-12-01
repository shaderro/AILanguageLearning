// Learning progress is independent of analysis status and knowledge mastery.
const STUDY_PROGRESS_KEY='linktext.analyze.sessions.v1';
let activeStudyView=null,suppressStudySave=false;
function readStudySessions(){try{const all=JSON.parse(localStorage.getItem(STUDY_PROGRESS_KEY)||'{}');let changed=false;for(const id of Object.keys(all))if(all[id]?.status==='completed'&&Object.keys(all[id]).length>1){all[id]={status:'completed'};changed=true}if(changed)localStorage.setItem(STUDY_PROGRESS_KEY,JSON.stringify(all));return all}catch{return {}}}
function studySession(id){
  if(typeof readingDatabaseUser!=='undefined'&&readingDatabaseUser){const state=databaseStudyStates.get(Number(id));return state?{...state.checkpoint,status:state.status,revision:state.revision}:null}
  const state=readStudySessions()[String(id)]||null;
  return state?.status==='completed'?{status:'completed'}:state;
}
function storeStudySession(id,state){
  const previous=studySession(id);
  if(previous?.status==='completed')state={status:'completed'};
  if(state.status==='completed')state={status:'completed'};
  if(typeof readingDatabaseUser!=='undefined'&&readingDatabaseUser){queueDatabaseStudy(id,state);return}
  const all=readStudySessions();all[String(id)]=state;localStorage.setItem(STUDY_PROGRESS_KEY,JSON.stringify(all));
}
function articleStudyCompleted(){return !!persistedArticleId&&studySession(persistedArticleId)?.status==='completed'}
function completeStudySession(){if(!isDemo&&persistedArticleId&&!articleStudyCompleted())storeStudySession(persistedArticleId,{status:'completed'})}
function libraryCardStatus(article){
  const status=studySession(Number(article.text_id))?.status;
  if(status==='completed')return '<span class="library-study-status">· <span>Finished</span></span>';
  if(status==='in_progress')return '<span class="library-study-status library-study-in-progress">· <span>In progress</span></span>';
  return '<span class="library-new-badge">New</span>';
}
function libraryCardActions(article,statusOverride=null){
  const id=Number(article.text_id),status=statusOverride||studySession(id)?.status;
  const button=(label,action,secondary=false)=>`<button type="button" class="library-action${secondary?' library-action-secondary':''}" onclick="openSavedArticle(${id},'${action}')">${label}</button>`;
  return `<div class="library-actions${status==='completed'?' library-actions-completed':''}">${status==='completed'?button('Start Over','restart',true)+button('Read','read',true)+button('Review Questions→','review'):button(status==='in_progress'?'Continue →':'Start →',status==='in_progress'?'continue':'start')}</div>`;
}
function articleOpenedTime(article){
  const time=Date.parse(article.last_opened_at);
  return Number.isFinite(time)&&time>0?time:0;
}
function sortLibraryArticles(rows){
  // Keep incoming order for missing, invalid or equal opening times.
  // Created timestamps and IDs do not represent opening history.
  return rows.map((article,index)=>({article,index}))
    .sort((a,b)=>articleOpenedTime(b.article)-articleOpenedTime(a.article)||a.index-b.index)
    .map(({article})=>article);
}
async function recordLibraryOpen(id){
  const opened=await readingRequest(`/articles/${id}/open`,{method:'POST'});
  if(typeof libraryRows!=='undefined'&&opened.last_opened_at){const row=libraryRows.find(a=>Number(a.text_id)===Number(id));if(row)row.last_opened_at=opened.last_opened_at}
  return opened;
}
function persistStudySession(){
  if(suppressStudySave||isDemo||!persistedArticleId||!['prepView','readingView','quizView'].includes(activeStudyView))return;
  const previous=studySession(persistedArticleId);
  if(previous?.status==='completed')return;
  if(activeStudyView==='quizView'&&['loading','error'].includes(quizPhase))return;
  const status='in_progress';
  try{storeStudySession(persistedArticleId,{
    version:1,status,view:activeStudyView,updatedAt:Date.now(),cardIndex,expanded,
    sentenceIndex,activePointOffset,readingExpanded,translated,furthestSentenceIndex,readingModeState,readingReturnState,revisitKnowledgeOpen,
    known:[...known],learningIds:[...learningIds],answers:{...answers},confirmedAnswers:[...confirmedAnswers],
    quizIndex,quizPhase,reviewQuestions,reviewQueue:[...reviewQueue],reviewQueueIndex,reviewOriginalAnswers,
    quizOptionOrders:[...quizOptionOrders],uiLanguage:reviewUiLanguage()
  })}catch(error){console.warn('Unable to save article progress',error)}
}
function restoreStudySession(saved){
  const bounded=(value,max)=>Math.max(0,Math.min(Number.isInteger(value)?value:0,max));
  cardIndex=bounded(saved.cardIndex,points.length);expanded=!!saved.expanded;
  sentenceIndex=bounded(saved.sentenceIndex,sentences.length);activePointOffset=bounded(saved.activePointOffset,points.length);
  readingExpanded=!!saved.readingExpanded;translated=!!saved.translated;
  furthestSentenceIndex=bounded(saved.furthestSentenceIndex,Math.max(0,sentences.length-1));
  readingArticleSentences=sentences;readingModeState=saved.readingModeState==='revisit'?'revisit':'normal';readingReturnState=saved.readingReturnState||null;revisitKnowledgeOpen=!!saved.revisitKnowledgeOpen;renderedSentenceIndex=-1;
  known.clear();for(const point of points)if(point.learnStatus==='mastered'||(!point.learnStatus&&(saved.known||[]).includes(point.id)))known.add(point.id);
  learningIds=(saved.learningIds||[]).filter(id=>points.some(p=>p.id===id));
  answers={...(saved.answers||{})};confirmedAnswers.clear();for(const id of saved.confirmedAnswers||[])confirmedAnswers.add(id);
  reviewQuestions=saved.uiLanguage===reviewUiLanguage()&&Array.isArray(saved.reviewQuestions)?saved.reviewQuestions:[];
  quizIndex=bounded(saved.quizIndex,reviewQuestions.length);quizPhase=['active','mistakeReview','completed','empty'].includes(saved.quizPhase)?saved.quizPhase:'idle';
  reviewQueue=(saved.reviewQueue||[]).filter(i=>Number.isInteger(i)&&i>=0&&i<reviewQuestions.length);reviewQueueIndex=bounded(saved.reviewQueueIndex,reviewQueue.length);reviewOriginalAnswers=saved.reviewOriginalAnswers||null;
  quizOptionOrders.clear();for(const [id,order] of saved.quizOptionOrders||[])if(Array.isArray(order))quizOptionOrders.set(id,order);
  sessionState.mastered_ids=known;sessionState.learning_ids=learningIds;sessionState.user_answers=answers;sessionState.quiz_questions=reviewQuestions;
  sessionState.current_question_index=quizIndex;sessionState.quiz_completed=saved.status==='completed';
}
async function openLibraryArticle(id,action='continue'){
  persistStudySession();
  if(typeof flushStudyWrites==='function')await flushStudyWrites();
  suppressStudySave=true;
  try{
    const data=await readingRequest(`/articles/${id}`);
    if(typeof ensureArticleLearningLanguage==='function')await ensureArticleLearningLanguage(data.content_language||data.language||'de');
    id=data.text_id;const saved=studySession(id);
    if(data.status!=='completed')throw new Error(data.status==='failed'?'Analysis failed. Please import this article again.':'This article is still processing. Try again shortly.');
    mapAnalysisToUi(data);articleText=data.raw_text;persistedArticleId=data.text_id;isDemo=false;
    await recordLibraryOpen(id);
    $('demoBadge').classList.add('hidden');resetLearning();resetQuizOptions();
    reviewGenerationLanguage=null;readingArticleSentences=null;renderedSentenceIndex=-1;readingModeState='normal';readingReturnState=null;furthestSentenceIndex=0;
    $('sentenceList').replaceChildren();$('levelSelect').value=data.level||'B1';const languageSelect=$('contentLanguage');if(languageSelect)languageSelect.value=data.content_language||data.language||'de';updateContentLanguage();document.querySelector('.title').textContent=data.title;
    history.replaceState(null,'',`?text_id=${data.text_id}`);
    if(action==='start'||action==='restart'){if(saved?.status!=='completed')storeStudySession(id,{status:'in_progress',view:'prepView'});activeStudyView=null;suppressStudySave=false;showView('prepView');return}
    if(action==='read'){activeStudyView=null;suppressStudySave=false;startReading();return}
    if(action==='review'){learningIds=points.map(p=>p.id);activeStudyView=null;suppressStudySave=false;await requestReviewQuiz();return}
    if(saved?.status==='in_progress')restoreStudySession(saved);
    activeStudyView=null;suppressStudySave=false;
    if(saved?.status==='completed'){startReading();return}
    if(saved?.view==='readingView'){showView('readingView');return}
    if(saved?.view==='quizView'){
      if(!reviewQuestions.length){const resumeIndex=saved.quizIndex||0;await requestReviewQuiz();if(quizPhase==='active'){quizIndex=Math.min(resumeIndex,Math.max(0,reviewQuestions.length-1));renderQuiz()}return}
      if(!['active','mistakeReview'].includes(quizPhase))quizPhase='active';
      showView('quizView');
      // A reload during the correct-answer pause must still advance automatically.
      const question=currentQuizQuestion(),state=answers;
      if(question&&confirmedAnswers.has(question.question_id)&&answers[question.question_id]===question.correct_answer)setTimeout(()=>{if(answers===state&&currentQuizQuestion()===question&&activeStudyView==='quizView')continueQuiz()},1000);
      return;
    }
    showView('prepView');
  }catch(error){toast(error.message)}finally{suppressStudySave=false}
}
// Save before navigation and after each stage rerender, including answer selections.
const studyShowView=showView;
showView=function(id){persistStudySession();activeStudyView=id;studyShowView(id);persistStudySession()};
const studyRenderCard=renderCard;renderCard=function(){studyRenderCard();persistStudySession()};
const studyRenderReading=renderReading;renderReading=function(){studyRenderReading();persistStudySession()};
const studyRenderQuiz=renderQuiz;renderQuiz=function(){studyRenderQuiz();persistStudySession()};
const studyRenderCompletion=renderCompletion;renderCompletion=function(...args){if(['completed','empty'].includes(quizPhase))completeStudySession();studyRenderCompletion(...args)};
const studyFinishSession=finishSession;finishSession=function(){persistStudySession();activeStudyView=null;studyFinishSession()};
window.addEventListener('pagehide',persistStudySession);
window.addEventListener('beforeunload',persistStudySession);
window.addEventListener('online',()=>{if(typeof readingDatabaseUser!=='undefined'&&readingDatabaseUser){for(const [id,pending] of Object.entries(readPendingStudies()))queueDatabaseStudy(id,{...pending.checkpoint,status:pending.status})}});
const entryParams=new URLSearchParams(location.search);
if(entryParams.get('text_id'))openSavedArticle(Number(entryParams.get('text_id')));else if(entryParams.has('sample'))loadDemo();
