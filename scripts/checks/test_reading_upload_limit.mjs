import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/upload-limit.js',import.meta.url),'utf8');
const host={textContent:'',appendChild(node){this.link=node}},calls=[];
const context=vm.createContext({document:{getElementById:()=>host,createElement:()=>({})},
 initializeReadingAccount:async()=>{},readingRequest:async path=>{calls.push(path);return {remaining:1,status:'available'}}});
vm.runInContext('let readingDatabaseUser=null;'+source,context);
const run=code=>vm.runInContext(code,context);
await assert.rejects(run('requireUploadAccount()'),error=>error.status===401);
await run('refreshUploadQuota()');assert.ok(host.textContent.includes('Sign in'));assert.equal(host.link.href,'/analyze-auth.html');assert.equal(calls.length,0);
run('readingDatabaseUser=7');await run('requireUploadAccount()');await run('refreshUploadQuota()');
assert.equal(calls.at(-1),'/upload-quota');assert.ok(host.textContent.includes('1 article available'));
run("readingRequest=async()=>({remaining:0,status:'completed'})");await run('refreshUploadQuota()');assert.ok(host.textContent.includes('Existing articles and reviews remain available'));
run("readingRequest=async()=>({remaining:0,status:'processing'})");await run('refreshUploadQuota()');assert.ok(host.textContent.includes('being analyzed'));
console.log('Daily upload notice: sign-in gate, guest sample policy, server quota and continued reading/review access passed');
