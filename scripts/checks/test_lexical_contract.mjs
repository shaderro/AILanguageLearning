import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const contract=readFileSync(new URL('lexical-contract.js',base),'utf8'),adapter=readFileSync(new URL('local-store.js',base),'utf8');
const context=vm.createContext({assert,URL,console});
await vm.runInContext(`(async()=>{
const storage=new Map(),localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},location={origin:'http://localhost:5173'};
const reviewUiLanguage=()=> 'English',apiBase=()=> 'http://localhost:8000';let readingRequest=()=>{throw new Error('Unexpected server fallback')},fetches=[];
let generated,finishReview;
const fetch=async(url,options)=>{const body=JSON.parse(options.body);fetches.push({url,body});if(url.endsWith('/guest-review'))return new Promise(resolve=>{finishReview=resolve});return {ok:true,json:async()=>generated}};
${contract}
${adapter}
function article(id,language='de',status='not_mastered',pos='ADV',sense=null){return {text_id:id,title:'Article '+id,raw_text:'Es ist nicht unbedingt nötig.',content_language:language,sentences:[{sentence_id:1,sentence_body:'Es ist nicht unbedingt nötig.'}],vocab_knowledge_points:[{vocab_id:1,knowledge_point_id:id*100,vocab_body:'unbedingt',canonical_form:'unbedingt',lexical_type:'word',part_of_speech:pos,sense_key:sense,explanation:'Absolutely',learn_status:status,examples:[{sentence_id:1,context_explanation:'Absolutely'}]}]}}
writeLocalArticles([article(1,'de','mastered'),article(2),article(3,'en'),article(4,'de','not_mastered','NOUN'),article(5,'de','not_mastered','ADV','other')]);
let catalog=(await readingRequest('/knowledge-points')).knowledge_points;assert.equal(catalog.length,4);assert.equal(catalog[0].sources.length,2);assert.equal(catalog[0].status,'mastered');
let data=await readingRequest('/articles/2');assert.equal(data.vocab_knowledge_points[0].knowledge_point_id,200);assert.equal(data.vocab_knowledge_points[0].learn_status,'mastered');assert.equal(data.vocab_knowledge_points[0].examples[0].context_explanation,null,'Legacy duplicated context is hidden');
await readingRequest('/knowledge-points/200/progress',{body:JSON.stringify({status:'learning'})});assert.equal((await readingRequest('/articles/1')).vocab_knowledge_points[0].learn_status,'learning');assert.equal((await readingRequest('/articles/3')).vocab_knowledge_points[0].learn_status,'not_mastered');
// A new article inherits mastery without borrowing another article's occurrence IDs.
generated=article(null);generated.vocab_knowledge_points[0].knowledge_point_id=undefined;
const fresh=await readingRequest('/analyze',{body:JSON.stringify({request_key:'new',content_language:'de',level:'B1',text:'Text',title:'New'})});assert.equal(fresh.vocab_knowledge_points[0].learn_status,'learning');assert.notEqual(fresh.vocab_knowledge_points[0].knowledge_point_id,200);
// A review request in flight must not overwrite a mastery update made while it waits.
const review=readingRequest('/articles/2/review');await Promise.resolve();assert.equal(fetches.at(-1).body.content_language,'de');assert.deepEqual(fetches.at(-1).body.points[0].sentence_contexts,['Es ist nicht unbedingt nötig.']);
await readingRequest('/knowledge-points/200/progress',{body:JSON.stringify({status:'mastered'})});finishReview({ok:true,json:async()=>({questions:[]})});await review;assert.equal((await readingRequest('/articles/1')).vocab_knowledge_points[0].learn_status,'mastered');
const good={context_reason:'usage_difference',context_quality_checked:true,context_explanation:'Not necessarily',context_evidence:['nicht unbedingt']};assert.equal(validLexicalContext(good,'Absolutely','Es ist nicht unbedingt nötig.'),'Not necessarily');assert.equal(validLexicalContext({...good,context_evidence:['absent']},'Absolutely','Es ist nicht unbedingt nötig.'),null);
assert.equal(lexicalTypeLabel({vocab_body:'die Wohnung'}),'词汇表达');assert.equal(lexicalTypeLabel({lexical_type:'word',vocab_body:'sich erinnern'}),'重点词汇');assert.equal(lexicalTypeLabel({lexical_type:'expression',vocab_body:'気に入る'}),'固定表达');
const legacy={analysis_version:'paragraph_v1',language:'de',sentences:[{sentence_id:1,sentence_body:'🙂 unbedingt'}],vocab_knowledge_points:[{vocab_body:'unbedingt',examples:[{sentence_id:1,anchors:[{char_start:2,char_end:11}]}]}]};normalizeReadingArticle(legacy);const anchor=legacy.vocab_knowledge_points[0].examples[0].anchors[0];assert.equal(legacy.sentences[0].sentence_body.slice(anchor.char_start,anchor.char_end),'unbedingt');normalizeReadingArticle(legacy);assert.equal(anchor.char_start,3);
const oldArticle=article(10,'de','mastered');delete oldArticle.vocab_knowledge_points[0].part_of_speech;delete oldArticle.vocab_knowledge_points[0].lexical_type;
writeLocalArticles([article(11),oldArticle]);assert.equal((await readingRequest('/knowledge-points')).knowledge_points.length,1);assert.equal((await readingRequest('/articles/11')).vocab_knowledge_points[0].learn_status,'mastered');
writeLocalArticles([article(11),oldArticle,article(12,'de','not_mastered','ADV','specific')]);assert.equal((await readingRequest('/knowledge-points')).knowledge_points.length,3,'Ambiguous legacy entries stay separate');
console.log('Lexical identity, context gating, migration and concurrent local persistence checks passed');
})()`,context);

// The catalog representative may belong to a different article than the open reader.
const engine=readFileSync(new URL('engine.js',base),'utf8'),flow=readFileSync(new URL('flow.js',base),'utf8');
const applyProgress=engine.slice(engine.indexOf('function applySharedPointProgress('),engine.indexOf('function saveLiveProgress('));
const updateKnowledge=flow.slice(flow.indexOf('async function updateKnowledge('),flow.indexOf('function knowledgeExplanationDetails('));
await vm.runInNewContext(`(async()=>{
let points=[{id:'vocab:1',persistedId:100,learnStatus:'learning'},{id:'vocab:2',persistedId:300,learnStatus:'learning'}],known=new Set(),learningIds=[],sessionState={};
const knowledgeRows=[{id:200,status:'learning'}],readingRequest=async()=>({knowledge_point_ids:[100,200],updated_at:20}),renderKnowledge=()=>{},toast=()=>{};
${applyProgress}
${updateKnowledge}
await updateKnowledge(200,'mastered');
assert.equal(points[0].learnStatus,'mastered');assert.equal(known.has('vocab:1'),true);assert.equal(knowledgeRows[0].status,'mastered');
assert.equal(points[1].learnStatus,'learning');assert.deepEqual(learningIds,['vocab:2']);
applySharedPointProgress(100,'learning',{knowledge_point_ids:[100],updated_at:10});
assert.equal(points[0].learnStatus,'mastered','An older response must not undo newer progress');
console.log('Catalog-to-reader shared mastery updates passed');
})()`,{assert});
