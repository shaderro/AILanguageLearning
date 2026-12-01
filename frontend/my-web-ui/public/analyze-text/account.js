// The existing React account components are embedded here, not the legacy app.
function openAnalyzeAccount(){
  if(document.getElementById('analyzeAccountDialog'))return;
  if(typeof persistStudySession==='function')persistStudySession();
  const target=location.pathname+location.search;
  localStorage.setItem('linktext.analyze.auth.return',target);
  const dialog=document.createElement('dialog');dialog.id='analyzeAccountDialog';
  dialog.style.cssText='width:100vw;max-width:none;height:100dvh;max-height:none;padding:0;margin:0;border:0;background:transparent';
  const frame=document.createElement('iframe');frame.title='LinkText account';
  frame.style.cssText='display:block;width:100%;height:100%;border:0';
  frame.src='/analyze-auth.html?return_to='+encodeURIComponent(target);
  dialog.appendChild(frame);document.body.appendChild(dialog);dialog.showModal();
  const receive=event=>{
    if(event.origin!==location.origin||event.source!==frame.contentWindow)return;
    if(event.data?.type==='linktext-account-close'){dialog.close();location.reload()}
    if(event.data?.type==='linktext-account-updated')location.reload();
  };
  window.addEventListener('message',receive);
  dialog.addEventListener('close',()=>{window.removeEventListener('message',receive);dialog.remove()},{once:true});
}
document.addEventListener('click',event=>{
  const link=event.target.closest('a[href]');if(!link)return;
  const url=new URL(link.href,location.origin);
  if(url.origin===location.origin&&url.pathname==='/analyze-auth.html'){
    event.preventDefault();openAnalyzeAccount();
  }
});
// A magic link may be opened in another tab. Refresh the account and import guest
// articles only after the existing auth provider has established the session.
window.addEventListener('storage',event=>{if(event.key==='access_token')location.reload()});
