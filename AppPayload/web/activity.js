/* Read-only command-bar task navigation. Uses existing job/component heartbeats,
 * and real progress from transfers. No additional background requests. */
'use strict';
const activityRequests=new Map();
let activityCounter=0,activityJobSeenAt=0,activityRows=[],activityPrimary='',activityMenuSignature='';
const activityJobLabels={
 download:'Загрузка Twitch VOD',sample:'Тестовый экспорт MP4',analyze:'Анализ видео',
 highlight:'Экспорт момента',compilation:'Сборка длинной нарезки',director:'Монтажный план',
 batch:'Пакетный экспорт',section:'Загрузка выбранного VOD-отрезка',remote_auto:'Поиск моментов в Twitch VOD',
 quick_export:'Экспорт Shorts',candidate_refine:'Проверка кандидатов',segment_batch:'Пакетная нарезка',
 smart_reframe_scan:'Поиск вебки',timeline_subtitles:'Распознавание субтитров монтажа',
 subtitle_render:'Экспорт видео с субтитрами',local_auto:'Автонарезка локального видео',
 vod_info:'Метаданные Twitch VOD',edit:'Экспорт отрезка',timeline:'Экспорт монтажа',
 monologues:'Поиск монологов',live_recover:'Live Scout · сборка моментов',
 live_fingerprint_align:'Live Scout · аудиосинхронизация'
};
const activityComponentLabels={whisper:'Faster Whisper',qwen:'Ollama / Qwen',opencv:'OpenCV',browser:'Playwright / Chromium',check:'Проверка AI-компонентов'};
function activityPercent(value){
 return value===null||value===undefined||value===''||!Number.isFinite(Number(value))?null:Math.max(0,Math.min(100,Math.round(Number(value))));
}
function activityBegin(info){
 const id='request-'+(++activityCounter);
 activityRequests.set(id,{id,type:'request',priority:1,progress:null,...info});
 activityRender();return id;
}
function activityUpdate(id,changes){const row=activityRequests.get(id);if(row){Object.assign(row,changes);activityRender();}}
function activityEnd(id){activityRequests.delete(id);activityRender();}
function activityTrackRequest(path,data,method){
 // Fast reads, auto-saves, previews/heartbeats and telemetry are intentionally
 // excluded: the indicator is for actual user work, not routine UI requests.
 if(method!=='POST')return null;
 let title='',page=stateUI.page,anchor='',detail='',stage='Выполняется';
 if(path==='/api/timeline/save'){title='Сохранение монтажного плана';page='review';anchor='timelineStudio';stage='Запись проекта';}
 else if(/^\/api\/exports\/[^/]+\/subtitles$/.test(path)){title='Сохранение субтитров';page='subtitles';anchor='subtitleStudioStatus';stage='Запись SRT';}
 else if(path==='/api/sources/local'){title='Импорт локального файла';page='sources';detail=String(data?.path||'').split(/[\\/]/).pop();stage='Чтение метаданных';}
 else if(path==='/api/sources/vod'){title='Добавление Twitch VOD';page='sources';stage='Добавление источника';}
 else if(path==='/api/production/start'){title='Подготовка нарезки';page='create';anchor='productionResults';stage='Добавление в очередь';}
 else if(path==='/api/components/install'){title=activityComponentLabels[data?.component]||'AI-компоненты';page='components';anchor='componentProgressLabel';detail=data?.model||'';stage='Подготовка';}
 else if(/^\/api\/jobs\/[a-z-]+$/.test(path)&&!['cancel','retry'].includes(path.split('/').pop())){
  const key=path.split('/').pop().replaceAll('-','_');
  title=activityJobLabels[key==='refine_candidates'?'candidate_refine':key==='smart_reframe'?'smart_reframe_scan':key]||'Подготовка задачи';
  stage='Добавление в очередь';
 }
 if(!title)return null;
 return activityBegin({title,page,anchor,detail,stage});
}
function activityGather(){
 const jobs=(appState.jobs||[]).filter(j=>['running','queued'].includes(j.status));
 const result=jobs.map(j=>{
  const production=['remote_auto','local_auto','batch','compilation'].includes(j.kind)&&!productionJobOpts(j)?.discovery_only;
  const progress=activityPercent(j.progress);
  const stage=j.status==='queued'?'В очереди':production?(j.production_selection?'Экспорт':progress!==null&&progress>=70?'Отбор':'Анализ'):'В работе';
  const source=sourceMap(j.source_id);
  return {id:'job-'+j.id,type:'job',jobId:j.id,kind:j.kind,production,priority:j.status==='running'?0:3,
   title:production?productionJobTitle(j):activityJobLabels[j.kind]||'Задача',
   detail:source?.name||'',stage,message:j.message||stage,progress,
   stale:activityJobSeenAt>0&&Date.now()-activityJobSeenAt>12000,created:j.created_at||''};
 });
 result.push(...activityRequests.values());
 const c=appState.components||{};
 if(['running','checking'].includes(c.phase)){
  result.push({id:'component-'+c.current,type:'component',priority:2,title:activityComponentLabels[c.current]||'AI-компоненты',
   detail:c.model||'',stage:c.phase==='checking'?'Проверка':'Установка',message:c.message||'',progress:activityPercent(c.progress),page:'components',anchor:'componentProgressLabel'});
 }
 for(const session of appState.live_scout_sessions||[]){
  if(session.status!=='capturing')continue;
  result.push({id:'live-'+session.id,type:'live',priority:4,sessionId:session.id,title:'Live Scout',detail:session.capture_tab_title||session.title||'',
   stage:session.capture_started_at?'Наблюдение за эфиром':'Ожидание захвата',progress:null,page:'live-scout'});
 }
 // Running work first. Keep the current primary stable amongst equal priorities.
 return result.sort((a,b)=>a.priority-b.priority||(a.id===activityPrimary?-1:b.id===activityPrimary?1:0)||String(a.created||'').localeCompare(String(b.created||'')));
}
function activityLabel(row){return row.progress===null?'…':row.progress+'%';}
function activityDescription(row){
 return [row.title,row.detail,row.stage,row.message&&row.message!==row.stage?row.message:'',row.stale?'Статус не обновлялся более 12 секунд.':'',row.progress===null?'Точный процент недоступен.':activityLabel(row)].filter(Boolean).join(' · ');
}
function activityRender(jobSnapshot=false){
 try{activityRenderDisplay(jobSnapshot);}catch(error){console.warn("Command-bar activity:",error);}
}
function activityRenderDisplay(jobSnapshot=false){
 // Can be called before the first full state is received, or from either existing monitor.
 if(jobSnapshot)activityJobSeenAt=Date.now();
 const main=$('#workspaceActivityMain');if(!main)return;
 activityRows=activityGather();
 const row=activityRows[0],scope=$('#workspaceActivity'),more=$('#workspaceActivityMore');
 activityPrimary=row?.id||'';
 scope.classList.toggle('is-idle',!row);scope.classList.toggle('is-waiting',!!row&&row.progress===null);
 scope.classList.toggle('is-stale',!!row?.stale);
 scope.classList.toggle('is-queued',row?.priority===3);
 main.disabled=!row;
 $('#workspaceActivityFill').style.width=row?.progress===null?'':(row?.progress||0)+'%';
 $('#workspaceActivityPercent').textContent=row?activityLabel(row):'—';
 const description=row?activityDescription(row):'Нет активных процессов';
 main.setAttribute('aria-label',description+(row?' · Открыть процесс':''));
 const tip=$('#workspaceActivityTip');tip.textContent=description;
 if(!row)tip.hidden=true;
 more.hidden=activityRows.length<2;
 more.textContent='+'+Math.max(0,activityRows.length-1);
 more.setAttribute('aria-label','Все активные процессы: '+activityRows.length);
 if(more.hidden)activityCloseMenu();
 const menu=$('#workspaceActivityMenu');
 if(!menu.hidden){
  const signature=JSON.stringify(activityRows.map(r=>[r.id,activityDescription(r)]));
  if(signature!==activityMenuSignature){
   const focusId=document.activeElement?.dataset.activityId;
   menu.replaceChildren();
   const heading=document.createElement('div');heading.className='workspace-activity-menu-title';heading.textContent='Активные процессы · '+activityRows.length;menu.append(heading);
   for(const item of activityRows){
    const button=document.createElement('button');button.type='button';button.className='workspace-activity-item';button.dataset.activityId=item.id;
    const text=document.createElement('span'),title=document.createElement('b'),detail=document.createElement('small'),percent=document.createElement('strong');
    title.textContent=item.title;detail.textContent=[item.detail,item.stage,item.message!==item.stage?item.message:'',item.stale?'Нет свежих данных':''].filter(Boolean).join(' · ');
    percent.textContent=activityLabel(item);text.append(title,detail);button.append(text,percent);menu.append(button);
    if(item.id===focusId)button.focus({preventScroll:true});
   }
   activityMenuSignature=signature;
  }
 }
}
function activityPositionPopup(popup){
 popup.style.left='';popup.style.right='0';
 const rect=popup.getBoundingClientRect();
 if(rect.left<8){popup.style.left=(8-$('#workspaceActivity').getBoundingClientRect().left)+'px';popup.style.right='auto';}
 if(rect.right>innerWidth-8){popup.style.left='auto';popup.style.right='0';}
}
function activityCloseMenu(){
 const menu=$('#workspaceActivityMenu');if(!menu)return;
 menu.hidden=true;$('#workspaceActivityMore').setAttribute('aria-expanded','false');activityMenuSignature='';
}
function activityReveal(id){
 if(!id)return;
 requestAnimationFrame(()=>{
  const el=document.getElementById(id);if(!el)return;
  el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
  el.classList.remove('workspace-activity-target');void el.offsetWidth;el.classList.add('workspace-activity-target');
  setTimeout(()=>el.classList.remove('workspace-activity-target'),1600);
 });
}
function activityOpen(id){
 // Re-resolve the task immediately; stale menu entries cannot trigger unrelated navigation.
 const row=activityRows.find(item=>item.id===id);if(!row)return;
 activityCloseMenu();$('#workspaceActivityTip').hidden=true;
 if(row.type==='job'){
  if(row.production){
   productionUI.filter='active';productionCollapsed.delete(row.jobId);
   switchPage('create');productionRenderResults(true);
   activityReveal('production-body-'+row.jobId);return;
  }
  if(row.kind==='timeline'&&typeof wbExportJobId!=='undefined'&&wbExportJobId===row.jobId&&wbExportBusy()){
   switchPage('review');wbOpenExport();return;
  }
  if(row.kind==='timeline_subtitles'&&stateUI.editorCaptionJobId===row.jobId){
   switchPage('review');wbTogglePanel('inspector',true);switchInspectorTab($('#editorTabCaptions'));return;
  }
  switchPage('jobs');renderJobs();activityReveal('job-card-'+row.jobId);return;
 }
 if(row.type==='live'){liveScout.sessionId=row.sessionId;}
 if(row.page==='components')stateUI.componentChecked=true;
 switchPage(row.page||'jobs');activityReveal(row.anchor);
}
(function initActivity(){
 const main=$('#workspaceActivityMain'),more=$('#workspaceActivityMore'),tip=$('#workspaceActivityTip'),menu=$('#workspaceActivityMenu'),root=$('#workspaceActivity');
 main.setAttribute('aria-describedby',tip.id);
 const show=()=>{tip.hidden=!activityRows.length||!menu.hidden;if(!tip.hidden)activityPositionPopup(tip);};
 const hide=()=>{tip.hidden=true;};
 main.addEventListener('pointerenter',show);main.addEventListener('pointerleave',hide);main.addEventListener('focus',show);main.addEventListener('blur',hide);
 main.addEventListener('click',()=>activityOpen(activityPrimary));
 more.addEventListener('click',()=>{hide();if(!menu.hidden){activityCloseMenu();return;}menu.hidden=false;more.setAttribute('aria-expanded','true');activityRender();activityPositionPopup(menu);});
 menu.addEventListener('click',e=>{const item=e.target.closest('[data-activity-id]');if(item)activityOpen(item.dataset.activityId);});
 document.addEventListener('pointerdown',e=>{if(!root.contains(e.target))activityCloseMenu();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!menu.hidden){activityCloseMenu();more.focus();}});
 window.addEventListener('resize',()=>{if(!menu.hidden)activityPositionPopup(menu);if(!tip.hidden)activityPositionPopup(tip);});
 activityRender();
})();
