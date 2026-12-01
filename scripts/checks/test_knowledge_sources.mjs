import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const contract=readFileSync(new URL('lexical-contract.js',base),'utf8'),adapter=readFileSync(new URL('local-store.js',base),'utf8');
const flow=readFileSync(new URL('flow.js',base),'utf8');
const render=flow.slice(flow.indexOf('function knowledgeExampleGroups('));
await vm.runInNewContext(`(async()=>{
const storage=new Map(),localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},location={origin:'http://localhost:5173'};
let readingRequest=()=>{throw new Error('Unexpected request')};const reviewUiLanguage=()=> 'English';
const persistedArticleId=1;
const escapeHtml=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
${contract}
${adapter}
${render}
const target={payload:{vocab_body:'am Strand'}};
assert.equal(renderKnowledgeExample({sentence:'Die Kinder spielten am Strand.',highlights:[]},target),'Die Kinder spielten <strong>am Strand</strong>.');
assert.equal(renderKnowledgeExample({sentence:'Er ging und ging.',highlights:[{start:3,end:7},{start:12,end:16}]},{payload:{vocab_body:'gehen'}}),'Er <strong>ging</strong> und <strong>ging</strong>.');
assert.equal(renderKnowledgeExample({sentence:'Strandbad am Strand',highlights:[]},{payload:{vocab_body:'Strand'}}),'Strandbad am <strong>Strand</strong>');
assert.equal(renderKnowledgeExample({sentence:'<b>am Strand</b>',highlights:[]},target),'&lt;b&gt;<strong>am Strand</strong>&lt;/b&gt;');
assert.equal(renderKnowledgeExample({sentence:'sowohl gut als auch nett',highlights:[{start:0,end:6},{start:11,end:19}]},{payload:{display_name:'sowohl … als auch'}}),'<strong>sowohl</strong> gut <strong>als auch</strong> nett');
const bodies=['Wir schlendern durch die Stadt.','Am Fluss schlendern wir langsam.'];
function article(id){return {text_id:id,title:'German reading',raw_text:bodies[id-1],content_language:'de',sentences:[{sentence_id:1,sentence_body:bodies[id-1]}],vocab_knowledge_points:[{vocab_id:1,knowledge_point_id:id*100,vocab_body:'schlendern',canonical_form:'schlendern',part_of_speech:'VERB',lexical_type:'word',explanation:'To stroll',examples:[{sentence_id:1,sentence_body:bodies[0],context_reason:'usage_difference',context_explanation:'Old context',context_quality_checked:true,context_evidence:['schlendern']}]}]}}
writeLocalArticles([article(1),article(2)]);
let catalog=(await readingRequest('/knowledge-points')).knowledge_points;
assert.equal(catalog.length,1);assert.equal(catalog[0].sources.length,2);
for(const source of catalog[0].sources){assert.equal(source.examples[0].sentence_body,bodies[source.text_id-1]);assert.equal(source.examples[0].text_id,source.text_id);assert.equal(source.preview,bodies[source.text_id-1])}
assert.equal(catalog[0].sources[1].examples[0].context_explanation,null,'A note from another sentence is not carried over');
let html=knowledgeSourcesDetails(catalog[0]);
assert.ok(html.includes('data-source-text-id="1"'));assert.ok(html.includes('data-source-text-id="2"'));
assert.equal((html.match(/openSavedArticle\\(1\\)/g)||[]).length,1);assert.equal((html.match(/openSavedArticle\\(2\\)/g)||[]).length,1);
let groups=knowledgeExampleGroups(catalog[0]);
assert.equal(groups.length,2);assert.deepEqual(groups.map(group=>group.sentence),bodies);
assert.deepEqual(groups.map(group=>group.sources.map(source=>source.text_id)),[[1],[2]]);
assert.equal((html.match(/<blockquote/g)||[]).length,2);
assert.ok(!html.includes('source-article-preview'),'Article previews must not repeat the quoted sentence');
assert.ok(html.includes('German reading (current article)'));
// Duplicate uploads and repeated annotations produce ONE visible quote, while
// retaining every owning article ID and its own navigation target.
const duplicate=article(2);duplicate.raw_text=bodies[0];duplicate.sentences[0].sentence_body=bodies[0];
const repeated=article(1);repeated.vocab_knowledge_points[0].examples.push({...repeated.vocab_knowledge_points[0].examples[0]});
writeLocalArticles([repeated,duplicate]);let merged=(await readingRequest('/knowledge-points')).knowledge_points[0];
const original=JSON.stringify(merged);groups=knowledgeExampleGroups(merged);html=knowledgeSourcesDetails(merged);
assert.equal(groups.length,1);assert.deepEqual(groups[0].sources.map(source=>source.text_id),[1,2]);
assert.equal((html.match(/<blockquote/g)||[]).length,1);assert.equal(html.replaceAll('<strong>','').replaceAll('</strong>','').split(bodies[0]).length-1,1);
assert.equal((html.match(/Old context/g)||[]).length,1,'Identical approved notes are displayed once');
assert.equal((html.match(/openSavedArticle\\(1\\)/g)||[]).length,1);assert.equal((html.match(/openSavedArticle\\(2\\)/g)||[]).length,1);
assert.equal(JSON.stringify(merged),original,'Presentation deduplication does not rewrite article records');
// Different notes keep their own attribution without duplicating source links.
merged.sources[1].examples[0].context_explanation='A distinct contextual note';
html=knowledgeSourcesDetails(merged);assert.ok(html.includes('data-context-source-ids="1"'));assert.ok(html.includes('data-context-source-ids="2"'));
assert.equal((html.match(/openSavedArticle\\(1\\)/g)||[]).length,1);
assert.equal((html.match(/openSavedArticle\\(2\\)/g)||[]).length,1);
// Normalize Unicode and whitespace, while preserving language and lexical case.
const variant=JSON.parse(JSON.stringify(merged));variant.sources.forEach(source=>{source.examples[0].context_explanation=null});
variant.sources[0].examples=[{text_id:1,sentence_body:'Café  am Fluss.'}];variant.sources[1].examples=[{text_id:2,sentence_body:'Cafe\\u0301 am Fluss.'}];
assert.equal(knowledgeExampleGroups(variant).length,1);
variant.sources[1].content_language='fr';assert.equal(knowledgeExampleGroups(variant).length,2);
variant.sources[1].content_language='de';variant.sources[1].examples[0].sentence_body='café am Fluss.';assert.equal(knowledgeExampleGroups(variant).length,2);
// The raw article, not a previous example body, is the source of truth.
const invalid=article(2);invalid.vocab_knowledge_points[0].examples[0].sentence_id=999;
normalizeReadingArticle(invalid);assert.equal(invalid.vocab_knowledge_points[0].examples[0].sentence_body,'');
const corrupt=article(2);corrupt.sentences[0].sentence_body=bodies[0];normalizeReadingArticle(corrupt);assert.equal(corrupt.vocab_knowledge_points[0].examples[0].source_validated,false);
const legacy=article(1);delete legacy.sentences;normalizeReadingArticle(legacy);assert.equal(legacy.vocab_knowledge_points[0].examples[0].sentence_body,bodies[0],'Legacy bodies are usable only when grounded in their own raw article');
const foreignLegacy=article(2);delete foreignLegacy.sentences;normalizeReadingArticle(foreignLegacy);assert.equal(foreignLegacy.vocab_knowledge_points[0].examples[0].sentence_body,'');
writeLocalArticles([article(1),invalid]);catalog=(await readingRequest('/knowledge-points')).knowledge_points;
assert.equal(catalog[0].sources[1].examples.length,0);
html=knowledgeSourcesDetails({...catalog[0],sources:[{text_id:2,title:'<unsafe>',preview:'<preview>',examples:[{text_id:1,sentence_body:bodies[0]}]}]});
assert.equal(html,'','An example attached to another article is never displayed');
html=knowledgeSourcesDetails({...catalog[0],sources:[{text_id:2,title:'<unsafe>',preview:'<preview>',examples:[{text_id:2,sentence_body:bodies[1]}]}]});
assert.ok(html.includes('&lt;unsafe&gt;'));assert.ok(!html.includes('<unsafe>'));assert.ok(!html.includes('preview'));
console.log('Unique example rendering, grouped article sources, independent links and stale-source rejection checks passed');
})()`,{assert,URL,console});
