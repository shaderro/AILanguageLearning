import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/flow.js',import.meta.url),'utf8');
const helpers=source.slice(source.indexOf('function reviewUiLanguage()'),source.indexOf('function submitQuiz()'));
const sandbox=vm.createContext({assert});
const lexicalContract=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/lexical-contract.js',import.meta.url),'utf8');
vm.runInContext(`
${lexicalContract}
let language='en';
const document={documentElement:{get lang(){return language}}};
const localStorage={getItem:()=>'zh'};
const escapeHtml=text=>String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const sentences=[{id:1,de:'Die Teilung Deutschlands.'}];
${helpers}
const point={de:'die Teilung',spans:[{sentenceId:1,start:4,end:11}]};
const question={question_type:'vocabulary_in_context',question:'Was bedeutet Teilung? Die Teilung Deutschlands.'};
const stem=reviewQuestionStem(question,point,sentences[0].de);
assert.equal(stem,'What does “die Teilung” mean in this sentence?');
assert.ok(!stem.includes('Deutschlands'));
assert.ok(reviewQuestionMarkup(stem,point).includes('<strong>die Teilung</strong>'));
assert.equal(reviewContextMarkup(sentences[0].de,point),'Die <strong>Teilung</strong> Deutschlands.');
assert.equal(reviewQuestionMarkup('What does the um .... zu part express in this sentence?',{de:'um ... zu + Infinitiv'}),'What does the “<strong>um .... zu</strong>” part express in this sentence?');
assert.equal(reviewQuestionMarkup('What does **um ... zu** express?',{}),'What does “<strong>um ... zu</strong>” express?');
assert.equal(reviewQuestionMarkup('What does um … zu express?',{de:'um ... zu'}),'What does “<strong>um … zu</strong>” express?');
assert.equal(reviewQuestionMarkup('如何理解 **把**？',{}),'如何理解 “<strong>把</strong>”？');
assert.equal(reviewQuestionMarkup('Explain **<img>**',{}),'Explain “<strong>&lt;img&gt;</strong>”');
const grammar={de:'Auch wenn + Nebensatz'};
assert.equal(reviewQuestionMarkup('What does the clause introduced by auch wenn express?',grammar),'What does the clause introduced by “<strong>auch wenn</strong>” express?');
for(const cited of ['“**auch wenn**”','**“auch wenn”**','“auch wenn”','**auch wenn**'])assert.equal(reviewQuestionMarkup('Explain '+cited,grammar),'Explain “<strong>auch wenn</strong>”');
language='zh';
assert.equal(reviewQuestionStem(question,point,sentences[0].de),'“die Teilung”在这句话中是什么意思？');
assert.equal(reviewQuestionMarkup('<script>',{de:'<script>'}),'“<strong>&lt;script&gt;</strong>”');
`,sandbox);
console.log('Review formatting checks passed');
