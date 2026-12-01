import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base=new URL('../../frontend/my-web-ui/public/analyze-text/',import.meta.url);
const contract=readFileSync(new URL('lexical-contract.js',base),'utf8');
const adapter=readFileSync(new URL('local-store.js',base),'utf8');
const library=readFileSync(new URL('library-session.js',base),'utf8');
const helpers=library.slice(library.indexOf('function articleOpenedTime('),library.indexOf('function persistStudySession('));
const flow=readFileSync(new URL('flow.js',base),'utf8');
const render=flow.slice(flow.indexOf('function renderLibrary('),flow.indexOf('let knowledgeRows='));
await vm.runInNewContext(`(async()=>{
 const storage=new Map(),localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)};
 const location={origin:'http://localhost:5173'};
 let readingRequest=()=>{throw Error('Unexpected server request')};
 ${contract}
 ${adapter}
 ${helpers}
 const source=[{text_id:1,title:'Old',raw_text:'Old.',status:'completed',visibility:'private'},
 {text_id:2,title:'New',raw_text:'New.',status:'completed',visibility:'private'},
 {text_id:3,title:'Pending',raw_text:'Pending.',status:'processing',visibility:'private'}];
 const untouched=[{text_id:7,created_at:'2020-01-01'},
 {text_id:99,created_at:'2030-01-01',last_opened_at:'invalid'},
 {text_id:2,last_opened_at:null}];
 assert.deepEqual(sortLibraryArticles(untouched).map(a=>a.text_id),[7,99,2],
   'Missing or invalid opening times preserve incoming order');
 const same='2026-11-28T08:00:00Z';
 const mixed=[untouched[0],{text_id:4,last_opened_at:same},untouched[1],
 {text_id:3,last_opened_at:same},{text_id:5,last_opened_at:'2026-11-28T09:00:00Z'},untouched[2]];
 assert.deepEqual(sortLibraryArticles(mixed).map(a=>a.text_id),[5,4,3,7,99,2],
   'Newest first; ties and articles without opening times remain stable');
 assert.deepEqual(mixed.map(a=>a.text_id),[7,4,99,3,5,2],'Sorting does not mutate source data');
 writeLocalArticles(source);
 await readingRequest('/articles/2/open',{method:'POST'});
 const initial=(await readingRequest('/articles')).articles.find(a=>a.text_id===2).last_opened_at;
 await readingRequest('/articles/1/open',{method:'POST'});
 let libraryRows=(await readingRequest('/articles')).articles;
 assert.deepEqual(sortLibraryArticles(libraryRows).map(a=>a.text_id),[1,2,3]);
 assert.ok(Date.parse(libraryRows.find(a=>a.text_id===1).last_opened_at)>Date.parse(initial));
 await assert.rejects(()=>readingRequest('/articles/3/open',{method:'POST'}));
 await readingRequest('/articles/2/open',{method:'POST'});
 libraryRows=(await readingRequest('/articles')).articles;
 assert.deepEqual(sortLibraryArticles(libraryRows).map(a=>a.text_id),[2,1,3]);
 assert.equal(readLocalArticles().length,3,'Reopening does not duplicate articles');
 const nodes={},$=id=>nodes[id]??(nodes[id]={}),document={querySelectorAll:()=>[]};
 const escapeHtml=String,libraryCardStatus=()=>'',libraryCardActions=()=>'';
 let librarySource='private',libraryLevel='All';
 ${render}
 renderLibrary();
 assert.equal(($('libraryContent').innerHTML.match(/>Last opened</g)||[]).length,1);
 assert.ok($('libraryContent').innerHTML.indexOf('New')<$('libraryContent').innerHTML.indexOf('Old'));
 console.log('Library opening timestamps, persistence, ordering and single badge passed');
})()`,{assert,URL,console});
