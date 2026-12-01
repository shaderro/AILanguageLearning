// Finished articles always open as a full, selectable text. No study cursor is written.
function selectFullSentence(index){
  if(!Number.isInteger(index)||!sentences[index])return;
  sentenceIndex=index;activePointOffset=0;readingExpanded=false;translated=false;
  renderReading();
}
function renderFullReading(){
  const pane=document.querySelector('.reading');pane.classList.add('reading-full');pane.classList.remove('reading-browse','reading-revisit');
  $('readingDone').classList.add('hidden');document.querySelector('.stage-foot').classList.add('hidden');
  $('knowledgeDetail').replaceChildren();$('readingPause').replaceChildren();
  $('sentenceCount').textContent=`${sentences.length} sentences`;$('readProgress').style.width='100%';$('readPercent').textContent='100%';
  document.querySelector('.wordcount').textContent=`${sentences.length} sentences · ${points.length} expressions`;
  const list=$('sentenceList');list.replaceChildren();
  sentences.forEach((sentence,index)=>{
    const row=document.createElement('div');row.dataset.sentenceIndex=index;
    if(index!==sentenceIndex){
      const button=document.createElement('button');button.type='button';button.className='sentence full-sentence';button.lang=sentence.language||contentLanguage();button.textContent=sentence.de;button.onclick=()=>selectFullSentence(index);row.appendChild(button);
    }else{
      row.className='current-slot';
      const card=document.createElement('div');card.className='sentence current';
      card.innerHTML=`<div lang="${escapeHtml(sentence.language||contentLanguage())}">${pointMarkup(sentence,index)}</div><div class="sentence-tools"><button class="iconbtn" onclick="speakCurrent()" aria-label="Read sentence aloud"><img src="/assets/analyze-text/speaker.svg" width="18" height="18" alt=""></button><button class="softbtn small" data-translate aria-expanded="false" onclick="toggleTranslation()">Translate</button></div>`;
      row.appendChild(card);updateSentenceTranslation(card,sentence);
      quoteIndex=index;$('quotedSentence').textContent=sentence.de;
      const point=points[currentPoints()[activePointOffset]];
      if(point){
        const detail=document.createElement('div');detail.className='knowledge-pause';
        detail.innerHTML=`<h3 lang="${escapeHtml(contentLanguage())}">${renderPointTitle(point)}</h3>${readingExpanded?`<div class="explanation">${renderReadingExplanation(point)}</div>`:'<p class="recall-prompt">Do you remember this expression?</p>'}<div class="actions"><button class="softbtn" aria-expanded="${readingExpanded}" onclick="readingExpanded=!readingExpanded;renderReading()">${readingExpanded?'Hide explanation':'See explanation'}</button><button class="primary" onclick="advancePoint()">I remember, continue →</button></div>`;
        row.appendChild(detail);
      }
    }
    list.appendChild(row);
  });
}
