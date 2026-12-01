import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/review-sync.js',import.meta.url),'utf8');
const storage=new Map(),requests=[],observers=[],notices=[];
let active=true,visible=true,offline=false,guestRows=[{text_id:9}];
const card={getBoundingClientRect:()=>({top:100,bottom:200})};
const detail=[];
const context=vm.createContext({
  console,Map,Set,Number,JSON,Date,Intl,
  localStorage:{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)},
  window:{innerHeight:800,addEventListener(){}},
  document:{get visibilityState(){return visible?'visible':'hidden'},documentElement:{lang:'en'},addEventListener(){},
    querySelector(selector){if(selector==='#readingView.active')return active?{}:null;if(selector==='#readingView .knowledge-pause')return card;if(selector==='#knowledgeDetails .knowledge-detail-body')return {appendChild:s=>detail.push(s)};return null},
    createElement:()=>({setAttribute(){},className:'',innerHTML:''})},
  IntersectionObserver:class{constructor(callback){this.callback=callback;observers.push(this)}observe(){}disconnect(){}},
  crypto:{randomUUID:()=>`attempt-${requests.length}`},
  toast:message=>notices.push(message),
  readLocalArticles:()=>JSON.parse(JSON.stringify(guestRows)),writeLocalArticles:rows=>{guestRows=rows},
  databaseRequest:async(path,options)=>{requests.push({path,payload:JSON.parse(options.body)});if(offline)throw new Error('offline');if(path==='/stale')throw Object.assign(new Error('deleted'),{status:404});return {}},
});
vm.runInContext(`
let readingDatabaseUser=7,isDemo=false,persistedArticleId=9,sentenceIndex=0,activePointOffset=0,quizPhase='active';
let readingAccountPromise=null;async function initializeReadingAccount(){}
let points=[{persistedId:21}],sentences=[{id:1}],knowledgeRows=[{id:21,review_memory:{review_state:'learning',next_review_at:'2026-12-03T12:00:00Z'}}];
const confirmedAnswers=new Set();let answers={},question={question_id:'rq:31',options:['a','b','c','d']};
function renderReading(){}function currentPoints(){return [0]}function currentQuizQuestion(){return question}
function chooseAnswer(index,event){if(event?.detail>1||confirmedAnswers.has(question.question_id)||!Number.isInteger(index)||index<0||index>3)return;answers[question.question_id]=index;confirmedAnswers.add(question.question_id)}
function openKnowledge(){}function escapeHtml(text){return String(text)}
`,context);
vm.runInContext(source,context);
const run=code=>vm.runInContext(code,context);
const settle=()=>run('flushReviewWrites()');
const intersect=()=>observers.at(-1)?.callback([{isIntersecting:true}]);

// Analysis/preview and an unselected full article never count as Reading exposure.
active=false;run('renderReading()');assert.equal(observers.length,0);
active=true;run('sentenceIndex=-1;renderReading()');assert.equal(observers.length,0);
run('sentenceIndex=0;renderReading()');assert.equal(requests.length,0,'Off-screen card is not yet encountered');
intersect();await settle();
assert.equal(requests.length,1);
assert.deepEqual(requests[0],{path:'/articles/9/exposures',payload:{sentence_id:1,knowledge_point_ids:[21]}});
run('renderReading()');intersect();await settle();assert.equal(requests.length,1,'Rerender does not re-enroll');
visible=false;run('points=[{persistedId:22}];renderReading()');assert.equal(observers.length,2);
visible=true;run('renderReading()');intersect();await settle();assert.equal(requests.length,2);

run('chooseAnswer(2)');await settle();
assert.equal(requests.at(-1).path,'/articles/9/review/answers');
assert.equal(requests.at(-1).payload.question_id,31);
assert.equal(requests.at(-1).payload.selected_answer,2);
assert.ok(requests.at(-1).payload.attempt_id);
const count=requests.length;
run('chooseAnswer(1)');await settle();assert.equal(requests.length,count,'Locked answer creates one event');
run("question={question_id:'rq:32',options:['a','b','c','d']};chooseAnswer(2,{detail:2})");await settle();assert.equal(requests.length,count);

// Offline retry retains the exact submission identity and is scoped to its account.
offline=true;
run('chooseAnswer(1)');await settle();
const failed=JSON.stringify(requests.at(-1)),pending=storage.get('linktext.review.pending.v1:7');
assert.ok(Object.keys(JSON.parse(pending)).length);
run('readingDatabaseUser=8');await settle();assert.equal(JSON.stringify(requests.at(-1)),failed);
offline=false;run('readingDatabaseUser=7');await run('initializeReadingAccount()');await settle();
assert.equal(JSON.stringify(requests.at(-1)),failed,'Retry cannot count a second recall');
assert.deepEqual(JSON.parse(storage.get('linktext.review.pending.v1:7')),{});
run("queueReviewWrite('stale','/stale',{});queueReviewWrite('valid','/valid',{})");await settle();
assert.equal(requests.at(-1).path,'/valid','A rejected article cannot block later valid reviews');
assert.ok(JSON.parse(storage.get('linktext.review.rejected.v1:7')).stale);

// Guest encounters are explicit evidence for import, without pretending a DB user exists.
run('readingDatabaseUser=null;points=[{persistedId:23}];renderReading()');intersect();await settle();
assert.equal(guestRows[0].reading_exposures[0].knowledge_point_id,23);
assert.equal(guestRows[0].reading_exposures[0].sentence_id,1);
assert.ok(guestRows[0].reading_exposures[0].at>0);
run('openKnowledge(21)');assert.equal(detail.length,1);assert.ok(detail[0].innerHTML.includes('Next review:'));
assert.ok(!detail[0].innerHTML.includes('Review Now'));
console.log('Review synchronization checks passed');
