import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const engine=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/engine.js',import.meta.url),'utf8');
const source=engine.slice(engine.indexOf('function readingExplanationLines('),engine.indexOf('function quoteSentence('));
const sandbox=vm.createContext({assert});
const lexicalContract=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/lexical-contract.js',import.meta.url),'utf8');
vm.runInContext(`
${lexicalContract}
const sentences=[{id:1,de:'A contextual sentence'}],sentenceIndex=0;
const escapeHtml=text=>String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
${source}
const point={type:'语法重点',sourceExamples:[{sentence_id:1,context_explanation:'correlative conjunction；both … and; links two parallel adjectives'},{sentence_id:2,context_explanation:'Must not show another sentence'}]};
const html=renderReadingExplanation(point);
assert.equal(html,'<ul class="hint-list reading-context-list"><li>correlative conjunction</li><li>both … and</li><li>links two parallel adjectives</li></ul>');
assert.ok(!html.includes('这句话里的用法'));
assert.deepEqual(readingExplanationLines(' = First；； • Second;\\n - Third; '),['First','Second','Third']);
assert.equal(renderReadingExplanation({type:'语法重点',sourceExamples:[{sentence_id:1,explanation_context:'<script>;context'}]}),'<ul class="hint-list reading-context-list"><li>&lt;script&gt;</li><li>context</li></ul>');
const vocab=renderReadingExplanation({type:'重点词汇',meaning:'Meaning',sourceExamples:[{sentence_id:'1',context_explanation:'Context；Usage',context_reason:'usage_difference',context_quality_checked:true,context_evidence:['contextual']}]});
assert.equal((vocab.match(/<ul/g)||[]).length,1,'One list ensures only its first item receives the bold style');
assert.equal((vocab.match(/<li>/g)||[]).length,3);
assert.equal(renderReadingExplanation({type:'语法重点'}),'');
`,sandbox);
console.log('Reading context explanation checks passed');
