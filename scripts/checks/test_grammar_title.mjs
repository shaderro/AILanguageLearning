import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const engine=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/engine.js',import.meta.url),'utf8');
const flow=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/flow.js',import.meta.url),'utf8');
const component=engine.slice(engine.indexOf('function renderSemanticTitle('),engine.indexOf('function renderGrammarCard('));
const catalog=flow.slice(flow.indexOf('function renderKnowledgeTitle('),flow.indexOf('function renderKnowledge(){'));
const mapper=engine.slice(engine.indexOf('function mapAnalysisToUi('),engine.indexOf("document.addEventListener('keydown'"));
const lexicalContract=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/lexical-contract.js',import.meta.url),'utf8');
vm.runInNewContext(`
${lexicalContract}
const escapeHtml=text=>String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
let savedReview,sentences,points;const sessionState={};
${component}
${catalog}
${mapper}
for(const entries of [
[['weniger','target_form'],[' ... ','operator'],['als','target_form']],
[['um','target_form'],[' ... ','operator'],['zu','target_form'],[' + ','operator'],['Infinitiv','grammar_label']],
[['ob','target_form'],[' ... ','operator'],['sei','target_form'],[' / ','operator'],['sei','target_form'],[', ','operator'],['ob','target_form'],[' ...','operator']],
[['Passiv mit Modalverb','grammar_label'],[': ','operator'],['nicht mehr verkauft werden sollte','target_form']],
[['sich auf etwas vorbereiten','expression']],[['nach etwas fragen','expression']],[['lebhaft','target_form']],
[['把','target_form'],[' + ','operator'],['宾语','grammar_label']],[['食べる','target_form'],[' / ','operator'],['動詞','grammar_label']]
]){
 const parts=entries.map(([text,role])=>({text,role})),de=entries.map(e=>e[0]).join('');
 for(const type of ['语法重点','固定表达','重点词汇']){
 const rendered=renderPointTitle({type,de,titleSegments:parts});
 assert.equal(rendered.replace(/<[^>]*>/g,''),de);
 for(const {text,role} of parts)assert.ok(rendered.includes('font-weight:'+(['target_form','expression'].includes(role)?700:400)+'">'+text+'</span>'));
 }
 assert.equal(renderSemanticTitle(de),de);
}
const segments=[{text:'man',role:'target_form'},{text:' + ',role:'operator'},{text:'Modalverb',role:'grammar_label'},{text:' + ',role:'operator'},{text:'Infinitiv',role:'grammar_label'}];
const title='man + Modalverb + Infinitiv';
const html=renderGrammarTitle(title,segments);
assert.ok(html.includes('data-title-role="target_form" style="font-weight:700">man</span>'));
assert.ok(html.includes('data-title-role="grammar_label" style="font-weight:400">Modalverb</span>'));
assert.ok(html.includes('data-title-role="operator" style="font-weight:400"> + </span>'));
assert.equal((html.match(/font-weight:700/g)||[]).length,1);
assert.equal(html.replace(/<[^>]*>/g,''),title);
for(const bad of [undefined,[],null,'bad',[null],[{text:'man',role:'unknown'}],[{text:'wrong',role:'expression'}]]){
  const fallback=renderGrammarTitle(title,bad);
  assert.ok(!fallback.includes('font-weight:700'));
  assert.equal(fallback.replace(/<[^>]*>/g,''),title);
}
for(const [text,role] of [['把','target_form'],['ている','expression'],['不定式','grammar_label']]){
  assert.ok(renderGrammarTitle(text,[{text,role}]).includes('font-weight:'+(role==='grammar_label'?400:700)+'">'+text));
}
assert.ok(renderGrammarTitle('<img>',[{text:'<img>',role:'target_form'}]).includes('&lt;img&gt;'));
assert.equal(renderPointTitle({type:'重点词汇',de:'<word>',titleSegments:segments}),'&lt;word&gt;');
assert.equal(renderPointTitle({type:'固定表达',de:'known for',titleSegments:segments}),'known for');
assert.equal(renderKnowledgeTitle({kind:'expression',payload:{vocab_body:'known for',title_segments:segments}}),'known for');
assert.equal(renderKnowledgeTitle({kind:'grammar',payload:{display_name:title,title_segments:segments}}),html);
mapAnalysisToUi({sentences:[{sentence_id:1,sentence_body:'Man kann lesen.'}],grammar_knowledge_points:[{rule_id:1,display_name:title,title_segments:segments,examples:[{sentence_id:1}]}]});
assert.equal(renderPointTitle(points[0]),html);
`,{assert});
console.log('Grammar title rendering and mapping checks passed');
