import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const root=new URL('../../',import.meta.url);
const flow=readFileSync(new URL('frontend/my-web-ui/public/analyze-text/flow.js',root),'utf8');
const engine=readFileSync(new URL('frontend/my-web-ui/public/analyze-text/engine.js',root),'utf8');
const line=(source,name)=>source.split(/\r?\n/).find(line=>line.startsWith(`function ${name}(`));
const elements=new Map();
function element(id){
  if(!elements.has(id)){
    const classes=new Set();
    elements.set(id,{innerHTML:'',textContent:'',disabled:false,classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle(c,on){on?classes.add(c):classes.delete(c)}}});
  }
  return elements.get(id);
}
let clock=0;const timers=[];
function setTimeout(callback,delay){timers.push({callback,at:clock+delay})}
function tick(ms){clock+=ms;for(const timer of timers.filter(t=>t.at<=clock)){timers.splice(timers.indexOf(timer),1);timer.callback()}}
const context=vm.createContext({assert,element,console,setTimeout,tick});
const lexicalContract=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/lexical-contract.js',import.meta.url),'utf8');
vm.runInContext(`
${lexicalContract}
let uiLanguage='en',storedLanguage='zh',randomValue=0;
const localStorage={getItem:()=>storedLanguage};
const document={documentElement:{get lang(){return uiLanguage}},querySelector:()=>({})};
const $=element;
function escapeHtml(text){return String(text??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')}
Math.random=()=>randomValue;
${flow.slice(flow.indexOf('const quizOptionOrders='),flow.indexOf('// Figma'))}
${flow.slice(flow.indexOf('function reviewUiLanguage()'),flow.indexOf('function submitQuiz()'))}
${flow.slice(flow.indexOf('function renderQuiz()'),flow.indexOf('function reviewUiLanguage()'))}
${line(engine,'currentQuizQuestion')}
${line(engine,'continueQuiz')}
${line(flow,'reviewMistakes')}
let finished=false,lastView='',reviewOriginalAnswers=null;
function renderCompletion(){finished=true}
function showView(view){lastView=view;if(view==='quizView')renderQuiz()}
const points=[{id:'vocab:1',de:'Teilung',sentenceIds:[1],spans:[]}];
const sentences=[{id:1,de:'Die Teilung Deutschlands.'}];
const original=[{question_id:'q1',question_type:'vocabulary_in_context',question:'Old Chinese prompt',options:['Division','Unity','Border','Country'],correct_answer:0,explanation:'Division fits.',related_knowledge_point_ids:['vocab:1']},
{question_id:'q2',question_type:'grammar_understanding',question:'What relationship does it express?',options:['Duration','Contrast','Cause','Result'],correct_answer:0,explanation:'Duration fits.',related_knowledge_point_ids:['vocab:1']}];
let reviewQuestions=JSON.parse(JSON.stringify(original)),quizPhase='active',quizIndex=0,answers={},reviewQueue=[],reviewQueueIndex=0;
const confirmedAnswers=new Set(),sessionState={};

assert.equal(reviewUiLanguage(),'English','Visible English UI takes priority over stale Chinese storage');
uiLanguage='zh-CN';assert.equal(reviewUiLanguage(),'Chinese');uiLanguage='en';
renderQuiz();
assert.ok($('quizList').innerHTML.includes('What does'));
assert.ok($('quizSubmit').classList.contains('hidden'),'No confirmation step before answering');
const firstOrder=orderedQuizOptions(reviewQuestions[0]).map(o=>o.index);
assert.equal(firstOrder.indexOf(0),3,'The original A answer can be displayed as D');
assert.deepEqual(orderedQuizOptions(reviewQuestions[0]).map(o=>o.index),firstOrder,'Rerender retains option order');
randomValue=.999;resetQuizOptions();
assert.notDeepEqual(orderedQuizOptions(reviewQuestions[0]).map(o=>o.index),firstOrder,'New attempt reshuffles');
assert.deepEqual(reviewQuestions,original,'Shuffle never mutates cached options or correct indices');

resetQuizOptions();randomValue=0;renderQuiz();chooseAnswer(0);
assert.equal(quizIndex,0,'Correct answer remains visible');
assert.ok($('quizList').innerHTML.includes('selected correct'),'Correct selection is highlighted');
chooseAnswer(1);assert.equal(answers.q1,0,'Selection is locked during delay');
tick(999);assert.equal(quizIndex,0,'Waits for a full second');
tick(1);assert.equal(quizIndex,1,'Automatically advances after one second');
assert.equal(answers.q1,0,'Scores use the original option index');
assert.ok(!$('quizList').innerHTML.includes('Division fits.'),'Correct answer shows no explanation');
chooseAnswer(0,{detail:2});assert.equal(quizIndex,1,'A double click cannot answer the next question');
chooseAnswer(1);
assert.equal(quizIndex,1,'Wrong answer waits for manual continuation');
assert.ok(confirmedAnswers.has('q2'));
assert.ok($('quizList').innerHTML.includes('answer  correct'),'Correct option is highlighted green');
assert.ok($('quizList').innerHTML.includes('Correct answer: D'),'Feedback letter follows shuffled order');
assert.ok(!$('quizSubmit').classList.contains('hidden'));
chooseAnswer(0);assert.equal(answers.q2,1,'Answered question is locked');
continueQuiz();assert.equal(lastView,'doneView');assert.equal(sessionState.quiz_completed,true);

reviewMistakes();assert.equal(quizPhase,'mistakeReview');
assert.equal(currentQuizQuestion().question_id,'q2');
lastView='quizView';chooseAnswer(0);assert.equal(lastView,'quizView','Mistake review also pauses');
tick(1000);assert.equal(lastView,'doneView','Correct mistake review advances after one second');
assert.equal(reviewOriginalAnswers.q2,1,'Mistake review preserves original score');
assert.deepEqual(reviewQuestions,original);
`,context);
console.log('Review interaction checks passed');
