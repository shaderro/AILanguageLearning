// Guest article adapter; signed-in accounts use database-store.js. Lexical progress is shared across articles.
const LOCAL_READING_KEY='linktext.analyze.local.v2';
const LOCAL_REVIEW_VERSION=3;
const localServerRequest=readingRequest;
function localPointEntries(rows){
 const entries=rows.flatMap(article=>(article.vocab_knowledge_points||[]).map(point=>({article,point,key:lexicalIdentity(point,article.content_language)}))),bases=new Map();
 for(const entry of entries){const base=JSON.stringify([normalizeContentLanguage(entry.point.language||entry.article.content_language),normalizeLexicalText(entry.point.canonical_form||entry.point.vocab_body)]);if(!bases.has(base))bases.set(base,[]);bases.get(base).push(entry)}
 for(const members of bases.values()){
  const typed=members.filter(e=>e.point.part_of_speech||e.point.sense_key),keys=new Set(typed.map(e=>e.key));
  if(keys.size===1&&!typed.some(e=>e.point.sense_key)){const key=[...keys][0];for(const entry of members)if(!entry.point.part_of_speech&&!entry.point.sense_key)entry.key=key}
 }
 return entries;
}
function sharedLocalStatus(entries){
 const explicit=entries.filter(e=>Number(e.point.progress_updated_at)>0).sort((a,b)=>b.point.progress_updated_at-a.point.progress_updated_at);
 if(explicit.length)return {status:explicit[0].point.learn_status,at:explicit[0].point.progress_updated_at};
 return {status:entries.some(e=>e.point.learn_status==='mastered')?'mastered':entries.some(e=>e.point.learn_status==='learning')?'learning':'not_mastered',at:0};
}
function readLocalArticles(){
 const rows=JSON.parse(localStorage.getItem(LOCAL_READING_KEY)||'[]').map(normalizeReadingArticle),groups=new Map();
 for(const entry of localPointEntries(rows)){if(!entry.key)continue;if(!groups.has(entry.key))groups.set(entry.key,[]);groups.get(entry.key).push(entry)}
 for(const members of groups.values()){const state=sharedLocalStatus(members);for(const {point} of members){point.learn_status=state.status;point.progress_updated_at=state.at}}
 return rows;
}
function writeLocalArticles(rows){localStorage.setItem(LOCAL_READING_KEY,JSON.stringify(rows))}
function localKnowledgeCatalog(rows){
 const grouped=new Map(),identities=new Map(localPointEntries(rows).map(e=>[e.point.knowledge_point_id,e.key]));
 for(const article of rows)for(const group of ['vocab_knowledge_points','grammar_knowledge_points'])for(const point of article[group]||[]){
  const lexical=group==='vocab_knowledge_points',identity=lexical?identities.get(point.knowledge_point_id):null,key=identity||`point:${point.knowledge_point_id}`;
  const source={text_id:article.text_id,title:article.title,content_language:article.content_language,
    preview:article.raw_text.slice(0,120),explanation:point.explanation,
    examples:(point.examples||[]).filter(example=>example.source_validated!==false&&articleExampleSentence(article,example))
      .map(example=>({...example,text_id:article.text_id,sentence_body:articleExampleSentence(article,example)}))};
  if(grouped.has(key)){grouped.get(key).sources.push(source);continue}
  grouped.set(key,{id:point.knowledge_point_id,text_id:article.text_id,title:article.title,kind:lexical?lexicalKind(point):'grammar',payload:point,status:point.learn_status||'not_mastered',lexical_identity:identity,sources:[source]});
 }
 return [...grouped.values()];
}
const localArticleJobs=new Map();
function matchingLocalArticle(rows,body){
 const key=articleContentKey(body.text,body.content_language);let sessions={};try{sessions=JSON.parse(localStorage.getItem('linktext.analyze.sessions.v1')||'{}')}catch{}
 return rows.filter(article=>(article.status==='completed'||(!article.status&&article.sentences?.length))&&articleContentKey(article.raw_text,article.content_language||article.language||'de')===key)
   .sort((a,b)=>Number(sessions[b.text_id]?.status==='completed')-Number(sessions[a.text_id]?.status==='completed')||Number(b.text_id)-Number(a.text_id))[0];
}
function replayLocalArticle(rows,body){
 const existing=body.request_key&&rows.find(article=>article.request_key===body.request_key);
 if(existing&&(articleContentKey(existing.raw_text,existing.content_language||existing.language||'de')!==articleContentKey(body.text,body.content_language)
   ||(existing.level||'B1')!==(body.level||'B1')||(existing.reading_mode||'paragraph')!==(body.reading_mode||'paragraph')||(existing.ui_language||'English')!==(body.ui_language||'English')))throw new Error('This request identifier belongs to different content or settings.');
 return existing;
}
function analyzeLocalArticle(body){
 const key=articleContentKey(body.text,body.content_language);
 if(localArticleJobs.has(key))return localArticleJobs.get(key).then(article=>({...article,reused_article:true}));
 const create=async()=>{
  let current=readLocalArticles(),existing=replayLocalArticle(current,body)||matchingLocalArticle(current,body);
  if(existing)return {...existing,status:existing.status||'completed',reused_article:true};
  const response=await fetch(`${apiBase()}/api/v2/german-reading/analyze`,{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Analysis failed');
  current=readLocalArticles();existing=replayLocalArticle(current,body)||matchingLocalArticle(current,body);
  if(existing)return {...existing,status:existing.status||'completed',reused_article:true};
  let id=Date.now(),index=0;while(current.some(article=>article.text_id===id))id++;
  for(const group of ['vocab_knowledge_points','grammar_knowledge_points'])for(const point of data[group]||[]){point.knowledge_point_id=id*100+index++;point.learn_status='not_mastered'}
  Object.assign(data,{text_id:id,title:body.title,raw_text:body.text,content_language:body.content_language||data.content_language||'de',ui_language:body.ui_language||data.ui_language||'English',level:body.level,reading_mode:body.reading_mode,visibility:'private',ids_are_persisted:true,status:'completed',request_key:body.request_key});
  normalizeReadingArticle(data);
  const old=localPointEntries([data,...current]).filter(entry=>entry.article!==data);
  for(const point of data.vocab_knowledge_points||[]){const identity=lexicalIdentity(point,data.content_language),members=old.filter(entry=>identity&&entry.key===identity);if(members.length){const state=sharedLocalStatus(members);point.learn_status=state.status;point.progress_updated_at=state.at}}
  current.unshift(data);writeLocalArticles(current);return data;
 };
 // Web Locks serialize tabs on this origin. Hash collisions only serialize
 // unrelated work; full content keys are always compared before saving.
 let hash=2166136261;for(let i=0;i<key.length;i++)hash=Math.imul(hash^key.charCodeAt(i),16777619);
 const task=typeof navigator!=='undefined'&&navigator.locks?navigator.locks.request(`linktext.article:${hash>>>0}`,create):create();
 const tracked=task.finally(()=>{if(localArticleJobs.get(key)===tracked)localArticleJobs.delete(key)});
 localArticleJobs.set(key,tracked);return tracked;
}
readingRequest=async function(path,options={}){
 const requestUrl=new URL(path,location.origin);path=requestUrl.pathname;
 const rows=readLocalArticles(),body=options.body?JSON.parse(options.body):{};
 const scope=requestUrl.searchParams.get('content_language'),scopedRows=scope?rows.filter(a=>normalizeContentLanguage(a.content_language||a.language||'de')===normalizeContentLanguage(scope)):rows;
 if(path==='/analyze')return analyzeLocalArticle(body);
 if(path==='/articles')return {articles:scopedRows.map(a=>({...a,preview:a.raw_text.slice(0,240),word_count:a.raw_text.trim().split(/\s+/).length}))};
 const openMatch=path.match(/^\/articles\/(\d+)\/open$/);
 if(openMatch&&options.method==='POST'){
  const article=rows.find(a=>Number(a.text_id)===Number(openMatch[1]));if(!article)throw new Error('Local article not found');
  if(article.status!=='completed')throw new Error('Article is not ready to open');
  const latest=Math.max(0,...rows.map(a=>Date.parse(a.last_opened_at)||0));
  article.last_opened_at=new Date(Math.max(Date.now(),latest+1)).toISOString();
  writeLocalArticles(rows);return {text_id:article.text_id,last_opened_at:article.last_opened_at};
 }
 if(path==='/knowledge-points')return {knowledge_points:localKnowledgeCatalog(scopedRows)};
 const progressMatch=path.match(/^\/knowledge-points\/(\d+)\/progress$/);
 if(progressMatch){
  if(!['not_mastered','learning','mastered'].includes(body.status))throw new Error('Invalid mastery status');
  let selected=null;for(const article of rows)for(const group of ['vocab_knowledge_points','grammar_knowledge_points'])for(const point of article[group]||[])if(point.knowledge_point_id===Number(progressMatch[1]))selected={article,point,lexical:group==='vocab_knowledge_points'};
  if(!selected)throw new Error('Knowledge point not found');
  const key=selected.lexical?localPointEntries(rows).find(e=>e.point===selected.point)?.key:null;
  const targets=key?localPointEntries(rows).filter(e=>e.key===key):[selected],updatedAt=Date.now();
  for(const {point} of targets){point.learn_status=body.status;point.progress_updated_at=updatedAt}
  writeLocalArticles(rows);return {status:body.status,updated_at:updatedAt,knowledge_point_ids:targets.map(({point})=>point.knowledge_point_id)};
 }
 const match=path.match(/^\/articles\/(\d+)(\/review)?$/);
 if(match){
  const a=rows.find(a=>a.text_id===Number(match[1]));if(!a)throw new Error('Local article not found');
  const language=requestUrl.searchParams.get('ui_language')||reviewUiLanguage(),cached=a.reviews?.[language];
  if(!match[2])return {...a,review:cached?.generation_version===LOCAL_REVIEW_VERSION?cached:undefined};
  if(cached?.generation_version===LOCAL_REVIEW_VERSION&&cached.question_status==='completed')return cached;
  const sentenceById=new Map((a.sentences||[]).map(s=>[Number(s.sentence_id),s.sentence_body]));
  const points=['vocab_knowledge_points','grammar_knowledge_points'].flatMap(group=>(a[group]||[]).map(p=>reviewPointPayload(p,group==='grammar_knowledge_points'?'grammar':'lexical',sentenceById)));
  const response=await fetch(`${apiBase()}/api/v2/german-reading/guest-review`,{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:a.raw_text,content_language:a.content_language,points,level:a.level,ui_language:language})});
  const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Review generation failed');
  const current=readLocalArticles(),article=current.find(item=>item.text_id===a.text_id);if(!article)throw new Error('Article no longer available');
  const review={...data,question_status:'completed',ui_language:language,generation_version:LOCAL_REVIEW_VERSION};article.review=review;article.reviews={...article.reviews,[language]:review};writeLocalArticles(current);return review;
 }
 return localServerRequest(requestUrl.pathname+requestUrl.search,options);
};
