/* Clipper desktop workbench. UI layer over the existing editor/project engine.
 * All commands operate on the same project model and existing backend APIs.
 */
const wbIcons={
 folder:'<path d="M3 7V5h6l2 2h10v12H3z"/>',
 film:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 8h4M3 16h4M17 8h4M17 16h4"/>',
 wand:'<path d="m5 19 11-11 3 3L8 22zM14 4v4M12 6h4M20 1v4M18 3h4M4 7v4M2 9h4"/>',
 search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
 radio:'<circle cx="12" cy="12" r="2"/><path d="M7 7a7 7 0 0 0 0 10M17 7a7 7 0 0 1 0 10M3.5 3.5a12 12 0 0 0 0 17M20.5 3.5a12 12 0 0 1 0 17"/>',
 activity:'<path d="M2 12h4l3-8 5 16 3-8h5"/>',
 list:'<path d="M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1"/>',
 cpu:'<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 layers:'<path d="m12 3 9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
 'panel-left':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
 'panel-right':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
 reset:'<path d="M5 9a8 8 0 1 1 1 9M5 3v6h6"/>',
 layout:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 14h18M9 4v10M16 4v10"/>',
 save:'<path d="M4 3h13l3 3v15H4z"/><path d="M8 3v6h8V3M8 21v-7h8v7"/>',
 upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6"/>',
 keyboard:'<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h1M11 9h1M16 9h1M6 13h1M11 13h1M16 13h1M8 16h8"/>',
 refresh:'<path d="M20 8a8 8 0 0 0-14-3L3 8M3 3v5h5M4 16a8 8 0 0 0 14 3l3-3m0 5v-5h-5"/>',
 play:'<path d="m8 5 12 7-12 7z"/>',
 crop:'<path d="M6 2v16h16M2 6h16v16"/>',
 maximize:'<path d="M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6"/>',
 sliders:'<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="8" cy="6" r="2" fill="currentColor"/><circle cx="15" cy="12" r="2" fill="currentColor"/><circle cx="10" cy="18" r="2" fill="currentColor"/>',
 mask:'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="12" cy="12" r="5" stroke-dasharray="2 2"/>',
 camera:'<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/>',
 text:'<path d="M4 5h16M12 5v14M8 19h8"/>',
 settings:'<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2"/>',
 close:'<path d="m6 6 12 12M18 6 6 18"/>',
 link:'<path d="m9 15 6-6M7 17l-1 1a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0M17 7l1-1a4 4 0 0 1 6 6l-5 5a4 4 0 0 1-6 0" transform="translate(1 0) scale(.9)"/>',
 trash:'<path d="M4 7h16M7 7l1 14h8l1-14M9 4h6"/>',
 split:'<path d="m3 4 17 16M20 4 3 20"/><circle cx="5" cy="5" r="3"/><circle cx="5" cy="19" r="3"/>',
 audio:'<path d="M3 10h4l5-4v12l-5-4H3zM16 8a6 6 0 0 1 0 8M19 5a10 10 0 0 1 0 14"/>',
 duplicate:'<rect x="7" y="7" width="14" height="14" rx="2"/><path d="M17 7V3H3v14h4"/>'
};
function wbIcon(name){return '<svg class="wb-icon" viewBox="0 0 24 24" aria-hidden="true">'+(wbIcons[name]||wbIcons.film)+'</svg>';}
function wbDecorate(root=document){root.querySelectorAll('[data-ui-icon]').forEach(el=>{if(!el.querySelector(':scope > .wb-icon'))el.insertAdjacentHTML('afterbegin',wbIcon(el.dataset.uiIcon));});}
const wbEditor=document.getElementById('page-review');
const wbInspectorLabels={clip:'Параметры клипа',frame:'Кадр и трансформация',audio:'Звук',masks:'Маски и эффекты',webcam:'Перенос вебки',captions:'Субтитры монтажа',export:'Экспорт отдельного клипа'};
let wbMediaSig='',wbLastSelection='',wbLastSaved='',wbDraftTimer=0,wbLastDraft='',wbContext=null,wbMediaDrag=null,wbIgnoreMediaClick=false;
let wbPersistedDraft=null,wbDraftPending=false,wbDraftQueued=undefined;
function wbReadDraft(){if(wbPersistedDraft)return wbPersistedDraft;try{const d=JSON.parse(localStorage.getItem('clipper.workbench.draft')||'null');return d?.snapshot&&typeof d.snapshot==='string'?d:null;}catch(_){return null;}}
function wbShowDraftButtons(){for(const id of ['wbResumeDraft','productionResume']){const el=$('#'+id);if(el)el.hidden=!wbReadDraft();}}
async function wbCommitDraft(value){
 wbPersistedDraft=value;wbDraftQueued=value;wbShowDraftButtons();
 if(wbDraftPending)return;
 wbDraftPending=true;
 try{while(wbDraftQueued!==undefined){const pending=wbDraftQueued;wbDraftQueued=undefined;try{await api('/api/workbench/draft',pending===null?{clear:true}:{draft:pending});}catch(e){wbLastDraft='';break;}}}finally{wbDraftPending=false;}
}
api('/api/workbench/draft',null,'GET').then(r=>{if(!wbPersistedDraft)wbPersistedDraft=r.draft;wbShowDraftButtons();}).catch(()=>{});

function wbExportContentSignature(){const data=JSON.parse(timelineSnapshot());delete data.active;return JSON.stringify(data)+'|'+$('#reviewAspect').value+'|'+$('#timelineQuality').value+'|'+$('#reviewFraming').value;}
function wbProjectSignature(){return timelineSnapshot()+'|'+$('#reviewAspect').value+'|'+$('#timelineQuality').value+'|'+$('#reviewFraming').value;}
function wbWriteDraft(){try{
 if(stateUI.page!=='review')return;
 const count=timelineTracks.reduce((n,t)=>n+(t.clips?.length||0),0);
 if(!count)return; // retain the last non-empty recovery draft until another project replaces it
 const snapshot=timelineSnapshot(),sig=wbProjectSignature();if(sig===wbLastDraft)return;
 const first=timelineTracks.flatMap(t=>t.clips||[]).find(c=>c.source_id);
 const value={snapshot,source:first?.source_id||'',aspect:$('#reviewAspect').value,framing:$('#reviewFraming').value,quality:$('#timelineQuality').value,at:Date.now()};
 localStorage.setItem('clipper.workbench.draft',JSON.stringify(value));wbLastDraft=sig;wbCommitDraft(value);
 }catch(_){}}
function wbRestoreDraft(){
 try{const d=wbReadDraft();if(!d)return;
 if(timelineTracks.some(t=>t.clips.length)&&!confirm('Заменить текущий монтаж черновиком?'))return;
 const parsed=JSON.parse(d.snapshot),missing=parsed.tracks.flatMap(t=>t.clips||[]).find(c=>c.source_id&&!sourceMap(c.source_id)?.local_path);
 if(missing)throw Error('Один из исходников черновика отсутствует в медиатеке.');
 switchPage('review');if(d.source)chooseReviewMaterial('s:'+d.source);
 timelinePushHistory();restoreTimelineSnapshot(d.snapshot);$('#reviewAspect').value=d.aspect||'9:16';$('#reviewFraming').value=d.framing||'blur_background';$('#timelineQuality').value=d.quality||'balanced';
 const t=timelineTracks.find(t=>t.type==='video'&&t.clips.length);if(t){timelineActiveTrackId=t.id;rebindTimelineClips();selectTimelineClip(0);}
 renderTimeline();$('#timelineZoomFit').click();toast('Черновик восстановлен.');
 }catch(e){toast(e.message,true);}
}
function wbMarkSaved(){wbLastSaved=wbProjectSignature();wbSyncEditor();}
function wbRefresh(){
 if(stateUI.page==='sources'){wbFilterLibrary();const btn=$('#wbResumeDraft');if(btn){const d=wbReadDraft();btn.hidden=!d;}}
 if(stateUI.page==='review'){wbRenderMedia();wbSyncEditor();}
}
function wbOnPage(page){
 if(page==='review'){if(!timelineDurationSeconds()&&reviewInfo()?.local){stateUI.wbRawSource=true;stateUI.timelinePreviewActive=false;}wbRenderMedia();wbSyncEditor();requestAnimationFrame(()=>{updateEditorPreview();renderTimelineRuler();});}
 if(page==='sources')wbRefresh();
 if(wbContext)wbCloseContext();
}
function wbFilterLibrary(){
 const input=$('#librarySearch'),mode=$('#libraryFilter')?.value||'all';if(!input)return;
 const q=input.value.toLowerCase().trim();let visible=0;
 document.querySelectorAll('#sourcesTable [data-source-row]').forEach(el=>{const s=sourceMap(el.dataset.sourceRow),ok=!!s&&(!q||(s.name||'').toLowerCase().includes(q))&&(mode==='all'||(mode==='vod'?s.kind==='vod':!!s.local_path));el.hidden=!ok;if(ok)visible++;});
 const existing=$('#wbLibraryNoMatches');if(existing)existing.remove();
 if(appState.sources.length&&!visible){const div=document.createElement('div');div.id='wbLibraryNoMatches';div.className='empty-state';div.textContent='Ничего не найдено. Измени фильтр или запрос.';$('#sourcesTable').appendChild(div);}
}
function wbBinTab(mode){
 const moments=mode==='moments';$('#wbMediaPane').hidden=moments;$('#wbMomentsPane').hidden=!moments;$('#wbMediaTab').setAttribute('aria-selected',String(!moments));$('#wbMomentsTab').setAttribute('aria-selected',String(moments));
}
function wbMediaChoices(){
 const sources=appState.sources.map(s=>({key:'s:'+s.id,id:s.id,name:s.name||'Материал',source:s,kind:({'vod':'Twitch VOD','saved_short':'Сохранённый Shorts','editor_audio':'Аудио','editor_image':'Фото'})[s.kind]||'Видео',local:!!s.local_path,duration:Number(s.duration)||0}));
 const exports=(appState.exports||[]).map(e=>({key:'e:'+e.id,id:e.id,name:e.title||e.path.split(/[\\/]/).pop(),kind:'Экспорт',local:true,duration:Number(e.duration)||0}));
 return [...sources,...exports];
}
function wbRenderMedia(force=false){
 const host=$('#wbMediaItems');if(!host)return;
 const q=($('#wbMediaSearch').value||'').trim().toLowerCase(),choices=wbMediaChoices(),selected=stateUI.reviewSelected||$('#reviewSource').value;
 const sig=JSON.stringify([q,selected,choices.map(x=>[x.key,x.name,x.duration,x.local])]);
 if(!force&&sig===wbMediaSig)return;wbMediaSig=sig;const old=host.scrollTop;
 $('#wbMediaCount').textContent=choices.length;
 const list=choices.filter(x=>!q||x.name.toLowerCase().includes(q));
 if(!list.length){host.innerHTML='<div class="editor-bin-empty"><b>'+(q?'Ничего не найдено':'Нет файлов')+'</b><span>'+(q?'Измени запрос.':'Импортируй видео, чтобы начать монтаж.')+'</span></div>';return;}
 host.innerHTML=list.map(x=>{
 const thumb=x.source?.local_path&&x.source?.kind!=='editor_audio'?'<img alt="" draggable="false" loading="lazy" src="/api/sources/'+escapeHtml(x.id)+'/thumbnail?t=0">':'';
 return '<div class="wb-media-card '+(x.key===selected?'active':'')+'" data-wb-media="'+escapeHtml(x.key)+'" role="button" tabindex="0" aria-label="'+escapeHtml(x.name)+'" title="'+escapeHtml(x.name)+'"><span class="wb-media-thumb">'+wbIcon(x.source?.kind==='vod'?'radio':x.source?.kind==='editor_audio'?'audio':'film')+thumb+'</span><span class="wb-media-text"><b>'+escapeHtml(x.name)+'</b><small>'+escapeHtml(x.kind)+' · '+(x.duration?dur(x.duration):x.local?'Готово':'Удалённый')+'</small></span><button type="button" class="wb-media-add" data-wb-add="'+escapeHtml(x.key)+'" title="Добавить в монтаж" aria-label="Добавить в монтаж" '+(!x.local?'disabled':'')+'>+</button></div>';
 }).join('');
 host.scrollTop=old;
}
async function wbChooseMedia(key){
 if(!key)return;await chooseReviewMaterial(key);
 if(stateUI.reviewSelected){stateUI.timelineSelected=-1;stateUI.timelineSelection=new Set();wbSetMonitor('source');renderTimeline();}
 wbRenderMedia();
}
function wbSetMonitor(mode){
 if(mode==='source'){
  stopTimelinePlayback(false);stateUI.timelinePreviewActive=false;stateUI.editorSourceGuide=false;stateUI.editorWebcamDrawing=false;stateUI.wbRawSource=true;
  $('#editorSourceGuide').textContent='Рамка';const v=$('#reviewVideo');if(v)v.pause();
  stateUI.timelineSelected=-1;stateUI.timelineSelection=new Set();updateTimelineInspector();renderTimeline();
 }else{
  stateUI.wbRawSource=false;stateUI.editorSourceGuide=false;stateUI.editorWebcamDrawing=false;$('#editorSourceGuide').textContent='Рамка';
  if(timelineDurationSeconds()>0)timelineSeekOutput(stateUI.timelineOutputTime||0);
  else {stateUI.timelinePreviewActive=false;updateEditorPreview();}
 }
 wbSyncMonitor();
}
function wbSyncMonitor(){
 if(!wbEditor)return;const raw=!!stateUI.wbRawSource&&!stateUI.timelinePreviewActive,source=reviewInfo(),s=sourceMap(source?.source_id);
 const panel=$('.editor-preview-panel');panel.classList.toggle('wb-source-monitor',raw);
 $('#wbMonitorSource').setAttribute('aria-pressed',String(raw));$('#wbMonitorOutput').setAttribute('aria-pressed',String(!raw));
 const name=raw?(s?.name||'Исходный материал'):(stateUI.timelinePreviewActive?'Результат монтажа':s?'Предпросмотр отрезка · '+s.name:'Нет материала');
 if($('#wbMonitorName').textContent!==name)$('#wbMonitorName').textContent=name;
 const play=$('#editorPlayToggle');if(play)play.classList.toggle('wb-playing',stateUI.timelinePreviewActive?!!stateUI.timelinePlayback:!$('#reviewVideo')?.paused);
 if(raw){$('#editorPreviewNotice').hidden=true;$('#editorGpuStatus').textContent='Исходник';}
}
function wbSyncEditor(){
 const count=timelineTracks.reduce((n,t)=>n+t.clips.length,0),first=timelineTracks.flatMap(t=>t.clips).find(c=>c.source_id);
 const name=first?sourceMap(first.source_id)?.name||'Монтаж':'Новый монтаж';
 $('#wbProjectName').textContent=name;$('#wbProjectName').title=name;
 $('#wbExportOpen').disabled=!timelineProjectReady()&&!wbExportBusy();
 const snapshot=count?wbProjectSignature():'';
 const projectState=count?(wbLastSaved===snapshot?'Сохранено':'Изменения · '+dur(timelineDurationSeconds())):'Пустой проект';
 if($('#wbProjectState').textContent!==projectState)$('#wbProjectState').textContent=projectState;
 const selected=timelineClips[stateUI.timelineSelected],track=activeTimelineTrack();
 const add=$('#timelineAdd'),apply=$('#timelineClipApply');add.textContent=selected?'Добавить копию отрезка':'Добавить отрезок';apply.hidden=!selected;add.classList.toggle('button-primary',!selected);add.classList.toggle('button-secondary',!!selected);apply.classList.toggle('button-primary',!!selected);apply.classList.toggle('button-secondary',!selected);
 const key=selected?track?.type+':'+selected.id:'';
 if(key!==wbLastSelection){
  wbLastSelection=key;
  if(selected&&track?.type==='audio')switchInspectorTab($('#editorTabAudio'));
  else if(selected&&track?.type==='effects')switchInspectorTab($('#editorTabMasks'));
  else if(selected&&$('#editorTabExport').getAttribute('aria-selected')==='true')switchInspectorTab($('#editorTabClip'));
 }
 const active=$('[data-inspector-tab][aria-selected="true"]');
 $('#wbInspectorTitle').textContent=active?.dataset.inspectorTab==='clip'&&selected&&track?.type==='audio'?'Параметры аудио':wbInspectorLabels[active?.dataset.inspectorTab]||'Параметры клипа';
 const remote=$('#wbMomentsPane .vod-tools-disclosure');if(remote){const src=reviewInfo();remote.hidden=!(src?.kind==='vod'&&!src.local);}
 $('#wbExtractAudio').disabled=$('#timelineExtractAudio').disabled;$('#wbAudioHint').hidden=!!selected;wbSyncMonitor();if(typeof wbSyncAudioFX==='function')wbSyncAudioFX();if(typeof wbSyncAudioMixer==='function')wbSyncAudioMixer();
 clearTimeout(wbDraftTimer);wbDraftTimer=setTimeout(wbWriteDraft,450);
}
async function wbSourceForKey(key){
 if(key.startsWith('s:'))return sourceMap(key.slice(2));
 const [type,id]=key.split(':');
 const r=await api('/api/sources/from-result',{kind:type==='e'?'export':'job',id});const s=r.source;
 if(!sourceMap(s.id))appState.sources=[s,...appState.sources];
 return s;
}
async function wbAddMedia(key,trackId=null,position=null){
 try{
  const source=await wbSourceForKey(key);
  if(!source?.local_path)throw Error('Сначала скачай локальное видео.');
  const duration=source.kind==='editor_image'?Math.min(5,Number(source.duration)):Number(source.duration)||0;if(duration<.2)throw Error('Длительность исходника не определена.');
  if(duration>14400)throw Error('Источник длиннее 4 часов. Открой исходник и выбери нужный отрезок.');
  let track=trackId?timelineTracks.find(t=>t.id===trackId):activeTimelineTrack();
  if(!trackId&&source.kind==='editor_audio')track=timelineTracks.find(t=>t.type==='audio'&&!t.locked);
  if(!trackId&&source.kind==='editor_image'&&track?.type!=='video')track=timelineTracks.find(t=>t.type==='video'&&!t.locked);
  if(!track||track.locked||track.type==='effects')throw Error('Выбери разблокированную видео- или аудиодорожку.');
  requireTrackMedia(track,source.id);
  const at=position===null?timelineAppendPosition(track):snapTimelineSeconds(Math.max(0,position));
  const annotations=track.type==='video'&&(['saved_short','saved_short_unpinned'].includes(source.kind)||!key.startsWith('s:')||source.local_path.includes('.editor'))?await api('/api/sources/'+source.id+'/edit-data',null,'GET'):null;
  timelinePushHistory();
  const clip=makeTimelineClip(0,duration,source.name||'Видео',{source_id:source.id,timeline_start:at,audio_enabled:track.type==='audio'||track.id==='video-1',framing:track.type==='video'&&track.id==='video-1'?$('#reviewFraming').value:'contain'});
  track.clips.push(clip);timelineActiveTrackId=track.id;rebindTimelineClips();
  if(annotations&&typeof appendSavedAnnotations==='function')appendSavedAnnotations(annotations,at,timelineClipDuration(clip));
  stateUI.timelineSelection=new Set();stateUI.timelineOutputTime=at;stateUI.reviewSelected='s:'+source.id;
  // Do not set reviewSelected before loadTimelineClipIntoEditor checks its source.
  if(stateUI.reviewCurrent!=='s:'+source.id){$('#reviewSource').value='s:'+source.id;loadReviewChoice('s:'+source.id);timelineActiveTrackId=track.id;rebindTimelineClips();}
  selectTimelineClip(track.clips.length-1);stateUI.wbRawSource=false;wbSyncEditor();wbRenderMedia(true);
  if(timelineTracks.reduce((n,t)=>n+t.clips.length,0)===1)$('#timelineZoomFit').click();
  toast('Материал добавлен на '+track.name+'.');
  return clip;
 }catch(e){toast(e.message,true);return null;}
}
function wbTogglePanel(which,show=null){
 const cls=which==='media'?'wb-hide-media':'wb-hide-inspector',btn=which==='media'?'wbLayoutMedia':'wbLayoutInspector';
 const visible=show===null?wbEditor.classList.contains(cls):show;
 wbEditor.classList.toggle(cls,!visible);$('#'+btn).setAttribute('aria-pressed',String(visible));
 requestAnimationFrame(()=>{if(stateUI.page==='review'){updateEditorPreview();renderTimeline();}});
}
function wbBindDivider(id,which){
 const el=$('#'+id);let drag=null;
 function size(w){
  const grid=$('.creator-editor-grid').getBoundingClientRect().width,other=which==='media'?$('.editor-settings-panel').clientWidth:$('.editor-media-panel').clientWidth;
  const max=Math.max(190,Math.min(520,grid-(other||0)-300));
  const value=Math.round(Math.max(190,Math.min(max,w)));
  wbEditor.style.setProperty(which==='media'?'--wb-media-w':'--wb-inspector-w',value+'px');el.setAttribute('aria-valuenow',value);
 }
 el.addEventListener('pointerdown',e=>{if(e.button!==0)return;drag={id:e.pointerId,x:e.clientX,w:which==='media'?$('.editor-media-panel').clientWidth:$('.editor-settings-panel').clientWidth};el.setPointerCapture(e.pointerId);e.preventDefault();});
 el.addEventListener('pointermove',e=>{if(drag?.id===e.pointerId)size(drag.w+(which==='media'?1:-1)*(e.clientX-drag.x));});
 el.addEventListener('lostpointercapture',()=>{drag=null;});
 el.addEventListener('dblclick',()=>wbEditor.style.removeProperty(which==='media'?'--wb-media-w':'--wb-inspector-w'));
 el.addEventListener('keydown',e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();size((which==='media'?$('.editor-media-panel').clientWidth:$('.editor-settings-panel').clientWidth)+(e.key==='ArrowRight'?1:-1)*16*(which==='media'?1:-1));}});
}
function wbResetLayout(){wbTogglePanel('media',true);wbTogglePanel('inspector',true);wbEditor.style.removeProperty('--wb-media-w');wbEditor.style.removeProperty('--wb-inspector-w');resizeEditorTimeline(null);setEditorFocus('');}
function wbCloseContext(){wbContext?.remove();wbContext=null;}
function wbOpenContext(e,items){
 wbCloseContext();const menu=document.createElement('div');menu.className='wb-context-menu';menu.setAttribute('role','menu');
 for(const item of items){if(item===null){menu.appendChild(document.createElement('hr'));continue;}const b=document.createElement('button');b.type='button';b.setAttribute('role','menuitem');b.disabled=!!item.disabled;b.innerHTML=wbIcon(item.icon||'list')+'<span>'+escapeHtml(item.label)+'</span>';b.addEventListener('click',()=>{wbCloseContext();item.run();});menu.appendChild(b);}
 document.body.appendChild(menu);menu.style.left=Math.max(4,Math.min(e.clientX,innerWidth-menu.offsetWidth-4))+'px';menu.style.top=Math.max(4,Math.min(e.clientY,innerHeight-menu.offsetHeight-4))+'px';wbContext=menu;menu.querySelector('button:not(:disabled)')?.focus({preventScroll:true});
}
function wbTimelineMenu(e){
 const censor=e.target.closest('[data-effect-kind="censor"]');if(censor){const i=Number(censor.dataset.effectIndex);e.preventDefault();selectCensorEffect(i);wbOpenContext(e,[{label:'Удалить приглушение',icon:'trash',run:()=>deleteCensorEffect(i)}]);return;}

 const clipEl=e.target.closest('[data-clip-index]'),label=e.target.closest('[data-track-label]'),row=e.target.closest('[data-track-row]');
 if(!clipEl&&!label&&!row)return;e.preventDefault();
 if(clipEl){
 const track=timelineTracks.find(t=>t.id===clipEl.dataset.trackId),index=Number(clipEl.dataset.clipIndex);if(!track)return;
 const c=track.clips[index];const ids=selectedTimelineIds();if(timelineClips[stateUI.timelineSelected]?.id!==c.id){const keep=ids.has(c.id)?ids:new Set();timelineActiveTrackId=track.id;rebindTimelineClips();stateUI.timelineSelection=keep;selectTimelineClip(index);stateUI.timelineSelection=keep;renderTimeline();}
 const act=(id,label,icon)=>({label,icon,disabled:$('#'+id).disabled,run:()=>$('#'+id).click()});
 wbOpenContext(e,[{label:'Параметры',icon:'sliders',run:()=>{wbTogglePanel('inspector',true);$('#editorTabClip').click();}},
  {label:'Кадр',icon:'crop',disabled:track.type!=='video',run:()=>{$('#editorTabFrame').click();}},
  {label:'Добавить маску',icon:'mask',disabled:track.type==='audio'||track.locked,run:()=>{$('#editorTabMasks').click();$('#editorMaskAdd').click();}},
  null,act('timelineSplit','Разделить по курсору','split'),act('timelineExtractAudio','Извлечь звук','audio'),act('timelineDuplicate','Дублировать','duplicate'),act('timelineDelete','Удалить','trash')]);
 }else{
 const id=label?.dataset.trackLabel||row?.dataset.trackRow,t=timelineTracks.find(t=>t.id===id);if(!t)return;
 wbOpenContext(e,[{label:'Переименовать дорожку',icon:'text',run:()=>{const name=prompt('Название дорожки',t.name);if(name?.trim()){timelinePushHistory();t.name=name.trim().slice(0,60);renderTimeline();}}},
 {label:t.locked?'Разблокировать':'Заблокировать',icon:'settings',run:()=>{timelinePushHistory();t.locked=!t.locked;renderTimeline();}},
 {label:t.muted?'Включить':'Отключить',icon:'audio',run:()=>{timelinePushHistory();t.muted=!t.muted;renderTimeline();}},
 null,{label:'Удалить дорожку',icon:'trash',disabled:t.locked||timelineTracks.length===1||(t.type==='video'&&timelineTracks.filter(x=>x.type==='video').length===1),run:()=>{if(t.clips.length&&!confirm('Удалить дорожку и её клипы? Можно отменить Ctrl+Z.'))return;timelinePushHistory();timelineTracks=timelineTracks.filter(x=>x.id!==t.id);timelineActiveTrackId=timelineTracks.find(x=>x.type==='video')?.id||timelineTracks[0].id;stateUI.timelineSelection=new Set();stateUI.timelineSelected=-1;rebindTimelineClips();renderTimeline();}}]);
 }
}
let wbExportJobId='',wbExportSubmitting=false,wbExportLastJob=null,wbExportClearRequest=null;
function wbExportBusy(){return wbExportSubmitting||!!(wbExportJobId&&(!wbExportLastJob||['queued','running'].includes(wbExportLastJob.status)));}
function wbUpdateExportProgress(){
 const job=wbExportJobId?appState.jobs.find(j=>j.id===wbExportJobId):null;
 if(job)wbExportLastJob=job;
 const j=wbExportLastJob,busy=wbExportBusy(),completed=j?.status==='completed';
 if(j&&wbExportClearRequest?.id===j.id&&['completed','failed','cancelled','interrupted'].includes(j.status)){
  const pending=wbExportClearRequest;wbExportClearRequest=null;
  if(completed&&pending.clear){
   if(wbExportContentSignature()===pending.signature){
    clearTimelineProject();localStorage.removeItem('clipper.workbench.draft');wbLastDraft='';wbCommitDraft(null);toast('Экспорт готов. Монтаж очищен; Ctrl+Z вернёт дорожки.');
   }else toast('Экспорт готов. Новые изменения монтажа оставлены.');
  }
 }
 const percent=completed?100:Math.max(0,Math.min(100,Number(j?.progress)||0));
 $('#wbExportProgressPanel').hidden=!wbExportSubmitting&&!wbExportJobId;
 $('#wbExportProgress').value=percent;$('#wbExportPercent').textContent=percent.toFixed(0)+'%';
 $('#wbExportPhase').textContent=completed?'Экспорт завершён':j?.status==='failed'?'Ошибка экспорта':j?.status==='cancelled'?'Экспорт отменён':j?.status==='interrupted'?'Экспорт прерван':j?.message||'Добавление в очередь…';
 $('#wbExportResult').textContent=completed?(j.output_path||'Видео сохранено.'):j?.error||'';
 $('#wbExportCancelJob').hidden=!wbExportJobId||!busy;
 for(const id of ['wbExportName','wbExportAspect','timelineQuality','wbExportClearTimeline'])if($('#'+id))$('#'+id).disabled=busy;
 $('#wbExportClose').textContent=busy?'Свернуть':completed?'Закрыть':'Отмена';
 $('#timelineRender').disabled=busy||!timelineProjectReady();
 $('#wbExportOpen').disabled=!timelineProjectReady()&&!busy;
 $('#wbExportOpen').title=busy?'Экспорт · '+percent.toFixed(0)+'%':'Экспорт монтажа';
}
async function wbStartExport(){
 if(wbExportBusy()||!timelineProjectReady())return;
 wbExportJobId='';wbExportLastJob=null;wbExportSubmitting=true;wbUpdateExportProgress();
 try{
  const payload=timelinePayload();payload.export_name=$('#wbExportName').value.trim()||'Монтаж';
  const clear=$('#wbExportClearTimeline').checked,signature=wbExportContentSignature();
  const r=await api('/api/jobs/timeline',payload);wbExportJobId=r.id;wbExportClearRequest={id:r.id,clear,signature};
  wbExportLastJob={id:r.id,status:'queued',progress:0,message:'В очереди'};
  toast('Экспорт запущен. Можно свернуть окно и продолжить монтаж.');await refresh();
 }catch(e){toast(e.message,true);}
 finally{wbExportSubmitting=false;wbUpdateExportProgress();}
}
function wbOpenExport(){
 if(wbExportBusy()){if(!$('#wbExportDialog').open)$('#wbExportDialog').showModal();wbUpdateExportProgress();return;}
 if(!timelineProjectReady()){toast('Добавь хотя бы один видеоклип.',true);return;}
 wbExportJobId='';wbExportLastJob=null;
 const p=timelinePayload().project,first=timelineTracks.flatMap(t=>t.clips).find(c=>c.source_id);
 const name=(first?.title||sourceMap(first?.source_id)?.name||'Монтаж').replace(/\.(?:mp4|mkv|mov|avi|webm)$/i,'');
 $('#wbExportName').value=name.slice(0,100);
 $('#wbExportClearTimeline').checked=true;$('#wbExportAspect').value=p.aspect;$('#wbExportFolderPath').textContent=appState.settings?.output_dir||'Export';
 wbOpenExportSummaryOnly();wbUpdateExportProgress();$('#wbExportDialog').showModal();
}
// Move existing controls, preserving IDs and listeners. No parallel/duplicate model.
(function wbInit(){
 wbDecorate();
 $('#wbToolstrip').appendChild($('.inspector-tabs'));
 const transition=$('.timeline-transition');transition.classList.add('wb-inspector-transition');$('.editor-clip-inspector').appendChild(transition);
 const fps=$('.timeline-fps-control');fps.classList.add('field');$('#wbProjectSettings').appendChild(fps);
 const footer=$('.timeline-footer-buttons');$('#wbProjectSettings').appendChild(footer);
 const quality=$('.timeline-quality-field');$('#wbExportSettings').appendChild(quality);
 const aspect=document.createElement('div');aspect.className='field';aspect.innerHTML='<label class="field-label" for="wbExportAspect">Формат видео</label><select id="wbExportAspect"><option value="9:16">9:16 · Вертикальное</option><option value="16:9">16:9 · Горизонтальное</option><option value="1:1">1:1 · Квадрат</option></select>';
 $('#wbExportSettings').prepend(aspect);
 $('#wbExportAspect').addEventListener('change',e=>{$('#reviewAspect').value=e.target.value;$('#reviewAspect').dispatchEvent(new Event('change'));wbOpenExportSummaryOnly();});
 const remote=$('.wb-remote-tools');remote.classList.remove('wb-remote-tools');$('#wbMomentsPane').appendChild(remote);
 // Keep trim controls first; move independent audio and visual properties to contextual tools.
 $('.editor-trim-actions').prepend($('#timelineClipApply'));const audio=$('#wbAudioControls');audio.insertBefore($('#timelineClipVolume').closest('.field'),$('#wbExtractAudio'));audio.insertBefore($('#timelineClipAudioEnabled').closest('label'),$('#wbExtractAudio'));$('#wbExtractAudio').addEventListener('click',()=>$('#timelineExtractAudio').click());
 $('#editorPaneFrame').appendChild($('#timelineClipOpacity').closest('.field'));
 const titleActions=$('#page-sources .wb-title-actions')||$('.wb-title-actions'),draft=document.createElement('button');draft.type='button';draft.id='wbResumeDraft';draft.className='button button-secondary';draft.hidden=!wbReadDraft();draft.innerHTML=wbIcon('film')+'Продолжить черновик';draft.addEventListener('click',wbRestoreDraft);titleActions.prepend(draft);$('#productionResume')?.addEventListener('click',wbRestoreDraft);wbShowDraftButtons();
 $('#wbMediaTab').addEventListener('click',()=>wbBinTab('media'));$('#wbMomentsTab').addEventListener('click',()=>wbBinTab('moments'));
 $('#wbMediaSearch').addEventListener('input',()=>wbRenderMedia(true));$('#librarySearch').addEventListener('input',wbFilterLibrary);$('#libraryFilter').addEventListener('change',wbFilterLibrary);
 $('#wbEditorImport').addEventListener('click',openVideoCommand);$('#libraryImport').addEventListener('click',openVideoCommand);
 document.addEventListener('click',e=>{if(e.target.closest('#wbEmptyImport'))openVideoCommand();if(wbContext&&!wbContext.contains(e.target))wbCloseContext();const close=e.target.closest('[data-dialog-close]');if(close)$('#'+close.dataset.dialogClose).close();});
 $('#wbMediaItems').addEventListener('click',e=>{
  if(wbIgnoreMediaClick){wbIgnoreMediaClick=false;return;}const add=e.target.closest('[data-wb-add]');if(add){wbAddMedia(add.dataset.wbAdd);return;}
  const item=e.target.closest('[data-wb-media]');if(item)wbChooseMedia(item.dataset.wbMedia);
 });
 $('#wbMediaItems').addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('[data-wb-media]'))wbChooseMedia(e.target.dataset.wbMedia);});
 $('#wbMediaItems').addEventListener('pointerdown',e=>{const item=e.target.closest('[data-wb-media]');if(e.button!==0||!item||e.target.closest('button'))return;const m=wbMediaChoices().find(c=>c.key===item.dataset.wbMedia);if(!m?.local)return;wbMediaDrag={key:m.key,x:e.clientX,y:e.clientY,active:false,row:null};});
 document.addEventListener('pointermove',e=>{const d=wbMediaDrag;if(!d)return;if(!d.active&&Math.hypot(e.clientX-d.x,e.clientY-d.y)>6)d.active=true;if(!d.active)return;const row=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-track-row]'),track=row&&timelineTracks.find(t=>t.id===row.dataset.trackRow);if(d.row)d.row.classList.remove('drop-target');d.row=track&&!track.locked&&track.type!=='effects'?row:null;if(d.row)d.row.classList.add('drop-target');});
 document.addEventListener('pointerup',e=>{const d=wbMediaDrag;wbMediaDrag=null;if(!d)return;d.row?.classList.remove('drop-target');if(!d.active)return;wbIgnoreMediaClick=true;setTimeout(()=>wbIgnoreMediaClick=false,120);if(d.row)wbAddMedia(d.key,d.row.dataset.trackRow,timelinePointerTime(e.clientX));});
 document.addEventListener('pointercancel',()=>{wbMediaDrag?.row?.classList.remove('drop-target');wbMediaDrag=null;});
 $('#wbMonitorSource').addEventListener('click',()=>wbSetMonitor('source'));$('#wbMonitorOutput').addEventListener('click',()=>wbSetMonitor('output'));
 $('#wbLayoutMedia').addEventListener('click',()=>wbTogglePanel('media'));$('#wbLayoutInspector').addEventListener('click',()=>wbTogglePanel('inspector'));$('#wbInspectorHide').addEventListener('click',()=>wbTogglePanel('inspector',false));$('#wbResetLayout').addEventListener('click',wbResetLayout);
 for(const b of inspectorTabs)b.addEventListener('click',()=>{wbTogglePanel('inspector',true);$('#wbInspectorTitle').textContent=wbInspectorLabels[b.dataset.inspectorTab]||'Параметры';if(['frame','masks'].includes(b.dataset.inspectorTab)&&stateUI.wbRawSource){stateUI.wbRawSource=false;stateUI.timelinePreviewActive=false;wbSyncMonitor();updateEditorPreview();}});
 wbBindDivider('wbMediaDivider','media');wbBindDivider('wbInspectorDivider','inspector');
 $('#wbExportOpen').addEventListener('click',wbOpenExport);$('#wbTimelineOptions').addEventListener('click',()=>$('#wbProjectDialog').showModal());$('#wbShortcutHelp').addEventListener('click',()=>$('#wbKeysDialog').showModal());
 $('#timelineTrack').addEventListener('contextmenu',wbTimelineMenu);
 $('#timelineScroll').addEventListener('wheel',e=>{if(!e.ctrlKey)return;e.preventDefault();const r=$('#timelineScroll').getBoundingClientRect(),anchor=Math.max(0,e.clientX-r.left-timelineLabelWidth()),scroll=$('#timelineScroll'),time=timelinePixelsToSeconds(scroll.scrollLeft+anchor);stateUI.timelineZoom=Math.max(.1,Math.min(10,stateUI.timelineZoom*(e.deltaY>0?.85:1.18)));renderTimeline();scroll.scrollLeft=Math.max(0,timelineTimeToPixels(time)-anchor);},{passive:false});
 $('#timelineClear').addEventListener('click',e=>{if(!confirm('Очистить монтажную шкалу? Можно отменить Ctrl+Z.')){e.preventDefault();e.stopImmediatePropagation();}},true);
 document.addEventListener('keydown',e=>{
  if(e.key==='Escape')wbCloseContext();if(stateUI.page!=='review'||document.querySelector('dialog[open]'))return;
  if(e.target instanceof Element&&e.target.closest('input,textarea,select,[contenteditable=true]'))return;
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();$('#timelineSave').click();return;}
  if(!e.ctrlKey&&!e.altKey&&!e.metaKey&&['ArrowLeft','ArrowRight'].includes(e.key)&&!e.target.closest('[role=separator],[role=tab],button')){e.preventDefault();$('#editorStep'+(e.key==='ArrowLeft'?'Back':'Forward'))?.click();}
  if(!e.ctrlKey&&!e.altKey&&!e.metaKey&&['i','o'].includes(e.key.toLowerCase())){$('#markReview'+(e.key.toLowerCase()==='i'?'Start':'End')).click();}
 });
 $('#reviewAspect').addEventListener('change',wbSyncEditor);$('#timelineQuality').addEventListener('change',wbSyncEditor);$('#reviewSource').addEventListener('change',()=>{stateUI.wbRawSource=true;wbSyncMonitor();wbRenderMedia(true);});
 document.addEventListener('error',e=>{if(e.target instanceof HTMLImageElement&&e.target.matches('.wb-media-thumb img,.wb-clip-thumb,.wb-moment-thumb'))e.target.hidden=true;},true);
 window.addEventListener('beforeunload',wbWriteDraft);
 wbRefresh();
})();
function wbOpenExportSummaryOnly(){
 const p=timelinePayload().project,clips=p.tracks.reduce((n,t)=>n+t.clips.length,0);
 $('#wbExportSummary').innerHTML=[['Формат',p.aspect],['Длительность',formatTimelineRuler(timelineDurationSeconds())],['Разрешение',editorAspectDimensions(p.aspect)],['Клипы и кадры',clips+' · '+projectFps().toFixed(projectFps()%1?2:0)+' fps']].map(x=>'<div><span>'+escapeHtml(x[0])+'</span><b>'+escapeHtml(x[1])+'</b></div>').join('');
}

$('#wbExportOpenFolder').addEventListener('click',async()=>{try{await api('/api/open-dir',wbExportJobId?{kind:'timeline_export',job_id:wbExportJobId}:{kind:'exports'});}catch(e){toast(e.message,true);}});
$('#wbExportCancelJob').addEventListener('click',async()=>{if(!wbExportJobId)return;try{await api('/api/jobs/cancel',{job_id:wbExportJobId});await refresh();wbUpdateExportProgress();}catch(e){toast(e.message,true);}});
