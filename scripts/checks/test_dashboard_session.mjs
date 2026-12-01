import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const root=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const source=readFileSync(new URL('dashboard.js',root),'utf8');
const flow=readFileSync(new URL('flow.js',root),'utf8');
const elements=new Map(),storage=new Map(),requests=[],timers=[];
let fail=true,active=true;
function element(id){if(!elements.has(id))elements.set(id,{innerHTML:'',appendChild(){},setAttribute(){}});return elements.get(id)}
const context=vm.createContext({console,Date,Map,Set,JSON,Number,URLSearchParams,
  localStorage:{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)},
  document:{querySelector:()=>active?{}:null,createElement:()=>({setAttribute(){}})},
  $:element,escapeHtml:text=>String(text??''),renderSimpleExample:text=>text,
  reviewQuestionMarkup:text=>text,reviewContextMarkup:text=>text,
  orderedQuizOptions:q=>q.options.map((text,index)=>({text,index})),
  setTimeout:(callback,ms)=>{timers.push({callback,ms})},
  request:async(path,options)=>{
    requests.push({path,payload:JSON.parse(options.body)});
    if(fail)throw new Error('offline');
    return {session:{id:'s1',status:'in_progress',mode:'due',completed_count:1,total_count:2,remaining_count:1,
      items:[{id:1,status:'answered',rating:'remembered'},{id:2,status:'pending'}],
      current_item:{id:2,position:1,question:{title:'next',question:'Next question',options:[],source:{}}}}};
  }});
vm.runInContext(flow.slice(flow.indexOf('function reviewQuestionCardMarkup('),flow.indexOf('function reviewUiLanguage()')),context);
vm.runInContext(source.slice(0,source.indexOf('// Navigation integration')),context);
const run=code=>vm.runInContext(code,context);
run(`let readingDatabaseUser=7;dashboardRequest=request;
dailySession={id:'s1',status:'in_progress',completed_count:0,total_count:2,remaining_count:2,
items:[{id:1,status:'pending'},{id:2,status:'pending'}],current_item:{id:1,position:0,revealed_at:'2026-12-01T00:00:00Z',
question:{title:'word',question:'What does word mean?',options:['a','b','c','d'],source:{sentence_body:'A word.'},answer:{correct_answer:0,explanation:'Definition'}}}};
const articleAnswers={existing:'preserve'};`);

await run("rateDailyRecall('remembered')");
assert.equal(requests.length,1);
assert.equal(run('currentDailyPending().rating'),'remembered');
assert.ok(element('dailyReviewContent').innerHTML.includes('offline'));
assert.equal(timers.length,0,'A failed save never advances');
await run("rateDailyRecall('forgot')");assert.equal(requests.length,1,'A pending rating cannot be changed after a possible lost acknowledgement');
fail=false;
await run('retryPendingDailyRating()');
assert.deepEqual(requests[0],requests[1],'Retry reuses the exact session/item/rating');
assert.equal(run('currentDailyPending()'),undefined);
assert.equal(timers.length,1);assert.equal(timers[0].ms,1000);
assert.ok(!element('dailyReviewContent').innerHTML.includes('Your last rating is waiting'),'Normal save does not flash an offline warning');
await run("rateDailyRecall('remembered')");assert.equal(requests.length,2,'Double click is blocked during the pause');
await timers[0].callback();
assert.ok(element('dailyReviewContent').innerHTML.includes('2 / 2'));
assert.ok(element('dailyReviewContent').innerHTML.includes('Next question'));
assert.equal(run('articleAnswers.existing'),'preserve');

// A response arriving after navigation may acknowledge storage but must not
// replace the destination view or start an automatic next-question timer.
run("dailyBusy=false;dailySession.current_item.revealed_at='2026-12-01T00:00:00Z';dailySession.current_item.question.answer={explanation:'Next'};");
let resolveAnswer;
context.deferred=()=>new Promise(resolve=>{resolveAnswer=resolve});
run('dashboardRequest=deferred');
const inFlight=run("rateDailyRecall('forgot')");
run('dailyEpoch++');active=false;
const previousMarkup=element('dailyReviewContent').innerHTML;
resolveAnswer({session:{id:'s1',status:'completed',completed_count:2,total_count:2,items:[]}});
await inFlight;
assert.equal(element('dailyReviewContent').innerHTML,previousMarkup);
assert.equal(timers.length,1);
active=true;
context.savedByOtherTab={id:'s1',status:'in_progress',completed_count:1,total_count:2,remaining_count:1,
  items:[{id:2,status:'answered',rating:'remembered'},{id:3,status:'pending'}],
  current_item:{id:3,question:{title:'another',question:'Saved progress from another tab',options:[],source:{}}}};
run(`dailyBusy=false;dashboardRequest=async(path,options)=>{if(options?.method==='POST')throw Object.assign(new Error('already answered'),{status:409});return savedByOtherTab;}`);
await run("rateDailyRecall('forgot')");
assert.equal(run('dailySession.current_item.id'),3);
assert.equal(run('currentDailyPending()'),undefined);
assert.ok(element('dailyReviewContent').innerHTML.includes('Saved progress from another tab'));
console.log('Daily Review rating persistence, retry, one-second pause, double-click and navigation-race checks passed');
