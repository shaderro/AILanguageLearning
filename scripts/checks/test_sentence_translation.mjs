import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/flow.js',import.meta.url),'utf8');
const helpers=source.slice(source.indexOf('const sentenceTranslations='),source.indexOf('function renderSentenceStage('));
let region=null,expanded=false,calls=[],reply;
const card={classList:{toggle:(name,on)=>{expanded=on}},querySelector:selector=>selector==='[data-translate]'?{setAttribute(){},textContent:''}:region,appendChild:r=>{region=r}};
const list={querySelector:()=>card};
const context=vm.createContext({assert,AbortController,setTimeout,clearTimeout,
 $:()=>list,document:{createElement:()=>({setAttribute(){},remove(){region=null},textContent:''})},
 fetch:async(url,options)=>{calls.push({url,...JSON.parse(options.body)});return new Promise(resolve=>{reply=resolve})},
 apiBase:()=> 'http://localhost:8000',reviewUiLanguage:()=> 'English',readingTransition:false,translated:false,sentenceIndex:0,sentences:[{de:'Es gibt viel zu sehen.'},{de:'Guten Tag.'}]});
vm.runInContext(helpers,context);
const pending=context.toggleTranslation();
assert.equal(calls.length,1);assert.equal(calls[0].source_lang,'de');assert.equal(calls[0].target_lang,'en');assert.equal(expanded,true);assert.equal(region.textContent,'Translating…');
await context.toggleTranslation();assert.equal(region,null);assert.equal(expanded,false);
const reopen=context.toggleTranslation();assert.equal(calls.length,1,'Reuses in-flight request');
reply({ok:true,json:async()=>({data:{translation:'There is much to see.'}})});await Promise.all([pending,reopen]);assert.equal(region.textContent,'There is much to see.');
await context.toggleTranslation();await context.toggleTranslation();assert.equal(calls.length,1,'Caches successful translation');
await context.toggleTranslation();context.sentenceIndex=1;
const late=context.toggleTranslation();context.sentenceIndex=0;context.translated=false;context.updateSentenceTranslation(card,context.sentences[0]);
reply({ok:true,json:async()=>({data:{translation:'Good day.'}})});await late;assert.equal(region,null,'Late result never opens another sentence');
context.sentenceIndex=1;await context.toggleTranslation();assert.equal(region.textContent,'Good day.');
await context.toggleTranslation();context.sentences=[{de:'Retry this.'}];context.sentenceIndex=0;
const fail=context.toggleTranslation();reply({ok:false});await fail;assert.ok(region.textContent.includes('unavailable'));
await context.toggleTranslation();const retry=context.toggleTranslation();reply({ok:true,json:async()=>({data:{translation:'Retry succeeded.'}})});await retry;assert.equal(region.textContent,'Retry succeeded.');
assert.ok(!helpers.includes('renderReading()'),'Translation avoids history layout recalculation');
console.log('Sentence translation checks passed');
