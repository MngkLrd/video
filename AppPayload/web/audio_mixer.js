/* Reversible audio automation and preview meters; no dependency on the render thread. */
const wbEnvelopeCache=new WeakMap(),wbEmptyEnvelope=Object.freeze({fade_in:0,fade_out:0,keyframes:[]});
const wbClamp=(n,a,b)=>Math.max(a,Math.min(b,Number.isFinite(Number(n))?Number(n):0));
function wbNormalizedEnvelope(clip){
 const span=timelineClipDuration(clip),raw=clip.audio_envelope;if(!raw)return {fade_in:0,fade_out:0,keyframes:[]};
 const prior=wbEnvelopeCache.get(clip);if(prior?.raw===raw&&prior.span===span)return {fade_in:prior.value.fade_in,fade_out:prior.value.fade_out,keyframes:prior.value.keyframes.map(p=>({...p}))};
 let fade_in=wbClamp(raw.fade_in,0,Math.min(30,span)),fade_out=wbClamp(raw.fade_out,0,Math.min(30,span));
 if(fade_in+fade_out>span){const factor=span/(fade_in+fade_out);fade_in*=factor;fade_out*=factor;}
 const map=new Map();
 for(const p of Array.isArray(raw.keyframes)?raw.keyframes.slice(0,32):[]){
  if(Number.isFinite(Number(p.source_time))&&Number(p.source_time)>=0)map.set(Number(p.source_time),{source_time:Number(p.source_time),db:wbClamp(p.db,-60,12)});
 }
 const value={fade_in,fade_out,keyframes:[...map.values()].sort((a,b)=>a.source_time-b.source_time)};wbEnvelopeCache.set(clip,{raw,span,value});return {fade_in,fade_out,keyframes:value.keyframes.map(p=>({...p}))};
}
function wbDbAt(points,t){
 if(!points.length)return 0;
 if(t<=points[0].source_time)return points[0].db;
 for(let i=1;i<points.length;i++){
  const a=points[i-1],b=points[i];
  if(t<=b.source_time)return a.db+(b.db-a.db)*(t-a.source_time)/(b.source_time-a.source_time);
 }
 return points[points.length-1].db;
}
function wbTimelineAudioGain(clip,track,local){
 const span=timelineClipDuration(clip),raw=clip.audio_envelope;let d=wbEmptyEnvelope;if(raw){const prior=wbEnvelopeCache.get(clip);d=prior?.raw===raw&&prior.span===span?prior.value:wbNormalizedEnvelope(clip);}
 const t=wbClamp(local,0,span),source=Number(clip.source_in??clip.start)||0;
 let fade=d.fade_in?Math.min(1,t/d.fade_in):1;
 if(d.fade_out)fade*=Math.min(1,Math.max(0,(span-t)/d.fade_out));
 const db=wbClamp(track.gain_db,-60,12)+wbClamp(clip.audio_fx?.gain_db,-60,12)+wbDbAt(d.keyframes,source+t);
 return Math.min(8,wbClamp(clip.volume??1,0,2)*Math.pow(10,db/20))*fade;
}
// A WebAudio bus per timeline track, then a shared post-mix peak analyser.
// Audio FX requiring lookahead are rendered in the existing exact clip audition.
function wbMakeMeterBus(ctx,destination){
 const node=ctx.createGain(),splitter=ctx.createChannelSplitter(2),meters=[ctx.createAnalyser(),ctx.createAnalyser()];
 node.connect(destination);node.connect(splitter);
 for(let i=0;i<2;i++){meters[i].fftSize=1024;meters[i].smoothingTimeConstant=0;splitter.connect(meters[i],i);}
 return {node,splitter,meters};
}
function wbAudioBus(ctx,trackId){
 let g=stateUI.timelineAudioGraph;
 if(!g||g.ctx!==ctx){
  g={ctx,master:wbMakeMeterBus(ctx,ctx.destination),tracks:new Map(),samples:new Float32Array(1024)};stateUI.timelineAudioGraph=g;
 }
 if(!trackId)return g.master.node;
 if(!g.tracks.has(trackId))g.tracks.set(trackId,wbMakeMeterBus(ctx,g.master.node));
 return g.tracks.get(trackId).node;
}
function wbPruneAudioGraph(){
 const g=stateUI.timelineAudioGraph;if(!g)return;
 const current=new Set(wbMixerVisibleTracks().map(t=>t.id));
 for(const [id,bus] of g.tracks)if(!current.has(id)){
  try{bus.node.disconnect();bus.splitter.disconnect();for(const a of bus.meters)a.disconnect();}catch(_){}
  g.tracks.delete(id);
 }
}
let wbEnvelopeSignature='',wbMixerSignature='',wbMixerRaf=0,wbMeterTime=0,wbMixerGesture=null;
function wbSetEnvelope(value,clip=wbSelectedAudio()){
 if(!clip)return;timelinePushHistory();clip.audio_envelope=value;renderTimeline();wbSyncAudioMixer();
}
function wbSyncEnvelope(){
 const clip=wbSelectedAudio(),d=clip?wbNormalizedEnvelope(clip):{fade_in:0,fade_out:0,keyframes:[]};
 for(const [id,k] of [['wbFadeIn','fade_in'],['wbFadeOut','fade_out']]){
  const el=$('#'+id);el.disabled=!clip;el.max=clip?Math.min(30,timelineClipDuration(clip)):30;
  if(document.activeElement!==el)el.value=Number(d[k].toFixed(2));
 }
 for(const id of ['wbEnvelopeDb','wbEnvelopeAdd','wbEnvelopeReset'])$('#'+id).disabled=!clip||(id==='wbEnvelopeReset'&&!d.keyframes.length);
 const sourceStart=Number(clip?.source_in??clip?.start)||0,sourceEnd=Number(clip?.source_out??clip?.end)||0;
 const sig=JSON.stringify([clip?.id,sourceStart,sourceEnd,d.keyframes]);if(sig===wbEnvelopeSignature)return;wbEnvelopeSignature=sig;
 const host=$('#wbEnvelopeRows');host.replaceChildren();
 for(let i=0;i<d.keyframes.length;i++){
  const point=d.keyframes[i],row=document.createElement('div');row.className='wb-envelope-row';
  const seek=document.createElement('button');seek.type='button';seek.className='text-button';seek.dataset.envelopeSeek=i;seek.textContent=(point.source_time-sourceStart).toFixed(2)+' c';
  seek.disabled=point.source_time<sourceStart||point.source_time>sourceEnd;seek.title=seek.disabled?'Точка вне текущей обрезки; сохранена в исходной позиции':'Перейти к точке на шкале';
  const input=document.createElement('input');input.type='number';input.min=-60;input.max=12;input.step=.5;input.value=point.db;input.dataset.envelopeDb=i;input.setAttribute('aria-label','Громкость точки '+(i+1)+' в дБ');
  const del=document.createElement('button');del.type='button';del.className='small-button';del.dataset.envelopeDelete=i;del.textContent='×';del.title='Удалить точку';
  row.append(seek,input,del);host.append(row);
 }
}
for(const [id,k] of [['wbFadeIn','fade_in'],['wbFadeOut','fade_out']])$('#'+id).addEventListener('change',e=>{
 const clip=wbSelectedAudio();if(!clip)return;const d=wbNormalizedEnvelope(clip),limit=Math.min(30,Math.max(0,timelineClipDuration(clip)-d[k==='fade_in'?'fade_out':'fade_in']));
 d[k]=wbClamp(e.target.value,0,limit);e.target.value=d[k];wbSetEnvelope(d,clip);
});
$('#wbEnvelopeAdd').addEventListener('click',()=>{
 const clip=wbSelectedAudio();if(!clip)return;const pos=Number(stateUI.timelineOutputTime)||0,start=timelineClipStart(clip),span=timelineClipDuration(clip);
 if(pos<start-.01||pos>start+span+.01){toast('Поставь курсор внутри выбранного клипа.',true);return;}
 const d=wbNormalizedEnvelope(clip),sourceStart=Number(clip.source_in??clip.start)||0;
 const source_time=Number((sourceStart+wbClamp(pos-start,0,span)).toFixed(6));
 const index=d.keyframes.findIndex(p=>Math.abs(p.source_time-source_time)<Math.max(.001,projectFrameSeconds()/2));
 const point={source_time,db:wbClamp($('#wbEnvelopeDb').value,-60,12)};
 if(index>=0)d.keyframes[index]=point;else if(d.keyframes.length<32)d.keyframes.push(point);else return toast('Максимум 32 ключевых кадра на клип.',true);
 d.keyframes.sort((a,b)=>a.source_time-b.source_time);wbSetEnvelope(d,clip);
});
$('#wbEnvelopeRows').addEventListener('change',e=>{
 const el=e.target.closest('[data-envelope-db]'),clip=wbSelectedAudio();if(!el||!clip)return;
 const d=wbNormalizedEnvelope(clip),point=d.keyframes[Number(el.dataset.envelopeDb)];if(!point)return;
 point.db=wbClamp(el.value,-60,12);wbSetEnvelope(d,clip);
});
$('#wbEnvelopeRows').addEventListener('click',e=>{
 const clip=wbSelectedAudio();if(!clip)return;const d=wbNormalizedEnvelope(clip),del=e.target.closest('[data-envelope-delete]'),seek=e.target.closest('[data-envelope-seek]');
 if(del){d.keyframes.splice(Number(del.dataset.envelopeDelete),1);wbSetEnvelope(d,clip);}
 if(seek){const p=d.keyframes[Number(seek.dataset.envelopeSeek)];if(p)timelineSeekOutput(timelineClipStart(clip)+p.source_time-Number(clip.source_in??clip.start));}
});
$('#wbEnvelopeReset').addEventListener('click',()=>{const clip=wbSelectedAudio();if(!clip)return;const d=wbNormalizedEnvelope(clip);d.keyframes=[];wbSetEnvelope(d,clip);});
function wbAudioMarkers(clip){
 if(clip.audio_enabled===false||!sourceMap(clip.source_id)?.audio||!clip.audio_envelope?.keyframes?.length)return '';
 const start=Number(clip.source_in??clip.start)||0,span=timelineClipDuration(clip);
 return wbNormalizedEnvelope(clip).keyframes.filter(p=>p.source_time>=start&&p.source_time<=start+span).map(p=>'<i class="wb-audio-marker" style="left:'+wbClamp((p.source_time-start)/span*100,0,100).toFixed(2)+'%" title="Ключевой кадр громкости"></i>').join('');
}
function wbMixerVisibleTracks(){return timelineTracks.filter(t=>t.type==='video'||t.type==='audio');}
function wbRenderMixer(){
 if(!$('#wbMixerDialog').open)return;
 const tracks=wbMixerVisibleTracks(),sig=JSON.stringify(tracks.map(t=>[t.id,t.name,t.gain_db||0,t.muted,t.solo,t.locked]));
 if(sig===wbMixerSignature)return;wbMixerSignature=sig;
 if(wbMixerGesture)return;
 const host=$('#wbMixerTracks');host.replaceChildren();
 for(const t of tracks){
  const row=document.createElement('div');row.className='wb-mixer-track';row.dataset.mixTrack=t.id;
  const header=document.createElement('div');header.className='wb-mixer-track-head';
  const name=document.createElement('b');name.textContent=t.name;name.title=t.name;
  const mute=document.createElement('button'),solo=document.createElement('button');
  for(const [el,type] of [[mute,'muted'],[solo,'solo']]){
   el.type='button';el.className='small-button';el.dataset.mixToggle=type;el.textContent=type==='muted'?'M':'S';el.disabled=!!t.locked;
   el.setAttribute('aria-pressed',String(!!t[type]));el.title=type==='muted'?'Приглушить дорожку (как M на шкале)':'Solo';if(t[type])el.classList.add('primary');
  }
  header.append(name,mute,solo);
  const level=document.createElement('div');level.className='wb-mixer-level';
  const slider=document.createElement('input');slider.type='range';slider.min=-60;slider.max=12;slider.step=.5;slider.value=wbClamp(t.gain_db,-60,12);slider.dataset.mixGain='1';slider.disabled=!!t.locked;slider.setAttribute('aria-label','Громкость '+t.name);
  const label=document.createElement('output');label.dataset.mixGainLabel='1';label.textContent=Number(slider.value).toFixed(1)+' дБ';
  level.append(slider,label);
  const peak=document.createElement('div');peak.className='wb-mixer-peak';
  const meter=document.createElement('meter');meter.min=-60;meter.max=0;meter.low=-18;meter.high=-3;meter.optimum=-12;meter.value=-60;meter.setAttribute('aria-label','Пиковый уровень '+t.name);
  const value=document.createElement('span');value.dataset.mixMeterValue='1';value.textContent='−∞ dBFS';peak.append(meter,value);
  row.append(header,level,peak);host.append(row);
 }
 // Remove analyser nodes for deleted tracks to bound memory across projects.
 wbPruneAudioGraph();
}
function wbSamplePeak(bus,buffer){
 if(!bus||!stateUI.timelinePlayback)return -Infinity;
 let peak=0;
 for(const analyser of bus.meters){analyser.getFloatTimeDomainData(buffer);for(let i=0;i<buffer.length;i++)peak=Math.max(peak,Math.abs(buffer[i]));}
 return peak>1e-5?20*Math.log10(peak):-Infinity;
}
function wbApplyMeter(meter,label,db){
 meter.value=Number.isFinite(db)?Math.max(-60,Math.min(0,db)):-60;label.textContent=Number.isFinite(db)?db.toFixed(1)+' dBFS':'−∞ dBFS';
 label.classList.toggle('wb-meter-over',db>=0);
}
function wbMeterTick(now){
 if(!$('#wbMixerDialog').open)return;
 if(now-wbMeterTime>=90){
  wbMeterTime=now;const g=stateUI.timelineAudioGraph;const buf=g?.samples;
  wbApplyMeter($('#wbMixerMasterMeter'),$('#wbMixerMasterValue'),g?wbSamplePeak(g.master,buf):-Infinity);
  for(const row of $('#wbMixerTracks').querySelectorAll('[data-mix-track]'))wbApplyMeter(row.querySelector('meter'),row.querySelector('[data-mix-meter-value]'),g?wbSamplePeak(g.tracks.get(row.dataset.mixTrack),buf):-Infinity);
  $('#wbMixerTime').textContent=formatTimelineRuler(stateUI.timelineOutputTime||0);$('#wbMixerPlay').textContent=stateUI.timelinePlayback?'Пауза':'Воспроизвести';
 }
 wbMixerRaf=requestAnimationFrame(wbMeterTick);
}
$('#wbMixerOpen').addEventListener('click',()=>{$('#wbMixerDialog').showModal();wbMixerSignature='';wbRenderMixer();cancelAnimationFrame(wbMixerRaf);wbMixerRaf=requestAnimationFrame(wbMeterTick);});
for(const id of ['wbMixerClose','wbMixerDone'])$('#'+id).addEventListener('click',()=>$('#wbMixerDialog').close());
$('#wbMixerDialog').addEventListener('close',()=>{cancelAnimationFrame(wbMixerRaf);wbMixerGesture=null;});
$('#wbMixerPlay').addEventListener('click',()=>{if(stateUI.timelinePlayback)stopTimelinePlayback();else if(timelineDurationSeconds()>0)startTimelinePlayback();});
$('#wbMixerTracks').addEventListener('input',e=>{
 const slider=e.target.closest('[data-mix-gain]'),row=slider?.closest('[data-mix-track]');if(!row)return;
 const t=timelineTracks.find(t=>t.id===row.dataset.mixTrack);if(!t||t.locked)return;
 if(wbMixerGesture!==t.id){timelinePushHistory();wbMixerGesture=t.id;}
 t.gain_db=wbClamp(slider.value,-60,12);row.querySelector('[data-mix-gain-label]').textContent=t.gain_db.toFixed(1)+' дБ';
});
$('#wbMixerTracks').addEventListener('change',e=>{if(!e.target.matches('[data-mix-gain]'))return;wbMixerGesture=null;wbMixerSignature='';renderTimeline();wbSyncAudioMixer();});
$('#wbMixerTracks').addEventListener('click',e=>{
 const b=e.target.closest('[data-mix-toggle]'),t=b&&timelineTracks.find(t=>t.id===b.closest('[data-mix-track]').dataset.mixTrack);if(!t||t.locked)return;
 timelinePushHistory();t[b.dataset.mixToggle]=!t[b.dataset.mixToggle];wbMixerSignature='';renderTimeline();wbSyncAudioMixer();
});
function wbSyncAudioMixer(){wbSyncEnvelope();wbPruneAudioGraph();wbRenderMixer();}
wbSyncAudioMixer();
