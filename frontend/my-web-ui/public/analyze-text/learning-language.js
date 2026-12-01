// Account learning scope is independent of an article's language and the UI language.
let learningLanguageCode='de',learningLanguageCodes=['de'],learningLanguageCatalog=[],learningLanguageReady=false;
let learningLanguageSave=Promise.resolve(),learningLanguageBusy=false;
function currentLearningLanguage(){return learningLanguageCode}
function learningLanguageStorageKey(){return `linktext.learning.languages.v1:${readingDatabaseUser||'guest'}`}
function cleanLearningLanguages(values){return [...new Set((values||[]).map(normalizeContentLanguage))].filter(code=>learningLanguageCatalog.some(row=>row.code===code))}
async function initializeLearningLanguages(profile){
  const ui=profile?.ui_language||localStorage.getItem('ui_language');
  if(ui&&document.documentElement){document.documentElement.lang=/^(zh|chinese|中文|简体中文)/i.test(ui)?'zh':'en'}
  if(!learningLanguageCatalog.length){const response=await fetch('/analyze-text/languages.json');if(!response.ok)throw new Error('Unable to load learning languages.');learningLanguageCatalog=await response.json()}
  let stored={};try{stored=JSON.parse(localStorage.getItem(learningLanguageStorageKey())||'{}')}catch{}
  const fromServer=profile?cleanLearningLanguages(profile.languages_list):[];
  learningLanguageCodes=fromServer.length?fromServer:profile?cleanLearningLanguages([profile.content_language]):cleanLearningLanguages(stored.languages);
  if(!learningLanguageCodes.length)learningLanguageCodes=['de'];
  const selected=normalizeContentLanguage(profile?profile.content_language:stored.current);
  learningLanguageCode=learningLanguageCodes.includes(selected)?selected:learningLanguageCodes[0];
  learningLanguageReady=true;renderLearningLanguageControls();
  if(!new URLSearchParams(location.search).has('text_id'))document.getElementById('contentLanguage').value=learningLanguageCode;
}
function renderLearningLanguageControls(){
  const header=document.getElementById('headerLanguage');if(!header)return;
  header.innerHTML=learningLanguageCodes.map(code=>`<option value="${code}">${escapeHtml(contentLanguageName(code))}</option>`).join('')+'<option value="__manage">Manage languages…</option>';
  header.value=learningLanguageCode;header.disabled=learningLanguageBusy;
  const label=document.getElementById('contentLanguageLabel');if(label)label.textContent=contentLanguageName(learningLanguageCode);
}
async function persistLearningLanguages(code,codes){
  if(readingDatabaseUser){
    const token=localStorage.getItem('access_token');
    const response=await fetch(`${apiBase()}/api/auth/preferences`,{method:'PATCH',credentials:'include',headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},body:JSON.stringify({content_language:code,languages_list:codes,destination:'analyze-text'})});
    if(!response.ok)throw new Error('Unable to save your learning language. Please try again.');
    Object.assign(readingAccountProfile,{content_language:code,languages_list:codes});
  }
  localStorage.setItem(learningLanguageStorageKey(),JSON.stringify({current:code,languages:codes}));
}
function setLearningLanguage(value,{navigate=true,languages=null}={}){
  const run=async()=>{
    const code=normalizeContentLanguage(value),codes=cleanLearningLanguages(languages||[...learningLanguageCodes,code]);
    if(!codes.includes(code))throw new Error('Choose a supported learning language.');
    if(typeof busy!=='undefined'&&busy&&navigate)throw new Error('Wait for article analysis to finish.');
    learningLanguageBusy=true;renderLearningLanguageControls();
    try{
      if(navigate){
        if(typeof dashboardEpoch!=='undefined')dashboardEpoch++;
        if(typeof dailyEpoch!=='undefined')dailyEpoch++;
        if(typeof libraryLoadEpoch!=='undefined')libraryLoadEpoch++;
        if(typeof knowledgeLoadEpoch!=='undefined')knowledgeLoadEpoch++;
      }
      if(typeof persistStudySession==='function')persistStudySession();
      if(typeof flushStudyWrites==='function')await flushStudyWrites();
      if(typeof flushReviewWrites==='function')await flushReviewWrites();
      await persistLearningLanguages(code,codes);
      learningLanguageCode=code;learningLanguageCodes=codes;
      if(typeof dashboardData!=='undefined')dashboardData=null;
      document.getElementById('contentLanguage').value=code;
      if(navigate){
        const active=document.querySelector('.view.active')?.id;
        if(active==='libraryView')await showLibrary();else if(active==='knowledgeView')await showKnowledge();
        else if(active==='sourceView'){updateContentLanguage()}else await showHome();
      }
    }finally{learningLanguageBusy=false;renderLearningLanguageControls()}
  };
  const job=learningLanguageSave.catch(()=>{}).then(run);learningLanguageSave=job;return job;
}
async function ensureArticleLearningLanguage(code){
  if(!learningLanguageReady)await initializeReadingAccount();
  code=normalizeContentLanguage(code||'de');
  if(code!==learningLanguageCode||!learningLanguageCodes.includes(code))await setLearningLanguage(code,{navigate:false});
}
function openLearningLanguageManager(){
  let dialog=document.getElementById('learningLanguageDialog');
  if(!dialog){dialog=document.createElement('dialog');dialog.id='learningLanguageDialog';dialog.className='learning-language-dialog';document.body.appendChild(dialog)}
  dialog.innerHTML='<h2>Learning languages</h2><p>Removing a language keeps its articles and learning history.</p><div class="learning-language-list"></div><p class="learning-language-error" role="alert"></p><button class="softbtn" data-close>Done</button>';
  const list=dialog.querySelector('.learning-language-list');
  for(const row of learningLanguageCatalog){
    const added=learningLanguageCodes.includes(row.code),item=document.createElement('div'),label=document.createElement('span'),button=document.createElement('button');
    label.textContent=row.name+(row.code===learningLanguageCode?' · Current':'');button.className='softbtn small';button.textContent=added?'Remove':'Add';button.disabled=added&&learningLanguageCodes.length===1;
    button.onclick=async()=>{
      dialog.querySelectorAll('button').forEach(b=>b.disabled=true);
      try{const codes=added?learningLanguageCodes.filter(code=>code!==row.code):[...learningLanguageCodes,row.code];const code=added?(row.code===learningLanguageCode?codes[0]:learningLanguageCode):row.code;await setLearningLanguage(code,{languages:codes});openLearningLanguageManager()}
      catch(error){dialog.querySelector('.learning-language-error').textContent=error.message;dialog.querySelectorAll('button').forEach(b=>b.disabled=false)}
    };
    item.append(label,button);list.appendChild(item);
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close();if(!dialog.open)dialog.showModal();
}
