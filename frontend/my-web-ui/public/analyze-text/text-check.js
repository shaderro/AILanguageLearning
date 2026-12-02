// Optional preparation happens before knowledge generation. The source is never rewritten.
let readingTextCheck=null,readingTextCheckApproved=false;
function textCheckEnabled(){return !!document.getElementById('llmTextCheck')?.checked}
function textCheckSignature(){return JSON.stringify([importedText.trim(),contentLanguage(),mode()])}
function readingPreparationPayload(){return textCheckEnabled()?{llm_check:true,preparation_id:readingTextCheck?.preparation_id||null}:{llm_check:false}}
function resetTextCheckDisplay(){const host=document.getElementById('preparationReport');if(host){host.replaceChildren();host.classList.add('hidden')}}
async function prepareReadingText(){
  if(!textCheckEnabled()){readingTextCheck=null;readingTextCheckApproved=false;return true}
  const signature=textCheckSignature();
  if(readingTextCheck?.signature===signature){
    if(readingTextCheckApproved)return true;
    renderTextCheckReview();return false;
  }
  readingTextCheck=null;readingTextCheckApproved=false;
  $('statusTitle').textContent='Checking your text';$('statusDescription').textContent='Checking reading units and possible page clutter before analysis.';
  $('statusLabel').textContent='AI TEXT CHECK';
  const result=await readingRequest('/prepare',{method:'POST',body:JSON.stringify({text:importedText,content_language:contentLanguage(),ui_language:reviewUiLanguage(),reading_mode:mode(),llm_check:true})});
  if(result.status==='reused'){await openSavedArticle(result.text_id);toast('Opening your existing article. Its content and explanations are unchanged.');return false}
  if(result.status!=='checked'||!result.preparation_id||!Array.isArray(result.units)||!result.units.length)throw new Error('AI text check did not return a valid preview. Your original text is unchanged.');
  readingTextCheck={...result,signature};renderTextCheckReview();return false;
}
function renderTextCheckReview(){
  const plan=readingTextCheck,host=$('preparationReport');
  $('statusSymbol').classList.remove('loading');$('statusSymbol').textContent='✓';
  $('statusTitle').textContent='Review your text before analysis';$('statusDescription').textContent='Confirm the proposed reading units and any page content to exclude. Your original text is kept.';
  $('statusLabel').textContent='TEXT CHECK COMPLETE';
  const labels={incomplete_text:'The text may be incomplete.',reading_order:'Check the reading order.',uncertain_content:'Some content needs review.',uncertain_content_retained:'Uncertain content was kept.',language_mismatch:'Detected language differs from the selected text language.'};
  host.classList.remove('hidden');
  host.innerHTML=`<p><strong>${plan.units.length} reading units · ${(plan.excluded||[]).length} page blocks proposed for exclusion</strong></p>${(plan.warnings||[]).map(w=>`<p class="text-check-warning">${escapeHtml(labels[w]||w)}</p>`).join('')}<ol class="text-check-units">${plan.units.map(unit=>`<li>${escapeHtml(unit.text)}</li>`).join('')}</ol>${plan.excluded?.length?`<details class="text-check-excluded" open><summary>Review excluded page content</summary>${plan.excluded.map(unit=>`<div><small>${escapeHtml(unit.reason)}</small><pre>${escapeHtml(unit.text)}</pre></div>`).join('')}</details>`:''}`;
  $('statusGuidance').textContent='Use the checked text, keep the original, or return to edit it. Analysis starts only after you choose.';
  $('statusActions').classList.remove('hidden');$('statusActions').innerHTML='<button class="softbtn" onclick="showView(\'sourceView\')">Edit source</button><button class="softbtn" onclick="continueWithOriginalText()">Keep original & analyze</button><button class="primary" onclick="approveTextCheck()">Use checked text & analyze</button>';
}
function approveTextCheck(){
  if(busy)return;
  if(readingTextCheck?.signature!==textCheckSignature()){readingTextCheck=null;readingTextCheckApproved=false;return startPreview()}
  readingTextCheckApproved=true;return startPreview();
}
function continueWithOriginalText(){
  if(busy)return;
  $('llmTextCheck').checked=false;readingTextCheck=null;readingTextCheckApproved=false;return startPreview();
}
