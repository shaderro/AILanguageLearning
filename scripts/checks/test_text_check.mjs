import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const flow=readFileSync(new URL('flow.js',base),'utf8');
const preview=flow.slice(flow.indexOf('async function startPreview('),flow.indexOf('function previewProgress('));
const elements=new Map(),calls=[];
const element=id=>{if(!elements.has(id)){const classes=new Set();elements.set(id,{value:'B1',checked:true,textContent:'',innerHTML:'',replaceChildren(){this.innerHTML=''},classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c)}})}return elements.get(id)};
let fail=false;
const context=vm.createContext({console,crypto,$:element,
 document:{getElementById:element,querySelector:()=>element('title')},
 escapeHtml:value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;'),
 mode:()=> 'paragraph',contentLanguage:()=> 'de',reviewUiLanguage:()=> 'English',
 showView:()=>{},mapAnalysisToUi:()=>{},resetLearning:()=>{},toast:()=>{},history:{replaceState(){}},location:{pathname:'/analyze-text.html'},
 readingRequest:async(path,options)=>{
   calls.push({path,payload:JSON.parse(options.body)});
   if(path==='/prepare'){
     if(fail)throw new Error('Check failed. Text unchanged.');
     return {status:'checked',preparation_id:'plan-1',units:[{text:'Body <script>.'}],excluded:[{text:'Subscribe <img>',reason:'subscription'}],warnings:[]};
   }
   return {status:'completed',text_id:1};
 }});
vm.runInContext(`let busy=false,importedText='Source.',importedTitle='Title',analysisRequestKey=null,analysisRequestSignature=null,sentences=[{}],articleText='',persistedArticleId=null;
function setBusy(value){busy=value}
`+readFileSync(new URL('text-check.js',base),'utf8')+preview,context);
const run=code=>vm.runInContext(code,context);
await run('startPreview()');
assert.deepEqual(calls.map(c=>c.path),['/prepare']);
assert.ok(element('preparationReport').innerHTML.includes('&lt;script&gt;'));
assert.ok(element('statusActions').innerHTML.includes('Use checked text'));
await run('approveTextCheck()');
assert.equal(calls.at(-1).path,'/analyze');assert.equal(calls.at(-1).payload.preparation_id,'plan-1');assert.equal(calls.at(-1).payload.llm_check,true);
calls.length=0;run("importedText='Changed source.'");await run('startPreview()');
assert.deepEqual(calls.map(c=>c.path),['/prepare']);
await run('continueWithOriginalText()');assert.equal(calls.at(-1).payload.llm_check,false);assert.equal(calls.at(-1).payload.preparation_id,undefined);
calls.length=0;element('llmTextCheck').checked=true;run("importedText='Another source.'");fail=true;
await run('startPreview()');assert.deepEqual(calls.map(c=>c.path),['/prepare']);
assert.ok(element('statusDescription').textContent.includes('Text unchanged'));
assert.equal(element('statusActions').classList.contains('hidden'),false);
console.log('AI preparation UI: off/on, explicit confirmation, source invalidation, escaped preview, original-text fallback and failure pause passed');
