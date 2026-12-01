import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/flow.js',import.meta.url),'utf8');
const code=source.slice(source.indexOf('async function importSource('),source.indexOf('function resetLearning('))+source.slice(source.indexOf('async function startPreview('),source.indexOf('function previewProgress('));
const elements=new Map();
const element=id=>{if(!elements.has(id)){const classes=new Set();elements.set(id,{value:'',textContent:'',disabled:false,classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c)}})}return elements.get(id)};
let finishAnalysis,calls=[],view='',error='',busy=false;
const sandbox=vm.createContext({console,crypto,FormData,fetch:async()=>({ok:true,json:async()=>({text:'PDF article'})}),assert,$:element,
 setBusy:value=>{busy=value;sandbox.busy=value},mode:()=> 'paragraph',showView:id=>{view=id},sourceError:message=>{error=message},
 readingRequest:async(path,options)=>{calls.push({path,body:JSON.parse(options.body)});if(path==='/import/url')return {text:'URL article',title:'Web title'};return new Promise(resolve=>{finishAnalysis=resolve})},
 toast:()=>{},mapAnalysisToUi:()=>{},resetLearning:()=>{},history:{replaceState(){}},location:{pathname:'/analyze-text.html'},document:{querySelector:()=>element('title')},
 contentLanguage:()=> 'de',contentLanguageName:()=> 'German',reviewUiLanguage:()=> 'English',busy:false,importedText:'',importedTitle:'',importedFile:null,isDemo:false,analysisRequestSignature:null,analysisRequestKey:null,sentences:[{}],articleText:'',persistedArticleId:null});
vm.runInContext(code,sandbox);
for(const kind of ['file','paste','url']){
 calls=[];view='';error='';sandbox.importedFile={name:'article.txt',text:async()=> 'File article'};element('customText').value='Pasted article';element('levelSelect').value='B1';
 const pending=sandbox.importSource(kind);
 for(let i=0;i<10&&!finishAnalysis;i++)await Promise.resolve();
 assert.equal(calls.filter(c=>c.path==='/analyze').length,1,'Import automatically starts exactly one analysis');
 assert.equal(view,'statusView');assert.equal(element('statusTitle').textContent,'Analyzing your article');assert.ok(element('statusActions').classList.contains('hidden'));assert.equal(busy,true);
 await sandbox.importSource(kind);assert.equal(calls.filter(c=>c.path==='/analyze').length,1,'Busy state prevents duplicate requests');
 finishAnalysis({status:'completed',text_id:1});await pending;finishAnalysis=null;
 assert.equal(view,'prepView');assert.equal(busy,false);assert.equal(error,'');
}
calls=[];sandbox.importedFile={name:'empty.txt',text:async()=>''};await sandbox.importSource('file');assert.equal(calls.length,0);assert.ok(error.includes('No readable text'));assert.equal(busy,false);
calls=[];sandbox.importedFile={name:'retry.txt',text:async()=>'Some article'};const pending=sandbox.importSource('file');for(let i=0;i<10&&!finishAnalysis;i++)await Promise.resolve();finishAnalysis({status:'failed'});await pending;
assert.equal(view,'statusView');assert.ok(!element('statusActions').classList.contains('hidden'));assert.equal(busy,false);
console.log('Automatic upload-to-analysis transition checks passed');
