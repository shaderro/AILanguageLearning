import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/library-session.js',import.meta.url),'utf8').split('const entryParams=')[0];
const storage=new Map(),timers=[];
const context=vm.createContext({assert,console,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},setTimeout:fn=>timers.push(fn),window:{addEventListener(){}},history:{replaceState(){}},location:{pathname:'/analyze-text.html'},timers});
await vm.runInContext(`(async()=>{
let cardIndex=0,expanded=false,sentenceIndex=0,activePointOffset=0,readingExpanded=false,translated=false,furthestSentenceIndex=0,readingModeState='normal',readingReturnState=null,revisitKnowledgeOpen=false;
let known=new Set(),learningIds=[],answers={},confirmedAnswers=new Set(),quizIndex=0,quizPhase='idle',reviewQuestions=[],reviewQueue=[],reviewQueueIndex=0,reviewOriginalAnswers=null,quizOptionOrders=new Map();
let isDemo=false,persistedArticleId=null,points=[],sentences=[],articleText='',readingArticleSentences=null,renderedSentenceIndex=-1,reviewGenerationLanguage=null;
const sessionState={},elements=new Map(),$=id=>{if(!elements.has(id))elements.set(id,{value:'',classList:{add(){}},replaceChildren(){}});return elements.get(id)};
const document={querySelector:()=>({textContent:''})};let visible='',reviewRequests=0,completionRenders=0,advances=0;
function showView(id){visible=id}
function renderCard(){}function renderReading(){}function renderQuiz(){}function finishSession(){persistedArticleId=null}
function toast(message){throw new Error(message)}
function updateContentLanguage(){}
function reviewUiLanguage(){return 'English'}
function currentQuizQuestion(){return reviewQuestions[quizIndex]}
function continueQuiz(){advances++}
function renderCompletion(){completionRenders++}
function startReading(){readingModeState=articleStudyCompleted()?'full':'normal';sentenceIndex=readingModeState==='full'?-1:0;showView('readingView')}
async function requestReviewQuiz(){reviewRequests++;quizPhase='active';showView('quizView')}
const dataset={status:'completed',text_id:1,title:'Article',raw_text:'Sentence one. Sentence two.',level:'B1'};
async function readingRequest(){return dataset}
function mapAnalysisToUi(){points=[{id:'vocab:1'},{id:'grammar:1'}];sentences=[{id:1},{id:2}]}
function resetLearning(){cardIndex=0;expanded=false;sentenceIndex=0;quizIndex=0;quizPhase='idle';known.clear();learningIds=points.map(p=>p.id);answers={};confirmedAnswers.clear();reviewQuestions=[]}
function resetQuizOptions(){quizOptionOrders.clear()}
${source}
assert.ok(libraryCardActions({text_id:1,status:'completed'}).includes('>Start →</button>'),'Analysis completed is not study completed');
assert.ok(libraryCardStatus({text_id:1}).includes('library-new-badge'));
await openLibraryArticle(1,'start');assert.equal(visible,'prepView');assert.equal(studySession(1).status,'in_progress');
assert.ok(libraryCardStatus({text_id:1}).includes('In progress'));
cardIndex=1;expanded=true;renderCard();showView('libraryView');assert.ok(libraryCardActions({text_id:1}).includes('>Continue →</button>'));
await openLibraryArticle(1);assert.equal(cardIndex,1);assert.equal(expanded,true);assert.equal(visible,'prepView');
sentenceIndex=1;furthestSentenceIndex=1;readingExpanded=true;showView('readingView');showView('libraryView');await openLibraryArticle(1);
assert.equal(visible,'readingView');assert.equal(sentenceIndex,1);assert.equal(furthestSentenceIndex,1);assert.equal(readingExpanded,true);
reviewQuestions=[{question_id:'q1',correct_answer:0,options:['a','b','c','d']}];quizIndex=0;quizPhase='active';answers={q1:0};confirmedAnswers.add('q1');quizOptionOrders.set('q1',[3,1,0,2]);showView('quizView');showView('libraryView');await openLibraryArticle(1);
assert.equal(visible,'quizView');assert.equal(answers.q1,0);assert.equal(confirmedAnswers.has('q1'),true);assert.equal(quizOptionOrders.get('q1')[0],3);assert.equal(timers.length,1);timers[0]();assert.equal(advances,1,'Resuming a confirmed correct answer still advances');
quizPhase='completed';renderCompletion();showView('doneView');showView('libraryView');assert.ok(libraryCardStatus({text_id:1}).includes('Finished'));const completed=libraryCardActions({text_id:1});for(const label of ['Start Over','Read','Review Questions→'])assert.ok(completed.includes('>'+label+'</button>'));
assert.deepEqual(studySession(1),{status:'completed'},'Completed articles retain no cursor or answers');
await openLibraryArticle(1,'read');assert.equal(visible,'readingView');assert.equal(sentenceIndex,-1);assert.equal(readingModeState,'full');assert.equal(studySession(1).status,'completed','Rereading preserves completion');
await openLibraryArticle(1,'review');assert.equal(reviewRequests,1);assert.equal(learningIds.length,2,'Review Questions includes mastered points too');assert.equal(studySession(1).status,'completed');
await openLibraryArticle(1,'restart');assert.equal(visible,'prepView');assert.equal(cardIndex,0);assert.equal(quizIndex,0);assert.equal(Object.keys(answers).length,0);assert.equal(studySession(1).status,'completed');
cardIndex=1;renderCard();showView('libraryView');assert.ok(libraryCardActions({text_id:1}).includes('>Start Over</button>'));
await openLibraryArticle(1,'restart');assert.equal(cardIndex,0);assert.deepEqual(studySession(1),{status:'completed'});
await openLibraryArticle(1,'review');quizIndex=1;renderQuiz();showView('libraryView');await openLibraryArticle(1,'review');assert.equal(quizIndex,0);assert.equal(studySession(1).status,'completed');
assert.ok(!libraryCardActions({text_id:2}).includes('Continue'),'Other articles remain untouched');
console.log('Library session state, resume and completed actions checks passed');
})()`,context);
