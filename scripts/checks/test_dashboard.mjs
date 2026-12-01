import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../../frontend/my-web-ui/public/analyze-text/dashboard.js',import.meta.url),'utf8');
const storage=new Map();
const context=vm.createContext({console,Date,Map,Set,JSON,Number,Intl,URLSearchParams,
  localStorage:{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)},
  escapeHtml:value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;'),
  contentLanguageName:()=> 'German',libraryCardActions:(article,status)=>`<button>${status==='in_progress'?'Continue':'Start'}</button>`});
vm.runInContext(source.slice(0,source.indexOf('// Navigation integration')),context);
const run=code=>vm.runInContext(code,context);
run(`const now=new Date('2026-12-01T10:00:00');const base={total_due:27,selected_count:10,active_session:null,last_completed_session:null,random_available_count:27,can_start_random:false};`);
assert.equal(run('dailyCardState(base,now).headline'),'10 items');
assert.equal(run('dailyCardState(base,now).detail'),'Next session · 27 due in queue');
assert.equal(run('dailyCardState(base,now).action'),'Start Session');
run("const active={...base,total_due:23,active_session:{id:'a',remaining_count:6,completed_count:4,total_count:10,mode:'due'}};");
assert.equal(run('dailyCardState(active,now).headline'),'6 items left');
assert.equal(run('dailyCardState(active,now).detail'),'Current session · 4 / 10 completed');
assert.equal(run('dailyCardState(active,now).action'),'Resume Session');
run("const completed={...base,total_due:17,last_completed_session:{completed_at:'2026-12-01T09:00:00'}};");
assert.equal(run('dailyCardState(completed,now).badge'),'Session completed');
assert.equal(run('dailyCardState(completed,now).action'),'Review Next 10');
assert.equal(run('dailyCardState({...completed,total_due:7,selected_count:7},now).action'),'Review Next 7');
assert.equal(run("dailyCardState({...completed,last_completed_session:{completed_at:'2026-11-30T09:00:00'}},now).action"),'Start Session','Yesterday does not turn a new due queue into today’s completed session');
run('const caughtUp={...base,total_due:0,selected_count:0,can_start_random:true};');
assert.equal(run('dailyCardState(caughtUp,now).headline'),'You’re all caught up!');
assert.equal(run('dailyCardState(caughtUp,now).action'),'Review 10 Random Items');
assert.equal(run('dailyCardState({...caughtUp,random_available_count:3},now).action'),'Review 3 Random Items');
assert.equal(run('dailyCardState({...caughtUp,random_available_count:0,can_start_random:false},now).action'),null);
assert.equal(run('dailyCardState(null).action'),'Sign in');
assert.ok(!run('dailyReviewCardMarkup(base,now)').includes('27 items</p>'),'Session count is the prominent figure');
assert.ok(!run('dailyReviewCardMarkup(base,now)').includes('Grammar'),'State matrix omits extra explanatory rows');

run(`const noArticles={daily_review:caughtUp,recommended_articles:[],uploaded_unread_articles:[],continue_articles:[]};`);
assert.ok(!run('dashboardSectionsMarkup(noArticles)').includes('Explore reading'),'Hide the entire empty Explore section');
assert.ok(!run('dashboardSectionsMarkup(noArticles)').includes('Continue reading'));
run(`const preset={text_id:1,title:'Preset',visibility:'public',level:'B1'},upload={text_id:2,title:'Upload',visibility:'private'};`);
assert.ok(run('dashboardSectionsMarkup({...noArticles,recommended_articles:[preset]})').includes('Explore reading'));
assert.ok(run('dashboardSectionsMarkup({...noArticles,uploaded_unread_articles:[upload]})').includes('Explore reading'));
assert.ok(run('dashboardSectionsMarkup({...noArticles,recommended_articles:[preset]})').includes('Start reading →'));
assert.ok(run('dashboardSectionsMarkup({...noArticles,uploaded_unread_articles:[upload]})').includes('Open article →'));
assert.equal(run('dashboardExploreArticles({...noArticles,recommended_articles:[preset],uploaded_unread_articles:[preset,upload]}).length'),2);
assert.ok(run('dashboardArticleCard({...upload,title:"<script>bad()</script>"})').includes('&lt;script&gt;'));
assert.equal(run('dashboardArticleCard({...upload,text_id:"x);bad()"})'),'');
assert.ok(run('dashboardArticleCard({...upload,stage:"Review",word_count:200},true)').includes('In progress · Review'));
assert.ok(run('dashboardArticleCard({...upload,stage:"Review",word_count:200},true)').includes('Continue'));
assert.equal(run("dashboardGreeting(new Date('2026-12-01T20:00:00'))"),'Good evening!');

// Daily rating retries keep the same item/rating and cannot touch article answers.
run("let readingDatabaseUser=7; dailySession={id:'session',items:[{id:11,status:'pending'}],current_item:{id:11}};storeDailyPending('session',11,'forgot');");
assert.equal(run('currentDailyPending().rating'),'forgot');
run('readingDatabaseUser=8');assert.equal(run('currentDailyPending()'),undefined);
run("readingDatabaseUser=7;clearAcknowledgedDailyPending({id:'session',items:[{id:11,status:'answered'}]})");
assert.equal(run('currentDailyPending()'),undefined);
run("storeDailyPending('old-mixed-session',12,'remembered');dailySession={id:'new-fr-session',current_item:{id:12}};clearAcknowledgedDailyPending({id:'new-fr-session',items:[{id:12,status:'pending'}]})");
assert.equal(run('currentDailyPending().rating'),'remembered','Offline ratings follow items split into another language session');
assert.equal(run("readDailyPending()['old-mixed-session:12']"),undefined);
assert.ok(!source.includes('interval_days *'),'The client never calculates SRS intervals');
console.log('Dashboard state matrix, article visibility, account isolation and pending-rating checks passed');
