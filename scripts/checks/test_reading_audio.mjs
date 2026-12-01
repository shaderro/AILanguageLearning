import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const engine=readFileSync(new URL('engine.js',base),'utf8');
const speak=engine.split(/\r?\n/).find(line=>line.startsWith('function speakCurrent('));
const storage=new Map(),spoken=[],messages=[];
const synth={cancel(){},getVoices:()=>[{lang:'de-DE'},{lang:'fr-FR'}],speak:utterance=>spoken.push(utterance)};
const context=vm.createContext({console,window:{speechSynthesis:synth,addEventListener(){}},speechSynthesis:synth,
  SpeechSynthesisUtterance:class{constructor(text){this.text=text}},toast:text=>messages.push(text),
  document:{querySelector:selector=>selector==='#readingView.active'?true:null},
  localStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)},contentLanguage:()=> 'de'});
vm.runInContext(`let readingDatabaseUser=1,sentenceIndex=0,sentences=[{de:'Guten Tag.',language:'de'},{de:'Bonjour.',language:'fr'}];function renderReading(){};function showView(){};${speak}\n`+readFileSync(new URL('reading-audio.js',base),'utf8'),context);
const run=code=>vm.runInContext(code,context);
run('renderReading()');assert.equal(spoken.length,0,'Audio starts only after opt-in');
run('setAutoRead(true)');assert.equal(spoken.length,1);assert.equal(spoken[0].lang,'de');assert.equal(spoken[0].voice.lang,'de-DE');
run('renderReading();renderReading()');assert.equal(spoken.length,1,'Knowledge rerenders never repeat speech');
run('sentenceIndex=1;renderReading()');assert.equal(spoken.length,2);assert.equal(spoken[1].lang,'fr');
run('readingDatabaseUser=2;renderReading()');assert.equal(spoken.length,2,'Audio preference is account scoped');
run('readingDatabaseUser=1;setAutoRead(false);sentenceIndex=0;renderReading()');assert.equal(spoken.length,2);
run('speakCurrent()');assert.equal(spoken.length,3,'Manual speaker remains usable');
spoken.at(-1).onerror({error:'not-allowed'});assert.ok(messages.at(-1).includes('Click the speaker'));
console.log('Reading audio: opt-in, account isolation, target-language voices, single play per sentence and manual fallback passed');
