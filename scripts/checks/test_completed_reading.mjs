import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/completed-reading.js',import.meta.url),'utf8');
vm.runInNewContext(`
function element(){return {children:[],dataset:{},style:{},classList:{values:new Set(),add(...v){v.forEach(x=>this.values.add(x))},remove(...v){v.forEach(x=>this.values.delete(x))}},appendChild(e){this.children.push(e)},replaceChildren(){this.children=[]}}}
const elements=new Map(),$=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id)},document={createElement:element,querySelector:$};
let sentenceIndex=-1,activePointOffset=0,readingExpanded=false,translated=false,quoteIndex=0;
const sentences=[{de:'First sentence',language:'de'},{de:'Second sentence',language:'de'},{de:'Third sentence',language:'de'}],points=[{id:'vocab:1',de:'Second'}];
const contentLanguage=()=> 'de',escapeHtml=v=>v,pointMarkup=s=>s.de,renderPointTitle=p=>p.de,renderReadingExplanation=p=>p.de;
const currentPoints=()=>sentenceIndex===1?[0]:[];let translatedSentence=null;
const updateSentenceTranslation=(card,sentence)=>translatedSentence=sentence,renderReading=()=>renderFullReading();
${source}
renderFullReading();assert.equal($('sentenceList').children.length,3);assert.equal($('readPercent').textContent,'100%');
assert.equal($('sentenceList').children.every(row=>row.children[0].className==='sentence full-sentence'),true);
$('sentenceList').children[1].children[0].onclick();
assert.equal(sentenceIndex,1);assert.equal($('sentenceList').children.length,3,'Selecting a sentence never hides the rest');
const row=$('sentenceList').children[1];assert.equal(row.className,'current-slot');assert.ok(row.children[0].innerHTML.includes('toggleTranslation()'));assert.ok(row.children[0].innerHTML.includes('speakCurrent()'));
assert.equal(row.children[1].className,'knowledge-pause');assert.equal($('quotedSentence').textContent,'Second sentence');assert.equal(translatedSentence,sentences[1]);
readingExpanded=true;renderFullReading();assert.ok($('sentenceList').children[1].children[1].innerHTML.includes('class="explanation"'));
selectFullSentence(2);assert.equal(activePointOffset,0);assert.equal(readingExpanded,false);assert.equal(translated,false);assert.equal($('sentenceList').children[2].children.length,1,'A sentence without knowledge still has translation and audio');
`,{assert});
console.log('Full article rendering, sentence selection and knowledge/translation/audio targeting checks passed');
