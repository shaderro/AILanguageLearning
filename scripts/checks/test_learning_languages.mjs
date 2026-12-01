import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const catalog=JSON.parse(readFileSync(new URL('languages.json',base),'utf8'));
const storage=new Map(),nodes=new Map(['headerLanguage','contentLanguageLabel','contentLanguage'].map(id=>[id,{value:'de',innerHTML:'',textContent:''}]));
const requests=[],visits=[];let fail=false;
const context=vm.createContext({console,Map,Set,JSON,Promise,URL,URLSearchParams,Intl,
  localStorage:{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)},
  location:{search:'',origin:'http://localhost:5173'},document:{getElementById:id=>nodes.get(id),querySelector:()=>({id:'libraryView'})},
  escapeHtml:value=>String(value),apiBase:()=> 'http://api.invalid',
  fetch:async(url,options={})=>{
    if(url==='/analyze-text/languages.json')return {ok:true,json:async()=>catalog};
    const body=JSON.parse(options.body);requests.push(body);
    return {ok:!fail,json:async()=>({success:true})};
  },persistStudySession:()=>visits.push('save-progress'),flushStudyWrites:async()=>{},flushReviewWrites:async()=>{},
  showLibrary:async()=>visits.push('library'),showKnowledge:async()=>visits.push('knowledge'),showHome:async()=>visits.push('home')});
vm.runInContext(readFileSync(new URL('lexical-contract.js',base),'utf8')+`
let readingDatabaseUser=7,readingAccountProfile={};
let dashboardData={old:true},dashboardEpoch=0,dailyEpoch=0,libraryLoadEpoch=0,knowledgeLoadEpoch=0;
`+readFileSync(new URL('learning-language.js',base),'utf8'),context);
const run=code=>vm.runInContext(code,context);
await run("initializeLearningLanguages({content_language:'fr',languages_list:['de','fr']})");
assert.equal(run('currentLearningLanguage()'),'fr');
assert.equal(nodes.get('contentLanguage').value,'fr');
assert.ok(!nodes.get('headerLanguage').innerHTML.includes('Italian'));
await run("setLearningLanguage('it')");
assert.equal(run('currentLearningLanguage()'),'it');
assert.deepEqual(requests.at(-1),{content_language:'it',languages_list:['de','fr','it'],destination:'analyze-text'});
assert.equal(visits.at(-1),'library');assert.ok(visits.includes('save-progress'));
assert.equal(run('dashboardData'),null);
await run("setLearningLanguage('de',{languages:['de','fr']})");
assert.equal(run('currentLearningLanguage()'),'de');
await run("initializeLearningLanguages({content_language:'fr',languages_list:['de','fr']})");
assert.equal(run('currentLearningLanguage()'),'fr','Server state wins over local account cache');
fail=true;
await assert.rejects(run("setLearningLanguage('de')"),/Unable to save/);
assert.equal(run('currentLearningLanguage()'),'fr','Failed preference write must not change scope');
assert.equal(nodes.get('headerLanguage').value,'fr');
fail=false;
await Promise.all([run("setLearningLanguage('de')"),run("setLearningLanguage('fr')")]);
assert.deepEqual(requests.slice(-2).map(row=>row.content_language),['de','fr']);
assert.equal(run('currentLearningLanguage()'),'fr');
run('readingDatabaseUser=null');
await run('initializeLearningLanguages(null)');
await run("setLearningLanguage('ja')");
assert.equal(run('currentLearningLanguage()'),'ja');
await run('initializeLearningLanguages(null)');
assert.equal(run('currentLearningLanguage()'),'ja','Guest choice survives reload');
run('readingDatabaseUser=8');
await run("initializeLearningLanguages({content_language:'en',languages_list:['en']})");
assert.equal(run('currentLearningLanguage()'),'en','Guest and other accounts cannot override a login');
await run("ensureArticleLearningLanguage('pt')");
assert.equal(run('currentLearningLanguage()'),'pt');
assert.equal(visits.at(-1),'save-progress','Opening an article switches scope without navigating away');
assert.ok(catalog.some(row=>row.code==='pt'));

// Guest adapters filter before building the knowledge catalog, not after merging.
run('let readingRequest=()=>{}');
vm.runInContext(readFileSync(new URL('local-store.js',base),'utf8'),context);
storage.set('linktext.analyze.local.v2',JSON.stringify(['de','fr'].map((language,index)=>({
  text_id:index+1,content_language:language,raw_text:'word',vocab_knowledge_points:[{
    knowledge_point_id:index+1,vocab_id:index+1,vocab_body:'word',canonical_form:'word',lexical_type:'word',
    examples:[],explanation:language}]}))));
assert.equal((await run("readingRequest('/articles?content_language=fr')")).articles.length,1);
assert.equal((await run("readingRequest('/articles?content_language=fr')")).articles[0].text_id,2);
assert.equal((await run("readingRequest('/knowledge-points?content_language=de')")).knowledge_points.length,1);
console.log('Learning languages: account/guest restoration, persistence, failed saves, serialized switches, article language and guest filters passed');
