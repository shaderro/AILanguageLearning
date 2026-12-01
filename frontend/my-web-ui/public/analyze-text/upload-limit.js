// The server enforces account-wide limits. This notice never gates library/review.
let uploadQuotaEpoch=0;
async function requireUploadAccount(){
  await initializeReadingAccount();
  if(!readingDatabaseUser){const error=new Error('Sign in to upload your daily article. You can try the sample without signing in.');error.status=401;throw error}
}
async function refreshUploadQuota(){
  const host=document.getElementById('uploadQuota');if(!host)return;
  const epoch=++uploadQuotaEpoch;
  host.textContent='One new article per day · resets at midnight Beijing time.';
  try{
    await initializeReadingAccount();if(epoch!==uploadQuotaEpoch)return;
    if(!readingDatabaseUser){
      host.textContent='Sign in to upload one article per day. ';
      const link=document.createElement('a');link.href='/analyze-auth.html';link.textContent='Sign in →';host.appendChild(link);return;
    }
    const quota=await readingRequest('/upload-quota');if(epoch!==uploadQuotaEpoch)return;
    host.textContent=quota.remaining?'Today: 1 article available · resets at midnight Beijing time.':quota.status==='processing'?'Your article is being analyzed. Existing articles and reviews remain available.':'Today’s article has been uploaded · upload again after midnight Beijing time. Existing articles and reviews remain available.';
  }catch(error){if(epoch===uploadQuotaEpoch)host.textContent='One new article per day. Availability will be checked when you submit.'}
}
