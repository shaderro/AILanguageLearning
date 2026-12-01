import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const engine=readFileSync(new URL('engine.js',base),'utf8');
const flow=readFileSync(new URL('flow.js',base),'utf8');
const adapter=readFileSync(new URL('local-store.js',base),'utf8');
const getFunction=(source,name)=>source.split(/\r?\n/).find(line=>line.startsWith(`function ${name}(`));
const sandbox=vm.createContext({assert,URL});
const lexicalContract=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/lexical-contract.js',import.meta.url),'utf8');
vm.runInContext(`
${lexicalContract}
let pageLanguage='en',fetches=0,fallbacks=0,reviewGenerationPromise=null,reviewGenerationLanguage=null,reviewGenerationError='',reviewQuestions=[];
const point={id:'vocab:1'};
const question={question_id:'q1',question_type:'vocabulary_in_context',question:'Meaning?',options:['分裂','统一','边境','国家'],correct_answer:0,explanation:'解释',related_knowledge_point_ids:['vocab:1']};
const initial=[{text_id:123,title:'Local reading',raw_text:'Die Teilung Deutschlands.',level:'B1',vocab_knowledge_points:[{vocab_id:1,vocab_body:'Teilung',examples:[{sentence_body:'Die Teilung Deutschlands.'}]}],reviews:{Chinese:{questions:[question],ui_language:'Chinese',generation_version:3,question_status:'completed'}}}];
const storage=new Map([['ui_language','zh'],['linktext.analyze.local.v2',JSON.stringify(initial)]]);
const localStorage={getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)};
const document={documentElement:{get lang(){return pageLanguage}}};
const location={origin:'http://localhost:5173'};
const sessionState={},points=[point],persistedArticleId=123;
const apiBase=()=> 'http://localhost:8000';
let readingRequest=()=>{fallbacks++;throw new Error('Local article incorrectly forwarded to server')};
const fetch=async(url,options)=>{
 fetches++;
 const body=JSON.parse(options.body);
 assert.equal(body.ui_language,'English');
 assert.deepEqual(body.points[0].sentence_contexts,['Die Teilung Deutschlands.']);
 return {ok:true,json:async()=>({questions:[{...question,question:'What does Teilung mean?',options:['Division','Unity','Border','Country'],explanation:'Division.'}]})};
};
${getFunction(flow,'reviewUiLanguage')}
${getFunction(engine,'validateQuizQuestions')}
${getFunction(engine,'generateLiveReview')}
${adapter}
globalThis.check=async()=>{
 const english=await generateLiveReview();
 assert.equal(english[0].options[0],'Division','English page must not use Chinese cached options');
 assert.equal(fetches,1);assert.equal(fallbacks,0);
 await generateLiveReview();assert.equal(fetches,1,'Same-language promise is reused');
 reviewGenerationPromise=null;
 await generateLiveReview();assert.equal(fetches,1,'Generated English cache is reused');
 pageLanguage='zh';
 const chinese=await generateLiveReview();
 assert.equal(chinese[0].options[0],'分裂','Changing UI language bypasses the old promise');
 assert.equal(fetches,1,'Chinese cache is independent of English');
 const saved=JSON.parse(storage.get('linktext.analyze.local.v2'))[0];
 assert.equal(saved.reviews.English.ui_language,'English');
 assert.equal(saved.reviews.Chinese.ui_language,'Chinese');
 pageLanguage='en';globalThis.readingAccountProfile={ui_language:'zh'};
 assert.equal(reviewUiLanguage(),'Chinese','Account UI preference wins over the static HTML default and target language');
};
`,sandbox);
await sandbox.check();
console.log('Review language and local cache checks passed');
