/* Workbench media and audio: editable settings, real recording, bounded imports. */
const wbAudioDefaults={gain_db:0,denoise:'off',highpass:false,compress:false,normalize:false};
const wbAudioFields={gain_db:'wbAudioDb',denoise:'wbAudioDenoise',highpass:'wbAudioHighpass',compress:'wbAudioCompress',normalize:'wbAudioNormalize'};
let wbAudioPreviewUrl='',wbAudioPreviewSerial=0,wbAudioPreviewBusy=false,wbAudioInspectorKey='',wbImportBusy=false,wbNativePastePending=false;
function wbSelectedAudio(){
 const track=activeTimelineTrack(),clip=track?.clips?.[stateUI.timelineSelected];
 return clip&&track.type!=='effects'&&!track.locked&&sourceMap(clip.source_id)?.audio?clip:null;
}
function wbReleaseAudioPreview(){
 wbAudioPreviewSerial++;wbAudioPreviewBusy=false;
 const player=$('#wbAudioPreviewPlayer');player.pause();player.removeAttribute('src');player.hidden=true;
 if(wbAudioPreviewUrl)URL.revokeObjectURL(wbAudioPreviewUrl);wbAudioPreviewUrl='';
}
function wbSyncAudioFX(){
 const clip=wbSelectedAudio(),d={...wbAudioDefaults,...clip?.audio_fx};
 const key=clip?.id+JSON.stringify(d)+String(clip?.volume)+JSON.stringify(clip?.audio_envelope)+String(activeTimelineTrack()?.gain_db||0);
 if(key!==wbAudioInspectorKey){wbAudioInspectorKey=key;wbReleaseAudioPreview();$('#wbAudioPreviewStatus').textContent='Фильтры применяются при экспорте и отдельном прослушивании. Усиление дБ слышно и на шкале.';}
 for(const [k,id] of Object.entries(wbAudioFields)){
  const el=$('#'+id);el.disabled=!clip;
  if(typeof d[k]==='boolean')el.checked=d[k];else if(document.activeElement!==el)el.value=d[k];
 }
 for(const id of ['wbAudioAuto','wbAudioReset','wbAudioPreview'])$('#'+id).disabled=!clip||(id==='wbAudioPreview'&&wbAudioPreviewBusy);
}
function wbSetAudioFX(patch){
 const clip=wbSelectedAudio();if(!clip)return;
 timelinePushHistory();clip.audio_fx={...wbAudioDefaults,...clip.audio_fx,...patch};renderTimeline();wbSyncAudioFX();
}
for(const [k,id] of Object.entries(wbAudioFields)){
 $('#'+id).addEventListener('change',e=>{
  const el=e.target,v=el.type==='checkbox'?el.checked:k==='gain_db'?Math.max(-60,Math.min(12,Number(el.value)||0)):el.value;
  if(k==='gain_db')el.value=v;wbSetAudioFX({[k]:v});
 });
}
$('#wbAudioAuto').addEventListener('click',()=>wbSetAudioFX({denoise:'medium',highpass:true,compress:true,normalize:true}));
$('#wbAudioReset').addEventListener('click',()=>wbSetAudioFX(wbAudioDefaults));
$('#wbAudioPreview').addEventListener('click',async()=>{
 const clip=wbSelectedAudio();if(!clip||wbAudioPreviewBusy)return;
 stopTimelinePlayback(false);$('#reviewVideo')?.pause();wbReleaseAudioPreview();const serial=wbAudioPreviewSerial;wbAudioPreviewBusy=true;wbSyncAudioFX();
 const clipStart=timelineClipStart(clip),span=timelineClipDuration(clip),cursor=Number(stateUI.timelineOutputTime)||0;
 const offset=cursor>=clipStart&&cursor<clipStart+span?cursor-clipStart:0;
 const start=Number(clip.source_in??clip.start)+offset,remaining=span-offset;
 const length=Math.min(15,remaining);
 $('#wbAudioPreviewStatus').textContent='Обрабатываю '+length.toFixed(1)+' с звука…';
 try{
  const response=await fetch('/api/editor/audio-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source_id:clip.source_id,start,length,volume:clip.volume??1,audio_fx:clip.audio_fx||{},audio_envelope:clip.audio_envelope||{},track_db:activeTimelineTrack()?.gain_db||0,source_start:Number(clip.source_in??clip.start),clip_duration:span})});
  if(!response.ok){const j=await response.json();throw Error(j.error||'Не удалось обработать звук.');}
  const blob=await response.blob();if(serial!==wbAudioPreviewSerial)return;
  wbAudioPreviewUrl=URL.createObjectURL(blob);const player=$('#wbAudioPreviewPlayer');player.src=wbAudioPreviewUrl;player.hidden=false;player.play().catch(()=>{});$('#wbAudioPreviewStatus').textContent='Обработанный звук · без изменения исходника.';
 }catch(e){if(serial===wbAudioPreviewSerial)$('#wbAudioPreviewStatus').textContent=e.message;}
 finally{if(serial===wbAudioPreviewSerial){wbAudioPreviewBusy=false;$('#wbAudioPreview').disabled=!wbSelectedAudio();}}
});
function appendSavedAnnotations(data,at,span){
 const cues=(data.cues||[]).filter(c=>c.start>=0&&c.start<span&&c.end>c.start).map(c=>CaptionStudio.shiftCue(c,at+c.start,at+Math.min(c.end,span),at));
 const existing=stateUI.editorCaptions||[];
 if(!existing.length&&data.caption_design){stateUI.editorCaptionDesign=CaptionStudio.normalize(data.caption_design);stateUI.editorCaptionScale=stateUI.editorCaptionDesign.size;if(data.caption_censor!=null)stateUI.editorCaptionCensor=data.caption_censor;}
 stateUI.editorCaptions=[...existing,...cues].sort((a,b)=>a.start-b.start);
 stateUI.editorCensorRanges=normalizeEditorCensorRanges([...(stateUI.editorCensorRanges||[]),...(data.censor_ranges||[]).filter(c=>c.start<span&&c.end>c.start).map(c=>({start:at+c.start,end:at+Math.min(span,c.end)}))]);
 renderEditorCaptions();renderEditorCensorRanges();
}
function wbImportProgress(message){$('#wbMediaImportStatus').textContent=message;}
function wbUploadMedia(file,voice=false){
 return new Promise((resolve,reject)=>{
  const req=new XMLHttpRequest();req.open('POST','/api/editor/upload');
  req.setRequestHeader('X-Filename',encodeURIComponent(file.name||'Медиа.webm'));
  req.setRequestHeader('Content-Type','application/octet-stream');if(voice)req.setRequestHeader('X-Voiceover','1');
  req.upload.onprogress=e=>{if(e.lengthComputable)wbImportProgress(file.name+' · '+Math.round(e.loaded/e.total*100)+'%');};
  req.upload.onload=()=>wbImportProgress('Подготовка '+file.name+'…');
  req.onload=()=>{try{const result=JSON.parse(req.responseText);if(req.status>=400||!result.ok)throw Error(result.error||'Ошибка импорта.');resolve(result.source);}catch(err){reject(err);}};
  req.onerror=()=>reject(Error('Не удалось загрузить файл.'));req.ontimeout=()=>reject(Error('Истёк срок импорта.'));req.timeout=960000;
  req.send(file);
 });
}
function wbRegisterMedia(source){
 appState.sources=[source,...appState.sources.filter(s=>s.id!==source.id)];renderReviewSources();wbRenderMedia(true);renderSources();
}
function wbImportTrack(source,targetId){
 const desired=source.kind==='editor_audio'?'audio':'video';
 let target=targetId&&timelineTracks.find(t=>t.id===targetId);
 if(target&&!target.locked&&target.type===desired)return target;
 if(target&&!target.locked&&target.type==='audio'&&source.audio&&source.kind!=='editor_audio')return target;
 target=timelineTracks.find(t=>t.type===desired&&!t.locked);
 if(!target){
  if(timelineTracks.filter(t=>t.type===desired).length>=(desired==='audio'?8:16))throw Error('Нет свободной дорожки.');
  addTimelineTrack(desired);target=activeTimelineTrack();
 }
 return target;
}
function wbVoiceTarget(source,targetId,position){
 const suitable=t=>t?.type==='audio'&&!t.locked&&!(t.clips||[]).some(c=>timelineClipStart(c)<position+source.duration&&timelineClipStart(c)+timelineClipDuration(c)>position);
 let target=timelineTracks.find(t=>t.id===targetId&&suitable(t))||timelineTracks.find(suitable);
 if(!target){
  if(timelineTracks.filter(t=>t.type==='audio').length>=8)throw Error('Запись сохранена в медиатеке; нет свободной аудиодорожки.');
  addTimelineTrack('audio');target=activeTimelineTrack();
 }
 return target.id;
}
async function wbInsertImported(source,targetId,position){
 const target=wbImportTrack(source,targetId),clip=await wbAddMedia('s:'+source.id,target.id,position);
 return clip;
}
async function wbImportFiles(files,options={}){
 if(wbImportBusy||wbVoice){toast('Дождись окончания текущего импорта или записи.',true);return;}
 const items=Array.from(files).slice(0,50);if(!items.length)return;
 wbImportBusy=true;let at=options.position??(Number(stateUI.timelineOutputTime)||0),success=0,errors=[];
 try{
  for(let i=0;i<items.length;i++){
   try{
    wbImportProgress('Импорт '+(i+1)+'/'+items.length+'…');
    const source=typeof items[i]==='string'?(await api('/api/editor/import-local',{path:items[i]})).source:await wbUploadMedia(items[i],options.voice);
    // Refresh polling could replace appState using an older source snapshot.
    if(refreshRequest)await refreshRequest.catch(()=>{});
    wbRegisterMedia(source);success++;
    if(options.insert&&stateUI.page==='review'){
     const trackId=options.voice?wbVoiceTarget(source,options.trackId,at):options.trackId;
     const c=await wbInsertImported(source,trackId,at);
     if(c)at=timelineClipStart(c)+timelineClipDuration(c);
    }
   }catch(e){errors.push(e.message);}
  }
  wbImportProgress('Добавлено '+success+'/'+items.length+(errors.length?' · '+errors.join('; '):''));
  toast('Импортировано: '+success+(errors.length?' · '+errors.length+' ошибок':''),!!errors.length);await refresh();
 }finally{wbImportBusy=false;}
}
$('#wbImportMedia').addEventListener('click',()=>$('#wbMediaFileInput').click());
$('#wbMediaFileInput').addEventListener('change',e=>{const files=Array.from(e.target.files||[]);e.target.value='';wbImportFiles(files);});
function wbFileDrag(e){return Array.from(e.dataTransfer?.types||[]).includes('Files');}
document.addEventListener('dragover',e=>{if(!wbFileDrag(e))return;e.preventDefault();e.dataTransfer.dropEffect=stateUI.page==='review'?'copy':'none';});
document.addEventListener('drop',e=>{
 if(!wbFileDrag(e))return;e.preventDefault();if(stateUI.page!=='review')return;
 const row=e.target.closest('[data-track-row]');const onTimeline=!!e.target.closest('#timelineScroll');
 const files=Array.from(e.dataTransfer.files||[]);
 wbImportFiles(files,{insert:onTimeline,trackId:row?.dataset.trackRow,position:onTimeline?timelinePointerTime(e.clientX):null});
});
function wbEditingText(element){return element instanceof Element&&!!element.closest('input,textarea,select,[contenteditable=true]');}
let wbPasteKeyTimer=0,wbPasteResetTimer=0;
function wbNativePaste(){if(wbNativePastePending)return;wbNativePastePending=true;clearTimeout(wbPasteResetTimer);wbPasteResetTimer=setTimeout(()=>wbNativePastePending=false,3000);window.clipperNative.pasteFiles().catch(err=>{wbNativePastePending=false;toast(err.message||'Не удалось прочитать файлы.',true);});}
document.addEventListener('keydown',e=>{
 if(stateUI.page==='review'&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='v'&&!wbEditingText(e.target)&&!document.querySelector('dialog[open]')&&window.clipperNative?.pasteFiles){
  clearTimeout(wbPasteKeyTimer);wbPasteKeyTimer=setTimeout(wbNativePaste,120);
 }
});
document.addEventListener('paste',e=>{
 clearTimeout(wbPasteKeyTimer);
 if(stateUI.page!=='review'||document.querySelector('dialog[open]')||wbEditingText(e.target))return;
 const files=Array.from(e.clipboardData?.files||[]);
 if(files.length){e.preventDefault();wbNativePastePending=false;wbImportFiles(files,{insert:true});return;}
 // Explorer CF_HDROP isn't always represented as JS File objects in WebView2.
 if(window.clipperNative?.pasteFiles){e.preventDefault();wbNativePaste();}
});
window.clipperPasteMediaPaths=paths=>{clearTimeout(wbPasteResetTimer);wbNativePastePending=false;if(stateUI.page==='review'&&Array.isArray(paths)&&paths.length)wbImportFiles(paths,{insert:true});};
document.addEventListener('click',async e=>{
 const btn=e.target.closest('[data-library-unpin]');if(!btn||!confirm('Снять закрепление Shorts? Файл и дорожки сохранятся; в новой версии он больше не будет подгружаться автоматически.'))return;
 try{await api('/api/library/unpin',{source_id:btn.dataset.libraryUnpin,confirmed:true});await refresh();toast('Закрепление снято. Файлы сохранены.');}catch(err){toast(err.message,true);}
});
// Voice recording starts only after a direct click and permission. No auto-start.
let wbVoice=null,wbVoicePending=false;
function wbVoiceStatus(text){$('#wbRecordStatus').textContent=text;}
function wbStopVoice(discard=false){
 const v=wbVoice;if(!v)return;v.discard=discard;
 if(v.recorder.state!=='inactive')v.recorder.stop();else v.stream.getTracks().forEach(t=>t.stop());
}
$('#wbRecordVoice').addEventListener('click',async()=>{
 if(wbVoice){wbStopVoice();return;}if(wbVoicePending||wbImportBusy)return;
 if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){wbVoiceStatus('Этот WebView2 не поддерживает запись микрофона.');return;}
 wbVoicePending=true;$('#wbRecordVoice').disabled=true;wbVoiceStatus('Ожидаю разрешение на микрофон…');
 let stream;
 try{
  const at=Number(stateUI.timelineOutputTime)||0,track=activeTimelineTrack();
  stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:false,autoGainControl:false},video:false});
  if(stateUI.page!=='review'){stream.getTracks().forEach(t=>t.stop());return;}
  const mime=['audio/webm;codecs=opus','audio/mp4','audio/webm'].find(m=>MediaRecorder.isTypeSupported(m));
  const recorder=new MediaRecorder(stream,mime?{mimeType:mime,audioBitsPerSecond:128000}:{});
  const v={recorder,stream,at,trackId:track?.type==='audio'&&!track.locked?track.id:null,chunks:[],started:performance.now(),discard:false,timer:null};
  wbVoice=v;recorder.ondataavailable=e=>{if(e.data.size)v.chunks.push(e.data);};
  recorder.onerror=()=>{v.discard=true;wbVoiceStatus('Ошибка записи микрофона.');wbStopVoice(true);};
  recorder.onstop=async()=>{
   clearInterval(v.timer);stream.getTracks().forEach(t=>t.stop());if(wbVoice===v)wbVoice=null;
   $('#wbRecordVoice').textContent='Записать микрофон';$('#wbRecordVoice').disabled=false;$('#wbRecordDiscard').hidden=true;
   if(v.discard||!v.chunks.length){wbVoiceStatus('Запись отменена.');return;}
   const ext=recorder.mimeType.includes('mp4')?'m4a':'webm',file=new File(v.chunks,'Голос_'+new Date().toISOString().replace(/[:.]/g,'-')+'.'+ext,{type:recorder.mimeType});
   wbVoiceStatus('Сохраняю запись…');await wbImportFiles([file],{insert:true,voice:true,position:v.at,trackId:v.trackId});wbVoiceStatus('Запись завершена. Проверь медиатеку.');
  };
  recorder.start(1000);$('#wbRecordVoice').textContent='Остановить и добавить';$('#wbRecordDiscard').hidden=false;wbVoiceStatus('Запись · 00:00');
  v.timer=setInterval(()=>{const sec=Math.floor((performance.now()-v.started)/1000);wbVoiceStatus('Запись · '+dur(sec));if(sec>=1800)wbStopVoice();},500);
 }catch(e){stream?.getTracks().forEach(t=>t.stop());wbVoiceStatus('Микрофон недоступен: '+e.message);}
 finally{wbVoicePending=false;$('#wbRecordVoice').disabled=false;}
});
$('#wbRecordDiscard').addEventListener('click',()=>wbStopVoice(true));
window.addEventListener('beforeunload',()=>{wbVoice?.stream.getTracks().forEach(t=>t.stop());wbReleaseAudioPreview();});
wbSyncAudioFX();
