// Browser speech is opt-in. Reading/knowledge rerenders do not repeat a sentence.
let autoSpokenSentence=null;
function autoReadStorageKey(){return `linktext.reading.auto-read.v1:${readingDatabaseUser||'guest'}`}
function autoReadEnabled(){return localStorage.getItem(autoReadStorageKey())==='1'}
function setAutoRead(enabled){
  localStorage.setItem(autoReadStorageKey(),enabled?'1':'0');
  if(enabled){autoSpokenSentence=sentences[sentenceIndex];speakCurrent()}
  else{window.speechSynthesis?.cancel();autoSpokenSentence=null}
}
function updateReadingAudio(){
  if(!document.querySelector('#readingView.active'))return;
  const sentence=sentences[sentenceIndex],tools=document.querySelector('.current-slot .sentence.current:not(.outgoing) .sentence-tools');
  if(tools&&!tools.querySelector('[data-auto-read]')){
    const label=document.createElement('label');label.className='reading-auto-read';
    const input=document.createElement('input');input.type='checkbox';input.dataset.autoRead='';input.checked=autoReadEnabled();input.disabled=!('speechSynthesis' in window);
    input.onchange=()=>setAutoRead(input.checked);label.append(input,document.createTextNode('Auto read'));tools.prepend(label);
  }
  if(!sentence){window.speechSynthesis?.cancel();autoSpokenSentence=null;return}
  if(autoReadEnabled()&&autoSpokenSentence!==sentence){autoSpokenSentence=sentence;speakCurrent()}
}
const audioRenderReading=renderReading;
renderReading=function(...args){const result=audioRenderReading(...args);updateReadingAudio();return result};
const audioShowView=showView;
showView=function(id){if(id!=='readingView'){window.speechSynthesis?.cancel();autoSpokenSentence=null}return audioShowView(id)};
window.addEventListener('pagehide',()=>window.speechSynthesis?.cancel());
