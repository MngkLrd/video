const EDITOR_PROFANITY_RU=new RegExp("^(?:бля(?:д[ьи]?[а-я]*|т[ьи]?[а-я]*|)|бляд[а-я]*|(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|недо|пиздо|оху)?еб(?:[ауюиео]|л|н|ш|т)[а-я]*|(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|недо)?пизд[а-я]*|(?:на|за|по|про|пере|вы|под|об|от|раз|до|при|с|у|в|о|ни|до)?ху(?:й|я|е|ю|и|евый|йн)[а-я]*|су(?:ка|ки|ку|кой|кою|чка|чки|чку)|муда(?:к|ки|ка|ком|чь[а-я]*|чок)|гандон[а-я]*|долбо[её]б[а-я]*)$",'i'),EDITOR_PROFANITY_EN=new RegExp("^(?:fuck(?:s|ed|ing|er|ers|in|off|up)?|motherfuck(?:er|ers|ing)?|shit(?:s|ty|ting|head|heads)?|bullshit(?:s|ting)?|bitch(?:es|y|ing)?|asshole(?:s)?|cunt(?:s)?|dick(?:s|head|heads)?|bastard(?:s)?)$",'i');
const EDITOR_PROFANITY_HOMO={"a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х", "y": "у", "k": "к", "b": "в", "m": "м", "t": "т", "h": "н"};

'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const stateUI = {page:'create', selected:'', highlightSource:'', highlightKey:'', highlightData:[], aspect:'16:9', lastSources:'', lastJobs:'', initializedSettings:false, quickSource:'', quickJobId:'', quickExportJobId:'', quickLoadedSource:'', quickLoadedJob:'', quickCandidates:[], quickSelected:new Set(), quickActionMap:null, quickActionMapProcessed:0, quickPresetOptions:null, quickExportPresets:[], batchExportPresets:[], quickPresetSource:'', batchPresetSource:'', quickMode:'radar', quickRange:'all', quickPollAt:0, quickPollBusy:false, quickExportCompletedId:'', quickRefineJobId:'', quickRefineCompletedId:'', quickRefineBusy:false, batchSmartJobId:'', batchSmartResult:null, batchSmartTimer:null, subtitleExportId:'', subtitleCues:[], subtitleDuration:0, subtitleDirty:false};
let appState = {sources:[], jobs:[], exports:[], settings:{}, dependencies:{}};
const liveScout = {sessionId:null,stream:null,video:null,ctx:null,source:null,meter:null,analyser:null,gain:null,managedBrowser:false,
  timer:null,uiPollTimer:null,fingerprintPollTimer:null,fingerprintPollBusy:false,fingerprintJobId:null,startedAt:0,audioSamples:[],audioHistory:[],prevPixels:null,chatRect:null,selecting:false,dragStart:null,dragCurrent:null,
  frameCanvas:null,lastChatFrame:0,metricsBusy:false,stopping:false,lastElapsed:0,alignmentPreview:null,sessionActive:false,telemetryHealth:"inactive"};
let toastTimeout;
function toast(message, error=false) { const el=$('#toast'); el.textContent=message; el.className=`show ${error?'error':''}`; clearTimeout(toastTimeout); toastTimeout=setTimeout(()=>el.className='',4800); }
async function api(path, data=null, method='POST', signal=undefined) {
  const own=method==='GET'&&!signal?new AbortController():null;
  const timer=own?setTimeout(()=>own.abort(),15000):null;
  const activity=typeof activityTrackRequest==='function'?activityTrackRequest(path,data,method):null;
  try{
    const req={method, signal:signal||own?.signal, headers:{'Content-Type':'application/json'}};
    if(data!==null)req.body=JSON.stringify(data);
    const response=await fetch(path,req);
    let result;try{result=await response.json();}catch{throw Error('Некорректный ответ локального сервера.');}
    if(!response.ok||!result.ok)throw Error(result.error||`Ошибка HTTP ${response.status}`);
    return result;
  }finally{if(timer)clearTimeout(timer);if(activity)activityEnd(activity);}
}
function liveSetStatus(id, text, good=false, warn=false){
 const dot=$('#'+id+'Dot'), label=$('#'+id+'Status');
 if(dot){dot.classList.toggle('ok',!!good);dot.classList.toggle('warn',!!warn);}
 if(label)label.textContent=text;
}
function liveTime(seconds){seconds=Math.max(0,Math.floor(Number(seconds)||0));const h=Math.floor(seconds/3600),m=Math.floor(seconds%3600/60),s=seconds%60;return h?`${h}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`:`${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;}
function liveScoutPollStart(){
 if(liveScout.uiPollTimer)return;
 liveScout.uiPollTimer=setInterval(()=>{
  if(stateUI.page==='live-scout')loadLiveScout(true);
 },4000);
}
function liveScoutPollStop(){
 if(liveScout.uiPollTimer){clearInterval(liveScout.uiPollTimer);liveScout.uiPollTimer=null;}
}
function liveFingerprintPollStop(){
 if(liveScout.fingerprintPollTimer){clearInterval(liveScout.fingerprintPollTimer);liveScout.fingerprintPollTimer=null;}
}
async function liveFingerprintPoll(){
 const id=liveScout.fingerprintJobId;if(!id||liveScout.fingerprintPollBusy)return;
 liveScout.fingerprintPollBusy=true;
 try{
  const state=await api('/api/state',null,'GET');
  const job=(state.jobs||[]).find(x=>x.id===id);
  if(!job){$('#liveFingerprintStatus').textContent='Задача синхронизации не найдена в списке.';liveScout.fingerprintJobId=null;liveFingerprintPollStop();$('#liveFingerprintCancel').disabled=true;await loadLiveScout(true);return;}
  const progress=Math.max(0,Math.min(100,Number(job.progress||0)));
  $('#liveFingerprintStatus').textContent=`${job.message||'Аудиосинхронизация'} · ${progress}%`;
  const active=['queued','running'].includes(job.status);
  $('#liveFingerprintCancel').disabled=!active;
  $('#liveFingerprintAlign').disabled=active;
  if(!active){
   liveFingerprintPollStop();liveScout.fingerprintJobId=null;
   if(job.status==='completed'){
    $('#liveFingerprintStatus').textContent=`Готово: ${job.message||'синхронизация уточнена'}.`;
    await loadLiveScout(true);
   }else if(job.status==='cancelled'){
    $('#liveFingerprintStatus').textContent='Поиск аудиосовпадений отменён. Исходная привязка сохранена.';
   }else{
    $('#liveFingerprintStatus').textContent=`Не удалось уточнить синхронизацию: ${job.error||job.message||'ошибка задачи'}. Исходная привязка сохранена.`;
   }
  }
 }catch(e){$('#liveFingerprintStatus').textContent='Не удалось обновить состояние синхронизации: '+e.message;}
 finally{liveScout.fingerprintPollBusy=false;}
}
function liveFingerprintPollStart(){
 liveFingerprintPollStop();
 liveFingerprintPoll();
 liveScout.fingerprintPollTimer=setInterval(liveFingerprintPoll,1500);
}
let liveScoutLoading=false;
async function loadLiveScout(silent=false){
 if(liveScoutLoading)return;liveScoutLoading=true;
 try{
  const caps=await api('/api/live-scout/capabilities',null,'GET');
  const browserStatus=await api('/api/live-scout/browser/status',null,'GET');
  $('#liveOpenExtension').disabled=!browserStatus.running;
  $('#liveOpenExtension').title=browserStatus.running?'Откроет панель управления в управляемом Chromium.':'Сначала запусти управляемый Chromium.';
  liveSetStatus('liveChat',caps.chat_ocr?'OCR установлен':'OCR не установлен',!!caps.chat_ocr);
  if(!caps.chat_ocr)$('#liveChatStatus').title='Для подсчёта новых строк чата запусти install_live_windows.bat. Аудио и визуальные сигналы работают без OCR.';
  if(!caps.playwright_available||!caps.playwright_chromium_installed){
   $('#liveScoutNotice').textContent='Для захвата конкретной Twitch-вкладки сначала запусти install_browser_windows.bat. Старый системный способ остаётся доступен как резервный.';
  }
  if(liveScout.sessionId){
   const r=await api('/api/live-scout/'+liveScout.sessionId,null,'GET');
   renderLiveSession(r);
  }else{
   const r=await api('/api/live-scout/sessions',null,'GET');
   const last=(r.sessions||[])[0];
   if(last){
    liveScout.sessionId=last.id;
    const detail=await api('/api/live-scout/'+last.id,null,'GET');
    renderLiveSession(detail);
    $('#liveCaptureStatus').textContent=last.status==='capturing'?(last.capture_started_at?'Захват вкладки активен: '+(last.capture_tab_title||'Twitch'):'Ожидает подключения расширения'):last.status;
    $('#liveAttachVod').disabled=last.status==='capturing';
   }
  }
 }catch(e){if(!silent)toast('Live Scout: '+e.message,true);}finally{liveScoutLoading=false;}
}
function renderLiveSession(r){
 const session=r.session||{},events=r.events||[],summary=r.summary||{},fingerprints=r.fingerprints||{};
 liveScout.alignmentPreview=session.alignment?{ranges:r.ranges||[]}:null;
 $('#liveEventCount').textContent=events.length;
 $('#liveElapsed').textContent=liveTime(session.last_elapsed||0);
 $('#liveMetricTime').textContent=liveTime(session.last_elapsed||0);
 $('#liveMetricChat').textContent=Number(session.chat_messages||0).toLocaleString('ru-RU');
 $('#liveMetricEvents').textContent=events.length;
 $('#liveMetricAudio').textContent=events.filter(e=>['audio_visual','long_monologue','chat_audio'].includes(e.kind)).length;
 const liveSignals=summary.latest_signals||{};
 const health=summary.telemetry_health||'inactive';
 liveScout.telemetryHealth=health;
 const telemetryAge=summary.telemetry_age_seconds;
 const healthLabels={healthy:'Стабильно',delayed:'Задержка',lost:'Нет сигнала',waiting:'Ожидание',armed:'Не подключено',stopped:'Остановлено',interrupted:'Прервано'};
 $('#liveMetricHealth').textContent=healthLabels[health]||health;
 const speechPct=Math.round(Number(liveSignals.speech_density_30||0)*100);
 $('#liveMetricSpeech').textContent=Number.isFinite(speechPct)?speechPct+'%':'—';
 $('#liveMetricChatRate').textContent=Math.round(Number(liveSignals.chat_rate_per_min||0))+'/мин';
 $('#liveMetricLoudness').textContent='×'+Number(liveSignals.loudness_ratio||0).toFixed(1);
 $('#liveMetricFusion').textContent=Number(liveSignals.active_signals||0)+'/4';
 $('#liveEventList').innerHTML=events.length?events.slice().reverse().map(e=>{
  const ev=e.evidence||{}, labels={manual_marker:'Ручная отметка',chat_audio:'Чат + аудио',chat_burst:'Всплеск чата',long_monologue:'Продолжительная речь',audio_visual:'Аудио / визуальное событие'};
  const proof=[];
  if(ev.manual_note)proof.push('заметка: '+ev.manual_note);
  if(ev.manual)proof.push('отмечено вручную');
  if(ev.chat_messages_15s)proof.push('чат: '+ev.chat_messages_15s+'/15с');
  if(ev.chat_unique_users_15s)proof.push('участников: '+ev.chat_unique_users_15s);
  if(ev.speech_run_seconds)proof.push('речь: '+Math.round(ev.speech_run_seconds)+'с');
  if(ev.speech_density_30)proof.push('речь за 30с: '+Math.round(ev.speech_density_30*100)+'%');
  if(ev.loudness_spike)proof.push('громкость ×'+Number(ev.loudness_ratio||0).toFixed(1));
  if(ev.visual_event)proof.push('изменение кадра');
  const parts=ev.score_breakdown||{};
  const breakdown=['чат '+Math.round(parts.chat||0),'речь '+Math.round(parts.speech||0),'звук '+Math.round(parts.loudness||0),'визуал '+Math.round(parts.visual||0),'связь '+Math.round(parts.correlation||0)].join(' · ');
  return `<div class="live-event-card ${ev.manual?'manual-event':''}"><div class="live-event-time">${liveTime(e.start_sec)} – ${liveTime(e.end_sec)}</div><div class="live-event-main"><b>${escapeHtml(labels[e.kind]||e.kind)}</b><small>${escapeHtml(proof.join(' · ')||'Сигналы активности')} · ${escapeHtml(e.priority)}<br>${ev.manual?'Ручной выбор · включается в восстановление VOD':escapeHtml(breakdown)}</small></div><div class="live-event-score">${ev.manual?'MANUAL':Math.round(e.score)+' / 100'}<small>${ev.manual?'твой выбор':'предварительный балл'}</small></div></div>`;
 }).join(''):'<div class="empty-state"><div class="empty-icon">◉</div><h3>Пока нет событий</h3><p>Продолжай наблюдение. Кандидаты появятся при совпадении сигналов.</p></div>';
 if(session.vod_url)$('#liveVodUrl').value=session.vod_url;
 if(session.status==='capturing'){
  const active=session.capture_started_at;
  const managedCapture=!!(active && session.capture_surface==='browser' && !String(session.capture_tab_title||'').startsWith('Системный захват'));
  liveScout.managedBrowser=managedCapture;
  liveScout.sessionActive=!!active;
  const ageText=Number.isFinite(Number(telemetryAge))?`${Number(telemetryAge).toFixed(0)} сек назад`:'';
  const healthText=health==='healthy'?`Сигналы поступают · ${ageText}`:health==='delayed'?`Сигналы задерживаются · ${ageText}`:health==='lost'?`НЕТ СИГНАЛА · ${ageText}`:health==='waiting'?'Ожидаю первый пакет сигналов':'Ожидает подключения расширения';
  $('#liveCaptureStatus').textContent=active?`${session.capture_tab_title||'Twitch'} · ${healthText}`:'Ожидает подключения расширения в Chromium';
  $('#livePreviewPlaceholder').textContent=active?'Захват работает в фоне. Можно переключаться на другие вкладки и окна.':'Chromium запущен. Открой панель управления Live Scout и выбери Twitch-вкладку.';
  $('#liveStop').disabled=false;
  $('#liveStart').disabled=true;
  $('#liveSelectChat').disabled=!active||managedCapture;
  $('#liveClearChat').disabled=!active||managedCapture;
  $('#liveSelectChat').title=managedCapture?'Для управляемого Chromium выдели чат через отдельную панель управления Live Scout.':'';
  $('#liveChatRegionHint').textContent=managedCapture?'Для выделения/сброса области чата открой отдельную панель управления Live Scout и нажми «Выделить область чата». После выделения можно снова переключаться на другие вкладки.':'Область чата выделяется в окне предпросмотра системного захвата.';
  const healthy=health==='healthy';
  liveSetStatus('liveCapture',healthText,healthy,health==='delayed');
  liveSetStatus('liveAudio',health==='lost'?'Нет свежих аудиометрик':(Number(liveSignals.audio_rms||0)>0.0001?'Аудиометрики поступают':'Тишина или аудиодорожка недоступна'),healthy,health==='delayed');
  liveSetStatus('liveVisual',health==='lost'?'Нет свежих видеосигналов':'Кадры анализируются с низкой частотой',healthy,health==='delayed');
  if(active)liveSetStatus('liveChat',Number(session.chat_messages||0)>0?'OCR получает сообщения':'Выдели чат в расширении',Number(session.chat_messages||0)>0);
  $('#liveAddMarker').disabled=!active||health!=='healthy';
  $('#liveMarkerStatus').textContent=health==='lost'?'Нет свежих сигналов. Проверь расширение и Twitch-вкладку.':health==='waiting'?'Жду первый пакет, затем можно будет отмечать события.':health==='delayed'?'Сигналы задерживаются. Дождись стабильного соединения, чтобы отметка попала в точное время.':'Нажми кнопку или клавишу M, чтобы отметить момент. Контекст до/после будет добавлен автоматически.';
 }else{
  liveScout.sessionActive=false;
  $('#liveAddMarker').disabled=true;
  $('#liveCaptureStatus').textContent=session.status==='stopped'?'Наблюдение остановлено':(session.error||session.status||'Не активно');
  $('#liveStart').disabled=false;
  $('#liveStop').disabled=true;
  $('#liveSelectChat').disabled=true;
  $('#liveClearChat').disabled=true;
  liveSetStatus('liveAudio','Не активно',false);
  liveSetStatus('liveVisual','Не активно',false);
 }
 $('#liveAttachVod').disabled=!session.id||!session.status||session.status==='capturing';
 $('#liveAlignVod').disabled=!session.id||!session.vod_url||session.status==='capturing';
 $('#liveRecoverVod').disabled=!session.id||!session.alignment||session.status==='capturing'||!(r.ranges||[]).length;
 $('#liveFingerprintAlign').disabled=!session.id||!session.vod_url||!session.alignment||session.status==='capturing'||!fingerprints.available||!!liveScout.fingerprintJobId;
 if(session.status==='capturing'){
  $('#liveFingerprintSummary').textContent=`Собрано аудиоотпечатков: ${Number(fingerprints.usable_count||0).toLocaleString('ru-RU')} пригодных из ${Number(fingerprints.count||0).toLocaleString('ru-RU')}. Они сохраняются локально, исходный звук не записывается.`;
 }else if(fingerprints.available){
  $('#liveFingerprintSummary').textContent=`Доступно ${Number(fingerprints.usable_count||0).toLocaleString('ru-RU')} пригодных аудиоотпечатков · покрытие ${Math.round(Number(fingerprints.coverage||0)*100)}%.`;
 }else{
  $('#liveFingerprintSummary').textContent='В этой сессии нет достаточного количества аудиоотпечатков. Старые сессии v0.16.2 нельзя дополнить задним числом.';
 }
 if(session.alignment){
  const a=session.alignment;
  $('#liveVodStatus').textContent=a.mode==='audio_fingerprint'
   ?`Синхронизация уточнена по аудио: ${a.fingerprint_sync?.anchor_count||0} опорных точек, дрейф ${Number(a.fingerprint_sync?.drift_ppm||0).toFixed(0)} ppm. Это не гарантия покадровой точности.`
   :(a.mode==='manual'?'Смещение задано вручную. Перед загрузкой проверь выбранные диапазоны.':'Автоматическое смещение рассчитано по Twitch VOD timestamp. Это предварительная синхронизация, не покадровая гарантия.');
  const savedRanges=r.ranges||[],savedMinutes=savedRanges.reduce((sum,x)=>sum+Number(x.duration||0),0)/60;
  $('#liveRecoverySummary').textContent=`VOD: ${a.vod_title||a.vod_id||'запись'} · offset ${liveTime(a.offset_seconds)} · ${savedRanges.length} диапазонов · ${savedMinutes.toFixed(1)} мин материала при стандартных настройках. Погрешность оценки около ±${a.uncertainty_seconds||0} сек.`;
 }else{
  $('#liveVodStatus').textContent=session.vod_url?'Ссылка сохранена. Теперь сопоставь временную шкалу.':'После эфира добавь ссылку на архивный VOD.';
 }
}
function liveResizeOverlay(){
 const video=$('#livePreview'),canvas=$('#liveOverlay');
 if(!video||!canvas||!video.videoWidth)return;
 canvas.width=video.videoWidth;canvas.height=video.videoHeight;
 liveDrawOverlay();
}
function liveDrawOverlay(){
 const canvas=$('#liveOverlay');if(!canvas||!canvas.width)return;
 const c=canvas.getContext('2d');c.clearRect(0,0,canvas.width,canvas.height);
 const r=liveScout.dragCurrent||liveScout.chatRect;
 if(r){const x=r.x*canvas.width,y=r.y*canvas.height,w=r.w*canvas.width,h=r.h*canvas.height;
  c.fillStyle='rgba(139,92,246,.13)';c.fillRect(x,y,w,h);c.strokeStyle='#c4a7ff';c.lineWidth=Math.max(2,canvas.width/700);c.setLineDash(liveScout.selecting?[8,5]:[]);c.strokeRect(x,y,w,h);c.setLineDash([]);
 }
}
async function liveStart(){
 if(liveScout.sessionId){
  try{const current=await api('/api/live-scout/'+liveScout.sessionId,null,'GET');if(current.session?.status==='capturing')return toast('Сессия Live Scout уже активна. Сначала останови её.');}catch(_){}
 }
 let sessionId='';
 try{
  $('#liveStart').disabled=true;
  $('#liveScoutNotice').textContent='Создаю сессию и запускаю отдельный профиль Chromium…';
  const created=await api('/api/live-scout/start',{channel:$('#liveChannel').value.trim(),profile:$('#liveProfile').value,capture_surface:'browser'});
  sessionId=created.session.id;liveScout.sessionId=sessionId;liveScout.managedBrowser=true;liveScout.stream=null;
  const browser=await api('/api/live-scout/browser/launch',{channel:$('#liveChannel').value.trim()});
  let controlPanelOpened=false;
  try{await api('/api/live-scout/browser/control-panel',{});controlPanelOpened=true;}catch(panelError){console.warn('Live Scout control panel did not open:',panelError);}
  $('#liveStart').disabled=true;$('#liveStop').disabled=false;$('#liveOpenExtension').disabled=false;
  $('#liveSelectChat').disabled=true;$('#liveClearChat').disabled=true;$('#liveAttachVod').disabled=true;
  $('#livePreviewWrap').classList.remove('has-source');
  $('#livePreviewPlaceholder').textContent=controlPanelOpened?'Chromium запущен. Панель управления открыта отдельной вкладкой. Выбери в ней Twitch-источник.':'Chromium запущен. Нажми «Открыть панель управления Live Scout» или открой расширение через меню браузера.';
  liveSetStatus('liveCapture','Chromium запущен · ожидает расширение',true);
  liveSetStatus('liveAudio','Ожидает захват вкладки',false);
  liveSetStatus('liveVisual','Ожидает захват вкладки',false);
  $('#liveScoutNotice').textContent=controlPanelOpened?'Используется отдельный профиль Chromium. Авторизуйся в Twitch, открой эфир и выбери его в отдельной панели Live Scout. Клик по иконке расширения больше не обязателен.':'Используется отдельный профиль Chromium. Авторизуйся в Twitch, затем открой панель управления кнопкой ниже. Она позволяет выбрать Twitch-вкладку без меню расширений.';
  toast(browser.already_running?'Управляемый Chromium уже открыт.':'Открыт отдельный Chromium с расширением Live Scout.');
  await loadLiveScout(true);
 }catch(e){
  if(sessionId)await api('/api/live-scout/stop',{session_id:sessionId}).catch(()=>{});
  liveScout.sessionId=null;liveScout.managedBrowser=false;$('#liveStart').disabled=false;$('#liveStop').disabled=true;
  toast(e.message||'Не удалось запустить управляемый Chromium.',true);
  $('#liveScoutNotice').textContent=e.message||'Проверь установку Playwright и браузера.';
 }
}
async function liveStartLegacy(){
 if(liveScout.stream)return toast('Live Scout уже запущен.');
 if(!navigator.mediaDevices?.getDisplayMedia)return toast('Захват вкладки/окна не поддерживается этим браузером. Используй актуальный Chrome или Edge.',true);
 let stream=null;
 try{
  // Must be called directly from the user gesture; browser owns the source picker.
  stream=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{ideal:5,max:10}},audio:true,
   selfBrowserSurface:'exclude',systemAudio:'exclude',windowAudio:'window',surfaceSwitching:'exclude'});
  const videoTrack=stream.getVideoTracks()[0];
  if(!videoTrack)throw Error('Браузер не вернул видеопоток.');
  const settings=videoTrack.getSettings?videoTrack.getSettings():{};
  const surface=settings.displaySurface||'unknown';
  if(surface==='monitor')throw Error('Выбран весь монитор. Остановил захват: выбери конкретную вкладку или окно.');
  const surfaceKind=surface==='browser'?'browser':surface==='window'?'window':'unknown';
  const created=await api('/api/live-scout/start',{channel:$('#liveChannel').value.trim(),profile:$('#liveProfile').value,capture_surface:surfaceKind});
  liveScout.sessionId=created.session.id;
  await api('/api/live-scout/capture-start',{session_id:liveScout.sessionId,tab_title:'Системный захват'});
  liveScout.stream=stream;liveScout.startedAt=performance.now();liveScout.lastElapsed=0;liveScout.managedBrowser=false;
  liveScout.audioSamples=[];liveScout.audioHistory=[];liveScout.prevPixels=null;liveScout.lastChatFrame=0;liveScout.chatRect=null;liveScout.stopping=false;liveScout.alignmentPreview=null;
  const video=$('#livePreview');liveScout.video=video;video.addEventListener('loadedmetadata',liveResizeOverlay,{once:true});video.srcObject=stream;await video.play().catch(()=>{});if(video.videoWidth)liveResizeOverlay();
  $('#livePreviewWrap').classList.add('has-source');$('#liveStart').disabled=true;$('#liveStop').disabled=false;$('#liveSelectChat').disabled=false;$('#liveClearChat').disabled=false;$('#liveAttachVod').disabled=true;
  videoTrack.addEventListener('ended',()=>{if(liveScout.stream&&!liveScout.stopping)liveStop(true);},{once:true});
  let audioOk=false;
  try{audioOk=await liveStartAudio(stream);}catch(err){$('#liveScoutNotice').textContent='Аудио не удалось подключить: '+err.message+' . Продолжаю визуальное наблюдение и OCR.';}
  liveSetStatus('liveCapture','Захватывается: '+(surface==='browser'?'вкладка':surface==='window'?'окно':'источник'),true);
  liveSetStatus('liveVisual','Сэмплирование 1 кадр/сек',true);
  liveSetStatus('liveAudio',audioOk?'Аудио анализируется':(stream.getAudioTracks().length?'Аудио недоступно в браузере':'Источник не отдаёт звук'),audioOk);
  $('#liveScoutNotice').textContent=audioOk?'Идёт локальный анализ аудио и изображения. Полный видеопоток на сервер не передаётся.':(stream.getAudioTracks().length?'Браузер отдал аудиодорожку, но AudioContext не запустился. Визуальный анализ и OCR продолжаются.':'Захват запущен без аудио. Чат OCR и визуальные сигналы доступны, но аудиособытия обнаруживаться не будут.');
  liveScout.timer=setInterval(liveSendMetrics,1000);
  toast('Live Scout запущен. Выдели область чата на предпросмотре.');
  await loadLiveScout(true);
 }catch(e){if(liveScout.sessionId){api('/api/live-scout/stop',{session_id:liveScout.sessionId}).catch(()=>{});}if(stream)stream.getTracks().forEach(t=>t.stop());liveScout.stream=null;liveScout.sessionId=null;toast(e.message||'Не удалось начать захват.',true);}
}
async function liveStartAudio(stream){
 const tracks=stream.getAudioTracks();if(!tracks.length)return false;
 const audioStream=new MediaStream(tracks);
 const Ctx=window.AudioContext||window.webkitAudioContext;if(!Ctx)return false;
 const ctx=new Ctx({latencyHint:'interactive'});liveScout.ctx=ctx;
 const source=ctx.createMediaStreamSource(audioStream);liveScout.source=source;
 const analyser=ctx.createAnalyser();analyser.fftSize=2048;liveScout.analyser=analyser;source.connect(analyser);
 const gain=ctx.createGain();gain.gain.value=0;liveScout.gain=gain;analyser.connect(gain);gain.connect(ctx.destination);
 try{
  await ctx.audioWorklet.addModule('/live-audio-worklet.js');
  const meter=new AudioWorkletNode(ctx,'live-audio-meter');liveScout.meter=meter;
  meter.port.onmessage=e=>{liveScout.audioSamples.push(e.data);if(liveScout.audioSamples.length>30)liveScout.audioSamples.shift();};
  source.connect(meter);meter.connect(gain);gain.connect(ctx.destination);
 }catch(_){
 }
 await ctx.resume().catch(()=>{});
 return ctx.state==='running';
}
function liveAudioAggregate(){
 const samples=liveScout.audioSamples.splice(0,liveScout.audioSamples.length);
 if(!samples.length&&liveScout.analyser){
  const data=new Float32Array(liveScout.analyser.fftSize);liveScout.analyser.getFloatTimeDomainData(data);
  let sum=0,peak=0,cross=0;for(let i=0;i<data.length;i++){sum+=data[i]*data[i];peak=Math.max(peak,Math.abs(data[i]));if(i&&((data[i]>=0)!==(data[i-1]>=0)))cross++;}
  return {rms:Math.sqrt(sum/data.length),peak,zcr:cross/Math.max(1,data.length-1)};
 }
 if(!samples.length)return {rms:0,peak:0,zcr:0};
 const rms=Math.sqrt(samples.reduce((s,x)=>s+Number(x.rms||0)**2,0)/samples.length);
 return {rms,peak:Math.max(...samples.map(x=>Number(x.peak||0))),zcr:samples.reduce((s,x)=>s+Number(x.zcr||0),0)/samples.length};
}
function liveVoiceBandRatio(){
 const a=liveScout.analyser;if(!a||!liveScout.ctx)return 0;
 const data=new Float32Array(a.frequencyBinCount);a.getFloatFrequencyData(data);
 let voice=0,total=0;const rate=liveScout.ctx.sampleRate/a.fftSize;
 for(let i=1;i<data.length;i++){const hz=i*rate,db=data[i];if(!Number.isFinite(db)||db<=-120)continue;const power=Math.pow(10,db/10);if(hz>=80&&hz<=8000)total+=power;if(hz>=120&&hz<=4000)voice+=power;}
 return total>0?Math.max(0,Math.min(1,voice/total)):0;
}
function liveVisualSample(){
 const video=liveScout.video;if(!video||video.readyState<2||!video.videoWidth)return 0;
 const canvas=liveScout.frameCanvas||(liveScout.frameCanvas=document.createElement('canvas'));canvas.width=320;canvas.height=180;
 const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(video,0,0,320,180);
 const data=ctx.getImageData(0,0,320,180).data;let change=0,count=0;
 if(liveScout.prevPixels){for(let i=0;i<data.length;i+=16){change+=Math.abs(data[i]-liveScout.prevPixels[i])+Math.abs(data[i+1]-liveScout.prevPixels[i+1])+Math.abs(data[i+2]-liveScout.prevPixels[i+2]);count+=3;}}
 liveScout.prevPixels=new Uint8ClampedArray(data);
 return count?Math.min(1,change/(count*255)):0;
}
function liveChatFrame(){
 if(!liveScout.chatRect||!liveScout.video||liveScout.video.readyState<2)return '';
 const v=liveScout.video,r=liveScout.chatRect;
 const sx=Math.max(0,Math.floor(r.x*v.videoWidth)),sy=Math.max(0,Math.floor(r.y*v.videoHeight));
 const sw=Math.min(v.videoWidth-sx,Math.max(1,Math.floor(r.w*v.videoWidth))),sh=Math.min(v.videoHeight-sy,Math.max(1,Math.floor(r.h*v.videoHeight)));
 if(sw<20||sh<20)return '';
 const c=document.createElement('canvas');c.width=Math.min(720,sw);c.height=Math.min(900,sh);
 const x=c.getContext('2d');x.drawImage(v,sx,sy,sw,sh,0,0,c.width,c.height);
 return c.toDataURL('image/jpeg',0.58);
}
async function liveSendMetrics(){
 if(!liveScout.sessionId||!liveScout.stream||liveScout.metricsBusy)return;
 liveScout.metricsBusy=true;
 try{
  const elapsed=Math.max(liveScout.lastElapsed+0.01,(performance.now()-liveScout.startedAt)/1000);liveScout.lastElapsed=elapsed;
  const a=liveAudioAggregate(),voiceRatio=liveVoiceBandRatio();
  const noise=liveScout.audioHistory.slice(-60).map(x=>x.rms).filter(x=>x>0.001).sort((x,y)=>x-y);
  const floor=noise.length?noise[Math.floor(noise.length/2)]:0.004;
  const voiceFactor=Math.max(0,Math.min(1,(voiceRatio-0.20)/0.48));
  const zcrFactor=a.zcr<0.015?Math.max(0,Math.min(1,a.zcr/0.015)):a.zcr>0.24?Math.max(0,Math.min(1,1-(a.zcr-0.24)/0.16)):1;
  const levelRatio=a.rms/Math.max(0.0025,floor*0.85);
  const levelFactor=Math.max(0,Math.min(1,(levelRatio-0.75)/1.8));
  const speechConfidence=Math.max(0,Math.min(1,voiceFactor*0.48+zcrFactor*0.27+levelFactor*0.25));
  const speechLike=speechConfidence>=0.58;
  liveScout.audioHistory.push({rms:a.rms});if(liveScout.audioHistory.length>90)liveScout.audioHistory.shift();
  const visual=liveVisualSample();
  const payload={session_id:liveScout.sessionId,elapsed_seconds:elapsed,audio_rms:a.rms,audio_peak:a.peak,
   voice_band_ratio:voiceRatio,speech_like:speechLike,speech_confidence:speechConfidence,visual_change:visual};
  if(liveScout.chatRect&&elapsed-liveScout.lastChatFrame>=2){payload.chat_frame=liveChatFrame();liveScout.lastChatFrame=elapsed;}
  const r=await api('/api/live-scout/metrics',payload);
  $('#liveMetricTime').textContent=liveTime(elapsed);$('#liveElapsed').textContent=liveTime(elapsed);
  if(r.ocr_available)liveSetStatus('liveChat','OCR установлен · область чата',true);
  else if(liveScout.chatRect)liveSetStatus('liveChat','Установи OCR-компонент',false);
  if(r.signals?.chat_new_messages)$('#liveMetricChat').textContent=(Number($('#liveMetricChat').textContent.replace(/\D/g,''))||0)+r.signals.chat_new_messages;
 }catch(e){$('#liveScoutNotice').textContent='Ошибка передачи сигналов: '+e.message;liveSetStatus('liveCapture','Ошибка передачи',false);}
 finally{liveScout.metricsBusy=false;}
}
async function liveStop(fromSource=false){
 if(liveScout.stopping)return;liveScout.stopping=true;
 if(liveScout.timer){clearInterval(liveScout.timer);liveScout.timer=null;}
 const id=liveScout.sessionId;
 if(liveScout.stream)liveScout.stream.getTracks().forEach(t=>t.stop());
 liveScout.stream=null;liveScout.video?.pause();if(liveScout.video){liveScout.video.srcObject=null;}
 if(liveScout.ctx){await liveScout.ctx.close().catch(()=>{});}
 liveScout.ctx=null;liveScout.source=null;liveScout.meter=null;liveScout.analyser=null;liveScout.gain=null;
 $('#livePreviewWrap').classList.remove('has-source');$('#livePreviewPlaceholder').textContent='Захват остановлен';$('#liveStart').disabled=false;$('#liveStop').disabled=true;
 $('#liveSelectChat').disabled=true;$('#liveClearChat').disabled=true;$('#liveOverlay').classList.remove('selecting');liveScout.selecting=false;
 liveSetStatus('liveCapture',fromSource?'Источник захвата завершён':'Остановлено',false);liveSetStatus('liveAudio','Не активно',false);liveSetStatus('liveVisual','Не активно',false);
 $('#liveStart').disabled=false;$('#liveStop').disabled=true;$('#livePreviewPlaceholder').textContent='Наблюдение остановлено. События сохранены.';
 try{if(id)await api('/api/live-scout/stop',{session_id:id});}catch(e){toast(e.message,true);}
 liveScout.stopping=false;liveScout.managedBrowser=false;$('#liveAttachVod').disabled=!id;toast('Наблюдение остановлено. События сохранены.');await loadLiveScout(true);
}
function liveSelectChat(){
 if(liveScout.managedBrowser)return toast('Для управляемого Chromium открой отдельную панель управления Live Scout и выбери «Выделить область чата».');
 if(!liveScout.stream)return toast('Сначала запусти захват.',true);
 liveScout.selecting=true;liveScout.dragStart=null;liveScout.dragCurrent=null;$('#liveOverlay').classList.add('selecting');
 $('#liveChatRegionHint').textContent='Зажми левую кнопку мыши и выдели прямоугольник с сообщениями чата. Отпускай, когда область выделена.';
}
function liveOverlayPoint(e){
 const v=liveScout.video;if(!v||!v.videoWidth||!v.videoHeight)return {x:0,y:0};
 const r=v.getBoundingClientRect(),scale=Math.min(r.width/v.videoWidth,r.height/v.videoHeight);
 const w=v.videoWidth*scale,h=v.videoHeight*scale,left=r.left+(r.width-w)/2,top=r.top+(r.height-h)/2;
 return {x:Math.max(0,Math.min(1,(e.clientX-left)/Math.max(1,w))),y:Math.max(0,Math.min(1,(e.clientY-top)/Math.max(1,h)))};
}
function liveOverlayDown(e){if(!liveScout.selecting)return;const p=liveOverlayPoint(e);liveScout.dragStart=p;liveScout.dragCurrent={x:p.x,y:p.y,w:0,h:0};e.currentTarget.setPointerCapture(e.pointerId);liveDrawOverlay();}
function liveOverlayMove(e){if(!liveScout.selecting||!liveScout.dragStart)return;const p=liveOverlayPoint(e),a=liveScout.dragStart;liveScout.dragCurrent={x:Math.min(a.x,p.x),y:Math.min(a.y,p.y),w:Math.abs(p.x-a.x),h:Math.abs(p.y-a.y)};liveDrawOverlay();}
function liveOverlayUp(e){if(!liveScout.selecting||!liveScout.dragStart)return;liveOverlayMove(e);const r=liveScout.dragCurrent;liveScout.selecting=false;liveScout.dragStart=null;liveScout.chatRect=r&&r.w>.02&&r.h>.02?r:null;liveScout.dragCurrent=null;$('#liveOverlay').classList.remove('selecting');liveDrawOverlay();$('#liveChatRegionHint').textContent=liveScout.chatRect?'Область чата сохранена. OCR будет читать новые строки примерно раз в 2 секунды.':'Область слишком маленькая. Попробуй ещё раз.';}

const workspaceHistory={pages:['create'],index:0};
function navigateWorkspace(direction){
 const next=workspaceHistory.index+direction;
 if(next<0||next>=workspaceHistory.pages.length)return;
 workspaceHistory.index=next;
 switchPage(workspaceHistory.pages[next],true);
}
$('#workspaceBack').addEventListener('click',()=>navigateWorkspace(-1));
$('#workspaceForward').addEventListener('click',()=>navigateWorkspace(1));
document.addEventListener('keydown',event=>{
 if(!event.altKey||!['ArrowLeft','ArrowRight'].includes(event.key))return;
 if(event.target instanceof Element&&event.target.closest('input,textarea,select,[contenteditable="true"]'))return;
 event.preventDefault();
 navigateWorkspace(event.key==='ArrowLeft'?-1:1);
});
function switchPage(page,fromHistory=false) {
  if(!document.getElementById('page-'+page))return;
  if(!fromHistory&&page!==stateUI.page){
   workspaceHistory.pages.splice(workspaceHistory.index+1);
   workspaceHistory.pages.push(page);
   workspaceHistory.index++;
  }
  $('#workspaceBack').disabled=workspaceHistory.index===0;
  $('#workspaceForward').disabled=workspaceHistory.index>=workspaceHistory.pages.length-1;
  if(stateUI.page==='review'&&page!=='review'){if(typeof wbStopVoice==='function')wbStopVoice();if(typeof wbWriteDraft==='function')wbWriteDraft();if(stateUI.timelinePlayback)stopTimelinePlayback();setEditorFocus('');}
  if(stateUI.page==='batch-studio'&&page!=='batch-studio')$('#batchSourceVideo').pause();
  stateUI.page=page;
  document.body.classList.toggle('editor-workspace',page==='review');
  $$('.page').forEach(el=>el.classList.toggle('visible',el.id===`page-${page}`));
  $$('.workspace-nav [data-page],.workspace-menu [data-page]').forEach(button=>{
   const active=button.dataset.page===page||(button.dataset.page==='review'&&['batch-studio','subtitles'].includes(page)||button.dataset.page==='create'&&page==='studio');
   button.classList.toggle('active',active);
   if(active)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  });
  $('#workspaceTools').classList.toggle('current',!!$('.workspace-menu .active'));
  $('#workspaceTools').open=false;
  if(page==='components'){renderComponents();if(!stateUI.componentChecked)checkComponents();}
  if(page==='studio')renderStudio();
  if(page==='create'&&typeof renderProduction==='function')renderProduction(true);
  if(page==='quick-scan'){renderQuickSources();if(stateUI.quickPresetSource!==stateUI.quickSource){stateUI.quickPresetSource=stateUI.quickSource;loadExportPresets('quickExport',stateUI.quickSource,true);}if(stateUI.quickSource&&stateUI.quickLoadedSource!==stateUI.quickSource)loadQuickCandidates(stateUI.quickSource);}
  if(page==='highlights'){updateAnalysisMethod();loadHighlights();}
  if(page==='monologues')loadReviewQueue();
  if(page==='review'){renderReviewSources();renderTimeline();updateEditorPreview();}
  if(page==='batch-studio'){renderBatchSources();if(stateUI.batchPresetSource!==stateUI.batchSource){stateUI.batchPresetSource=stateUI.batchSource;loadExportPresets('batch',stateUI.batchSource,true);}}
  if(page==='subtitles')renderSubtitleExports();
  if(page==='live-scout'){loadLiveScout();liveScoutPollStart();}else liveScoutPollStop();
  if(typeof wbOnPage==='function')wbOnPage(page);
  window.scrollTo({top:0,behavior:'instant'});
}
function dur(sec) {sec=Math.round(Number(sec)||0); if (!sec)return '—'; let h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60;return h?`${h} ч ${String(m).padStart(2,'0')} мин`:`${m}:${String(s).padStart(2,'0')}`;}
function bytes(v) {let n=Number(v)||0;if(!n)return '—';return n>1024**3?(n/1024**3).toFixed(2)+' ГБ':(n/1024**2).toFixed(1)+' МБ';}
const genreNames={auto:'Авто',talk:'Разговорный',gaming:'Игровой',mixed:'Смешанный'};
const statuses={ready:'Готов',needs_download:'Ожидает загрузки',downloading:'Загрузка',failed:'Ошибка',running:'В работе',queued:'В очереди',completed:'Готово',interrupted:'Прервано',cancelled:'Отменено'};
function sourceLabel(s) {return `${({'vod':'Twitch VOD','saved_short':'Сохранённый Shorts','editor_audio':'Аудио','editor_image':'Фото'})[s.kind]||'Локальный файл'} · ${genreNames[s.genre]||'Авто'}`;}
function sourceMap(id){return appState.sources.find(s=>s.id===id);}
function timecode(seconds){
 seconds=Math.max(0,Math.floor(Number(seconds)||0));
 const h=Math.floor(seconds/3600),m=Math.floor(seconds%3600/60),s=seconds%60;
 return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
}
function parseTimecode(value){
 const raw=String(value||'').trim();
 if(!raw)throw Error('Укажи таймкод в формате ЧЧ:ММ:СС.');
 const parts=raw.split(':').map(x=>x.trim());
 if(parts.length!==2&&parts.length!==3)throw Error('Используй формат ЧЧ:ММ:СС или ММ:СС.');
 if(parts.some(x=>!/^\d{1,2}$/.test(x)))throw Error('Таймкод должен содержать только цифры и двоеточия.');
 const nums=parts.map(Number);
 if(nums.slice(1).some(x=>x>59))throw Error('Минуты и секунды должны быть меньше 60.');
 return parts.length===3?nums[0]*3600+nums[1]*60+nums[2]:nums[0]*60+nums[1];
}
function quickSource(){return sourceMap(stateUI.quickSource);}
function presetControlIds(prefix){
 return prefix==='quickExport'?{select:'quickExportPresetSelect',name:'quickExportPresetName',scope:'quickExportPresetScope',apply:'quickExportPresetApply',save:'quickExportPresetSave',def:'quickExportPresetDefault',del:'quickExportPresetDelete',hint:'quickExportPresetHint'}:
  {select:'batchPresetSelect',name:'batchPresetName',scope:'batchPresetScope',apply:'batchPresetApply',save:'batchPresetSave',def:'batchPresetDefault',del:'batchPresetDelete',hint:'batchPresetHint'};
}
function presetList(prefix){return prefix==='quickExport'?stateUI.quickExportPresets:stateUI.batchExportPresets;}
function setPresetList(prefix,items){if(prefix==='quickExport')stateUI.quickExportPresets=items||[];else stateUI.batchExportPresets=items||[];}
function selectedExportPreset(prefix){
 const ids=presetControlIds(prefix),id=$('#'+ids.select)?.value||'';
 return presetList(prefix).find(item=>item.id===id)||null;
}
function renderExportPresetControls(prefix){
 const ids=presetControlIds(prefix),select=$('#'+ids.select);if(!select)return;
 const previous=select.value;
 select.innerHTML='<option value="">Выбери сохранённый пресет</option>'+presetList(prefix).map(item=>
  `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}${item.source_id?' · этот VOD':' · общий'}${item.is_default?' · ★':''}</option>`).join('');
 const items=presetList(prefix);
 const keep=items.some(item=>item.id===previous)?previous:
  (items.find(item=>item.is_default)?.id||'');
 select.value=keep;
 const active=!!keep;
 $('#'+ids.apply).disabled=!active;$('#'+ids.def).disabled=!active;$('#'+ids.del).disabled=!active;
}
async function loadExportPresets(prefix,sourceId='',applyDefault=false){
 try{
  const query=sourceId?'?source_id='+encodeURIComponent(sourceId):'';
  const result=await api('/api/export-presets'+query,null,'GET');
  setPresetList(prefix,result.presets||[]);renderExportPresetControls(prefix);
  if(applyDefault){const preset=selectedExportPreset(prefix);if(preset?.is_default){
   if(prefix==='quickExport')applyQuickExportPreset(preset);else applyBatchExportPreset(preset);
  }}
 }catch(error){
  setPresetList(prefix,[]);renderExportPresetControls(prefix);
  toast('Не удалось загрузить пресеты экспорта: '+error.message,true);
 }
}
function setPresetHint(prefix,message){const ids=presetControlIds(prefix);const node=$('#'+ids.hint);if(node)node.textContent=message;}
async function refreshOtherPresetList(prefix){
 const other=prefix==='quickExport'?'batch':'quickExport';
 const source=other==='quickExport'?quickSource():batchSource();
 await loadExportPresets(other,source?.id||'',false);
}
async function saveExportPreset(prefix,options){
 const ids=presetControlIds(prefix),name=$('#'+ids.name).value.trim();
 if(name.length<2)throw Error('Укажи название пресета (минимум 2 символа).');
 const src=prefix==='quickExport'?quickSource():batchSource();
 const webcam=options.webcam||{enabled:false};
 const smart=options.smart_reframe||{};
 const sourceScope=$('#'+ids.scope).checked||webcam.enabled||
  (options.layout==='smart_crop'&&Array.isArray(smart.keyframes)&&smart.keyframes.length>0);
 if(sourceScope&&!src)throw Error('Для пресета, привязанного к видео, сначала выбери источник.');
 const result=await api('/api/export-presets',{name,source_id:sourceScope?src.id:'',options,make_default:false});
 setPresetList(prefix,result.presets||[]);renderExportPresetControls(prefix);
 $('#'+ids.select).value=result.preset.id;$('#'+ids.name).value='';
 await refreshOtherPresetList(prefix);
 setPresetHint(prefix,`Сохранено: ${result.preset.name}${result.preset.source_id?' · привязано к этому VOD':' · общий пресет'}.`);
 toast('Пресет экспорта сохранён.');
}
async function setSelectedPresetDefault(prefix){
 const ids=presetControlIds(prefix),preset=selectedExportPreset(prefix);if(!preset)throw Error('Сначала выбери пресет.');
 const result=await api('/api/export-presets/'+preset.id+'/default',{});
 setPresetList(prefix,result.presets||[]);renderExportPresetControls(prefix);
 $('#'+ids.select).value=preset.id;await refreshOtherPresetList(prefix);
 setPresetHint(prefix,`Пресет «${preset.name}» теперь используется как вариант по умолчанию.`);
 toast('Пресет назначен стандартным.');
}
async function deleteSelectedPreset(prefix){
 const ids=presetControlIds(prefix),preset=selectedExportPreset(prefix);if(!preset)throw Error('Сначала выбери пресет.');
 await api('/api/export-presets/'+preset.id,null,'DELETE');
 const src=prefix==='quickExport'?quickSource():batchSource();
 const result=await api('/api/export-presets'+(src?'?source_id='+encodeURIComponent(src.id):''),null,'GET');
 setPresetList(prefix,result.presets||[]);renderExportPresetControls(prefix);
 await refreshOtherPresetList(prefix);
 setPresetHint(prefix,`Пресет «${preset.name}» удалён.`);toast('Пресет удалён.');
}
function quickCurrentPresetOptions(){
 const saved=stateUI.quickPresetOptions||{};
 return {aspect:$('#quickExportAspect').value,layout:$('#quickExportFraming').value,
  quality:$('#quickExportQuality').value,subtitle_mode:$('#quickExportSubtitle').value,
  subtitle_style:$('#quickExportSubtitleStyle').value,subtitle_position:$('#quickExportSubtitlePosition').value,
  mirror:$('#quickExportMirror').checked,gray_tint:Number($('#quickExportGrayTint').value)||0,
  webcam:saved.webcam||{enabled:false},smart_reframe:$('#quickExportFraming').value==='smart_crop'?(saved.smart_reframe||{keyframes:[],time_offset:0}):{keyframes:[],time_offset:0},
  whisper_model:saved.whisper_model||'tiny',language:saved.language||'auto'};
}
function applyQuickExportPreset(preset){
 const o=preset.options||{};
 $('#quickExportAspect').value=o.aspect||'9:16';$('#quickExportFraming').value=o.layout||'blur';
 $('#quickExportQuality').value=o.quality||'balanced';$('#quickExportSubtitle').value=o.subtitle_mode||'none';
 $('#quickExportSubtitleStyle').value=o.subtitle_style||'bold';$('#quickExportSubtitlePosition').value=o.subtitle_position||'bottom';
 $('#quickExportMirror').checked=!!o.mirror;$('#quickExportGrayTint').value=String(o.gray_tint||0);
 $('#quickExportGrayTintValue').textContent=`${Number(o.gray_tint)||0}%`;
 stateUI.quickPresetOptions=JSON.parse(JSON.stringify(o));
 $('#quickExportFraming option[value=smart_crop]').disabled=!(o.smart_reframe?.keyframes||[]).length;
 const cam=o.webcam?.enabled?'Вебка будет перенесена из пресета.':'Перенос вебки выключен.';
 setPresetHint('quickExport',`Применён «${preset.name}». ${cam}`);
 $('#quickExportSubtitleStyle').disabled=o.subtitle_mode==='none';$('#quickExportSubtitlePosition').disabled=o.subtitle_mode==='none';
}
function batchCurrentPresetOptions(){
 const webcamEnabled=$('#batchWebcamEnabled').checked;
 return {aspect:stateUI.batchAspect,layout:stateUI.batchLayout,quality:$('#batchQuality').value,
  subtitle_mode:$('#batchSubtitleMode').value,subtitle_style:$('#batchSubtitleStyle').value,
  subtitle_position:$('#batchSubtitlePosition').value,mirror:$('#batchMirrorVideo').checked,
  gray_tint:Number($('#batchGrayTint').value)||0,
  webcam:{enabled:webcamEnabled,crop:webcamEnabled?stateUI.batchWebcamCrop:null,
   position:$('#batchWebcamPosition').value,size:Number($('#batchWebcamSize').value)/100,
   mask_original:$('#batchWebcamMask').checked},
  smart_reframe:stateUI.batchLayout==='smart_crop'&&stateUI.batchSmartResult?{keyframes:stateUI.batchSmartResult.keyframes||[],time_offset:0}:{keyframes:[],time_offset:0},
  whisper_model:$('#batchWhisperModel').value,language:$('#batchSubtitleLanguage').value};
}
function applyBatchExportPreset(preset){
 const o=preset.options||{},webcam=o.webcam||{enabled:false},smart=o.smart_reframe||{keyframes:[]};
 stateUI.batchAspect=o.aspect||'9:16';stateUI.batchLayout=o.layout||'blur';
 stateUI.batchSmartResult=(smart.keyframes||[]).length?{keyframes:smart.keyframes,faces_found:true,message:'Ключевые кадры загружены из пресета'}:null;
 stateUI.batchWebcamCrop=webcam.enabled?webcam.crop:null;
 $('#batchQuality').value=o.quality||'fast';$('#batchSubtitleMode').value=o.subtitle_mode||'none';
 $('#batchSubtitleStyle').value=o.subtitle_style||'clean';$('#batchSubtitlePosition').value=o.subtitle_position||'bottom';
 $('#batchMirrorVideo').checked=!!o.mirror;$('#batchGrayTint').value=String(o.gray_tint||0);
 $('#batchGrayTintValue').textContent=`${Number(o.gray_tint)||0}%`;
 $('#batchWebcamEnabled').checked=!!webcam.enabled;$('#batchWebcamPosition').value=webcam.position||'bottom-right';
 $('#batchWebcamSize').value=Math.round(Number(webcam.size||.28)*100);$('#batchWebcamSizeValue').textContent=$('#batchWebcamSize').value+'% ширины';
 $('#batchWebcamMask').checked=webcam.mask_original!==false;
 $('#batchSubtitleMode').dispatchEvent(new Event('change'));
 $('#batchWhisperModel').value=o.whisper_model||'tiny';$('#batchSubtitleLanguage').value=o.language||'auto';
 $$('[data-batch-aspect]').forEach(b=>b.classList.toggle('selected',b.dataset.batchAspect===stateUI.batchAspect));
 $$('[data-batch-layout]').forEach(b=>b.classList.toggle('selected',b.dataset.batchLayout===stateUI.batchLayout));
 $('#batchLayoutChoices [data-batch-layout=smart_crop]').disabled=!stateUI.batchSmartResult?.keyframes?.length||stateUI.batchAspect==='16:9';
 const selection=$('#batchWebcamSelection');
 if(webcam.enabled&&webcam.crop){selection.style.display='block';selection.style.left=webcam.crop.x*100+'%';selection.style.top=webcam.crop.y*100+'%';selection.style.width=webcam.crop.w*100+'%';selection.style.height=webcam.crop.h*100+'%';$('#batchWebcamRegionHint').textContent='Область загружена из пресета.';}
 else{selection.style.display='none';$('#batchWebcamRegionHint').textContent='Область не выбрана.';}
 setPresetHint('batch',`Применён «${preset.name}». Проверь область вебки и предпросмотр перед запуском.`);
 batchDrawPreview();batchUpdateSummary();
}
function renderQuickSources(){
 const select=$('#quickSource');if(!select)return;
 const items=(appState.sources||[]).filter(s=>s.kind==='vod');
 const previous=stateUI.quickSource||select.value;
 select.innerHTML=items.length?items.map(s=>`<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)}${s.duration?' · '+escapeHtml(dur(s.duration)):''}</option>`).join(''):'<option value="">Сначала добавь Twitch VOD</option>';
 stateUI.quickSource=items.some(s=>s.id===previous)?previous:(items[0]?.id||'');
 select.value=stateUI.quickSource;
 const src=quickSource();
 const meta=$('#quickSourceMeta');
 if(src){
  meta.classList.toggle('ready',!!src.duration);
  meta.innerHTML=`<span class="meta-dot"></span><span>${escapeHtml(src.name)} · ${src.duration?escapeHtml(dur(src.duration)):'длительность уточняется'}${src.status==='ready'?' · локальный файл':' · VOD без полной загрузки'}</span>`;
  if(stateUI.quickRange==='all'&&src.duration)$('#quickRangeEnd').value=timecode(src.duration);
  else if(stateUI.quickRange==='hour'&&src.duration){try{const start=parseTimecode($('#quickRangeStart').value||'00:00:00');$('#quickRangeEnd').value=timecode(Math.min(src.duration,start+3600));}catch{}}
  $('#quickRangeEnd').placeholder=src.duration?timecode(src.duration):'08:00:00';
 }else{
  meta.classList.remove('ready');meta.innerHTML='<span class="meta-dot"></span><span>Источник ещё не выбран</span>';
 }
 const noDuration=!src||!src.duration;
 $('#quickRangeFields').classList.toggle('disabled',stateUI.quickRange==='all');
 $('#quickRangeStart').disabled=stateUI.quickRange==='all';$('#quickRangeEnd').disabled=stateUI.quickRange==='all';
 $('#quickStartScan').disabled=!src||!!appState.jobs.some(j=>j.source_id===src.id&&j.kind==='remote_auto'&&['queued','running'].includes(j.status));
 if(src&&!src.duration){$('#quickPreflight').textContent='Сначала получим длительность VOD. Поиск можно будет запустить сразу после этого.';}
 else if(!appState.dependencies.yt_dlp||!appState.dependencies.ffmpeg||!appState.dependencies.ffprobe){$('#quickPreflight').textContent='Для Twitch Quick Scan нужны yt-dlp, FFmpeg и FFprobe. Проверь компоненты в Настройках.';}
 else if(stateUI.quickMode==='deep'&&!appState.dependencies.faster_whisper){$('#quickPreflight').textContent='Deep Scan требует faster-whisper. Radar уже доступен без него.';}
 else $('#quickPreflight').textContent=stateUI.quickMode==='radar'?'Radar строит карту секундной аудиоактивности и выделяет пики. Балл 0–100 относительный, не вероятность интересного события.':'Deep Scan распознаёт речь и ищет эпизоды в выбранном диапазоне. На CPU он будет заметно медленнее.';
}
function renderQuickSelectionControls(){
 const selected=stateUI.quickSelected?.size||0;
 $('.quick-export-bar').hidden=!stateUI.quickCandidates.length;
 $('#quickSelectedCount').textContent=selected;
 $('#quickAvailableCount').textContent=stateUI.quickCandidates.length;
 $('#quickExportSelected').disabled=selected===0||selected>20;
 $('#quickSelectTop').disabled=!stateUI.quickCandidates.length;
 $('#quickClearSelection').disabled=selected===0;
 const hasAsr=!!appState.dependencies.faster_whisper;
 $('#quickRefineSelected').disabled=selected===0||selected>20||stateUI.quickRefineBusy||!hasAsr;
 $('#quickRefineHint').textContent=!hasAsr?'Для точечной проверки установи Faster Whisper в AI-компонентах. Radar продолжает работать.':
  stateUI.quickRefineBusy?'Проверяем только выбранные фрагменты. Остальной VOD повторно не анализируется.':
  'Проверка выбранных: речь + три реальных кадра на каждый момент. Можно пропустить и сразу экспортировать.';
}
function quickRenderActionMap(){
 const panel=$('#quickActionPanel'),canvas=$('#quickActionCanvas'),host=$('#quickActionPeaks');
 if(!panel||!canvas||!host)return;
 const map=stateUI.quickActionMap,scores=Array.isArray(map?.scores)?map.scores:[];
 panel.hidden=!scores.length;
 const colors=getComputedStyle(document.documentElement);
 const ctx=canvas.getContext('2d'),W=canvas.width,H=canvas.height;
 ctx.clearRect(0,0,W,H);ctx.fillStyle=colors.getPropertyValue('--surface-inset').trim();ctx.fillRect(0,0,W,H);
 if(!scores.length){
  ctx.fillStyle='#94a0ad';ctx.textAlign='center';ctx.font='13px Segoe UI,Arial';
  ctx.fillText('График появится после обработки первого аудиоблока',W/2,H/2);
  $('#quickActionStart').textContent='—';$('#quickActionEnd').textContent='—';
  host.innerHTML='<span class="quick-timeline-empty">Пики появятся после анализа выбранного диапазона.</span>';
  $('#quickActionHint').textContent='Radar строит карту по секундным аудиосигналам. Это относительная активность, а не вероятность интересного события.';
  return;
 }
 const start=Number(map.start_seconds)||0,end=Number(map.end_seconds)||start+scores.length,span=Math.max(1,end-start);
 $('#quickActionStart').textContent=timecode(start);$('#quickActionEnd').textContent=timecode(end);
 ctx.strokeStyle=colors.getPropertyValue('--stroke').trim();ctx.lineWidth=1;ctx.font='11px Segoe UI,Arial';ctx.fillStyle=colors.getPropertyValue('--muted').trim();ctx.textAlign='left';
 [25,50,75].forEach(v=>{const y=H-22-(v/100)*(H-42);ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(W,y);ctx.stroke();ctx.fillText(String(v),5,y-3);});
 const peaks=Array.isArray(map.peaks)?map.peaks:[];
 const candidates=stateUI.quickCandidates||[];
 // Existing clip candidates appear as faint bands underneath the signal curve.
 for(const c of candidates){
  const x=Math.max(0,(Number(c.start)-start)/span*W),x2=Math.min(W,(Number(c.end)-start)/span*W);
  if(x2>x){ctx.fillStyle='rgba(126,165,139,.10)';ctx.fillRect(x,10,x2-x,H-32);}
 }
 const bottom=H-22,plotH=H-42;
 for(let x=0;x<W;x++){
  const from=Math.floor(x/W*scores.length),to=Math.max(from+1,Math.ceil((x+1)/W*scores.length));
  let value=0;for(let i=from;i<Math.min(scores.length,to);i++)value=Math.max(value,Number(scores[i])||0);
  const barH=Math.max(1,plotH*value/100);
  ctx.fillStyle=colors.getPropertyValue(value>=75?'--warn':value>=50?'--accent':'--faint').trim();
  ctx.fillRect(x,bottom-barH,Math.max(1,W/scores.length),barH);
 }
 ctx.strokeStyle=colors.getPropertyValue('--muted').trim();ctx.lineWidth=1;
 peaks.forEach(peak=>{
  const x=(Number(peak.time)-start)/span*W;if(x<0||x>W)return;
  const y=bottom-plotH*(Number(peak.score)||0)/100;
  ctx.beginPath();ctx.moveTo(x,12);ctx.lineTo(x,bottom);ctx.stroke();
  ctx.fillStyle=colors.getPropertyValue('--warn').trim();ctx.beginPath();ctx.arc(x,y,3.2,0,Math.PI*2);ctx.fill();
 });
 host.innerHTML=peaks.length?[...peaks].sort((a,b)=>Number(b.score)-Number(a.score)).slice(0,12).map((peak,i)=>
  `<button type="button" class="action-peak-chip" data-action-time="${Number(peak.time)}" data-action-score="${Number(peak.score)}"><span>Пик ${i+1}</span><b>${Math.round(Number(peak.score)||0)}/100</b><span>${timecode(peak.time)}</span></button>`).join(''):
  '<span class="quick-timeline-empty">Ярко выраженных локальных пиков пока не найдено. Проверь кандидатов на общей шкале.</span>';
 $('#quickActionHint').textContent=`Обработано ${dur(span)} · ${scores.length.toLocaleString('ru-RU')} секундных замеров · ${peaks.length} выраженных пиков. Баллы нормированы относительно выбранного отрезка и не являются вероятностью события.`;
}
function quickOpenActionTime(seconds,score=0){
 const source=quickSource();if(!source)return toast('Сначала выбери Twitch VOD.',true);
 const match=/\/videos\/(\d+)/.exec(source.original||'');if(!match)return toast('Не удалось определить ID Twitch VOD.',true);
 const sec=Math.max(0,Math.floor(Number(seconds)||0)),h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60;
 const at=`${h?h+'h':''}${m?m+'m':''}${s}s`;
 $('#quickPreviewTitle').textContent='Пик аудиоактивности';
 $('#quickPreviewTime').textContent=`${timecode(sec)} · сигнал ${Math.round(Number(score)||0)}/100`;
 $('#quickPreviewFrame').src='https://player.twitch.tv/?video=v'+match[1]+'&time='+encodeURIComponent(at)+'&parent='+encodeURIComponent(location.hostname)+'&autoplay=false';
 $('#quickPreviewModal').classList.remove('hidden');
}

function quickRenderCandidates(){
 const host=$('#quickCandidates');if(!host)return;
 const candidates=[...(stateUI.quickCandidates||[])].sort((a,b)=>Number(b.score||0)-Number(a.score||0));
 $('#quickCandidateCount').textContent=candidates.length;
 $('#quickCandidateTimeline').hidden=!candidates.length;
 $('#quickAvailableCount').textContent=candidates.length;
 if(!candidates.length){
  host.innerHTML='<div class="quick-empty"><div class="empty-icon">✦</div><b>Кандидаты не найдены</b><small>Попробуй увеличить диапазон или переключиться на Deep Scan. Тихие игровые моменты Radar может пропускать.</small></div>';
  $('#quickCandidateTimeline').innerHTML='<span class="quick-timeline-empty">Карта появится после поиска</span>';
  quickRenderActionMap();renderQuickSelectionControls();return;
 }
 const source=quickSource();
 host.innerHTML=candidates.map((c,i)=>{
  const id=escapeHtml(c.id),selected=stateUI.quickSelected.has(c.id),signals=c.signals||{};
  const audio=Math.max(0,Math.min(1,Number(signals.audio||0))),speech=Math.max(0,Math.min(1,Number(signals.speech||0))),visual=Math.max(0,Math.min(1,Number(signals.visual||0)));
  const signalData=[['Звук',audio],['Речь',speech]];if(visual>.02)signalData.push(['Кадры',visual]);
  const bars=signalData.map(([label,value])=>`<i class="signal-level-${Math.max(1,Math.min(5,Math.round(value*5)))}" title="${label}: ${Math.round(value*100)}"></i>`).join('');
  const signalLabels=signalData.map(x=>x[0]).join(' · ');
  const text=c.transcript?String(c.transcript).slice(0,420):String(c.reason||'Найден по акустическим сигналам. Смысл момента не подтверждён.').slice(0,260);
  const refined=!!signals.asr_refined,framesReady=!!signals.preview_frames;
  const frameStrip=framesReady?`<div class="quick-frame-strip">${[0,1,2].map(n=>`<img loading="lazy" src="/api/highlights/${id}/frames/${n}?v=${encodeURIComponent(signals.preview_generated_at||'1')}" alt="Кадр ${n+1} · ${timecode(c.start)}" onerror="this.closest('.quick-frame-strip')?.classList.add('frames-unavailable')">`).join('')}</div>`:
   `<div class="quick-frame-placeholder"><span>▧</span><span>Кадры появятся после точечной проверки</span></div>`;
  return `<article class="quick-candidate ${selected?'is-selected':''}" data-quick-candidate="${id}">
    <div class="quick-candidate-check"><input type="checkbox" aria-label="Выбрать момент ${i+1}" data-quick-select="${id}" ${selected?'checked':''}></div>
    <div class="quick-candidate-body">
      <div class="quick-candidate-head"><h3>${String(i+1).padStart(2,'0')}. ${escapeHtml(c.title||'Интересный эпизод')}</h3><div class="quick-score">${Math.round(Number(c.score||0))}<small>СИГНАЛЫ</small></div></div>
      <div class="quick-candidate-time"><strong>${timecode(c.start)} – ${timecode(c.end)}</strong><span>·</span><span>${Math.round(Number(c.end)-Number(c.start))} сек</span>${refined?'<span class="quick-refined-badge">ASR ПРОВЕРЕН</span>':''}</div>
      ${frameStrip}
      <div class="quick-signal-row"><div class="quick-signal-bars">${bars}</div><span class="quick-signal-label">${signalLabels}</span></div>
      <p class="quick-candidate-text">${escapeHtml(text)}</p>
      <div class="quick-candidate-actions"><button class="small-button primary" data-quick-preview="${id}">▶ Смотреть VOD</button><button class="small-button" data-quick-edit="${id}">Изменить границы</button></div>
      <div class="quick-edit-fields" data-quick-edit-fields="${id}" hidden>
        <label>НАЧАЛО<input type="text" inputmode="numeric" data-quick-bound="start" data-item="${id}" value="${timecode(c.start)}"></label>
        <label>КОНЕЦ<input type="text" inputmode="numeric" data-quick-bound="end" data-item="${id}" value="${timecode(c.end)}"></label>
      </div>
    </div>
  </article>`;
 }).join('');
 const timeline=[...candidates].sort((a,b)=>a.start-b.start);
 const totalDuration=Math.max(1,Number(source?.duration)||Math.max(...timeline.map(c=>Number(c.end)||0)));
 $('#quickCandidateTimeline').innerHTML=`<div class="quick-timeline-axis"><span>00:00:00</span><div class="quick-timeline-track">${timeline.map((c,i)=>`<button type="button" class="quick-timeline-mark ${stateUI.quickSelected.has(c.id)?'selected':''}" data-start="${Number(c.start)}" data-end="${Number(c.end)}" title="${timecode(c.start)} · ${Math.round(c.score||0)} баллов" data-quick-preview="${escapeHtml(c.id)}" aria-label="Просмотр кандидата ${i+1}"></button>`).join('')}</div><span>${timecode(totalDuration)}</span></div>`;
 $$('#quickCandidateTimeline .quick-timeline-mark').forEach(mark=>{
  const start=Math.max(0,Number(mark.dataset.start)||0),end=Math.max(start,Number(mark.dataset.end)||start);
  mark.style.left=(start/totalDuration*100)+'%';
  mark.style.width=Math.max(.45,(end-start)/totalDuration*100)+'%';
 });
 quickRenderActionMap();renderQuickSelectionControls();
}
async function loadQuickCandidates(sourceId){
 if(!sourceId)return;
 try{
  const res=await api('/api/highlights?source_id='+encodeURIComponent(sourceId),null,'GET');
  if(stateUI.quickSource!==sourceId)return;
  stateUI.quickCandidates=res.highlights||[];stateUI.quickLoadedSource=sourceId;
  const current=new Set(stateUI.quickCandidates.map(x=>x.id));
  stateUI.quickSelected=new Set([...stateUI.quickSelected].filter(x=>current.has(x)));
  $('#quickResultsHint').textContent=res.analysis?`Последний поиск: ${res.analysis.mode}. Оценка предварительная: открой момент и проверь его перед экспортом.`:'Запусти поиск, чтобы получить кандидатов.';
  quickRenderCandidates();
  renderQuickExports();
 }catch(e){$('#quickResultsHint').textContent='Не удалось загрузить кандидатов: '+e.message;}
}
function renderQuickExports(){
 const host=$('#quickExports');if(!host)return;
 const items=(appState.exports||[]).filter(x=>x.source_id===stateUI.quickSource&&x.kind==='short').slice(0,12);
 host.innerHTML=items.length?'<div class="kicker" style="grid-column:1/-1">ГОТОВЫЕ РОЛИКИ</div>'+items.map(x=>`<div class="quick-export-card"><div class="quick-export-thumb">▶</div><div style="min-width:0;flex:1"><b title="${escapeHtml(x.title)}">${escapeHtml(x.title)}</b><small>MP4 · отдельный Shorts</small></div><button class="icon-button" data-play-url="/api/exports/${escapeHtml(x.id)}/video" title="Смотреть">▶</button></div>`).join(''):'';
}
function quickRenderProgress({title='Готов к запуску',badge='ОЖИДАНИЕ',percent=0,text='Добавь VOD и запусти поиск',preview=''}={}){
 $('#quickProgressTitle').textContent=title;$('#quickProgressBadge').textContent=badge;
 $('#quickProgressFill').style.width=Math.max(0,Math.min(100,percent))+'%';
 $('#quickProgressPercent').textContent=Math.round(percent)+'%';$('#quickProgressText').textContent=text;
 const progressPreview=$('#quickProgressPreview');
 progressPreview.hidden=!preview;
 if(preview)progressPreview.innerHTML=preview;
}
async function refreshQuickScan(jobs=[]){
 if(stateUI.quickPollBusy)return;
 const now=Date.now();if(now-stateUI.quickPollAt<1800)return;stateUI.quickPollAt=now;stateUI.quickPollBusy=true;
 try{
  if(!stateUI.quickJobId&&stateUI.quickSource){
   const lastScan=jobs.find(j=>j.kind==='remote_auto'&&j.source_id===stateUI.quickSource&&(()=>{try{return JSON.parse(j.options||'{}').discovery_only===true;}catch{return false;}})());
   if(lastScan)stateUI.quickJobId=lastScan.id;
  }
  if(!stateUI.quickExportJobId&&stateUI.quickSource){
   const lastExport=jobs.find(j=>j.kind==='quick_export'&&j.source_id===stateUI.quickSource);
   if(lastExport){stateUI.quickExportJobId=lastExport.id;if(lastExport.status==='completed')stateUI.quickExportCompletedId=lastExport.id;}
  }
  if(!stateUI.quickRefineJobId&&stateUI.quickSource){
   const lastRefine=jobs.find(j=>j.kind==='candidate_refine'&&j.source_id===stateUI.quickSource);
   if(lastRefine){stateUI.quickRefineJobId=lastRefine.id;if(lastRefine.status==='completed')stateUI.quickRefineCompletedId=lastRefine.id;}
  }
  const activeScan=jobs.some(j=>j.kind==='remote_auto'&&j.source_id===stateUI.quickSource&&['queued','running'].includes(j.status));
  const activeExport=jobs.some(j=>j.kind==='quick_export'&&j.source_id===stateUI.quickSource&&['queued','running'].includes(j.status));
  const activeRefine=jobs.some(j=>j.kind==='candidate_refine'&&j.source_id===stateUI.quickSource&&['queued','running'].includes(j.status));
  stateUI.quickRefineBusy=activeRefine;
  $('#quickStartScan').disabled=!stateUI.quickSource||activeScan;
  $('#quickExportSelected').disabled=!stateUI.quickSelected.size||stateUI.quickSelected.size>20||activeExport;
  $('#quickRefineSelected').disabled=!stateUI.quickSelected.size||stateUI.quickSelected.size>20||activeRefine||!appState.dependencies.faster_whisper;
  const scan=stateUI.quickJobId?jobs.find(j=>j.id===stateUI.quickJobId):null;
  if(scan){
   if(['queued','running'].includes(scan.status)){
    const r=await api('/api/jobs/'+scan.id+'/discovery?action_map_after='+encodeURIComponent(stateUI.quickActionMapProcessed||0),null,'GET');
    if(r.action_map){stateUI.quickActionMap=r.action_map;stateUI.quickActionMapProcessed=Number(r.processed_seconds)||0;quickRenderActionMap();}
    const start=Number(r.range_start_seconds||0),end=Number(r.range_end_seconds||r.duration||0),done=Number(r.processed_seconds||start);
    const ratio=end>start?Math.max(0,Math.min(100,(done-start)/(end-start)*100)):0;
    const speed=Number(r.stats?.speed_x||0),count=Number(r.total_scenes||0);
    quickRenderProgress({title:scan.status==='queued'?'Поиск в очереди':'Ищем моменты',badge:scan.status==='queued'?'В ОЧЕРЕДИ':'RADAR',percent:ratio,text:done<=start?(scan.message||'Подключение к источнику'):`${timecode(Math.max(0,done-start))} из ${timecode(Math.max(0,end-start))} · ${count} кандидатов${speed?' · '+speed.toFixed(1)+'×':''}`,
     preview:`<div class="progress-placeholder"><span class="placeholder-play">⌁</span><b>Карта моментов строится</b><small>Пока обработан отрезок ${timecode(start)} – ${timecode(done)}</small></div>`});
    $('#quickResultsHint').textContent='Поиск продолжается. Черновые сигналы могут измениться после завершения анализа.';
   }else if(scan.status==='completed'&&stateUI.quickLoadedJob!==scan.id){
    stateUI.quickLoadedJob=scan.id;stateUI.quickExportJobId='';
    try{const detail=await api('/api/jobs/'+scan.id+'/discovery',null,'GET');stateUI.quickActionMap=detail.action_map||null;stateUI.quickActionMapProcessed=Number(detail.processed_seconds)||0;}catch{stateUI.quickActionMap=null;stateUI.quickActionMapProcessed=0;}
    await loadQuickCandidates(scan.source_id);
    quickRenderProgress({title:'Поиск завершён',badge:'ГОТОВО',percent:100,text:scan.message||'Кандидаты готовы к проверке',
      preview:`<div class="progress-placeholder"><span class="placeholder-play">✓</span><b>Кандидаты готовы к отбору</b><small>${stateUI.quickCandidates.length} моментов · открой любой, чтобы проверить реальный VOD</small></div>`});
   }else if(scan.status==='failed'){
    quickRenderProgress({title:'Поиск не завершился',badge:'ОШИБКА',percent:0,text:scan.error||'Проверь настройки и повтори запуск'});
   }else if(scan.status==='cancelled'){
    quickRenderProgress({title:'Поиск отменён',badge:'ОТМЕНЕНО',percent:0,text:'Результаты уже найденных кандидатов сохранены, если этап успел завершиться'});
   }
  }else if(stateUI.quickSource&&stateUI.quickLoadedSource!==stateUI.quickSource){
   await loadQuickCandidates(stateUI.quickSource);
  }
  const refineJob=stateUI.quickRefineJobId?jobs.find(j=>j.id===stateUI.quickRefineJobId):null;
  if(refineJob){
   if(['queued','running'].includes(refineJob.status)){
    quickRenderProgress({title:'Углублённая проверка',badge:'DEEP SCAN',percent:Number(refineJob.progress||0),text:refineJob.message||'Распознаём речь и извлекаем реальные кадры только выбранных моментов'});
   }else if(refineJob.status==='completed'&&stateUI.quickRefineCompletedId!==refineJob.id){
    stateUI.quickRefineCompletedId=refineJob.id;await loadQuickCandidates(refineJob.source_id);
    quickRenderProgress({title:'Проверка завершена',badge:'ГОТОВО',percent:100,text:refineJob.message||'Речь и кадры добавлены к выбранным моментам'});
    toast(refineJob.message||'Выбранные моменты проверены.');
   }else if(refineJob.status==='failed'){
    quickRenderProgress({title:'Проверка не завершилась',badge:'ОШИБКА',percent:0,text:refineJob.error||'Проверь установку faster-whisper и повтори запуск'});
   }else if(refineJob.status==='cancelled'){
    quickRenderProgress({title:'Проверка отменена',badge:'ОТМЕНЕНО',percent:0,text:'Уже проверенные кандидаты сохранены'});
   }
  }
  const exportJob=stateUI.quickExportJobId?jobs.find(j=>j.id===stateUI.quickExportJobId):null;
  if(exportJob){
   if(['queued','running'].includes(exportJob.status)){
    quickRenderProgress({title:'Собираем Shorts',badge:'ЭКСПОРТ',percent:Number(exportJob.progress||0),text:exportJob.message||'Скачиваем и кодируем выбранные фрагменты'});
   }else if(exportJob.status==='completed'&&stateUI.quickExportCompletedId!==exportJob.id){
    stateUI.quickExportCompletedId=exportJob.id;renderQuickExports();
    quickRenderProgress({title:'Клипы готовы',badge:'ГОТОВО',percent:100,text:exportJob.message||'Отдельные MP4 сохранены'});
    toast(exportJob.message||'Shorts готовы.');
   }else if(exportJob.status==='failed'){
    quickRenderProgress({title:'Экспорт не завершился',badge:'ОШИБКА',percent:0,text:exportJob.error||'Проверь экспорт'});
   }
  }else renderQuickExports();
 }catch(e){$('#quickProgressText').textContent=e.message;}
 finally{stateUI.quickPollBusy=false;}
}
function quickOpenPreview(candidateId){
 const item=stateUI.quickCandidates.find(x=>x.id===candidateId);const source=quickSource();
 if(!item||!source)return toast('Кандидат или источник не найден.',true);
 const match=/\/videos\/(\d+)/.exec(source.original||'');if(!match)return toast('Не удалось определить ID Twitch VOD.',true);
 const sec=Math.max(0,Math.floor(Number(item.start)||0));
 const h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60;
 const at=`${h?h+'h':''}${m?m+'m':''}${s}s`;
 $('#quickPreviewTitle').textContent=item.title||'Предпросмотр момента';
 $('#quickPreviewTime').textContent=`${timecode(item.start)} – ${timecode(item.end)}`;
 $('#quickPreviewFrame').src='https://player.twitch.tv/?video=v'+match[1]+'&time='+encodeURIComponent(at)+'&parent='+encodeURIComponent(location.hostname)+'&autoplay=false';
 $('#quickPreviewModal').classList.remove('hidden');
}
function closeQuickPreview(){const modal=$('#quickPreviewModal'),frame=$('#quickPreviewFrame');frame.src='about:blank';modal.classList.add('hidden');}
function quickUpdateSelection(){
 const selected=stateUI.quickSelected;
 $$('#quickCandidates [data-quick-select]').forEach(input=>{input.checked=selected.has(input.dataset.quickSelect);input.closest('.quick-candidate')?.classList.toggle('is-selected',input.checked);});
 $$('#quickCandidateTimeline .quick-timeline-mark').forEach(mark=>mark.classList.toggle('selected',selected.has(mark.dataset.quickPreview)));
 renderQuickSelectionControls();
}
function renderStats(){
  $('#statSources').textContent=appState.sources.length;
  $('#statReady').textContent=appState.sources.filter(s=>s.status==='ready').length;
  $('#statActive').textContent=appState.jobs.filter(j=>['running','queued'].includes(j.status)).length;
  $('#statExports').textContent=appState.jobs.filter(j=>['sample','highlight','compilation','batch','section','remote_auto','quick_export','edit','timeline','local_auto','live_recover','segment_batch','subtitle_render'].includes(j.kind)&&j.status==='completed').length;
  $('#navSourcesCount').textContent=appState.sources.length;
  $('#navJobsCount').textContent=appState.jobs.filter(j=>['running','queued'].includes(j.status)).length;
  $('#sourceListCount').textContent=appState.sources.length;
  $('#jobsListCount').textContent=appState.jobs.length;
}
function renderSources(){
 const host=$('#sourcesTable');
 if(!appState.sources.length){host.innerHTML='<div class="empty-state"><div class="empty-icon">◫</div><h3>Пока нет исходников</h3><p>Добавь Twitch VOD или локальное видео.</p></div>'; return;}
 host.innerHTML=`<div class="source-row head"><span>НАЗВАНИЕ</span><span>СТАТУС</span><span>ИНФОРМАЦИЯ</span><span style="text-align:right">ДЕЙСТВИЯ</span></div>`+appState.sources.map(s=>{
 const usable=s.local_path&&s.status==='ready';
 const busy=appState.jobs.some(j=>j.source_id===s.id&&['running','queued'].includes(j.status));
 const actions=s.kind==='editor_audio'||s.kind==='editor_image'? `<button class="small-button primary" data-review="s:${s.id}">Монтаж</button>`:usable?`<button class="small-button" data-analyze="${s.id}" data-help="Найти и проверить интересные моменты в этом видео">Анализ</button><button class="small-button" data-auto-source="${s.id}" data-help="Собрать короткие клипы или длинную нарезку из этого видео">Автоотбор</button><button class="small-button primary" data-review="s:${s.id}" data-help="Открыть исходник на монтажной шкале">Монтаж</button>`:
   (s.kind==='vod'?`<button class="small-button primary" data-auto-source="${s.id}">Создать нарезку</button><button class="small-button" data-review="s:${s.id}">Просмотр VOD</button>${!busy?`<button class="small-button" data-download="${s.id}">Скачать полностью</button>`:''}`:'');
 return `<div class="source-row" data-source-row="${s.id}"><div class="source-main"><span class="media-icon wb-library-thumb">${s.kind==='editor_audio'?'♫':s.local_path?`<img loading="lazy" alt="" src="/api/sources/${s.id}/thumbnail?t=0">`:s.kind==='vod'?'◉':'▤'}</span><div style="min-width:0"><b title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</b><small title="${escapeHtml(s.original)}">${escapeHtml(sourceLabel(s))}</small></div></div><div><span class="badge ${escapeHtml(s.status)}">${statuses[s.status]||s.status}</span></div><div class="row-secondary">${s.width?`${s.width}×${s.height} · `:''}${dur(s.duration)}${s.size?' · '+bytes(s.size):''}</div><div class="source-actions">${actions}${s.kind==='saved_short'?`<button title="Файлы останутся на диске" class="icon-button" data-library-unpin="${s.id}">Снять закрепление</button>`:`<button title="Удалить из библиотеки (файлы сохранятся)" class="icon-button" data-delete="${s.id}">Удалить</button>`}</div></div>`;
 }).join('');
}
function renderStudio(){
 let eligible=appState.sources.filter(s=>s.local_path&&s.status==='ready'&&!['editor_audio','editor_image'].includes(s.kind));
 if (!eligible.find(s=>s.id===stateUI.selected))stateUI.selected=eligible[0]?.id||'';
 const analysisEligible=[...eligible,...appState.sources.filter(s=>s.kind==='vod'&&!eligible.some(e=>e.id===s.id))];
 const analysisSelect=$('#analysisSource');
 analysisSelect.innerHTML=analysisEligible.length?analysisEligible.map(s=>`<option value="${s.id}">${escapeHtml(s.name)}</option>`).join(''):'<option value="">Сначала добавь доступное видео</option>';
 if(!analysisEligible.some(s=>s.id===stateUI.highlightSource))stateUI.highlightSource=stateUI.selected||analysisEligible[0]?.id||'';
 analysisSelect.value=stateUI.highlightSource;
 const select=$('#studioSource');
 select.innerHTML=eligible.length?eligible.map(s=>`<option value="${s.id}">${escapeHtml(s.name)}</option>`).join(''):'<option value="">Сначала добавь доступное видео</option>';
 select.value=stateUI.selected;
 const s=eligible.find(v=>v.id===stateUI.selected);
 $('#studioMeta').textContent=s?`${dur(s.duration)} · ${s.width?s.width+'×'+s.height:'размер не определён'} · ${bytes(s.size)} · ${genreNames[s.genre]}`:'Выберите доступный локальный файл';
 $('#startExport').disabled=!s;
 const autoSelect=$('#studioAutoSource');
 const autoId=stateUI.studioAutoSource||autoSelect.value;
 autoSelect.innerHTML=eligible.length?eligible.map(source=>`<option value="${escapeHtml(source.id)}">${escapeHtml(source.name)} · ${escapeHtml(dur(source.duration))}</option>`).join(''):'<option value="">Добавь локальное видео</option>';
 autoSelect.value=eligible.some(source=>source.id===autoId)?autoId:(stateUI.selected||'');
 stateUI.studioAutoSource=autoSelect.value;
 updateStudioAuto();
}
function renderExports(){
 const exports=appState.exports||[];
 const jobs=appState.jobs.filter(j=>j.status==='completed'&&/\.(mp4|mkv|mov|webm|m4v)$/i.test(j.output_path||''));
 const known=new Set(exports.map(e=>e.job_id));
 const entries=[...exports.map(e=>({label:e.title,path:e.path,src:e.source_id,id:e.id,kind:e.kind})),
  ...jobs.filter(j=>!known.has(j.id)).map(j=>({label:j.output_path.split(/[\\/]/).pop(),path:j.output_path,src:j.source_id,job_id:j.id,kind:j.kind}))];
 $('#exportsList').innerHTML=entries.length?entries.map(e=>{
  const source=sourceMap(e.src);
  return `<div class="export-row"><span class="export-icon">▶</span><div class="export-details"><b title="${escapeHtml(e.path)}">${escapeHtml(e.label)}</b><small>${escapeHtml(source?.name||'Источник удалён')} · ${escapeHtml(e.kind)}</small></div><button class="small-button primary" data-play-url="${escapeHtml(e.id?'/api/exports/'+e.id+'/video':'/api/jobs/'+e.job_id+'/video')}">▶</button>${e.id?`<button class="small-button" data-subtitle-editor="${escapeHtml(e.id)}">Субтитры</button>`:''}<button class="small-button" data-review="${escapeHtml(e.id?'e:'+e.id:'j:'+e.job_id)}">Монтаж</button><button class="small-button" data-batch-result="${escapeHtml(e.id?'e:'+e.id:'j:'+e.job_id)}">Нарезать</button></div>`;
 }).join(''):'<p class="hint-blank">Готовых экспортов пока нет.</p>';
}
function renderJobs(){
 const h=$('#jobsList');
 if (!appState.jobs.length){h.innerHTML='<div class="empty-state"><div class="empty-icon">≋</div><h3>Задач пока нет</h3><p>Добавь Twitch VOD или запусти тестовый экспорт.</p></div>';return;}
 h.innerHTML=appState.jobs.map(j=>{
   const s=sourceMap(j.source_id);
   const active=['running','queued'].includes(j.status);
   const playable=/\.(mp4|mkv|mov|webm|m4v)$/i.test(j.output_path||'');
   const hasExports=(appState.exports||[]).some(artifact=>artifact.job_id===j.id);
   const jobNames={download:'Загрузка Twitch VOD',sample:'Тестовый экспорт MP4',analyze:'Анализ интересных сцен',highlight:'Экспорт найденного момента',compilation:'Сборка длинной нарезки',director:'Монтажный план',batch:'Пакетный экспорт клипов и длинной версии',section:'Выборочная загрузка Twitch',remote_auto:'Поиск моментов в Twitch VOD',quick_export:'Экспорт выбранных Shorts',candidate_refine:'Проверка выбранных кандидатов',segment_batch:'Пакетная нарезка и оформление',smart_reframe_scan:'Smart Reframing · поиск лица',timeline_subtitles:'Распознавание речи монтажа',subtitle_render:'Subtitle Studio · встраивание текста',local_auto:'Полный цикл локального видео',vod_info:'Метаданные Twitch VOD',edit:'Ручной мини-монтаж',timeline:'Монтажная дорожка с переходами',monologues:'Поиск длинных монологов',live_recover:'Live Scout · выборочная загрузка и сборка'};
   return `<div class="job-card" id="job-card-${escapeHtml(j.id)}"><div class="job-top"><div class="job-heading"><div class="job-circle">${j.kind==='download'?'↓':'↗'}</div><div style="min-width:0"><h3>${jobNames[j.kind]||'Задача'} · ${escapeHtml(s?.name||'Видео удалено')}</h3><p>${escapeHtml(j.message||'')} · ${escapeHtml(j.created_at)}</p></div></div><div class="job-actions"><span class="badge ${escapeHtml(j.status)}">${statuses[j.status]||j.status}</span>${['failed','interrupted','cancelled'].includes(j.status)?`<button class="small-button primary" data-retry="${j.id}">Повторить</button>`:''}${active?`<button class="small-button" data-cancel="${j.id}">Отменить</button>`:''}${j.kind==='remote_auto'?`<button class="small-button" data-discovery="${j.id}">Моменты / план</button>`:''}${j.status==='completed'&&['analyze','local_auto'].includes(j.kind)?`<button class="small-button primary" data-open-results="${j.source_id}">Результаты анализа</button>`:''}${j.status==='completed'&&playable?`<button class="small-button primary" data-play="${j.id}">Смотреть</button><button class="small-button" data-review="j:${j.id}">Редактировать</button><button class="small-button" data-batch-result="j:${j.id}">Нарезать MP4</button>`:''}${j.status==='completed'&&hasExports?`<button class="small-button" data-auto-source="${j.source_id}" data-help="Открыть список готовых файлов">Экспорты</button>`:''}${j.status==='completed'&&j.source_id?`<button class="small-button" data-open-library="${j.source_id}">Медиатека</button>`:''}</div></div>${active?`<div class="job-progress"><span style="width:${Math.min(100,Math.max(0,Number(j.progress)||0))}%"></span></div>`:''}${j.error?`<div class="job-error">${escapeHtml(j.error)}</div>`:''}</div>`;
 }).join('');
}
function renderComponents(){
 const deps=appState.dependencies||{},data=appState.components||{};
 const busy=['running','checking'].includes(data.phase);
 $('#componentBusy').hidden=!busy;
 if(typeof activityRender==='function')activityRender();
 function status(id,text,ready){
  const node=$('#'+id);node.textContent=text;node.classList.toggle('ready',ready);
 }
 status('componentWhisperStatus',deps.faster_whisper?'Движок установлен':'Не установлен',!!deps.faster_whisper);
 status('componentOpenCVStatus',deps.opencv?'В комплекте · готов к работе':'Не установлен',!!deps.opencv);
 const qwen=data.qwen_models;
 const qwenReady=(qwen||[]).filter(n=>/^qwen[a-z0-9_.:-]*$/i.test(n));
 const prod=$('#productionQwen');
 if(prod)for(const name of qwenReady){
    if(![...prod.options].some(o=>o.value===name)){
       const option=document.createElement('option');option.value=name;option.textContent=name+' · установлена';prod.append(option);
    }
 }
 status('componentQwenStatus',qwen===null||qwen===undefined?(data.ollama_installed?'Ollama остановлена':'Ollama не установлена'):qwenReady.length>0?'Модель скачана · по требованию':data.ollama_installed?'Ollama установлена':'Ollama не установлена',qwenReady.length>0);
 status('componentBrowserStatus',appState.browser_capture?.chromium_installed?'Chromium готов':appState.browser_capture?.playwright_available?'Нужен Chromium':'Не установлен',!!appState.browser_capture?.chromium_installed);
 const whisperModels=data.whisper_models||[];
 $('#componentWhisperModels').textContent=whisperModels.length?'Скачаны: '+whisperModels.join(', '):'Скачанные модели пока не подтверждены.';
 $('#componentQwenModels').textContent=qwen?.length?'Локальные модели: '+qwen.join(', '):'';
 if(qwen?.length&&!stateUI.qwenDefaultChosen){
   const ready=qwenReady;
   if(ready.length){const selected=$('#componentQwenModel').value;
     const installerReady=ready.find(n=>[...$('#componentQwenModel').options].some(o=>o.value===n));
     if(!ready.includes(selected)&&installerReady)$('#componentQwenModel').value=installerReady;
     const prod=$('#productionQwen');if(prod&&!ready.includes(prod.value))prod.value=['qwen3.5:4b','qwen2.5:7b','qwen2.5:3b'].find(n=>ready.includes(n))||ready[0];stateUI.qwenDefaultChosen=true;}
 }
 if(whisperModels.length&&!stateUI.whisperDefaultChosen){
   const best=['base','small','tiny','medium'].find(n=>whisperModels.includes(n));
   if(best){if(!whisperModels.includes($('#componentWhisperModel').value))$('#componentWhisperModel').value=best;
     for(const id of ['productionWhisper','editorCaptionModel','batchWhisperModel']){const field=$('#'+id);if(field&&!whisperModels.includes(field.value)&&[...field.options].some(o=>o.value===best))field.value=best;}stateUI.whisperDefaultChosen=true;}
 }
 const compat=$('#productionCompatibility');if(compat)compat.textContent=deps.faster_whisper&&qwen?.length?'Whisper + Qwen доступны. Смысловой анализ по запросу.':deps.faster_whisper?'Whisper доступен: речь и субтитры. Qwen необязателен.':qwen?.length?'Qwen установлен. Для оценки диалогов нужен Whisper; обычный поиск и монтаж уже доступны.':'Аудио/визуальный поиск работает без моделей.';
 const selectedWhisper=$('#componentWhisperModel').value,selectedQwen=$('#componentQwenModel').value;
 const choices={whisper:selectedWhisper==='all'?['tiny','base','small'].every(x=>whisperModels.includes(x)):whisperModels.includes(selectedWhisper),qwen:!!qwen?.includes(selectedQwen),opencv:!!deps.opencv,browser:!!appState.browser_capture?.chromium_installed};
 $('#useWhisperModel').hidden=!choices.whisper||selectedWhisper==='all'; $('#useQwenModel').hidden=!choices.qwen;
 $$('[data-install-component]').forEach(button=>{
  const kind=button.dataset.installComponent,ready=choices[kind];
  button.disabled=busy||data.supported!==true||ready;
  button.textContent=ready?'Готово':busy&&data.current===kind?'Установка…':
   kind==='whisper'?(selectedWhisper==='all'?'Скачать комплект 3 моделей':deps.faster_whisper?'Скачать модель':'Установить и скачать модель'):
   kind==='qwen'?(qwen?'Скачать Qwen':data.ollama_installed?'Запустить Ollama и Qwen':'Установить Ollama и Qwen'):
   kind==='opencv'?'Установить OpenCV':'Установить Playwright и Chromium';
 });
 $('#componentCheck').disabled=busy;
 $('#componentProgressLabel').textContent=data.message||'Выберите компонент для установки.';
 const progress=$('#componentProgress');
 progress.hidden=!busy;
 if(busy&&Number.isFinite(data.progress))progress.value=Math.max(0,Math.min(100,data.progress));else progress.removeAttribute('value');
 $('#componentProgressHint').textContent=data.phase==='failed'?'Повторите установку после устранения ошибки.':
  data.supported===false?'Установка доступна в Windows-сборке Clipper.':
  busy?'Можно перейти в другой раздел. Установка продолжится.':'Установленные компоненты доступны в анализе и монтаже.';
 const log=$('#componentInstallLog');log.hidden=!data.log?.length;
 log.textContent=(data.log||[]).join('\n');
 $('#componentCoreStatus').innerHTML=[['FFmpeg',deps.ffmpeg],['FFprobe',deps.ffprobe],['yt-dlp',deps.yt_dlp]].map(([name,ok])=>`<div><span>${name}</span><span class="${ok?'ready':''}">${ok?'Готов':'Не найден'}</span></div>`).join('');
 $('#batchVisionInstall').hidden=!!deps.opencv;
 $('#batchWhisperInstall').hidden=!!deps.faster_whisper;
 $('#analysisComponentLinks').hidden=!!deps.faster_whisper&&qwenReady.length>0;
 $('#quickWhisperInstall').hidden=!!deps.faster_whisper;
}
let componentMonitor=0;
function watchComponent(){
 const id=++componentMonitor;
 let misses=0;
 async function poll(){
  if(id!==componentMonitor)return;
  const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),7000);
  try{
   const r=await api('/api/components/status',null,'GET',abort.signal);
   if(id!==componentMonitor)return;
   misses=0;appState.components=r.components;renderComponents();
   if(['running','checking'].includes(r.components.phase))setTimeout(poll,900);
   else refresh();
  }catch(error){
   if(id!==componentMonitor)return;
   if(++misses>=2)$('#componentProgressHint').textContent='Нет ответа от локального сервера установки. Проверяем связь…';
   setTimeout(poll,1600);
  }finally{clearTimeout(timer);}
 }
 setTimeout(poll,350);
}
async function startComponent(component){
 const model=component==='whisper'?$('#componentWhisperModel').value:component==='qwen'?$('#componentQwenModel').value:'';
 try{
  const result=await api('/api/components/install',{component,model});
  appState.components=result.components;renderComponents();
  watchComponent();
  await refresh();
 }catch(error){toast(error.message,true);}
}
function checkComponents(){
 stateUI.componentChecked=true;
 startComponent('check');
}
$('#componentCheck').addEventListener('click',checkComponents);
$('#useWhisperModel').addEventListener('click',()=>{
 $('#productionWhisper').value=$('#componentWhisperModel').value;$('#productionAnalysis').value='speech';
 switchPage('create');
});
$('#useQwenModel').addEventListener('click',()=>{
 $('#productionQwen').value=$('#componentQwenModel').value;$('#productionAnalysis').value='semantic';
 if(!appState.dependencies?.faster_whisper)toast('Без Whisper можно оценивать локальное видео с готовыми субтитрами SRT.');
 switchPage('create');
});
$('#componentWhisperModel').addEventListener('change',renderComponents);
$('#componentQwenModel').addEventListener('change',renderComponents);
$$('[data-install-component]').forEach(button=>button.addEventListener('click',()=>startComponent(button.dataset.installComponent)));

function renderDeps(){
 const d=appState.dependencies;
 $('#dependencyList').innerHTML=[['ffmpeg','FFmpeg','Монтаж и кодирование'],['ffprobe','FFprobe','Информация о видео'],['yt_dlp','yt-dlp','Скачивание VOD'],['faster_whisper','faster-whisper','Распознавание речи'],['opencv','OpenCV','Smart Reframing']].map(([id,label,sub])=>`<div class="dep-item"><span class="dep-light ${d[id]?'ok':''}"></span><b>${label} <small>· ${sub}</small></b><small>${d[id]?'Обнаружен':'Не установлен'}</small></div>`).join('');
}
function loadSettings(){
 const s=appState.settings;
 $('#studioAutoMin').value=s.short_min_s??30;
 $('#studioAutoMax').value=s.short_max_s??90;
 $('#studioAutoMinutes').value=s.long_target_min??30;
 paintTheme(s.theme||'dark');
 $('#settingOutput').value=s.output_dir||'';
 $('#settingShortMin').value=s.short_min_s??30;
 $('#settingShortMax').value=s.short_max_s??90;
 $('#settingLong').value=s.long_target_min??30;
 $('#settingGenre').value=s.default_genre||'auto';
 $('#settingAspect').value=s.default_aspect||'16:9';
 $('#settingFrame').value=s.default_framing||'contain';
 $('#addGenre').value=s.default_genre||'auto';
 $('#studioFraming').value=s.default_framing||'contain';
 $('#studioQuality').value=s.quality||'balanced';
 setAspect(s.default_aspect||'16:9');
}
function installFieldHelp(){
 const hints={
  productionAnalysis:'Звук и кадры не требуют моделей. Whisper анализирует речь, а Qwen дополнительно оценивает смысл эпизода.',
  productionGenre:'Профиль влияет на отбор событий: игры, разговоры или смешанный контент.',
  productionMinutes:'Целевая длительность длинного видео. Фактическая длительность зависит от количества найденных качественных моментов.',
  productionCount:'Максимальное число отдельных вертикальных клипов.',
  productionWhisper:'Модель распознавания речи. Tiny быстрее, Small и Medium требуют больше ресурсов.',
  productionQwen:'Локальная модель смысловой оценки. Модели устанавливаются в разделе AI.',
  productionScore:'Порог оценки кандидата, не вероятность удачного клипа.',
  productionQuality:'Баланс качества и скорости кодирования MP4.',
  wbExportAspect:'Соотношение сторон итогового монтажного проекта.',
  analysisSource:'Исходное видео, которое будет анализироваться. Добавляй и управляй файлами в разделе «Медиатека».',
  analysisBackend:'Выбирает сигналы анализа: распознанная речь, громкость, изменения кадров или локальная модель Ollama.',
  analysisWhisper:'Модель распознавания речи. tiny быстрее, medium обычно точнее, но требует больше ресурсов компьютера.',
  analysisLanguage:'Язык речи в видео. Автоопределение подходит, если язык неизвестен или меняется.',
  analysisOllama:'Локальная текстовая модель Ollama для дополнительной оценки текста. Например, qwen2.5:3b. Модель должна быть заранее загружена в Ollama.',
  analysisMin:'Минимальная длительность одного найденного эпизода в секундах. Слишком низкое значение создаёт много коротких кандидатов.',
  analysisMax:'Максимальная длительность одного найденного эпизода в секундах. Длинные фрагменты могут включать лишний контекст.',
  analysisLimit:'Сколько лучших кандидатов сохранить и показать. Для видео на 30–60 минут начни с 15–25, чтобы не получить огромный список.',
  analysisFrameInterval:'Как часто брать кадры для анализа видеоряда. Меньший интервал даёт больше кадров и увеличивает время анализа.',
  analysisVisionModel:'Локальная визуально-языковая модель, запускаемая через Ollama. Например, llava:7b (семейство LLaVA на базе LLaMA). Она оценивает несколько кадров выбранного момента, а не весь ролик.',
  analysisVisionLimit:'Сколько верхних кандидатов отправить на визуальную проверку. Это не число найденных моментов; максимум 30 сцен.',
  localAutoMinutes:'Целевая длительность итоговой длинной нарезки. Если качественных сцен недостаточно, ролик может получиться короче.',
  localAutoCount:'Сколько коротких клипов дополнительно собрать.',
  localAutoScore:'Нижний порог предварительной оценки для автоматического отбора. Более высокий порог оставляет меньше сцен.',
  localAutoShortMax:'Максимальная длина одного короткого клипа в секундах.',
  localFactoryMode:'Алгоритм отбора сцен для длинной компиляции. Reverse сначала подбирает сцены под целевую длительность.',
  localAssembly:'Способ сборки итогового видео. Автоматический режим пробует быстрый проход и использует совместимый резервный способ при необходимости.',
  directorOrder:'Хронологически сохраняет порядок событий в исходнике. По рейтингу ставит самые высоко оценённые моменты первыми.',
  directorMax:'Жёсткое ограничение количества сцен в монтажном плане.',
  directorShort:'Сколько отдельных Shorts добавить в пакетный экспорт.',
  directorShortAspect:'Соотношение сторон для коротких клипов. 9:16 подходит для Shorts, Reels и TikTok.',
  directorFactoryMode:'Алгоритм, который выбирает сцены для длинной нарезки.',
  directorAssemblyMode:'Способ технической сборки монтажного плана.',
  directorReview:'Локальная Ollama может дополнительно проверить текст сцен. Без неё оценка остаётся эвристической.',
  compileMinutes:'Целевая длительность длинной нарезки в минутах.',
  compileScore:'Минимальный предварительный балл сцены, которую разрешено включить в длинную нарезку.',
  compileAspect:'Формат кадра итоговой длинной нарезки.',
  highlightSort:'Сортировка списка найденных эпизодов. По времени показывает ход событий; по рейтингу выводит сильнейшие оценки первыми.',
  highlightWindow:'Фильтр по десятиминутным отрезкам исходного видео.'
 };
 Object.assign(hints,{
  quickSource:'Выбрать Twitch VOD из медиатеки.',
  quickStartScan:'Начать поиск в выбранном диапазоне Twitch VOD.',
  quickSelectTop:'Отметить десять моментов с самым высоким рейтингом.',
  quickClearSelection:'Снять отметки со всех найденных моментов.',
  studioAutoSource:'Выбрать локальный файл или полностью скачанный Twitch VOD.',
  studioAutoAnalysis:'Авто сопоставляет изменения звука и кадра. Whisper добавляет распознавание речи.',
  studioAutoStart:'Найти моменты и собрать выбранный формат MP4. Ход обработки появится в задачах.',
  studioReviewMoments:'Открыть анализ этого видео и проверить найденные моменты.',
  studioOpenEditor:'Открыть выбранное видео на монтажном столе.',
  reviewSource:'Выбрать материал для предпросмотра, обрезки и монтажа.',
  editorAnalyzeSource:'Перейти к анализу текущего исходника. Текущий монтаж сохранится в рабочем окне.',
  timelineAdd:'Вставить диапазон «От — До» после последнего клипа активной дорожки.',
  timelineImport:'Добавить найденные моменты подряд на активную дорожку.',
  timelineRender:'Поставить весь монтаж в очередь экспорта MP4.',
  timelineSave:'Сохранить дорожки, порядок клипов и настройки в монтажный план.',
  timelineLoad:'Загрузить сохранённый план для выбранного исходника.',
  timelineClear:'Убрать все клипы с монтажной шкалы. Действие можно отменить.',
  timelineClipApply:'Применить введённые границы к выбранному клипу.',
  timelineClipTransition:'Эффект на входе в выбранный видеоклип. Плавное появление учитывается при просмотре и экспорте.',
  timelineClipTransitionDuration:'Сколько секунд занимает плавное появление клипа.',
  timelinePreviewFirst:'Воспроизвести монтаж с курсора · Пробел в режиме монтажа.',
  timelineExtractAudio:'Вынести звук выделенного видео на отдельную аудиодорожку в тот же таймкод.',
  timelineAddVideoTrack:'Добавить видеослой. Нижняя строка видео рисуется поверх верхних.',
  timelineAddAudioTrack:'Добавить независимую аудиодорожку.',
  timelineAddEffectsTrack:'Добавить дорожку масок, действующих на итоговый кадр.',
  timelineSnap:'Привязка к кадрам и ближайшим границам клипа. Alt во время перетаскивания пропускает границы.',
  reviewStart:'Точка входа во фрагмент в секундах от начала выбранного файла.',
  reviewEnd:'Точка выхода из фрагмента в секундах от начала выбранного файла.',
  markReviewStart:'Поставить начало фрагмента по текущему кадру исходника.',
  markReviewEnd:'Поставить конец фрагмента по текущему кадру исходника.',
  editorTimelineDivider:'Потяни вверх или вниз, чтобы изменить высоту шкалы. Стрелки вверх и вниз работают с клавиатуры.',
  quickAddVod:'Добавить ссылку Twitch и получить длительность VOD.',
  quickRefineSelected:'Проверить речь и кадры только в отмеченных эпизодах.',
  quickExportSelected:'Скачать выбранные участки Twitch и экспортировать готовые Shorts.',
  startAnalysis:'Запустить анализ с указанным методом и ограничениями.',
  localAutoCheck:'Проверить входной файл, компоненты и параметры полного цикла.',
  localAutoStart:'Запустить анализ и автоматическую сборку для локального видео.',
  generatePlan:'Составить монтажный план по найденным моментам.',
  startBatch:'Экспортировать длинную нарезку и заданное количество коротких клипов.',
  compileVideo:'Собрать длинную компиляцию из выбранных моментов.',
  addVod:'Добавить Twitch VOD в медиатеку.',
  addLocalPath:'Добавить существующий локальный файл по указанному пути.',
  startExport:'Экспортировать один отрезок файла в выбранном формате.',
  editorPreviewFit:'Сбросить масштаб предпросмотра.',
  downloadSection:'Скачать выбранный диапазон Twitch в исходном качестве.',
  editorAIMomentRefresh:'Повторно загрузить список сохранённых моментов для этого файла.',
  timelineClipDuplicate:'Создать копию выделенного клипа.',
  timelineClipRemove:'Удалить выделенный клип и сохранить остальные позиции.',
  editorTransformReset:'Сбросить масштаб и положение кадра.',
  editorMaskAdd:'Добавить новую область эффекта на кадре.',
  editorMaskDelete:'Удалить текущую маску.',
  blurKeyframeAdd:'Сохранить положение и размер маски в текущей точке времени.',
  blurKeyframeReset:'Удалить ключевые кадры текущей маски.',
  saveReviewEdit:'Экспортировать выбранный диапазон с текущим оформлением.',
  loadVodInfo:'Получить длительность и сведения об удалённой записи Twitch.',
  startRemoteAuto:'Запустить анализ удалённого VOD.',
  batchLoadDuration:'Получить длительность выбранного видео.',
  batchSelectWebcam:'Выделить область вебкамеры на кадре.',
  batchSmartScan:'Выполнить анализ положения лица средствами OpenCV.',
  batchApplyWebcamSuggestion:'Применить найденную область вебкамеры.',
  batchStart:'Разделить запись на части и выполнить экспорт.',
  subtitleAddCue:'Добавить новую строку субтитров.',
  subtitleSave:'Сохранить исправленные таймкоды и текст в SRT.',
  subtitleApply:'Пересобрать MP4 с обновлёнными субтитрами.',
  monologueStart:'Найти длинные речевые фрагменты в указанном источнике.',
  monologueRefresh:'Обновить результаты поиска монологов.',
  liveStart:'Открыть управляемый захват прямого эфира.',
  liveOpenExtension:'Открыть панель управления захватом.',
  liveStop:'Остановить текущую сессию захвата.',
  liveAddMarker:'Отметить интересное событие с заданным контекстом до и после.',
  liveSelectChat:'Выделить область чата для считывания.',
  liveClearChat:'Сбросить выбранную область чата.',
  liveAttachVod:'Связать завершённую сессию захвата с записью Twitch.',
  liveAlignVod:'Согласовать временную шкалу с записью Twitch.',
  liveRecoverVod:'Скачать фрагменты VOD по отмеченным событиям.',
  checkSystem:'Повторно проверить доступность FFmpeg и дополнительных компонентов.',
  saveSettings:'Сохранить настройки приложения.',

 });
 const nav={
  'quick-scan':'Найти моменты в Twitch VOD и собрать клипы.',
  sources:'Импортировать, скачать и открыть исходные видео.',
  jobs:'Посмотреть ход анализа, скачивания и экспорта.',
  highlights:'Настроить анализ и просмотреть найденные моменты.',
  review:'Открыть предпросмотр, инспектор клипа и многодорожечный монтаж.',
  studio:'Найти моменты и автоматически собрать короткие клипы или длинную нарезку.',
  'batch-studio':'Разделить запись на последовательные части и экспортировать их.',
  subtitles:'Отредактировать распознанный текст и время субтитров.',
  'live-scout':'Отметить моменты во время прямого эфира.',
  monologues:'Просмотреть найденные речевые отрывки.',
  settings:'Проверить компоненты и изменить параметры по умолчанию.',
 };
 for(const [id,message] of Object.entries(hints)){
  const input=document.getElementById(id);
  if(input)input.dataset.help=message;
  const label=document.querySelector(`label[for="${id}"]`)||input?.closest('label');
  if(label)label.dataset.help=message;
 }
 $$('[data-page]').forEach(el=>{el.dataset.help ||=nav[el.dataset.page];});
 $$('[data-inspector-tab]').forEach(el=>{
  el.dataset.help={clip:'Обрезка и параметры выбранного клипа.',frame:'Кадрирование, положение, масштаб и фон.',audio:'Громкость, звук исходника и отдельная аудиодорожка.',masks:'Локальные маски, размытие и ключевые кадры.',webcam:'Выделение веб-камеры, перенос и размер.',captions:'Распознавание речи монтажа, редактирование и импорт SRT.',export:'Настройки экспорта отдельного отрезка.'}[el.dataset.inspectorTab];
 });
 const dynamicHelp={
  download:'Скачать VOD целиком на диск.', 'open-results':'Перейти к найденным моментам этого исходника.',
  'open-library':'Показать исходник в медиатеке.', 'open-timeline-source':'Открыть текущий исходник в монтаже.',
  'preview-clip':'Просмотреть найденный эпизод.', 'timeline-clip':'Добавить эпизод в монтаж.',
  'export-clip':'Экспортировать именно этот эпизод.', 'open-dir':'Открыть папку с файлами в проводнике.',
  play:'Посмотреть готовый видеофайл.', review:'Редактировать выбранный файл.', retry:'Повторить задачу с прежними настройками.',
  cancel:'Остановить текущую задачу.', 'subtitle-editor':'Открыть субтитры этого видео для редактирования.',
 };
 const dynamicSelector=Object.keys(dynamicHelp).map(name=>'[data-'+name+']').join(',');
 const tooltip=$('#fieldHelpTooltip'),selector='[data-help],[title],'+dynamicSelector;
 let anchor=null,timer=0;
 function hideHelp(){
  clearTimeout(timer);
  if(anchor?.getAttribute('aria-describedby')===tooltip.id)anchor.removeAttribute('aria-describedby');
  anchor=null;
  tooltip.hidden=true;
 }
 function queueHelp(element,delay){
  if(!element){hideHelp();return;}
  if(element===anchor)return;
  hideHelp();
  const nativeTitle=element.getAttribute('title');
  if(nativeTitle){element.dataset.help ||= nativeTitle;element.removeAttribute('title');}
  const action=Object.keys(dynamicHelp).find(key=>element.hasAttribute('data-'+key));
  const message=element.dataset.help||dynamicHelp[action];
  if(!message)return;
  anchor=element;
  timer=setTimeout(()=>{
   if(!element.isConnected)return hideHelp();
   tooltip.textContent=message;
   tooltip.hidden=false;
   if(!element.hasAttribute('aria-describedby'))element.setAttribute('aria-describedby',tooltip.id);
   const target=element.getBoundingClientRect(),width=tooltip.offsetWidth,height=tooltip.offsetHeight;
   tooltip.style.left=Math.max(8,Math.min(target.left,innerWidth-width-8))+'px';
   tooltip.style.top=Math.max(8,Math.min(innerHeight-height-8,target.bottom+8))+'px';
   if(target.bottom+height+8>innerHeight&&target.top-height-8>=8)tooltip.style.top=(target.top-height-8)+'px';
  },delay);
 }
 document.addEventListener('pointerover',event=>queueHelp(event.target.closest(selector),320));
 document.addEventListener('pointerout',event=>{if(anchor?.contains(event.target)&&!(event.relatedTarget instanceof Node&&anchor.contains(event.relatedTarget)))hideHelp();});
 document.addEventListener('focusin',event=>queueHelp(event.target.closest(selector),520));
 document.addEventListener('focusout',hideHelp);
 document.addEventListener('pointerdown',hideHelp,true);
 document.addEventListener('keydown',event=>{if(event.key==='Escape')hideHelp();},true);
 window.addEventListener('scroll',hideHelp,{capture:true});
 window.addEventListener('resize',hideHelp);
}
let refreshRequest;
function refresh(){
 if(!refreshRequest)refreshRequest=refreshState().finally(()=>{refreshRequest=null;});
 return refreshRequest;
}
async function pollWithDeadline(path,ms=6500){
 const controller=new AbortController();
 const timer=setTimeout(()=>controller.abort(),ms);
 try{return await api(path,null,'GET',controller.signal);}
 finally{clearTimeout(timer);}
}
let jobProgressRequest=false, jobProgressRows=null, jobProgressAt=0;
function mergeJobProgress(rows,extras=appState.jobs){
 const byId=new Map(extras.map(j=>[j.id,j]));
 return rows.map(j=>({...byId.get(j.id),...j}));
}
async function pollJobProgress(){
 if(jobProgressRequest)return;
 jobProgressRequest=true;
 try{
   const response=await pollWithDeadline('/api/jobs/progress',3500);
   const previous=JSON.stringify(appState.jobs);
   jobProgressRows=response.jobs||[];
   jobProgressAt=Date.now();
   appState.jobs=mergeJobProgress(jobProgressRows);
   if(typeof activityRender==='function')activityRender(true);
   if(typeof wbUpdateExportProgress==='function')wbUpdateExportProgress();
   if(previous!==JSON.stringify(appState.jobs)){
     // The production card is independent of the full jobs/editor view.
     if(stateUI.page==='create'&&typeof productionRenderResults==='function'){
       try{productionRenderResults();}catch(err){console.warn('Production status rendering:',err);}
     }
     try{renderJobs();}catch(err){console.warn('Job list status rendering:',err);}
     if(typeof pollEditorCaptionJob==='function')pollEditorCaptionJob().catch(err=>console.warn('Caption status:',err));
   }
 }catch(err){
   // An unreachable engine must not look like a healthy 2% card indefinitely.
   if(appState.jobs.some(j=>j.status==='running')&&Date.now()-jobProgressAt>10000){
      $('#serverStatus').textContent='Нет свежих данных о задаче';
      $('#serverDot').style.background='#fb8792';
   }
 }finally{jobProgressRequest=false;if(typeof activityRender==='function')activityRender();}
}
async function refreshState(){
 const stateStarted=Date.now();
 try{
  let r;
  try{r=await pollWithDeadline('/api/state');}
  catch(err){
   // Nonessential component/browser status must not freeze the job card.
   const jobs=await pollWithDeadline('/api/jobs/status',3000);
   appState={...appState,...jobs,jobs:jobProgressRows&&jobProgressAt>=stateStarted?mergeJobProgress(jobProgressRows,jobs.jobs||[]):jobs.jobs};
   if(typeof activityRender==='function')activityRender(true);
   if(typeof wbUpdateExportProgress==='function')wbUpdateExportProgress();
   if(typeof renderProduction==='function')renderProduction();
   renderJobs();renderExports();
   $('#serverStatus').textContent='Обработка работает · обновление статуса';
   return;
  }
  if(jobProgressRows&&jobProgressAt>=stateStarted)r.jobs=mergeJobProgress(jobProgressRows,r.jobs||[]);
  appState=r;
  if(typeof activityRender==='function')activityRender(true);
  if(typeof wbUpdateExportProgress==='function')wbUpdateExportProgress();
  // Job progress is rendered before optional editor/component refreshes.
  if(typeof renderProduction==='function')renderProduction();
  const src=JSON.stringify(r.sources), jobs=JSON.stringify(r.jobs);
  if(src!==stateUI.lastSources){renderSources();renderStudio();renderQuickSources();if(stateUI.page==='batch-studio')renderBatchSources();stateUI.lastSources=src;}
  if(stateUI.page==='quick-scan'&&stateUI.quickPresetSource!==stateUI.quickSource){stateUI.quickPresetSource=stateUI.quickSource;loadExportPresets('quickExport',stateUI.quickSource,true);}
  if(stateUI.page==='batch-studio'&&stateUI.batchPresetSource!==stateUI.batchSource){stateUI.batchPresetSource=stateUI.batchSource;loadExportPresets('batch',stateUI.batchSource,true);}
  const exps=JSON.stringify(r.exports||[]);
  if(jobs!==stateUI.lastJobs||exps!==stateUI.lastExports){renderJobs();renderExports();if(stateUI.page==='subtitles')renderSubtitleExports();stateUI.lastJobs=jobs;stateUI.lastExports=exps;}
  if(stateUI.page==='review' && (src!==stateUI.reviewLastSrc || jobs!==stateUI.reviewLastJobs || exps!==stateUI.reviewLastExports)){renderReviewSources();stateUI.reviewLastSrc=src;stateUI.reviewLastJobs=jobs;stateUI.reviewLastExports=exps;}
  if(stateUI.page==='monologues'){
    const signature=(stateUI.monologueSource||'')+':'+r.jobs.filter(j=>['monologues','analyze','remote_auto','local_auto'].includes(j.kind)&&j.source_id===stateUI.monologueSource).map(j=>j.status+j.updated_at).join('|');
    if(signature!==stateUI.reviewQueueKey){stateUI.reviewQueueKey=signature;loadReviewQueue();}
  }
  if(stateUI.page==='highlights'){
    const check=(stateUI.highlightSource||'')+':'+r.jobs.filter(j=>['analyze','director','remote_auto','local_auto'].includes(j.kind)&&j.source_id===stateUI.highlightSource).map(j=>j.status+j.updated_at).join('|');
    if(check!==stateUI.highlightKey){stateUI.highlightKey=check;loadHighlights();}
  }
  renderStats();renderDeps();renderComponents();pollEditorCaptionJob();if(typeof renderProduction==='function')renderProduction();
  if(typeof wbRefresh==='function')wbRefresh();
  if(stateUI.page==='batch-studio'){batchUpdateSmartAvailability();batchUpdateSummary();}
  if(stateUI.page==='studio')updateStudioAuto();
  // Slow analysis/preview requests cannot keep the primary refresh lock.
  if(stateUI.page==='live-scout')loadLiveScout(true).catch(()=>{});
  if(stateUI.page==='quick-scan')refreshQuickScan(r.jobs||[]).catch(()=>{});
  if(!stateUI.initializedSettings){loadSettings();stateUI.initializedSettings=true;}
  if(!stateUI.themeSaving&&r.settings.theme&&r.settings.theme!==document.documentElement.dataset.theme)paintTheme(r.settings.theme);
  $('#serverStatus').textContent='Приложение работает';$('#serverDot').style.background='#48d6a2';
 }catch(err){$('#serverStatus').textContent='Нет связи с сервером';$('#serverDot').style.background='#fb8792';}

}
function setAspect(ratio){stateUI.aspect=ratio;$$('.aspect-btn').forEach(b=>b.classList.toggle('selected',b.dataset.aspect===ratio));}
async function doAction(f,payload,success){try{await api(f,payload);if(success)toast(success);await refresh();}catch(e){toast(e.message,true);}}
function sendFile(file){
 if(!file)return;
 const accepted=['.mp4','.mkv','.mov','.webm','.avi','.m4v','.ts','.flv'];
 if(!accepted.some(ext=>file.name.toLowerCase().endsWith(ext)))return toast('Выбери видео MP4, MKV, MOV, WebM, AVI, TS или FLV.',true);
 const activity=typeof activityBegin==='function'?activityBegin({title:'Импорт видео',detail:file.name,stage:'Передача файла',page:'sources',anchor:'uploadBar',progress:0}):null;
 const xhr=new XMLHttpRequest();
 xhr.open('POST','/api/sources/upload');xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.setRequestHeader('X-Filename',encodeURIComponent(file.name));xhr.setRequestHeader('X-Genre',$('#addGenre').value);
 $('#uploadBar').classList.remove('hidden');$('#uploadBarFill').style.width='0%';
 xhr.upload.onprogress=e=>{if(e.lengthComputable){const percent=Math.round(e.loaded/e.total*100);$('#uploadBarFill').style.width=percent+'%';if(activity)activityUpdate(activity,{progress:percent});}};
 xhr.upload.onload=()=>{if(activity)activityUpdate(activity,{progress:null,stage:'Проверка и добавление файла'});};
 xhr.onloadend=()=>{if(activity)activityEnd(activity);};
 xhr.onload=async()=>{ $('#uploadBar').classList.add('hidden');let out={};try{out=JSON.parse(xhr.responseText);}catch{} if(xhr.status>=200&&xhr.status<300&&out.ok){toast('Видео добавлено в библиотеку.');await refresh();if(stateUI.page==='create'&&out.source)selectProductionSource(out.source.id);}else toast(out.error||'Ошибка загрузки файла.',true); };
 xhr.onerror=()=>{$('#uploadBar').classList.add('hidden');toast('Соединение при импорте прервалось.',true);};
 xhr.send(file);
}
function playJob(id){const modal=$('#playerModal'), video=$('#previewPlayer');$('#playerModalTitle').textContent='Просмотр готового MP4';$('#playerModalHint').textContent='Готовый экспорт. Проверь качество, звук и границы перед публикацией.';video.src=`/api/jobs/${id}/video`;modal.classList.remove('hidden');video.play().catch(()=>{});}
function closePlayer(){const m=$('#playerModal'),v=$('#previewPlayer');v.pause();v.removeAttribute('src');v.load();m.classList.add('hidden');}

function openHighlightPreview(id){
 const clip=stateUI.highlightData.find(x=>x.id===id);
 const source=sourceMap(stateUI.highlightSource);
 if(!clip||!source)return toast('Момент или источник не найден.',true);
 if(source.kind==='vod'&&!source.local_path){
   const match=/\/videos\/(\d+)/.exec(source.original||'');
   if(!match)return toast('Не удалось определить ID Twitch VOD.',true);
   const sec=Math.max(0,Math.floor(Number(clip.start)||0));
   const h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60;
   const at=`${h?h+'h':''}${m?m+'m':''}${s}s`;
   $('#quickPreviewTitle').textContent=clip.title||'Предпросмотр момента';
   $('#quickPreviewTime').textContent=`${dur(clip.start)} – ${dur(clip.end)}`;
   $('#quickPreviewFrame').src='https://player.twitch.tv/?video=v'+match[1]+'&time='+encodeURIComponent(at)+'&parent='+encodeURIComponent(location.hostname)+'&autoplay=false';
   $('#quickPreviewModal').classList.remove('hidden');
   return;
 }
 const modal=$('#playerModal'),video=$('#previewPlayer');
 video.pause();video.removeAttribute('src');video.load();
 $('#playerModalTitle').textContent=`Момент ${dur(clip.start)} – ${dur(clip.end)}`;
 $('#playerModalHint').textContent='Предпросмотр исходного фрагмента. Первый запуск может занять несколько секунд: программа готовит браузерную MP4-копию, исходник не меняется.';
 video.src=`/api/highlights/${id}/preview`;
 modal.classList.remove('hidden');
 video.load();
 video.play().catch(()=>{});
}
function sendHighlightToTimeline(id){
 const clip=stateUI.highlightData.find(x=>x.id===id);
 const source=sourceMap(stateUI.highlightSource);
 if(!clip||!source)return toast('Момент или источник не найден.',true);
 if(!source.local_path)return toast('Для монтажной дорожки сначала скачай Twitch VOD в медиатеку.',true);
 stateUI.reviewSelected='s:'+source.id;
 switchPage('review');
 try{
  appendAnalyzedClip(clip,source);
  toast('Момент добавлен в монтажную дорожку.');
 }catch(error){toast(error.message,true);}
}
document.addEventListener('click',async e=>{
 const component=e.target.closest('[data-components]');if(component){
  switchPage('components');$('#component-'+component.dataset.components)?.scrollIntoView({block:'nearest',behavior:'smooth'});return;
 }
 const page=e.target.closest('[data-page]');if(page){switchPage(page.dataset.page);return;}
 const batchResult=e.target.closest('[data-batch-result]');if(batchResult){
  try{
   const [type,id]=batchResult.dataset.batchResult.split(':');
   const {source}=await api('/api/sources/from-result',{kind:type==='e'?'export':'job',id});
   appState.sources=[source,...appState.sources.filter(item=>item.id!==source.id)];
   openBatchSource(source.id);
  }catch(error){toast(error.message,true);}
  return;
 }
 const tools=$('#workspaceTools');
 if(tools.open&&!tools.contains(e.target))tools.open=false;
 const openResults=e.target.closest('[data-open-results]');if(openResults){stateUI.highlightSource=openResults.dataset.openResults;switchPage('highlights');return;}
 const openLibrary=e.target.closest('[data-open-library]');if(openLibrary){switchPage('sources');const row=document.querySelector(`[data-source-row="${openLibrary.dataset.openLibrary}"]`);row?.scrollIntoView({behavior:'smooth',block:'center'});row?.classList.add('source-row-focus');return;}
 const openTimeline=e.target.closest('[data-open-timeline-source]');if(openTimeline){const source=sourceMap(stateUI.highlightSource);if(!source)return toast('Сначала выбери видео для анализа.',true);if(!source.local_path)return toast('Сначала скачай VOD в медиатеку.',true);stateUI.reviewSelected='s:'+source.id;switchPage('review');return;}
 const previewClip=e.target.closest('[data-preview-clip]');if(previewClip){openHighlightPreview(previewClip.dataset.previewClip);return;}
 const timelineClip=e.target.closest('[data-timeline-clip]');if(timelineClip){sendHighlightToTimeline(timelineClip.dataset.timelineClip);return;}
 const aspect=e.target.closest('[data-aspect]');if(aspect){setAspect(aspect.dataset.aspect);return;}
 const download=e.target.closest('[data-download]');if(download)return doAction('/api/jobs/download',{source_id:download.dataset.download},'Загрузка добавлена в очередь.');
 const remove=e.target.closest('[data-delete]');if(remove){if(!confirm('Убрать источник из библиотеки? Исходный файл останется на диске.'))return;try{await api('/api/sources/'+remove.dataset.delete,null,'DELETE');toast('Источник удалён из библиотеки.');await refresh();}catch(err){toast(err.message,true);}return;}
 const autoSource=e.target.closest('[data-auto-source]');if(autoSource){if(typeof selectProductionSource==='function'){selectProductionSource(autoSource.dataset.autoSource);switchPage('create');}else {stateUI.studioAutoSource=autoSource.dataset.autoSource;switchPage('studio');}return;}
 const analyze=e.target.closest('[data-analyze]');if(analyze){stateUI.highlightSource=analyze.dataset.analyze;switchPage('highlights');return;}
 const clip=e.target.closest('[data-export-clip]');if(clip){
  const currentSource=sourceMap(stateUI.highlightSource);
  if(currentSource?.kind==='vod'&&!currentSource.local_path){
    const hit=stateUI.highlightData.find(x=>x.id===clip.dataset.exportClip);
    if(!hit)return toast('Фрагмент не найден.',true);
    return doAction('/api/jobs/section',{source_id:currentSource.id,start:hit.start,end:hit.end},'Выбранный VOD-фрагмент загружается в исходном качестве.');
  }
  return doAction('/api/jobs/highlight',{source_id:stateUI.highlightSource,highlight_id:clip.dataset.exportClip,
    aspect:$('#compileAspect').value,framing:$('#studioFraming').value,quality:$('#studioQuality').value},'Клип поставлен в очередь.');
 }
 const studio=e.target.closest('[data-studio]');if(studio){stateUI.selected=studio.dataset.studio;switchPage('studio');$('.manual-export-drawer').open=true;return;}
 const retry=e.target.closest('[data-retry]');if(retry)return doAction('/api/jobs/retry',{job_id:retry.dataset.retry},'Задача повторно поставлена в очередь.');
 const cancel=e.target.closest('[data-cancel]');if(cancel)return doAction('/api/jobs/cancel',{job_id:cancel.dataset.cancel},'Задача отменяется.');
 const play=e.target.closest('[data-play]');if(play){playJob(play.dataset.play);return;}
 const external=e.target.closest('[data-play-url]');if(external){const modal=$('#playerModal'),video=$('#previewPlayer');video.src=external.dataset.playUrl;modal.classList.remove('hidden');video.play().catch(()=>{});return;}
 const subtitleEditor=e.target.closest('[data-subtitle-editor]');if(subtitleEditor){stateUI.subtitleExportId=subtitleEditor.dataset.subtitleEditor;switchPage('subtitles');return;}
 const review=e.target.closest('[data-review]');if(review){await chooseReviewMaterial(review.dataset.review);switchPage('review');return;}
 const folder=e.target.closest('[data-open-dir]');if(folder)return doAction('/api/open-dir',{kind:folder.dataset.openDir});
});
// Live Scout controls: keep the browser's capture picker inside a real user gesture.
$('#liveStart').addEventListener('click',liveStart);
$('#liveOpenExtension').addEventListener('click',async()=>{
 try{
  $('#liveOpenExtension').disabled=true;
  await api('/api/live-scout/browser/control-panel',{});
  toast('Панель управления Live Scout открыта в Chromium.');
 }catch(e){toast(e.message||'Не удалось открыть панель управления.',true);}
 finally{$('#liveOpenExtension').disabled=false;}
});
$('#liveStop').addEventListener('click',()=>liveStop(false));
$('#liveSelectChat').addEventListener('click',()=>{
 if(liveScout.stream)return liveSelectChat();
 toast('Открой панель управления Live Scout и нажми «Выделить область чата».');
});
$('#liveClearChat').addEventListener('click',()=>{
 if(liveScout.stream){liveScout.chatRect=null;liveScout.dragCurrent=null;liveScout.selecting=false;$('#liveOverlay').classList.remove('selecting');liveDrawOverlay();$('#liveChatRegionHint').textContent='Область чата сброшена. Можно выделить её заново.';return;}
 toast('Чтобы сбросить область, открой панель управления Live Scout и нажми «Сбросить область чата».');
});
$('#liveLegacyStart').addEventListener('click',liveStartLegacy);
$('#liveOverlay').addEventListener('pointerdown',liveOverlayDown);
$('#liveOverlay').addEventListener('pointermove',liveOverlayMove);
$('#liveOverlay').addEventListener('pointerup',liveOverlayUp);
$('#liveOverlay').addEventListener('pointercancel',liveOverlayUp);
window.addEventListener('resize',()=>{if(liveScout.video?.videoWidth)liveResizeOverlay();});
async function addLiveMarker(){
 try{
  if(!liveScout.sessionId||!liveScout.sessionActive)throw Error('Сначала запусти захват Live Scout.');
  const pre=Number($('#liveMarkerPre').value),post=Number($('#liveMarkerPost').value);
  if(!Number.isFinite(pre)||pre<0||pre>120||!Number.isFinite(post)||post<0||post>120)throw Error('Контекст до/после должен быть от 0 до 120 секунд.');
  const button=$('#liveAddMarker');button.disabled=true;
  const result=await api('/api/live-scout/marker',{session_id:liveScout.sessionId,note:$('#liveMarkerNote').value.trim(),pre_roll_seconds:pre,post_roll_seconds:post});
  $('#liveMarkerNote').value='';
  $('#liveMarkerStatus').textContent=`Момент отмечен на ${liveTime(result.event.evidence.marker_elapsed)} · контекст −${pre}с / +${post}с.`;
  toast('Ручная отметка сохранена и попадёт в восстановление VOD.');
  await loadLiveScout(true);
 }catch(e){$('#liveMarkerStatus').textContent=e.message;toast(e.message,true);}
 finally{$('#liveAddMarker').disabled=!liveScout.sessionActive||liveScout.telemetryHealth!=='healthy';}
}
$('#liveAddMarker').addEventListener('click',addLiveMarker);
window.addEventListener('keydown',e=>{
 if(e.key.toLowerCase()!=='m'||e.repeat||e.ctrlKey||e.altKey||e.metaKey||stateUI.page!=='live-scout')return;
 const target=e.target;
 if(target&&(['INPUT','TEXTAREA','SELECT'].includes(target.tagName)||target.isContentEditable))return;
 if(!$('#liveAddMarker').disabled){e.preventDefault();addLiveMarker();}
});

$('#liveAttachVod').addEventListener('click',async()=>{
 try{
  if(!liveScout.sessionId)throw Error('Сначала запусти Live Scout.');
  const url=$('#liveVodUrl').value.trim();if(!url)throw Error('Вставь ссылку на архивный Twitch VOD.');
  const r=await api('/api/live-scout/vod',{session_id:liveScout.sessionId,url});
  liveScout.alignmentPreview=null;$('#liveRecoverySummary').textContent='VOD привязан к сессии и добавлен в библиотеку источников.';
  $('#liveAlignVod').disabled=false;$('#liveRecoverVod').disabled=true;
  toast('Архивный VOD привязан. Теперь сопоставь таймкоды.');await refresh();await loadLiveScout(true);
 }catch(err){toast(err.message,true);}
});
function liveRecoveryOptions(){
 const delay=Number($('#livePlaybackDelay').value),score=Number($('#liveMinScore').value),budget=Number($('#liveTargetMinutes').value);
 if(!Number.isFinite(delay)||delay<0||delay>180)throw Error('Задержка плеера должна быть от 0 до 180 секунд.');
 if(!Number.isFinite(score)||score<0||score>100)throw Error('Минимальный балл должен быть от 0 до 100.');
 if(!Number.isInteger(budget)||budget<60||budget>21600)throw Error('Целевая длительность должна быть от 1 до 360 минут.');
 const manualText=$('#liveManualOffset').value.trim();
 const options={session_id:liveScout.sessionId,playback_delay_seconds:delay,min_score:score,max_total_seconds:budget,max_segments:100};
 if(manualText!==''){const manual=Number(manualText);if(!Number.isFinite(manual)||manual<0)throw Error('Ручной offset должен быть неотрицательным числом секунд.');options.manual_offset_seconds=manual;}
 return options;
}
$('#liveAlignVod').addEventListener('click',async()=>{
 try{
  const options=liveRecoveryOptions();const r=await api('/api/live-scout/align',options);
  liveScout.alignmentPreview=r;$('#liveRecoverVod').disabled=!(r.ranges||[]).length;
  const a=r.alignment||{},m=r.summary||{};
  $('#liveVodStatus').textContent=a.mode==='manual'?'Используется ручное смещение.':'Используется оценка по Twitch VOD timestamp и задержке плеера.';
  $('#liveRecoverySummary').textContent=`Offset: ${liveTime(a.offset_seconds)} · ${m.count||0} диапазонов · ${(Number(m.duration_seconds||0)/60).toFixed(1)} мин материала к загрузке из ${(Number(m.vod_duration_seconds||0)/60).toFixed(1)} мин VOD. ${a.note||''}`;
  toast((m.count||0)+' диапазонов готовы к выборочной загрузке.');
 }catch(err){toast(err.message,true);$('#liveRecoverySummary').textContent=err.message;}
});
$('#liveFingerprintAlign').addEventListener('click',async()=>{
 try{
  if(!liveScout.sessionId)throw Error('Сначала выбери сохранённую сессию Live Scout.');
  const radius=Number($('#liveFingerprintRadius').value);
  if(![60,120,180,300].includes(radius))throw Error('Выбери радиус поиска от 60 до 300 секунд.');
  $('#liveFingerprintAlign').disabled=true;
  $('#liveFingerprintStatus').textContent='Ставлю поиск аудиосовпадений в очередь…';
  const r=await api('/api/live-scout/fingerprint-align',{session_id:liveScout.sessionId,radius_seconds:radius});
  liveScout.fingerprintJobId=r.id;
  $('#liveFingerprintStatus').textContent='Задача синхронизации поставлена в очередь.';
  liveFingerprintPollStart();
 }catch(err){
  $('#liveFingerprintStatus').textContent=err.message;
  $('#liveFingerprintAlign').disabled=false;
  toast(err.message,true);
 }
});
$('#liveFingerprintCancel').addEventListener('click',async()=>{
 try{
  if(!liveScout.fingerprintJobId)return;
  $('#liveFingerprintCancel').disabled=true;
  await api('/api/jobs/cancel',{job_id:liveScout.fingerprintJobId});
  $('#liveFingerprintStatus').textContent='Отправлен запрос на отмену синхронизации…';
 }catch(err){$('#liveFingerprintStatus').textContent=err.message;toast(err.message,true);}
});
$('#liveRecoverVod').addEventListener('click',async()=>{
 try{
  if(!liveScout.sessionId)throw Error('Сначала выбери сохранённую сессию Live Scout.');
  const options=liveRecoveryOptions();const r=await api('/api/live-scout/recover',options);
  toast(`Загрузка ${r.summary.count} фрагментов добавлена в очередь.`);switchPage('jobs');await refresh();
 }catch(err){toast(err.message,true);}
});

$('#addVod').addEventListener('click',async()=>{
 const value=$('#vodUrl').value.trim();if(!value)return toast('Вставь ссылку на Twitch VOD.',true);
 try{const res=await api('/api/sources/vod',{url:value,genre:$('#addGenre').value,download:false});$('#vodUrl').value='';toast('VOD добавлен без полной загрузки. Перейди в «VOD / Мини-редактор».');await refresh();}catch(e){toast(e.message,true);}
});
$('#vodUrl').addEventListener('keydown',e=>{if(e.key==='Enter')$('#addVod').click();});
$('#quickSource').addEventListener('change',e=>{
 stateUI.quickSource=e.target.value;stateUI.quickJobId='';stateUI.quickExportJobId='';stateUI.quickRefineJobId='';stateUI.quickRefineCompletedId='';stateUI.quickRefineBusy=false;stateUI.quickLoadedSource='';stateUI.quickLoadedJob='';stateUI.quickCandidates=[];stateUI.quickActionMap=null;stateUI.quickActionMapProcessed=0;stateUI.quickPresetOptions=null;$('#quickExportFraming option[value=smart_crop]').disabled=true;stateUI.quickSelected.clear();
 const src=quickSource();if(src?.duration){
  if(stateUI.quickRange==='all')$('#quickRangeEnd').value=timecode(src.duration);
  else if(stateUI.quickRange==='hour'){try{const start=parseTimecode($('#quickRangeStart').value||'00:00:00');$('#quickRangeEnd').value=timecode(Math.min(src.duration,start+3600));}catch{}}
 }
 stateUI.quickPresetSource=stateUI.quickSource;loadExportPresets('quickExport',stateUI.quickSource,true);
 renderQuickSources();quickRenderCandidates();quickRenderProgress({title:'Источник выбран',badge:'ГОТОВО',percent:0,text:'Выбери диапазон и глубину поиска'});
 if(stateUI.quickSource)loadQuickCandidates(stateUI.quickSource);
});
$('#quickAddVod').addEventListener('click',async()=>{
 try{
  const url=$('#quickVodUrl').value.trim();if(!url)throw Error('Вставь ссылку на Twitch VOD.');
  const added=await api('/api/sources/vod',{url,genre:$('#quickGenre').value,download:false});
  stateUI.quickSource=added.source.id;stateUI.quickPresetSource=stateUI.quickSource;stateUI.quickPresetOptions=null;
  await loadExportPresets('quickExport',stateUI.quickSource,true);$('#quickVodUrl').value='';
  await api('/api/jobs/vod-info',{source_id:stateUI.quickSource});
  await refresh();renderQuickSources();
  toast('VOD добавлен. Получаем длительность записи.');
 }catch(e){toast(e.message,true);}
});
$('#quickVodUrl').addEventListener('keydown',e=>{if(e.key==='Enter')$('#quickAddVod').click();});
$('#quickRangeStart').addEventListener('change',()=>{
 if(stateUI.quickRange!=='hour')return;
 try{const start=parseTimecode($('#quickRangeStart').value||'00:00:00'),duration=Number(quickSource()?.duration||start+3600);
  $('#quickRangeEnd').value=timecode(Math.min(duration,start+3600));}
 catch(error){toast(error.message,true);}
});
$('#quickRangeChoices').addEventListener('click',e=>{
 const choice=e.target.closest('[data-quick-range]');if(!choice)return;
 const mode=choice.dataset.quickRange,src=quickSource();
 stateUI.quickRange=mode;
 if(mode==='hour'){
  let start=0;
  try{start=parseTimecode($('#quickRangeStart').value||'00:00:00');}
  catch(error){toast(error.message,true);stateUI.quickRange='custom';return;}
  if(src?.duration&&start>=Number(src.duration)){toast('Начало часового отрезка выходит за пределы VOD.',true);stateUI.quickRange='custom';return;}
  const end=src?.duration?Math.min(Number(src.duration),start+3600):start+3600;
  $('#quickRangeEnd').value=timecode(end);
 }
 $$('#quickRangeChoices [data-quick-range]').forEach(x=>x.classList.toggle('selected',x===choice));
 const all=stateUI.quickRange==='all';$('#quickRangeStart').disabled=all;$('#quickRangeEnd').disabled=all;$('#quickRangeFields').classList.toggle('disabled',all);
 if(all&&src?.duration)$('#quickRangeEnd').value=timecode(src.duration);
 if(mode==='hour')$('#quickRangeEnd').title='Конец автоматически установлен через один час после начала. Его можно поправить вручную.';
});
$('#quickScanModes').addEventListener('click',e=>{
 const choice=e.target.closest('[data-quick-mode]');if(!choice)return;
 stateUI.quickMode=choice.dataset.quickMode;
 $$('#quickScanModes [data-quick-mode]').forEach(x=>x.classList.toggle('selected',x===choice));
 renderQuickSources();
});
$('#quickStartScan').addEventListener('click',async()=>{
 try{
  const src=quickSource();if(!src)throw Error('Сначала добавь Twitch VOD.');
  if(!src.duration){const pending=appState.jobs.some(j=>j.source_id===src.id&&j.kind==='vod_info'&&['queued','running'].includes(j.status));if(!pending)await api('/api/jobs/vod-info',{source_id:src.id});toast('Получаем длительность VOD. Запуск станет доступен после завершения этой задачи.');return;}
  let start=0,end=Number(src.duration);
  if(stateUI.quickRange!=='all'){start=parseTimecode($('#quickRangeStart').value);end=parseTimecode($('#quickRangeEnd').value);if(start<0||end<=start||end>src.duration+.5||end-start<3)throw Error('Проверь выбранный диапазон: минимум 3 секунды внутри VOD.');}
  const backend=stateUI.quickMode==='deep'?'speech':'audio';
  if(backend==='speech'&&!appState.dependencies.faster_whisper)throw Error('Для Deep Scan установи faster-whisper. Пока можно использовать Radar.');
  if(!appState.dependencies.yt_dlp||!appState.dependencies.ffmpeg||!appState.dependencies.ffprobe)throw Error('Установи yt-dlp, FFmpeg и FFprobe через Настройки.');
  const options={source_id:src.id,backend,scan_mode:'fast_audio',fast_chunk_seconds:120,
   range_start_seconds:start,range_end_seconds:end,discovery_only:true,genre:$('#quickGenre').value,
   target_minutes:5,min_score:Number($('#quickMinScore').value||15),factory_mode:'reverse',assembly_mode:'auto',
   whisper_model:$('#quickWhisper').value,language:'auto',min_seconds:12,max_seconds:100,
   short_count:0,short_min_seconds:15,short_max_seconds:90,review_ollama:false,quality:'fast'};
  const response=await api('/api/jobs/remote-auto',options);
  stateUI.quickJobId=response.id;stateUI.quickLoadedJob='';stateUI.quickLoadedSource=src.id;stateUI.quickRefineJobId='';stateUI.quickRefineCompletedId='';stateUI.quickRefineBusy=false;
  stateUI.quickActionMap=null;stateUI.quickActionMapProcessed=0;
  stateUI.quickCandidates=[];stateUI.quickSelected.clear();quickRenderCandidates();
  quickRenderProgress({title:'Поиск в очереди',badge:'В ОЧЕРЕДИ',percent:0,text:`Диапазон ${timecode(start)} – ${timecode(end)}`});
  $('#quickResultsHint').textContent='Идёт поиск. Кандидаты появятся после первого обработанного аудиоблока.';
  toast(stateUI.quickMode==='radar'?'Radar запущен. Whisper не используется.':'Deep Scan запущен. Распознаётся речь выбранного диапазона.');
  await refresh();
 }catch(e){toast(e.message,true);}
});
$('#quickSelectTop').addEventListener('click',()=>{
 const ranked=[...stateUI.quickCandidates].sort((a,b)=>Number(b.score||0)-Number(a.score||0));
 const distinct=[];
 for(const candidate of ranked){
  const a=Number(candidate.start),b=Number(candidate.end),duration=Math.max(.01,b-a);
  const duplicate=distinct.some(other=>{
   const overlap=Math.max(0,Math.min(b,Number(other.end))-Math.max(a,Number(other.start)));
   return overlap>=.65*Math.min(duration,Math.max(.01,Number(other.end)-Number(other.start)));
  });
  if(!duplicate)distinct.push(candidate);
  if(distinct.length>=10)break;
 }
 stateUI.quickSelected=new Set(distinct.map(x=>x.id));
 quickRenderCandidates();
});
$('#quickClearSelection').addEventListener('click',()=>{stateUI.quickSelected.clear();quickRenderCandidates();});
$('#quickCandidateTimeline').addEventListener('click',e=>{const mark=e.target.closest('[data-quick-preview]');if(mark)quickOpenPreview(mark.dataset.quickPreview);});
$('#quickActionPeaks').addEventListener('click',e=>{const mark=e.target.closest('[data-action-time]');if(mark)quickOpenActionTime(Number(mark.dataset.actionTime),Number(mark.dataset.actionScore));});
$('#quickActionCanvas').addEventListener('click',e=>{
 const map=stateUI.quickActionMap;if(!map?.scores?.length)return;
 const rect=e.currentTarget.getBoundingClientRect(),ratio=Math.max(0,Math.min(1,(e.clientX-rect.left)/rect.width));
 const time=Number(map.start_seconds||0)+ratio*(Number(map.end_seconds)-Number(map.start_seconds));
 const peak=(map.peaks||[]).reduce((best,item)=>!best||Math.abs(Number(item.time)-time)<Math.abs(Number(best.time)-time)?item:best,null);
 if(peak&&Math.abs(Number(peak.time)-time)<=Math.max(20,Number(map.bin_seconds||1)*8))quickOpenActionTime(peak.time,peak.score);
 else quickOpenActionTime(time,0);
});
$('#quickCandidates').addEventListener('change',e=>{
 const input=e.target.closest('[data-quick-select]');if(!input)return;
 if(input.checked)stateUI.quickSelected.add(input.dataset.quickSelect);else stateUI.quickSelected.delete(input.dataset.quickSelect);
 quickUpdateSelection();
});
$('#quickCandidates').addEventListener('click',e=>{
 const preview=e.target.closest('[data-quick-preview]');if(preview){quickOpenPreview(preview.dataset.quickPreview);return;}
 const edit=e.target.closest('[data-quick-edit]');if(edit){const panel=$(`[data-quick-edit-fields="${edit.dataset.quickEdit}"]`);if(panel)panel.hidden=!panel.hidden;return;}
});
$('#quickRefineSelected').addEventListener('click',async()=>{
 try{
  const src=quickSource();if(!src)throw Error('Источник не выбран.');
  const ids=[...stateUI.quickSelected];if(!ids.length)throw Error('Выбери хотя бы один момент.');
  if(ids.length>20)throw Error('За одну проверку можно отправить до 20 моментов.');
  if(!appState.dependencies.faster_whisper)throw Error('Установи Faster Whisper в разделе AI-компоненты.');
  const response=await api('/api/jobs/refine-candidates',{source_id:src.id,candidate_ids:ids,
   whisper_model:$('#quickWhisper').value||'tiny',language:'auto'});
  stateUI.quickRefineJobId=response.id;stateUI.quickRefineCompletedId='';stateUI.quickRefineBusy=true;
  quickRenderProgress({title:'Проверяем выбранные моменты',badge:'DEEP SCAN',percent:0,
   text:`Речь + три кадра для ${ids.length} выбранных фрагментов`});
  toast(`Проверка запущена: ${ids.length} моментов. Весь VOD повторно не сканируется.`);await refresh();
 }catch(e){toast(e.message,true);}
});
$('#quickExportSelected').addEventListener('click',async()=>{
 try{
  const src=quickSource();if(!src)throw Error('Источник не выбран.');
  if(!stateUI.quickSelected.size)throw Error('Выбери хотя бы один момент.');
  if(stateUI.quickSelected.size>20)throw Error('За один экспорт можно собрать до 20 роликов.');
  const clips=[...stateUI.quickSelected].map(id=>{
   const candidate=stateUI.quickCandidates.find(x=>x.id===id);if(!candidate)throw Error('Один из кандидатов исчез.');
   const startInput=$(`[data-quick-bound="start"][data-item="${id}"]`),endInput=$(`[data-quick-bound="end"][data-item="${id}"]`);
   return {id,start:startInput?parseTimecode(startInput.value):Number(candidate.start),
    end:endInput?parseTimecode(endInput.value):Number(candidate.end),title:candidate.title};
  });
  for(const clip of clips)if(clip.end<=clip.start||clip.end-clip.start<3||clip.end-clip.start>180)throw Error('Каждый Shorts должен длиться от 3 до 180 секунд. Проверь границы.');
  const response=await api('/api/jobs/quick-export',{source_id:src.id,clips,aspect:$('#quickExportAspect').value,
   layout:$('#quickExportFraming').value,framing:$('#quickExportFraming').value,
   subtitle_mode:$('#quickExportSubtitle').value,subtitle_style:$('#quickExportSubtitleStyle').value,
   subtitle_position:$('#quickExportSubtitlePosition').value,
   whisper_model:stateUI.quickPresetOptions?.whisper_model||$('#quickWhisper').value||'tiny',
   language:stateUI.quickPresetOptions?.language||'auto',
   quality:$('#quickExportQuality').value,mirror:$('#quickExportMirror').checked,
   gray_tint:Number($('#quickExportGrayTint').value)||0,
   webcam:stateUI.quickPresetOptions?.webcam||{enabled:false},
   smart_reframe:stateUI.quickPresetOptions?.smart_reframe||{keyframes:[],time_offset:0}});
  stateUI.quickExportJobId=response.id;stateUI.quickExportCompletedId='';
  quickRenderProgress({title:'Готовим выбранные клипы',badge:'ЭКСПОРТ',percent:0,text:`В очереди ${clips.length} отдельных роликов`});
  toast(`Экспорт запущен: ${clips.length} Shorts.`);await refresh();
 }catch(e){toast(e.message,true);}
});
$('#closeQuickPreview').addEventListener('click',closeQuickPreview);
$('#quickPreviewModal').addEventListener('click',e=>{if(e.target.id==='quickPreviewModal')closeQuickPreview();});
$('#addLocalPath').addEventListener('click',async()=>{
 const v=$('#localPath').value.trim();if(!v)return toast('Укажи полный путь к видео на диске.',true);
 try{const r=await api('/api/sources/local',{path:v,genre:$('#addGenre').value});$('#localPath').value='';toast('Материал добавлен в медиатеку.');await refresh();}catch(e){toast(e.message,true);}
});
$('#localPath').addEventListener('keydown',e=>{if(e.key==='Enter')$('#addLocalPath').click();});
$('#fileUpload').addEventListener('change',e=>{sendFile(e.target.files[0]);e.target.value='';});
$('#studioSource').addEventListener('change',e=>{stateUI.selected=e.target.value;renderStudio();});
$('#analysisSource').addEventListener('change',e=>{stateUI.highlightSource=e.target.value;stateUI.highlightKey='';loadHighlights();});
$('#highlightSort').addEventListener('change',()=>renderHighlightList());
$('#highlightWindow').addEventListener('change',()=>renderHighlightList());
function localAutoOptions(){
 const source=sourceMap(stateUI.highlightSource);
 if(!source||!source.local_path||source.status!=='ready')throw Error('Выбери локальный файл, доступный для обработки.');
 const backend=$('#analysisBackend').value;
 const obj={source_id:source.id,backend,whisper_model:$('#analysisWhisper').value,language:'auto',
 min_seconds:Number($('#analysisMin').value),max_seconds:Number($('#analysisMax').value),limit:Number($('#analysisLimit').value),max_scenes:Number($('#analysisLimit').value),
 frame_interval:Number($('#analysisFrameInterval').value),vision_limit:Number($('#analysisVisionLimit').value),
 vision_model:$('#analysisVisionModel').value,
 target_minutes:Number($('#localAutoMinutes').value),min_score:Number($('#localAutoScore').value),
 factory_mode:$('#localFactoryMode').value,assembly_mode:$('#localAssembly').value,
 short_count:Number($('#localAutoCount').value),short_min_seconds:15,short_max_seconds:Number($('#localAutoShortMax').value),
 include_long:true,aspect:'16:9',short_aspect:'9:16',framing:'contain',quality:'fast',
 review_ollama:$('#localAutoSemantic').checked,ollama_model:'qwen2.5:3b'};
 if(!Number.isInteger(obj.target_minutes)||obj.target_minutes<1||obj.target_minutes>240)throw Error('Длительность: 1–240 минут.');
 if(!Number.isInteger(obj.short_count)||obj.short_count<0||obj.short_count>20)throw Error('Shorts: 0–20.');
 if(obj.short_max_seconds<15||obj.short_max_seconds>600)throw Error('Shorts: максимум 15–600 секунд.');
 return obj;
}
$('#checkSystem').addEventListener('click',async()=>{
 try{const h=await api('/api/health',null,'GET');
 const free=(Number(h.free_bytes)/1024**3).toFixed(2);
 $('#machineResult').textContent=`FFmpeg: ${h.ffmpeg?'да':'нет'} · FFprobe: ${h.ffprobe?'да':'нет'} · yt-dlp: ${h.yt_dlp?'да':'нет'} · Whisper: ${h.faster_whisper?'да':'нет'} · Свободно: ${free} ГБ · Запись: ${h.writable_parent?'разрешена':'нет'}`;
 }catch(e){$('#machineResult').textContent=e.message;toast(e.message,true);}
});
$('#localAutoCheck').addEventListener('click',async()=>{
 try{const res=await api('/api/preflight',localAutoOptions());
 $('#localAutoPreflight').textContent=res.ready?'Готов к запуску. '+(res.warnings||[]).join(' '):'Нельзя запустить: '+res.blockers.join('; ');
 toast(res.ready?'Проверка пройдена':'Найдены блокирующие проблемы',!res.ready);
 }catch(e){$('#localAutoPreflight').textContent=e.message;toast(e.message,true);}
});
$('#localAutoStart').addEventListener('click',async()=>{
 try{const opts=localAutoOptions();const check=await api('/api/preflight',opts);
 if(!check.ready)throw Error(check.blockers.join('; '));
 await api('/api/jobs/local-auto',opts);toast('Полный цикл поставлен в очередь.');switchPage('jobs');await refresh();
 }catch(e){$('#localAutoPreflight').textContent=e.message;toast(e.message,true);}
});
function updateAnalysisMethod(){
 const mode=$('#analysisBackend').value,speech=['speech','ollama','multimodal','vision_ollama'].includes(mode);
 for(const id of ['analysisWhisper','analysisLanguage'])$('#'+id).closest('.field').hidden=!speech;
 $('#analysisOllama').closest('.field').hidden=mode!=='ollama';
 $('#analysisMethodHint').textContent={
  visual:'Сравнение активности звука и видеоряда с окружающим фоном.',
  audio:'Поиск изменений звука. Подходит для реакций и резких событий.',
  speech:'Распознавание речи и оценка звука. Требуется faster-whisper.',
  multimodal:'Совместный поиск по речи, звуку и кадрам. Требуется faster-whisper.',
  ollama:'Дополнительная смысловая оценка текста локальной моделью Ollama.',
  vision_ollama:'Речь и проверка нескольких кадров локальной визуальной моделью Ollama.'
 }[mode];
}
$('#analysisBackend').addEventListener('change',updateAnalysisMethod);
updateAnalysisMethod();
$('#startAnalysis').addEventListener('click',async()=>{
 const sid=stateUI.highlightSource;
 if(!sid)return toast('Сначала добавьте видео и выберите его.',true);
 const backend=$('#analysisBackend').value;
 if(['speech','ollama','multimodal','vision_ollama'].includes(backend)&&!appState.dependencies.faster_whisper)
   return toast('Установите Faster Whisper в AI-компонентах или выберите «Только звук».',true);
 const min=Number($('#analysisMin').value),max=Number($('#analysisMax').value);
 if(!Number.isInteger(min)||!Number.isInteger(max)||min<3||max<min||max>600)return toast('Проверьте границы 3–600 секунд.',true);
 await doAction('/api/jobs/analyze',{source_id:sid,backend,whisper_model:$('#analysisWhisper').value,
    language:$('#analysisLanguage').value,ollama_model:$('#analysisOllama').value,
    frame_interval:Number($('#analysisFrameInterval').value),vision_model:$('#analysisVisionModel').value.trim(),vision_limit:Number($('#analysisVisionLimit').value),
    min_seconds:min,max_seconds:max,limit:Number($('#analysisLimit').value)},'Анализ добавлен в очередь задач.');
});
function directorOptions(){
 return {source_id:stateUI.highlightSource,target_minutes:Number($('#compileMinutes').value),
  min_score:Number($('#compileScore').value),order:$('#directorOrder').value,
  factory_mode:$('#directorFactoryMode').value,assembly_mode:$('#directorAssemblyMode').value,
  max_scenes:Number($('#directorMax').value),approved_only:$('#directorApprovedOnly').checked,ollama_review:$('#directorReview').value==='ollama',
  ollama_model:$('#analysisOllama').value.trim(),aspect:$('#compileAspect').value,
  framing:$('#studioFraming').value,quality:$('#studioQuality').value,smart_audio:true};
}
async function loadDirectorPlan(id){
 const host=$('#directorPlanPreview');
 try{
  const r=await api('/api/director/plan?source_id='+encodeURIComponent(id),null,'GET');
  if(stateUI.highlightSource!==id)return;
  const current=r.latest;
  if(!current){host.innerHTML='<p class="input-hint">Монтажный план ещё не создан.</p>';return;}
  const plan=current.plan,m=plan.metrics;
  host.innerHTML=`<div class="director-summary"><b>Последний план: ${m.selected_count} сцен · ${dur(m.duration_seconds)} из ${dur(m.target_seconds)}</b><small>${escapeHtml(plan.mode)} · ${escapeHtml(plan.order)}</small><small>Отклонено: пересечений ${m.rejected?.overlap||0}, текстовых дублей ${m.rejected?.duplicate_text||0}, по хронометражу ${m.rejected?.budget||0}</small></div>${(plan.warnings||[]).map(w=>`<p class="input-hint">· ${escapeHtml(w)}</p>`).join('')}<div class="director-scenes">${(plan.scenes||[]).slice(0,25).map((v,i)=>`<div class="director-scene"><b>${i+1}. ${escapeHtml(v.title||'Сцена')}</b><small>${dur(v.start)} – ${dur(v.end)} · ${Math.round(v.score)} / 100${v.context_expanded?' · границы расширены':''}</small></div>`).join('')}</div>`;
 }catch(e){host.textContent='Не удалось загрузить план: '+e.message;}
}
$('#generatePlan').addEventListener('click',()=>doAction('/api/jobs/director',directorOptions(),'Создание плана поставлено в очередь.'));
$('#startBatch').addEventListener('click',()=>doAction('/api/jobs/batch',{
 ...directorOptions(),short_count:Number($('#directorShort').value),short_aspect:$('#directorShortAspect').value,include_long:true},
 'Пакетный экспорт поставлен в очередь.'));
$('#compileVideo').addEventListener('click',async()=>{
 const target=Number($('#compileMinutes').value),threshold=Number($('#compileScore').value);
 if(!(target>=1&&target<=240&&threshold>=0&&threshold<=100))return toast('Проверьте длительность и порог оценки.',true);
 await doAction('/api/jobs/compilation',directorOptions(),'Нарезка добавлена в очередь.');
});
$('#startExport').addEventListener('click',async()=>{
 const seconds=Number($('#studioStart').value),length=Number($('#studioDuration').value);
 if(!stateUI.selected)return toast('Сначала добавь исходное видео.',true);
 if(!Number.isFinite(seconds)||seconds<0||!Number.isInteger(length)||length<3||length>180)return toast('Проверь начало и длительность от 3 до 180 секунд.',true);
 try{await api('/api/jobs/sample',{source_id:stateUI.selected,start_seconds:seconds,duration_seconds:length,aspect:stateUI.aspect,framing:$('#studioFraming').value,quality:$('#studioQuality').value});toast('Экспорт добавлен в очередь.');switchPage('jobs');await refresh();}catch(e){toast(e.message,true);}
});
$('#saveSettings').addEventListener('click',async()=>{
 const payload={output_dir:$('#settingOutput').value.trim(),short_min_s:Number($('#settingShortMin').value),short_max_s:Number($('#settingShortMax').value),long_target_min:Number($('#settingLong').value),default_genre:$('#settingGenre').value,default_aspect:$('#settingAspect').value,default_framing:$('#settingFrame').value,quality:$('#studioQuality').value};
 try{const r=await api('/api/settings',payload);appState.settings=r.settings;$('#addGenre').value=r.settings.default_genre;toast('Настройки сохранены.');}catch(e){toast(e.message,true);}
});
$('#closePlayer').addEventListener('click',closePlayer);
$('#playerModal').addEventListener('click',e=>{if(e.target.id==='playerModal')closePlayer();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){closePlayer();closeQuickPreview();}});
let dragDepth=0;
document.addEventListener('dragenter',e=>{if(e.dataTransfer?.types?.includes('Files')){e.preventDefault();dragDepth++;document.body.classList.add('drop-hover');}});
document.addEventListener('dragover',e=>{if(e.dataTransfer?.types?.includes('Files'))e.preventDefault();});
document.addEventListener('dragleave',e=>{e.preventDefault();dragDepth--;if(dragDepth<=0){dragDepth=0;document.body.classList.remove('drop-hover');}});
document.addEventListener('drop',e=>{e.preventDefault();dragDepth=0;document.body.classList.remove('drop-hover');if(e.dataTransfer.files.length){switchPage('sources');sendFile(e.dataTransfer.files[0]);}});
function updateHighlightWindowOptions(scenes){
 const select=$('#highlightWindow');if(!select)return;
 const old=select.value||'all';
 const source=sourceMap(stateUI.highlightSource);
 const duration=Math.max(Number(source?.duration)||0,...scenes.map(c=>Number(c.end)||0));
 const buckets=Math.max(1,Math.ceil(duration/600));
 select.innerHTML='<option value="all">Всё видео</option>'+Array.from({length:buckets},(_,i)=>{
   const a=i*600,b=Math.min(duration,(i+1)*600);
   return `<option value="${i}">${timecode(a)} – ${timecode(b)}</option>`;
 }).join('');
 select.value=old==='all'||Number(old)<buckets?old:'all';
}
function renderHighlightList(){
 const host=$('#highlightList');if(!host)return;
 const all=[...(stateUI.highlightData||[])];
 const sort=$('#highlightSort')?.value||'time';
 const windowValue=$('#highlightWindow')?.value||'all';
 let scenes=all;
 if(windowValue!=='all'){
   const bucket=Number(windowValue);
   scenes=scenes.filter(c=>Math.floor(Math.max(0,Number(c.start)||0)/600)===bucket);
 }
 scenes.sort(sort==='score'
   ?(a,b)=>(Number(b.score)||0)-(Number(a.score)||0)||(Number(a.start)||0)-(Number(b.start)||0)
   :(a,b)=>(Number(a.start)||0)-(Number(b.start)||0));
 $('#highlightVisibleCount').textContent=`Показано ${scenes.length} из ${all.length}`;
 if(!scenes.length){
   host.innerHTML='<div class="empty-state"><div class="empty-icon">✦</div><h3>В этом отрезке моментов нет</h3><p>Выбери другой временной интервал или покажи всё видео.</p></div>';
   return;
 }
 const source=sourceMap(stateUI.highlightSource);
 const groups=[];
 if(sort==='time'&&windowValue==='all'){
   for(const c of scenes){
     const bucket=Math.floor(Math.max(0,Number(c.start)||0)/600);
     let group=groups[groups.length-1];
     if(!group||group.bucket!==bucket){group={bucket,items:[]};groups.push(group);}
     group.items.push(c);
   }
 }else groups.push({bucket:null,items:scenes});
 let index=0;
 const descriptions={audio_only:'Только звук',speech_heuristic:'Речь + сигналы',av_heuristic:'Речь/звук + изменения кадров',ollama_reviewed:'Текст оценён локальной Ollama',vision_reviewed:'Кадры оценены локальной Vision-моделью',mixed_review:'Частично оценено Ollama',speech_take_heuristic:'Речевой тейк · предварительно'};
 const html=groups.map(group=>{
   const heading=group.bucket===null?'':`<div class="time-bucket-heading">${dur(group.bucket*600)} – ${dur((group.bucket+1)*600)}</div>`;
   const cards=group.items.map(c=>{
     index++;
     const score=Math.round(Number(c.score)||0);
     const signalParts=[
       `Речь ${Math.round(Number(c.signals?.speech||0)*100)}`,
       `Текст ${Math.round(Number(c.signals?.text||0)*100)}`,
       `Звук ${Math.round(Number(c.signals?.audio||0)*100)}`,
       `Кадры ${Math.round(Number(c.signals?.visual||0)*100)}`
     ].join(' · ');
     const previewLabel=source?.kind==='vod'&&!source?.local_path?'Открыть VOD':'Смотреть момент';
     const thumbnail=source?.kind==='vod'&&!source?.local_path
       ?'<div class="highlight-thumbnail remote-thumbnail">VOD · SCAN</div>'
       :`<img class="highlight-thumbnail" loading="lazy" src="/api/highlights/${c.id}/frame" alt="Кадр исходного видео"/>`;
     return `<div class="highlight-card">
       ${thumbnail}
       <div class="highlight-score" title="Предварительная эвристическая оценка 0–100. Это не вероятность успеха и не вердикт AI. ${escapeHtml(signalParts)}">${score}<small>оценка*</small></div>
       <div class="highlight-main"><h3>${index}. ${escapeHtml(c.title)}</h3>
         <div class="highlight-details">${dur(c.start)} – ${dur(c.end)} · ${Math.round(c.end-c.start)} сек · ${escapeHtml(c.reason)}</div>
         <span class="analysis-mode">${escapeHtml(descriptions[c.mode]||c.mode)}</span>
         <p class="highlight-signals">${escapeHtml(signalParts)}${c.signals?.vision_ai!==undefined?' · Vision '+Math.round(c.signals.vision_ai*100):''}</p>
         <p>${escapeHtml(c.transcript?c.transcript.slice(0,420):'Речь не распознана. Оценка предварительная, по сигналам.')}</p>
       </div>
       <div class="highlight-actions">
         <button class="small-button primary" data-preview-clip="${c.id}">${previewLabel} ▶</button>
         <button class="small-button" data-timeline-clip="${c.id}">В монтажную</button>
         <button class="small-button" data-export-clip="${c.id}">Экспорт MP4 ↗</button>
       </div>
     </div>`;
   }).join('');
   return heading+cards;
 }).join('');
 const uniqueScores=new Set(all.map(c=>Math.round(Number(c.score)||0))).size;
 const note=uniqueScores<=2
   ?'<p class="input-hint">* У большинства эпизодов близкие предварительные оценки. Это эвристика по речи, звуку и кадрам, а не точное понимание сюжета. Сравнивай таймкоды и смотри предпросмотр.</p>'
   :'<p class="input-hint">* Оценка предварительная. Она помогает сортировать кандидатов, но не заменяет просмотр перед публикацией.</p>';
 host.innerHTML=html+note;
}
async function loadHighlights(){
 const id=stateUI.highlightSource;
 const host=$('#highlightList');
 const sourceSelect=$('#analysisSource');
 if(sourceSelect&&[...sourceSelect.options].some(option=>option.value===id))sourceSelect.value=id;
 if(!id){stateUI.highlightData=[];host.innerHTML='<div class="empty-state">Добавьте исходник для анализа.</div>';$('#highlightVisibleCount').textContent='Моменты появятся после анализа';return;}
 try{
   const response=await api('/api/highlights?source_id='+encodeURIComponent(id),null,'GET');
   if(stateUI.highlightSource!==id)return;
   const scenes=response.highlights||[], meta=response.analysis;
   stateUI.highlightData=scenes;
   $('#highlightCount').textContent=String(scenes.length);
   $('#analysisStatus').textContent=meta?`Последний анализ: ${meta.run_at} · ${meta.mode} · ${meta.language}`:'Нет результатов анализа';
   $('#compileVideo').disabled=!scenes.length;
   $('#generatePlan').disabled=!scenes.length;
   $('#startBatch').disabled=!scenes.length;
   loadDirectorPlan(id);
   updateHighlightWindowOptions(scenes);
   renderHighlightList(meta);
   const uniqueScores=new Set(scenes.map(c=>Math.round(Number(c.score)||0))).size;
   if(scenes.length&&uniqueScores<=2){
     $('#analysisStatus').textContent += ' · оценки близкие: ориентируйся также на таймкод и предпросмотр';
   }
 }catch(err){host.textContent='Ошибка загрузки сцен: '+err.message;}
}
/* v0.21 — Subtitle Studio: edit SRT cues and render a separate corrected MP4. */
function renderSubtitleExports(){
 const select=$('#subtitleExportSelect');if(!select)return;
 const exports=appState.exports||[],old=stateUI.subtitleExportId||select.value;
 select.innerHTML='<option value="">Выбери экспорт</option>'+exports.map(e=>`<option value="${escapeHtml(e.id)}">${escapeHtml(e.title)} · ${escapeHtml((e.path||'').split(/[\\/]/).pop())}</option>`).join('');
 const keep=exports.some(e=>e.id===old)?old:'';select.value=keep;
 if(keep&&keep!==stateUI.subtitleLoadedExport)loadSubtitleExport(keep);
}
function subtitleCueTime(value){return Math.max(0,Number(value)||0);}
function renderSubtitleCues(){
 const host=$('#subtitleCueList');if(!host)return;
 if(!stateUI.subtitleCues.length){host.innerHTML='<div class="empty-state"><h3>Субтитры пустые</h3><p>Добавь строку по текущему времени или проверь, что у выбранного MP4 есть SRT.</p></div>';return;}
 host.innerHTML=stateUI.subtitleCues.map((cue,i)=>`<div class="subtitle-cue" data-cue-index="${i}"><input type="number" step="0.01" min="0" data-cue-start value="${Number(cue.start).toFixed(2)}" aria-label="Начало, секунды"><input type="number" step="0.01" min="0" data-cue-end value="${Number(cue.end).toFixed(2)}" aria-label="Конец, секунды"><textarea data-cue-text aria-label="Текст субтитра">${escapeHtml(cue.text)}</textarea><button class="cue-delete" data-cue-delete="${i}" title="Удалить строку">×</button></div>`).join('');
}
async function loadSubtitleExport(id){
 stateUI.subtitleExportId=id||'';stateUI.subtitleLoadedExport='';stateUI.subtitleCues=[];stateUI.subtitleDirty=false;
 $('#subtitleSave').disabled=true;$('#subtitleAddCue').disabled=true;$('#subtitleApply').disabled=true;
 $('#subtitleVideo').pause();$('#subtitleVideo').removeAttribute('src');$('#subtitleVideo').load();
 if(!id){$('#subtitleStudioStatus').textContent='Выбери готовый экспорт.';renderSubtitleCues();return;}
 try{
  const result=await api('/api/exports/'+id+'/subtitles',null,'GET');
  const artifact=(appState.exports||[]).find(x=>x.id===id);
  $('#subtitleVideo').src='/api/exports/'+id+'/video';
  stateUI.subtitleDesign=CaptionStudio.normalize(result.caption_design||{style:'bold'});stateUI.subtitleCaptionCensor=result.caption_censor;$('#subtitleRenderStyle').value=stateUI.subtitleDesign.style;$('#subtitleRenderPosition').value=stateUI.subtitleDesign.position;$('#subtitleRenderScale').value=stateUI.subtitleDesign.size;updateSubtitleSafePreview();stateUI.subtitleCues=result.cues||[];stateUI.subtitleDuration=Number(result.duration)||0;stateUI.subtitleLoadedExport=id;
  $('#subtitleStudioStatus').textContent=result.exists?`${artifact?.title||'Экспорт'} · ${stateUI.subtitleCues.length} строк · ${dur(stateUI.subtitleDuration)}`:'У этого MP4 пока нет SRT. Создай субтитры в Batch Creator или Quick Export.';
  $('#subtitleSave').disabled=!result.exists&&!stateUI.subtitleCues.length;$('#subtitleAddCue').disabled=false;$('#subtitleApply').disabled=!result.exists&&!stateUI.subtitleCues.length;
  renderSubtitleCues();
 }catch(e){$('#subtitleStudioStatus').textContent='Не удалось открыть субтитры: '+e.message;renderSubtitleCues();}
}
function subtitleMarkDirty(){
 stateUI.subtitleDirty=true;$('#subtitleSave').disabled=false;$('#subtitleApply').disabled=false;
 $('#subtitleStudioStatus').textContent=`Есть несохранённые изменения · ${stateUI.subtitleCues.length} строк`;
}
$('#subtitleExportSelect').addEventListener('change',e=>loadSubtitleExport(e.target.value));
$('#subtitleCueList').addEventListener('input',e=>{
 const row=e.target.closest('[data-cue-index]');if(!row)return;const i=Number(row.dataset.cueIndex),cue=stateUI.subtitleCues[i];if(!cue)return;
 if(e.target.matches('[data-cue-start]'))cue.start=subtitleCueTime(e.target.value);
 else if(e.target.matches('[data-cue-end]'))cue.end=subtitleCueTime(e.target.value);
 else if(e.target.matches('[data-cue-text]'))cue.text=e.target.value;
 delete cue.words;
 subtitleMarkDirty();
});
$('#subtitleCueList').addEventListener('click',e=>{
 const del=e.target.closest('[data-cue-delete]');if(del){stateUI.subtitleCues.splice(Number(del.dataset.cueDelete),1);renderSubtitleCues();subtitleMarkDirty();return;}
 if(e.target.matches('input,textarea,button'))return;
 const row=e.target.closest('[data-cue-index]');if(row){const cue=stateUI.subtitleCues[Number(row.dataset.cueIndex)];if(cue)$('#subtitleVideo').currentTime=Math.max(0,Number(cue.start)||0);}
});
$('#subtitleAddCue').addEventListener('click',()=>{
 const video=$('#subtitleVideo'),start=Math.max(0,Number(video.currentTime)||0),end=Math.min(stateUI.subtitleDuration||start+2,start+2);
 stateUI.subtitleCues.push({start:Number(start.toFixed(2)),end:Number(Math.max(start+.2,end).toFixed(2)),text:''});
 stateUI.subtitleCues.sort((a,b)=>a.start-b.start);renderSubtitleCues();subtitleMarkDirty();
 const last=$('#subtitleCueList .subtitle-cue:last-child textarea');last?.focus();
});
$('#subtitleSave').addEventListener('click',async()=>{
 try{
  const cues=stateUI.subtitleCues.map(c=>({...c,start:Number(c.start),end:Number(c.end),text:String(c.text||'').trim()})).filter(c=>c.text);
  const r=await api('/api/exports/'+stateUI.subtitleExportId+'/subtitles',{cues,caption_design:subtitleDesign(),caption_censor:stateUI.subtitleCaptionCensor});
  stateUI.subtitleCues=cues;stateUI.subtitleDirty=false;$('#subtitleSave').disabled=true;$('#subtitleApply').disabled=false;
  $('#subtitleStudioStatus').textContent=`SRT сохранён · ${r.count} строк · повторное распознавание не требуется.`;toast('Субтитры сохранены.');
 }catch(e){toast(e.message,true);}
});
$('#subtitleApply').addEventListener('click',async()=>{
 try{
  if(stateUI.subtitleDirty)throw Error('Сначала сохрани изменения SRT.');
  const r=await api('/api/jobs/subtitle-render',{export_id:stateUI.subtitleExportId,style:$('#subtitleRenderStyle').value,
   position:$('#subtitleRenderPosition').value,quality:$('#subtitleRenderQuality').value,size:Number($('#subtitleRenderScale').value),caption_design:subtitleDesign()});
  toast('Пересборка MP4 добавлена в очередь.');switchPage('jobs');await refresh();
 }catch(e){toast(e.message,true);}
});
$('#subtitleVideo').addEventListener('timeupdate',()=>{
 const t=$('#subtitleVideo').currentTime;$$('#subtitleCueList .subtitle-cue').forEach(row=>{
  const cue=stateUI.subtitleCues[Number(row.dataset.cueIndex)];row.classList.toggle('active',!!cue&&t>=cue.start&&t<=cue.end);
 });
});
function subtitleDesign(){return CaptionStudio.normalize({...stateUI.subtitleDesign,style:$('#subtitleRenderStyle').value,position:$('#subtitleRenderPosition').value,size:Number($('#subtitleRenderScale').value)});}
function updateSubtitleSafePreview(){
 const frame=$('#subtitleSafeFrame');if(!frame)return;
 const d=subtitleDesign();frame.dataset.position=d.position;frame.dataset.style=d.style;
 $('#subtitleRenderScaleValue').textContent=d.size+'%';
 $('#subtitleDesignLabel').textContent=CaptionStudio.summary(d);
 CaptionStudio.paint($('#subtitleSafePreviewText'),{start:0,end:3,text:'Пример субтитров'},d,1,frame);
}
$('#subtitleAdvancedDesign').addEventListener('click',()=>CaptionStudio.open(subtitleDesign(),d=>{
 stateUI.subtitleDesign=d;$('#subtitleRenderStyle').value=d.style;$('#subtitleRenderPosition').value=d.position;$('#subtitleRenderScale').value=d.size;updateSubtitleSafePreview();
 if(stateUI.subtitleExportId)subtitleMarkDirty();
}));
$('#subtitleRenderPosition').addEventListener('change',updateSubtitleSafePreview);
$('#subtitleRenderStyle').addEventListener('change',updateSubtitleSafePreview);
$('#subtitleRenderScale').addEventListener('input',updateSubtitleSafePreview);
function studioAutoIsLong(){
 return $('input[name="studioAutoMode"]:checked').value==='long';
}
function updateStudioAuto(){
 const isLong=studioAutoIsLong(),source=sourceMap($('#studioAutoSource').value);
 const mode=$('#studioAutoAnalysis'),speech=mode.querySelector('option[value="speech"]');
 const status=$('#studioAutoStatus'),start=$('#studioAutoStart');
 $('#studioReviewMoments').disabled=!source;
 $('#studioOpenEditor').disabled=!source;
 $('#studioSourceStatus').textContent=source?`${source.name} · ${dur(source.duration)}`:'Выбери видео для автоотбора.';
 $('#studioAutoShortFields').hidden=isLong;
 $('#studioAutoLongFields').hidden=!isLong;
 $$('#studioAutoShortFields input').forEach(input=>{input.disabled=isLong;});
 $('#studioAutoMinutes').disabled=!isLong;
 speech.disabled=!appState.dependencies.faster_whisper||!source?.audio;
 mode.querySelector('option[value="multimodal"]').disabled=speech.disabled;
 const audio=mode.querySelector('option[value="audio"]');
 audio.disabled=!source?.audio;
 if(mode.selectedOptions[0].disabled)mode.value='auto';
 const busy=stateUI.studioAutoBusy||appState.jobs.some(job=>job.source_id===source?.id&&job.kind==='local_auto'&&['queued','running'].includes(job.status));
 const blocked=!appState.dependencies.ffmpeg||!appState.dependencies.ffprobe;
 const shortInput=!isLong&&source?.duration>0&&source.duration+.02<Number($('#studioAutoMin').value);
 start.disabled=!source||blocked||!!busy||shortInput;
 start.textContent=isLong?'Собрать нарезку':'Собрать клипы';
 if(stateUI.studioAutoError){status.textContent=stateUI.studioAutoError;return;}
 if(!source)status.textContent='Открой локальное видео или скачай VOD в медиатеке.';
 else if(blocked)status.textContent='Для экспорта нужны FFmpeg и FFprobe. Проверь компоненты в настройках.';
 else if(busy)status.textContent='Автоотбор уже выполняется. Ход обработки виден в задачах.';
 else if(shortInput)status.textContent='Исходник короче выбранного минимума. Уменьши значение «От, сек».';
 else if(mode.value==='multimodal')status.textContent='Будут сопоставлены звук, изменения кадров и распознанная речь.';
 else if(mode.value==='speech')status.textContent='Будут проанализированы звук и распознанная речь.';
 else if(mode.value==='audio')status.textContent='Будут проанализированы пики и изменения звука.';
 else if(!source.audio)status.textContent='Будет проанализирован видеоряд.';
 else status.textContent='Будут проанализированы звук и видеоряд. Whisper не требуется.';
}
$('#studioReviewMoments').addEventListener('click',()=>{
 stateUI.highlightSource=$('#studioAutoSource').value;
 switchPage('highlights');
});
$('#studioOpenEditor').addEventListener('click',()=>{
 stateUI.reviewSelected='s:'+$('#studioAutoSource').value;
 switchPage('review');
});
$('#editorAnalyzeSource').addEventListener('click',()=>{
 const source=reviewInfo();
 if(!source?.source_id)return;
 stateUI.highlightSource=source.source_id;
 switchPage('highlights');
});
$('#studioAutoForm').addEventListener('input',()=>{
 stateUI.studioAutoSource=$('#studioAutoSource').value;
 stateUI.studioAutoError='';
 updateStudioAuto();
});
$('#studioAutoForm').addEventListener('submit',async event=>{
 event.preventDefault();
 if($('#studioAutoStart').disabled)return;
 const source=sourceMap($('#studioAutoSource').value),isLong=studioAutoIsLong();
 const min=isLong?8:Number($('#studioAutoMin').value),max=isLong?120:Number($('#studioAutoMax').value);
 stateUI.studioAutoError='';
 if(max<min){
  stateUI.studioAutoError='Максимальная длина должна быть не меньше минимальной.';
  updateStudioAuto();$('#studioAutoMax').focus();return;
 }
 stateUI.studioAutoBusy=true;
 updateStudioAuto();
 try{
  const mode=$('#studioAutoAnalysis').value;
  const options={source_id:source.id,backend:mode==='auto'?'visual':mode,
   whisper_model:'base',language:'auto',frame_interval:2,limit:isLong?160:60,
   min_seconds:min,max_seconds:max,min_score:15,target_minutes:isLong?Number($('#studioAutoMinutes').value):1,
   short_count:isLong?0:Number($('#studioAutoCount').value),short_min_seconds:min,short_max_seconds:max,
   include_long:isLong,short_aspect:'9:16',aspect:'16:9',framing:'contain',
   factory_mode:'reverse',assembly_mode:'auto',quality:appState.settings.quality||'balanced'};
  await api('/api/jobs/local-auto',options);
  toast(isLong?'Нарезка добавлена в очередь.':'Клипы добавлены в очередь.');
  switchPage('jobs');await refresh();
 }catch(error){
  stateUI.studioAutoError=error.message;
 }finally{
  stateUI.studioAutoBusy=false;
  updateStudioAuto();
 }
});

function paintTheme(theme){
 const dark=theme==='dark';
 document.documentElement.dataset.theme=theme;
 $('meta[name="theme-color"]').content=dark?'#171a20':'#e9edf3';
 $('#themeToggle').setAttribute('aria-pressed',String(dark));
 $('#themeToggleLabel').textContent=dark?'Тёмная тема':'Светлая тема';
 $('#settingTheme').value=theme;
 quickRenderActionMap();
 window.clipperNative?.theme(theme).catch(()=>{});
}
async function setAppTheme(theme){
 if(stateUI.themeSaving||theme===document.documentElement.dataset.theme)return;
 const previous=document.documentElement.dataset.theme;
 stateUI.themeSaving=true;
 $('#themeToggle').disabled=true;
 $('#settingTheme').disabled=true;
 paintTheme(theme);
 try{
  const result=await api('/api/settings',{theme});
  appState.settings=result.settings;
 }catch(error){paintTheme(previous);toast('Не удалось сохранить тему. '+error.message,true);}
 finally{
  stateUI.themeSaving=false;
  $('#themeToggle').disabled=false;
  $('#settingTheme').disabled=false;
 }
}
$('#themeToggle').addEventListener('click',()=>setAppTheme(document.documentElement.dataset.theme==='dark'?'light':'dark'));
$('#settingTheme').addEventListener('change',event=>setAppTheme(event.target.value));
paintTheme(document.documentElement.dataset.theme||'dark');

async function openVideoCommand(){
 if(window.clipperNative){try{await window.clipperNative.openFile();}catch(error){toast(String(error),true);}return;}
 $('#fileUpload').click();
}
$('#openVideoCommand').addEventListener('click',openVideoCommand);
document.addEventListener('keydown',event=>{
 if(event.key==='Escape')$('#workspaceTools').open=false;
 if(event.ctrlKey&&!event.altKey&&!event.shiftKey&&event.key.toLowerCase()==='o'){
  event.preventDefault();
  openVideoCommand();
 }
});

const inspectorTabs=$$('[data-inspector-tab]');
function switchInspectorTab(target){
 for(const button of inspectorTabs){
  const active=button===target;
  button.setAttribute('aria-selected',String(active));
  button.tabIndex=active?0:-1;
  document.getElementById(button.getAttribute('aria-controls')).hidden=!active;
 }
}
for(const button of inspectorTabs){
 button.addEventListener('click',()=>switchInspectorTab(button));
 button.addEventListener('keydown',event=>{
  const current=inspectorTabs.indexOf(button),last=inspectorTabs.length-1;
  const controls={ArrowLeft:current?current-1:last,ArrowRight:current===last?0:current+1,Home:0,End:last};
  if(controls[event.key]===undefined)return;
  event.preventDefault();
  const next=inspectorTabs[controls[event.key]];
  switchInspectorTab(next);next.focus();
 });
}

quickRenderCandidates();
updateSubtitleSafePreview();
installFieldHelp();
refresh();setInterval(refresh,1600);pollJobProgress();setInterval(pollJobProgress,1600);

/* v0.27.0 editor: rational timebase, multi-track preview and non-destructive effects. */
stateUI.reviewSelected = '';
stateUI.reviewBlur = null;
stateUI.reviewBlurKeyframes = [];
stateUI.reviewBlurDirty = false;
stateUI.reviewCurrent = '';
stateUI.editorAIMoments = [];
stateUI.editorAIMomentSource = '';
stateUI.editorRenderFrameId = 0;
stateUI.editorBuffer = null;
stateUI.timelineSelected = -1;
stateUI.timelinePlayback = false;
stateUI.timelineCurrentClipIndex = -1;
stateUI.timelineOutputTime = 0;
stateUI.timelineZoom = 1;
stateUI.timelineSnap = true;
stateUI.timelineHistory = [];
stateUI.timelineRedo = [];
stateUI.timelineTrimState = null;

function renderReviewSources(){
 const select=$('#reviewSource');if(!select)return;
 const choices=[];
 for(const src of appState.sources)choices.push({v:'s:'+src.id,label:(src.kind==='vod'?'Twitch VOD · ':src.kind==='saved_short'?'Сохранено · ':src.kind==='editor_audio'?'Аудио · ':src.kind==='editor_image'?'Фото · ':'Локально · ')+src.name});
 for(const artifact of (appState.exports||[]))choices.push({v:'e:'+artifact.id,label:'Экспорт · '+artifact.title+' · '+artifact.path.split(/[\\/]/).pop()});
 for(const j of appState.jobs){
  if(j.status==='completed'&&j.output_path&&['section','sample','highlight','compilation','batch','remote_auto','edit','segment_batch','quick_export','local_auto','timeline','subtitle_render','live_recover'].includes(j.kind))
    choices.push({v:'j:'+j.id,label:'Готовый клип · '+j.output_path.split(/[\\/]/).pop()});
 }
 const last=select.value;
 select.innerHTML=choices.length?choices.map(i=>`<option value="${escapeHtml(i.v)}">${escapeHtml(i.label)}</option>`).join(''):'<option value="">Нет доступного видео</option>';
 const choice=choices.some(c=>c.v===stateUI.reviewSelected)?stateUI.reviewSelected:(choices.some(c=>c.v===last)?last:(choices[0]?.v||''));
 select.value=choice;
 if(choice!==stateUI.reviewCurrent&&!select.disabled){if(choice.startsWith('s:')||!choice){stateUI.reviewSelected=choice;loadReviewChoice(choice);}else chooseReviewMaterial(choice);}
 if(typeof wbRenderMedia==='function')wbRenderMedia();
}

// A result opened for montage is a real local media item, regardless of
// whether it was created with subtitles. Reopening never duplicates the clip.
function placeLocalMediaInTimeline(source,cues=[],censorRanges=[],captionDesign=null,captionCensor=null){
 ensureTimelineProject();
 if(!source?.local_path||!Number.isFinite(Number(source.duration))||Number(source.duration)<=0)
   throw Error('Локальный видеофайл недоступен или его длительность неизвестна.');
 const existingTrack=timelineTracks.find(t=>t.type==='video'&&(t.clips||[]).some(c=>c.source_id===source.id));
 if(existingTrack){
   const index=existingTrack.clips.findIndex(c=>c.source_id===source.id);
   const clip=existingTrack.clips[index];
   timelineActiveTrackId=existingTrack.id;rebindTimelineClips();
   stateUI.timelineSelected=index;stateUI.timelineSelection=new Set([clip.id]);
   renderTimeline();timelineSeekOutput(timelineClipStart(clip));
   return false;
 }
 const track=timelineTracks.find(t=>t.type==='video'&&!t.locked&&!t.muted)||
             timelineTracks.find(t=>t.type==='video'&&!t.locked);
 if(!track)throw Error('Нужна разблокированная видеодорожка для готового ролика.');
 // Keep existing editing work. Append only newly opened media, once.
 const hasMedia=timelineTracks.some(t=>t.type!=='effects'&&(t.clips||[]).length);
 const at=hasMedia?snapTimelineSeconds(timelineDurationSeconds()):0;
 timelinePushHistory();
 const clip=makeTimelineClip(0,Number(source.duration),source.name,{source_id:source.id,timeline_start:at,
      framing:'contain',audio_enabled:true});
 track.clips.push(clip);timelineActiveTrackId=track.id;rebindTimelineClips();
 const end=timelineClipDuration(clip);
 const incoming=(Array.isArray(cues)?cues:[]).filter(c=>Number.isFinite(c.start)&&Number.isFinite(c.end)&&c.start>=0&&c.start<end&&c.end>c.start)
       .map(c=>CaptionStudio.shiftCue(c,at+c.start,at+Math.min(c.end,end),at));
 const old=stateUI.editorCaptions||[],keys=new Set(old.map(c=>c.start+'|'+c.end+'|'+c.text));
 if(!old.length&&captionDesign){stateUI.editorCaptionDesign=CaptionStudio.normalize(captionDesign);stateUI.editorCaptionScale=stateUI.editorCaptionDesign.size;if(captionCensor!=null)stateUI.editorCaptionCensor=captionCensor;}
 stateUI.editorCaptions=[...old,...incoming.filter(c=>!keys.has(c.start+'|'+c.end+'|'+c.text))].sort((a,b)=>a.start-b.start);
 const muteIncoming=(Array.isArray(censorRanges)?censorRanges:[]).filter(c=>Number.isFinite(c.start)&&Number.isFinite(c.end)&&c.start>=0&&c.end>c.start&&c.start<end).map(c=>({start:at+c.start,end:at+Math.min(c.end,end)}));
 stateUI.editorCensorRanges=normalizeEditorCensorRanges([...(stateUI.editorCensorRanges||[]),...muteIncoming]);
 stateUI.timelineOutputTime=at;stateUI.timelineSelected=track.clips.length-1;
 stateUI.timelineSelection=new Set([clip.id]);
 renderTimeline();renderEditorCaptions();renderEditorCensorRanges();timelineSeekOutput(at);
 return true;
}

async function chooseReviewMaterial(choice){
 const [type,id]=choice.split(':');
 const serial=(stateUI.reviewOpenSerial||0)+1;stateUI.reviewOpenSerial=serial;
 const select=$('#reviewSource');
 if(type==='e'||type==='j'){
  select.disabled=true;
  try{
   const {source,editable_short,cues,censor_ranges,caption_design,caption_censor}=await api('/api/sources/from-result',{kind:type==='e'?'export':'job',id});
   // An in-flight pre-import state snapshot must not erase the new source.
   if(refreshRequest)await refreshRequest.catch(()=>{});
   if(stateUI.reviewOpenSerial!==serial)return;
   appState.sources=[source,...appState.sources.filter(item=>item.id!==source.id)];
   stateUI.reviewSelected='s:'+source.id;
   select.disabled=false;
   renderReviewSources();
   const added=placeLocalMediaInTimeline(source,cues,censor_ranges,caption_design,caption_censor);
   if(added)toast(editable_short?'Чистый ролик и отдельные дорожки обработки добавлены в монтаж.':'Готовый ролик добавлен в монтаж.');
   if(editable_short){
    const captionsTab=$('[data-inspector-tab="subtitles"]')||$('[data-inspector-tab="captions"]');
    if(cues?.length&&captionsTab)switchInspectorTab(captionsTab);else if(censor_ranges?.length)switchInspectorTab($('#editorTabAudio'));
   }
  }catch(error){if(stateUI.reviewOpenSerial===serial){select.value=stateUI.reviewSelected;toast(error.message,true);}}
  finally{if(stateUI.reviewOpenSerial===serial)select.disabled=false;}
  return;
 }
 select.disabled=false;
 stateUI.reviewSelected=choice;
 if(stateUI.reviewCurrent!==choice){
  select.value=choice;
  loadReviewChoice(choice);
 }
}
function reviewInfo(){
 const v=stateUI.reviewSelected || $('#reviewSource').value;
 const [type,id]=v.split(':');
 if(type==='s'){
  const s=sourceMap(id);
  return s?{kind:s.kind,source_id:s.id,local:Boolean(s.local_path),duration:Number(s.duration)||0,
    media:s.local_path?'/api/sources/'+id+'/preview':'',vod:s.original}:null;
 }
 if(type==='j'){
  const j=appState.jobs.find(t=>t.id===id);
  return j?{kind:'job',source_id:j.source_id,local:true,duration:0,media:'/api/jobs/'+id+'/video',job_id:id}:null;
 }
 if(type==='e'){
  const exp=(appState.exports||[]).find(t=>t.id===id);
  return exp?{kind:'export',source_id:exp.source_id,local:true,duration:0,media:'/api/exports/'+id+'/video',export_id:id}:null;
 }
 return null;
}

const EDITOR_TICKS_PER_SECOND = 120000;
const EDITOR_BASE_TIMELINE_PIXELS_PER_SECOND = 50;
const EDITOR_MIN_TRACK_HEIGHT = 61;
const EDITOR_CLIP_LANE_HEIGHT = 49;
const EDITOR_FPS = 30;

function editorAspectDimensions(aspect){
 return ({'9:16':'720 × 1280','16:9':'1280 × 720','1:1':'720 × 720'})[aspect]||'720 × 1280';
}
function editorCanvasDimensions(aspect){
 return ({'9:16':[720,1280],'16:9':[1280,720],'1:1':[720,720]})[aspect]||[720,1280];
}
function editorTransformValues(){
 return {scale:Math.max(.5,Math.min(2.5,(Number($('#reviewZoom')?.value)||100)/100)),
  x:Math.max(-.5,Math.min(.5,(Number($('#reviewPositionX')?.value)||0)/100)),
  y:Math.max(-.5,Math.min(.5,(Number($('#reviewPositionY')?.value)||0)/100))};
}
function editorDrawVideoLayer(ctx,video,width,height,mode,mirror,scale=1,offsetX=0,offsetY=0,overscan=1){
 const vw=video.videoWidth||video.width||16,vh=video.videoHeight||video.height||9;
 const baseScale=(mode==='cover'?Math.max(width/vw,height/vh):Math.min(width/vw,height/vh))*overscan;
 const drawW=vw*baseScale*scale,drawH=vh*baseScale*scale;
 const x=(width-drawW)/2+offsetX*width,y=(height-drawH)/2+offsetY*height;
 ctx.save();
 ctx.translate(x+drawW/2,y+drawH/2);
 if(mirror)ctx.scale(-1,1);
 ctx.drawImage(video,-drawW/2,-drawH/2,drawW,drawH);
 ctx.restore();
}
function editorBlurRectAt(time){
 const keys=(stateUI.reviewBlurKeyframes||[]).slice().sort((a,b)=>a.at-b.at);
 if(!keys.length)return stateUI.reviewBlur?{...stateUI.reviewBlur}:null;
 if(time<=keys[0].at)return {...keys[0]};
 if(time>=keys[keys.length-1].at)return {...keys[keys.length-1]};
 for(let i=0;i<keys.length-1;i++){
  const a=keys[i],b=keys[i+1];
  if(time<a.at||time>b.at)continue;
  const span=Math.max(.0001,b.at-a.at),t=(time-a.at)/span;
  return {x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t,w:a.w+(b.w-a.w)*t,h:a.h+(b.h-a.h)*t};
 }
 return {...keys[keys.length-1]};
}
function editorDrawBlurSelection(ctx,rect,width,height){
 if(!rect)return;
 const x=rect.x*width,y=rect.y*height,w=rect.w*width,h=rect.h*height;
 ctx.save();
 ctx.fillStyle='rgba(151,111,225,.12)';ctx.fillRect(x,y,w,h);
 ctx.strokeStyle='#eadfff';ctx.lineWidth=Math.max(2,width/500);ctx.setLineDash([8,5]);ctx.strokeRect(x,y,w,h);ctx.setLineDash([]);
 const handle=Math.max(8,Math.min(13,width/65));
 for(const [hx,hy] of [[x,y],[x+w,y],[x,y+h],[x+w,y+h]]){
  ctx.fillStyle='#fff';ctx.strokeStyle='#7655ae';ctx.lineWidth=2;ctx.fillRect(hx-handle/2,hy-handle/2,handle,handle);ctx.strokeRect(hx-handle/2,hy-handle/2,handle,handle);
 }
 ctx.restore();
}
function renderEditorFrame2D(){
 const canvas=$('#editorCanvas'),video=$('#reviewVideo');
 if(!canvas||!video)return;
 const [width,height]=editorCanvasDimensions($('#reviewAspect')?.value||'9:16');
 if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
 const ctx=canvas.getContext('2d');if(!ctx)return;
 ctx.fillStyle='#050609';ctx.fillRect(0,0,width,height);
 if(video.readyState<2||!video.videoWidth||!video.videoHeight){
  ctx.fillStyle='#a5a9b5';ctx.font='16px Segoe UI, sans-serif';ctx.textAlign='center';ctx.fillText('Ожидание кадра…',width/2,height/2);return;
 }
 const buffer=stateUI.editorBuffer||(stateUI.editorBuffer=document.createElement('canvas'));
 if(buffer.width!==width||buffer.height!==height){buffer.width=width;buffer.height=height;}
 const bctx=buffer.getContext('2d');bctx.clearRect(0,0,width,height);bctx.fillStyle='#050609';bctx.fillRect(0,0,width,height);
 const framing=$('#reviewFraming')?.value||'blur_background';
 const mirror=Boolean($('#reviewMirror')?.checked);
 const transform=editorTransformValues();
 if(framing==='blur_background'){
  bctx.save();bctx.filter='blur(26px) brightness(.62) saturate(.9)';
  editorDrawVideoLayer(bctx,video,width,height,'cover',mirror,1,0,0,1.16);
  bctx.restore();
  bctx.fillStyle='rgba(0,0,0,.12)';bctx.fillRect(0,0,width,height);
  editorDrawVideoLayer(bctx,video,width,height,'contain',mirror,transform.scale,transform.x,transform.y,1);
 }else{
  editorDrawVideoLayer(bctx,video,width,height,framing==='crop'?'cover':'contain',mirror,transform.scale,transform.x,transform.y,1);
 }
 ctx.drawImage(buffer,0,0);
 const masks=editorMasksAt(video.currentTime||0);
 for(const mask of masks){
  const rect=mask.rect;if(!rect||rect.w<.01||rect.h<.01)continue;
  const x=Math.max(0,Math.min(width-1,rect.x*width)),y=Math.max(0,Math.min(height-1,rect.y*height));
  const w=Math.max(1,Math.min(width-x,rect.w*width)),h=Math.max(1,Math.min(height-y,rect.h*height));
  ctx.save();ctx.beginPath();if(mask.shape==='ellipse'){ctx.ellipse(x+w/2,y+h/2,w/2,h/2,0,0,Math.PI*2);}else ctx.rect(x,y,w,h);ctx.clip();
  if(mask.effect==='solid'||mask.effect==='tint'){ctx.globalAlpha=Number(mask.opacity??1);ctx.fillStyle=mask.color||'#111111';ctx.fillRect(x,y,w,h);}
  else if(mask.effect==='pixelate'){
   const cell=Math.max(3,Number(mask.strength)||18),small=document.createElement('canvas');small.width=Math.max(1,Math.round(w/cell));small.height=Math.max(1,Math.round(h/cell));
   const sctx=small.getContext('2d');sctx.imageSmoothingEnabled=false;sctx.drawImage(buffer,x,y,w,h,0,0,small.width,small.height);ctx.imageSmoothingEnabled=false;ctx.drawImage(small,0,0,small.width,small.height,x,y,w,h);ctx.imageSmoothingEnabled=true;
  }else{ctx.filter=`blur(${Math.max(2,Number(mask.strength)||18)}px)`;ctx.drawImage(buffer,0,0);ctx.filter='none';}
  ctx.restore();
 }
 const selected=(stateUI.editorMasks||[]).find(m=>m.id===stateUI.editorMaskActiveId),selectedRect=selected?masks.find(m=>m.id===selected.id)?.rect:null;
 if($('#enableBlur')?.checked&&selectedRect)editorDrawBlurSelection(ctx,selectedRect,width,height);
}
function editorMasksAt(time){
 const start=Number(stateUI.editorMaskStart??(Number($('#reviewStart')?.value)||0)),local=Math.max(0,Number(time||0)-start);
 return (stateUI.editorMasks||[]).filter(m=>m.enabled!==false).map(mask=>{
  const keys=(mask.keyframes||[]).slice().sort((a,b)=>a.t-b.t);let rect={x:mask.x,y:mask.y,w:mask.w,h:mask.h};
  if(mask.id===stateUI.editorMaskActiveId&&stateUI.reviewBlurDirty&&stateUI.reviewBlur){rect={...stateUI.reviewBlur};}
  else if(keys.length){
   if(local<=keys[0].t)rect={...keys[0]};
   else if(local>=keys[keys.length-1].t)rect={...keys[keys.length-1]};
   else for(let i=0;i<keys.length-1;i++){const a=keys[i],b=keys[i+1];if(local>=a.t&&local<=b.t){const f=(local-a.t)/Math.max(.0001,b.t-a.t);rect={x:a.x+(b.x-a.x)*f,y:a.y+(b.y-a.y)*f,w:a.w+(b.w-a.w)*f,h:a.h+(b.h-a.h)*f};break;}}
  }
  return {...mask,rect};
 });
}
function ensureEditorCanvas2D(){
 let canvas=$('#editorCanvas');if(!canvas)return null;
 if(stateUI.editorGpu){try{stateUI.editorGpu.destroy?.();}catch(_){}stateUI.editorGpu=null;}
 if(!stateUI.editorGpuFallback){
  const replacement=document.createElement('canvas');replacement.id='editorCanvas';replacement.setAttribute('aria-label','Предпросмотр кадра');
  replacement.width=canvas.width||720;replacement.height=canvas.height||1280;canvas.replaceWith(replacement);canvas=replacement;
  stateUI.editorGpuFallback=true;bindBlurLayer(canvas);
 }
 return canvas;
}
function renderEditorFrame(){
 if(stateUI.wbRawSource&&!stateUI.timelinePreviewActive){if(typeof wbSyncMonitor==='function')wbSyncMonitor();return;}
 updateEditorCaptionOverlay();
 let canvas=$('#editorCanvas');const video=$('#reviewVideo');if(!canvas)return;
 const [width,height]=editorCanvasDimensions($('#reviewAspect')?.value||'9:16');
 if(!stateUI.editorSourceGuide&&(canvas.width!==width||canvas.height!==height)){canvas.width=width;canvas.height=height;}
 if(stateUI.timelinePreviewActive&&typeof timelineTracks!=='undefined'&&timelineTracks.some(track=>(track.clips||[]).length)){
  const time=Number(stateUI.timelineOutputTime)||0;
  const data=syncTimelinePreviewPlayers(Math.min(time,Math.max(0,timelineDurationSeconds()-projectFrameSeconds())),Boolean(stateUI.timelinePlayback));
  stateUI.timelinePreviewFrameData={time,data};stateUI.timelineBuffering=Boolean(data.pending);
  const status=$('#editorGpuStatus'),notice=$('#editorPreviewNotice');if(typeof wbSyncMonitor==='function')wbSyncMonitor();
  if(notice){notice.hidden=!(data.pending||data.failed||!data.layers.length);notice.textContent=data.failed?'Не удалось декодировать материал. Проверь исходник.':data.pending?'Подготовка кадра…':'Пустой участок шкалы';}
  if(data.failed&&stateUI.timelinePlayback)stopTimelinePlayback(false);
  if(data.pending||data.failed){if(status)status.textContent=data.failed?'Ошибка медиа':'Буферизация';return;}
  if(stateUI.editorSourceGuide&&data.layers.length){renderEditorSourceGuide(data.layers.find(l=>l.clip.id===stateUI.editorPreviewClipId)||data.layers.at(-1));if(status)status.textContent='Исходник · рамка';return;}
  const ok=renderTimelineComposite(time,Boolean(stateUI.timelinePlayback));
  if(status){status.textContent=ok?'GPU · '+data.layers.length+' сл.':'Превью · '+data.layers.length+' сл.';status.classList.toggle('fallback',!ok);}
  if(ok)return;
  ensureEditorCanvas2D();renderTimelineComposite2D(time);return;
 }
 if(!video)return;
 if(video.readyState<2){
  const status=$('#editorGpuStatus');
  if(status)status.textContent='Ожидаю кадр';
  return;
 }
 if(!stateUI.editorGpuAttempted){stateUI.editorGpuAttempted=true;stateUI.editorGpu=window.ClipperGpuCompositor?new window.ClipperGpuCompositor(canvas):null;}
 const masks=editorMasksAt(video.currentTime||0);
 const active=(stateUI.editorMasks||[]).find(m=>m.id===stateUI.editorMaskActiveId);
 const activeRect=active?editorMasksAt(video.currentTime||0).find(m=>m.id===active.id)?.rect:null;
 if(stateUI.editorGpu?.ready){
  const transform=editorTransformValues();
  const ok=stateUI.editorGpu.render(video,{width,height,framing:$('#reviewFraming')?.value||'blur_background',
   mirror:Boolean($('#reviewMirror')?.checked),scale:transform.scale,offsetX:transform.x,offsetY:transform.y,
   bgBlur:8,masks,selection:$('#enableBlur')?.checked?activeRect:null});
  const status=$('#editorGpuStatus');if(status){status.textContent=ok?'GPU · WEBGL2':'GPU · ОЖИДАНИЕ';status.classList.toggle('fallback',!ok);}
  if(ok)return;
  ensureEditorCanvas2D();
 }
 if(stateUI.editorGpu&&!stateUI.editorGpu.ready)ensureEditorCanvas2D();
 const status=$('#editorGpuStatus');if(status){status.textContent='Совместимое превью';status.classList.add('fallback');}
 renderEditorFrame2D();
}
function editorRenderLoop(){
 if(stateUI.editorRenderFrameId)cancelAnimationFrame(stateUI.editorRenderFrameId);
 let lastPaint=0;
 const tick=()=>{
  if(stateUI.timelinePlayback&&stateUI.timelinePreviewActive){
   const now=performance.now(),total=timelineDurationSeconds();
   if(now-lastPaint<1000/Math.min(30,projectFps())-3){stateUI.editorRenderFrameId=requestAnimationFrame(tick);return;}lastPaint=now;
   renderEditorFrame();
   if(!stateUI.timelinePlayback){stateUI.editorRenderFrameId=0;return;}
   if(stateUI.timelineBuffering){stateUI.timelinePlaybackStartTime=stateUI.timelineOutputTime;stateUI.timelinePlaybackWallStart=now;}
   else {
    const next=Number(stateUI.timelinePlaybackStartTime||0)+Math.max(0,(now-Number(stateUI.timelinePlaybackWallStart||now))/1000);
    const previewEnd=Number(stateUI.transitionPreviewUntil)||total;
    if(next>=Math.min(total,previewEnd)){stateUI.timelineOutputTime=Math.min(total,previewEnd);stopTimelinePlayback(false);renderTimelinePlayhead();renderEditorFrame();stateUI.editorRenderFrameId=0;return;}
    stateUI.timelineOutputTime=snapTimelineSeconds(next,true);
   }
   renderTimelinePlayhead();
   stateUI.editorRenderFrameId=requestAnimationFrame(tick);return;
  }
  renderEditorFrame();
  const video=$('#reviewVideo');
  if(video&&!video.paused&&!video.ended)stateUI.editorRenderFrameId=requestAnimationFrame(tick);
  else stateUI.editorRenderFrameId=0;
 };
 tick();
}
function updateEditorPreview(){
 const canvas=$('#editorCanvas');
 if(!canvas)return;
 const aspect=$('#reviewAspect')?.value||'9:16';
 const [width,height]=stateUI.editorSourceGuide&&stateUI.editorGuideSize?stateUI.editorGuideSize:editorCanvasDimensions(aspect);
 if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
 const frame=canvas.parentElement;
 if(frame){
  frame.style.aspectRatio=`${width} / ${height}`;
  const shell=frame.parentElement,controls=shell?.querySelector('.editor-player-controls');
  const availableH=Math.max(80,(shell?.clientHeight||height)-(controls?.offsetHeight||0)-8);
  const availableW=Math.max(80,shell?.clientWidth||width);
  const fit=Math.min(availableW/width,availableH/height);
  frame.style.width=`${Math.round(width*fit)}px`;frame.style.height=`${Math.round(height*fit)}px`;
 }
 canvas.classList.toggle('blur-mode',Boolean($('#enableBlur')?.checked));
 const zoom=$('#reviewZoomValue');if(zoom)zoom.textContent=`${Number($('#reviewZoom')?.value)||100}%`;
 const px=$('#reviewPositionXValue');if(px)px.textContent=`${Number($('#reviewPositionX')?.value)||0}%`;
 const py=$('#reviewPositionYValue');if(py)py.textContent=`${Number($('#reviewPositionY')?.value)||0}%`;
 const strengthValue=$('#reviewBlurStrengthValue');
 if(strengthValue)strengthValue.textContent=`${Number($('#reviewBlurStrength')?.value)||18} / 64`;
 const featherValue=$('#editorMaskFeatherValue');if(featherValue)featherValue.textContent=`${Number($('#editorMaskFeather')?.value)||0}%`;
 const aspectLabel=$('#editorOutputAspect');
 if(aspectLabel)aspectLabel.textContent=`${aspect} · ${editorAspectDimensions(aspect)}`;
 updateEditorSummary();renderEditorFrame();
}
function updateEditorSummary(){
 const start=Number($('#reviewStart')?.value)||0;
 const end=Number($('#reviewEnd')?.value)||0;
 const duration=end>start?end-start:0;
 const out=$('#editorOutputDuration');
 if(out)out.textContent=duration?`${dur(duration)} (${duration.toFixed(1)} сек)`:'Проверь начало и конец';
 const effects=[];
 if($('#reviewMirror')?.checked)effects.push('зеркало');
 if($('#reviewFraming')?.value==='crop')effects.push('обрезка');
 if($('#reviewFraming')?.value==='blur_background')effects.push('размытый фон');
 const masks=(stateUI.editorMasks||[]).filter(m=>m.enabled!==false);if(masks.length)effects.push(`${masks.length} маск${masks.length===1?'а':masks.length<5?'и':'ок'}`);
 const transform=editorTransformValues();if(Math.abs(transform.scale-1)>.001||Math.abs(transform.x)>.001||Math.abs(transform.y)>.001)effects.push(`масштаб ${Math.round(transform.scale*100)}%`);
 const node=$('#editorOutputEffects');
 if(node)node.textContent=effects.length?effects.join(' · '):'Нет';
}
function editorClock(seconds){
 const s=Math.max(0,Number(seconds)||0);
 return timecode(s);
}
function updateEditorPlayback(){
 if(typeof wbSyncMonitor==='function')wbSyncMonitor();
 const video=$('#reviewVideo'),seek=$('#editorSeek'),time=$('#editorTime'),play=$('#editorPlayToggle');
 if(stateUI.timelinePreviewActive&&typeof timelineTracks!=='undefined'&&timelineTracks.some(track=>track.type==='video'&&(track.clips||[]).length)){
  const duration=timelineDurationSeconds(),position=Math.max(0,Math.min(duration,Number(stateUI.timelineOutputTime)||0));
  if(seek){seek.max=String(Math.max(0,duration));seek.step=String(projectFrameSeconds());if(document.activeElement!==seek)seek.value=String(position);}
  if(time)time.textContent=`${formatTimelineRuler(position)} / ${formatTimelineRuler(duration)}`;
  if(play)play.textContent=stateUI.timelinePlayback?'Ⅱ':'▶';return;
 }
 if(!video)return;
 const duration=Number.isFinite(video.duration)?video.duration:0;
 if(seek){seek.max=String(Math.max(0,duration));seek.step=String(sourceFrameSeconds());if(document.activeElement!==seek)seek.value=String(video.currentTime||0);}
 if(time)time.textContent=`${editorClock(video.currentTime)} / ${editorClock(duration)}`;
 if(play)play.textContent=video.paused?'▶':'Ⅱ';
}
function renderBlurKeyframes(){
 const host=$('#blurKeyframeList');
 if(!host)return;
 const keys=stateUI.reviewBlurKeyframes||[];
 if(!keys.length){
  host.innerHTML='<span class="input-hint">Нарисуй рамку на превью. Перемести её в следующую точку времени и нажми «Ключевой кадр».</span>';
 }else{
  host.innerHTML=keys.map((k,i)=>{const label=editorClock(k.at);return `<span class="blur-keyframe-entry"><button class="blur-keyframe-chip" data-blur-keyframe="${i}" title="Перейти к позиции ${label}">${label}</button><button class="blur-keyframe-remove" data-blur-keyframe-remove="${i}" title="Удалить ключевой кадр" aria-label="Удалить ключевой кадр">×</button></span>`;}).join('');
 }
 const activeRect=stateUI.reviewBlur||editorBlurRectAt($('#reviewVideo')?.currentTime||0);
 const enabled=$('#enableBlur')?.checked&&Boolean(activeRect&&activeRect.w>=.01&&activeRect.h>=.01);
 if($('#blurKeyframeAdd'))$('#blurKeyframeAdd').disabled=!enabled;
 if($('#blurKeyframeReset'))$('#blurKeyframeReset').disabled=!keys.length;
 updateEditorSummary();
}
function drawBlurSelection(){renderEditorFrame();}
function loadReviewChoice(choice){
 stateUI.wbRawSource=false;
 stateUI.reviewCurrent=choice;$('#editorPreviewNotice').hidden=true;stateUI.editorSourceGuide=false;stateUI.editorWebcamDrawing=false;$('#editorSourceGuide').textContent='Исходник + рамка';stateUI.timelinePreviewActive=false;stateUI.timelinePlayback=false;
 if($('#timelinePreviewFirst'))$('#timelinePreviewFirst').textContent='Воспроизвести монтаж';
 for(const player of (stateUI.timelinePreviewPlayers||new Map()).values()){if(!player.video.paused)player.video.pause();timelinePlayerSetGain(player,0);}
 stateUI.editorGpu?.destroy?.();stateUI.editorGpuAttempted=false;stateUI.editorGpu=null;stateUI.editorGpuFallback=false;stateUI.editorMasks=[];stateUI.editorMaskActiveId='';stateUI.editorMaskStart=0;
 stateUI.reviewBlur=null;stateUI.reviewBlurKeyframes=[];stateUI.reviewBlurDirty=false;
 $('#enableBlur').checked=false;$('#reviewMirror').checked=false;renderEditorMasks();
 $('#reviewZoom').value='100';$('#reviewPositionX').value='0';$('#reviewPositionY').value='0';
 const host=$('#reviewPreview');host.replaceChildren();
 const info=reviewInfo();
 if(!info){host.innerHTML='<div class="editor-bin-empty wb-monitor-empty"><b>Открой видео</b><span>Импортируй файл или выбери материал в медиабраузере.</span><button class="button button-primary" type="button" id="wbEmptyImport">Импортировать видео</button></div>';if(typeof wbSyncEditor==='function')wbSyncEditor();return;}
 const media=sourceMap(info.source_id);
 if(typeof timelineTracks!=='undefined'&&!timelineTracks.some(t=>t.clips?.length)&&media?.width&&media?.height){
   const r=media.width/media.height;$('#reviewAspect').value=r>1.25?'16:9':r<.8?'9:16':'1:1';
 }
 const twitch=info.kind==='vod'&&!info.local;
 $('#reviewStart').value='0';$('#reviewEnd').value=info.duration?Math.min(info.duration,60):60;stateUI.editorMaskStart=0;
 $('#reviewHint').textContent=twitch
  ?'Это удалённый Twitch VOD. Для монтажа сначала скачай исходный материал в медиатеку.'
  :'Предпросмотр кадрирования, зеркала, трансформации и блюра обновляется до экспорта.';
 $('#editorSourceState').textContent=info.local?'Файл готов к монтажу.':'Удалённый Twitch VOD. Скачай его, чтобы включить монтаж.';
 if(twitch){
  const match=/\/videos\/(\d+)$/.exec(info.vod||'');
  if(!match){host.textContent='Неверная ссылка.';return;}
  const iframe=document.createElement('iframe');iframe.title='Twitch VOD';iframe.referrerPolicy='strict-origin-when-cross-origin';
  iframe.allow='autoplay; fullscreen';iframe.src='https://player.twitch.tv/?video=v'+match[1]+'&parent='+encodeURIComponent(location.hostname)+'&autoplay=false';host.appendChild(iframe);
 }else{
  const shell=document.createElement('div');shell.className='editor-stage-shell';
  const frame=document.createElement('div');frame.className='editor-canvas-frame';
  const canvas=document.createElement('canvas');canvas.id='editorCanvas';canvas.setAttribute('aria-label','Предпросмотр кадра');
  const video=document.createElement('video');video.id='reviewVideo';video.className='editor-source-video';video.playsInline=true;video.preload='auto';video.src=info.media;
  frame.appendChild(canvas);const caption=document.createElement('div');caption.id='editorCaptionOverlay';caption.hidden=true;frame.appendChild(caption);shell.append(frame,video);host.appendChild(shell);
  const controls=document.createElement('div');controls.className='editor-player-controls';
  controls.innerHTML=`<button id="editorPlayToggle" class="player-control-button" type="button" aria-label="Воспроизвести" data-help="Воспроизвести или поставить на паузу">▶</button>
   <button id="editorStepBack" class="player-control-button" type="button" title="Назад на один кадр">−1 кадр</button>
   <input id="editorSeek" type="range" min="0" max="1" step="0.033333" value="0" aria-label="Позиция видео">
   <button id="editorStepForward" class="player-control-button" type="button" title="Вперёд на один кадр">+1 кадр</button>
   <span id="editorTime" class="editor-time">00:00:00 / 00:00:00</span>`;
  shell.appendChild(controls);
  video.addEventListener('loadedmetadata',()=>{
   if(info.duration===0&&Number.isFinite(video.duration))$('#reviewEnd').value=Math.min(video.duration,60);
   updateEditorPlayback();updateEditorPreview();
  });
  video.addEventListener('loadeddata',()=>{updateEditorPreview();});
  video.addEventListener('timeupdate',()=>{updateEditorPlayback();renderEditorFrame();handleTimelinePlaybackTimeUpdate(video);});
  video.addEventListener('play',()=>{if($('#editorPlayToggle'))$('#editorPlayToggle').textContent='Ⅱ';if(typeof wbSyncMonitor==='function')wbSyncMonitor();editorRenderLoop();});
  video.addEventListener('pause',()=>{if($('#editorPlayToggle'))$('#editorPlayToggle').textContent='▶';if(typeof wbSyncMonitor==='function')wbSyncMonitor();editorRenderLoop();});
  video.addEventListener('seeking',renderEditorFrame);video.addEventListener('seeked',()=>{renderEditorFrame();updateEditorPlayback();});
  video.addEventListener('ended',()=>{handleTimelinePlaybackEnded(video);updateEditorPlayback();});
  $('#editorPlayToggle').addEventListener('click',()=>{
   if(stateUI.timelinePreviewActive&&timelineTracks.some(track=>track.type==='video'&&(track.clips||[]).length)){stateUI.timelinePlayback?stopTimelinePlayback():startTimelinePlayback();return;}
   video.paused?video.play().catch(()=>{}):video.pause();
  });
  $('#editorSeek').addEventListener('input',e=>{if(stateUI.timelinePreviewActive){timelineSeekOutput(Number(e.target.value)||0);return;}video.currentTime=Number(e.target.value)||0;});
  $('#editorStepBack').addEventListener('click',()=>{if(stateUI.timelinePreviewActive){stopTimelinePlayback(false);timelineSeekOutput(Math.max(0,(stateUI.timelineOutputTime||0)-projectFrameSeconds()));return;}video.pause();video.currentTime=Math.max(0,video.currentTime-sourceFrameSeconds());});
  $('#editorStepForward').addEventListener('click',()=>{if(stateUI.timelinePreviewActive){stopTimelinePlayback(false);timelineSeekOutput(Math.min(timelineDurationSeconds(),(stateUI.timelineOutputTime||0)+projectFrameSeconds()));return;}video.pause();video.currentTime=Math.min(video.duration||Infinity,video.currentTime+sourceFrameSeconds());});
  bindBlurLayer(canvas);updateEditorPreview();updateEditorPlayback();
 }
 const isVod=info.kind==='vod'&&!info.local;
 $('#loadVodInfo').disabled=!isVod;$('#downloadSection').disabled=!isVod;$('#downloadSection').hidden=!isVod;$('#editorVodDownloadHint').hidden=!isVod;
 $('#startRemoteAuto').disabled=!isVod;
 $('#saveReviewEdit').disabled=!info.local;
 $('#timelineAdd').disabled=!info.local;$('#timelineAddEffectClip').disabled=!info.local;
 $('#markReviewStart').disabled=twitch;$('#markReviewEnd').disabled=twitch;
 $('#enableBlur').disabled=!info.local;$('#reviewMirror').disabled=!info.local;
 $('#editorMaskAdd').disabled=!info.local;$('#editorMaskDelete').disabled=true;$('#editorMaskEffect').disabled=!info.local;$('#editorMaskShape').disabled=!info.local;$('#editorMaskFeather').disabled=!info.local;$('#editorMaskColor').disabled=!info.local;$('#reviewBlurStrength').disabled=!info.local;
 $('#reviewZoom').disabled=!info.local;$('#reviewPositionX').disabled=!info.local;$('#reviewPositionY').disabled=!info.local;
 $('#blurKeyframeAdd').disabled=true;$('#blurKeyframeReset').disabled=true;
 $('#reviewBlurCoordinates').textContent='Перетащи рамку на нужный объект. Размер рамки можно менять за углы.';
 renderBlurKeyframes();updateEditorPreview();
 if(typeof resetTimeline==='function')resetTimeline(choice);
 loadEditorAIMoments();
}
function bindBlurLayer(canvas){
 let gesture=null;
 function point(e){const r=canvas.getBoundingClientRect();return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};}
 function nearestHandle(p,b){
  if(!b)return null;const corners=[['nw',b.x,b.y],['ne',b.x+b.w,b.y],['sw',b.x,b.y+b.h],['se',b.x+b.w,b.y+b.h]];
  let best=null,dist=.035;
  for(const [name,x,y] of corners){const d=Math.hypot(p.x-x,p.y-y);if(d<dist){best=name;dist=d;}}
  return best;
 }
 canvas.addEventListener('pointerdown',e=>{
  if(e.button!==0)return;const p=point(e),video=$('#reviewVideo');
  if(stateUI.editorSourceGuide){if(!stateUI.editorWebcamDrawing)return;gesture={mode:'webcam',start:p};canvas.setPointerCapture(e.pointerId);e.preventDefault();return;}
  if($('#enableBlur').checked){const hit=[...(stateUI.editorMasks||[])].reverse().find(m=>p.x>=m.x&&p.x<=m.x+m.w&&p.y>=m.y&&p.y<=m.y+m.h);if(hit&&hit.id!==stateUI.editorMaskActiveId)setActiveEditorMask(hit.id);}
  if(stateUI.timelineSelected>=0)timelinePushHistory();
  if($('#enableBlur').checked){
   const current=editorBlurRectAt(video?.currentTime||0),handle=nearestHandle(p,current);
   let mode='draw',anchor=null;
   if(handle&&current){mode='resize';anchor={x:handle.includes('w')?current.x+current.w:current.x,y:handle.includes('n')?current.y+current.h:current.y};}
   else if(current&&p.x>=current.x&&p.x<=current.x+current.w&&p.y>=current.y&&p.y<=current.y+current.h)mode='move';
   gesture={mode,start:p,last:p,rect:current?{...current}:null,anchor};
  }else{
   gesture={mode:'transform',start:p,last:p,initial:editorTransformValues()};
  }
  canvas.setPointerCapture(e.pointerId);canvas.classList.add('dragging');e.preventDefault();
 });
 canvas.addEventListener('pointermove',e=>{
  if(!gesture)return;const p=point(e);
  if(gesture.mode==='webcam'){stateUI.editorWebcamDraft={x:Math.min(p.x,gesture.start.x),y:Math.min(p.y,gesture.start.y),w:Math.abs(p.x-gesture.start.x),h:Math.abs(p.y-gesture.start.y)};renderEditorFrame();return;}
  if(gesture.mode==='transform'){
   const dx=(p.x-gesture.start.x)*100,dy=(p.y-gesture.start.y)*100;
   $('#reviewPositionX').value=String(Math.max(-50,Math.min(50,Math.round(gesture.initial.x*100+dx))));
   $('#reviewPositionY').value=String(Math.max(-50,Math.min(50,Math.round(gesture.initial.y*100+dy))));
   syncSelectedClipEffectsFromEditor(false);updateEditorPreview();return;
  }
  let b;
  if(gesture.mode==='draw'){
   b={x:Math.min(gesture.start.x,p.x),y:Math.min(gesture.start.y,p.y),w:Math.abs(p.x-gesture.start.x),h:Math.abs(p.y-gesture.start.y)};
  }else if(gesture.mode==='move'&&gesture.rect){
   const old=gesture.rect;b={...old,x:Math.max(0,Math.min(1-old.w,old.x+p.x-gesture.last.x)),y:Math.max(0,Math.min(1-old.h,old.y+p.y-gesture.last.y))};gesture.rect=b;gesture.last=p;
  }else if(gesture.mode==='resize'&&gesture.rect){
   const a=gesture.anchor;b={x:Math.min(a.x,p.x),y:Math.min(a.y,p.y),w:Math.abs(p.x-a.x),h:Math.abs(p.y-a.y)};
  }
  if(b){stateUI.reviewBlur={x:Math.max(0,Math.min(1,b.x)),y:Math.max(0,Math.min(1,b.y)),w:Math.max(.01,Math.min(1-b.x,b.w)),h:Math.max(.01,Math.min(1-b.y,b.h))};stateUI.reviewBlurDirty=true;renderEditorFrame();}
 });
 const finish=()=>{
  if(!gesture)return;if(gesture.mode==='webcam'){gesture=null;finishEditorWebcamDraw();return;}const wasTransform=gesture.mode==='transform';gesture=null;canvas.classList.remove('dragging');
  if(!wasTransform){const b=stateUI.reviewBlur;if(b&&b.w>=.01&&b.h>=.01){
    const active=editorActiveMask();if(active){Object.assign(active,{x:b.x,y:b.y,w:b.w,h:b.h});}
    $('#reviewBlurCoordinates').textContent=`Область ${(b.w*100).toFixed(0)} × ${(b.h*100).toFixed(0)}% · X ${(b.x*100).toFixed(0)}% · Y ${(b.y*100).toFixed(0)}%`;
    renderEditorMasks();renderBlurKeyframes();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);stateUI.reviewBlurDirty=false;
   }else $('#reviewBlurCoordinates').textContent='Нарисуй прямоугольник больше 1% кадра.';
  }
  renderEditorFrame();
 };
 canvas.addEventListener('contextmenu',e=>{e.preventDefault();const p=point(e),hit=[...(stateUI.editorMasks||[])].reverse().find(m=>p.x>=m.x&&p.x<=m.x+m.w&&p.y>=m.y&&p.y<=m.y+m.h);if(hit){setActiveEditorMask(hit.id);if(confirm('Удалить выбранную маску?'))deleteEditorMask();}});
 canvas.addEventListener('pointerup',finish);canvas.addEventListener('pointercancel',finish);
}
function reviewBounds(){
 const a=Number($('#reviewStart').value),b=Number($('#reviewEnd').value);
 if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b<=a)throw Error('Проверь начало и конец отрезка.');
 return {start:a,end:b};
}
function editorActiveMask(){return (stateUI.editorMasks||[]).find(m=>m.id===stateUI.editorMaskActiveId)||null;}
function renderEditorMasks(){
 const host=$('#editorMaskList');if(!host)return;const masks=stateUI.editorMasks||[];
 if(!masks.length)host.innerHTML='<span class="input-hint">Масок пока нет. Создай маску и нарисуй область на кадре.</span>';
 else host.innerHTML=masks.map((m,i)=>`<button type="button" class="editor-mask-item ${m.id===stateUI.editorMaskActiveId?'active':''}" data-editor-mask="${escapeHtml(m.id)}"><span><b>${i+1}. ${escapeHtml(m.name||m.effect)}</b><br><small>${m.effect==='blur'?'Размытие':m.effect==='pixelate'?'Пикселизация':'Заливка'} · ${m.shape==='ellipse'?'эллипс':'прямоугольник'}</small></span><small>${m.enabled===false?'Выкл':'Вкл'}</small></button>`).join('');
 const active=editorActiveMask();$('#editorMaskDelete').disabled=!active;$('#editorMaskApplySelected').disabled=!active;
 if(active){$('#editorMaskEffect').value=active.effect||'blur';$('#editorMaskShape').value=active.shape||'rect';$('#reviewBlurStrength').value=String(active.strength||18);$('#editorMaskFeather').value=String(Math.round((active.feather||0)*100));$('#editorMaskColor').value=active.color||'#111111';$('#editorMaskOpacity').value=Math.round(Number(active.opacity??1)*100);$('#enableBlur').checked=active.enabled!==false;}
 const f=$('#editorMaskFeatherValue');if(f)f.textContent=`${Number($('#editorMaskFeather').value)||0}%`;
}
function setActiveEditorMask(id){
 const mask=(stateUI.editorMasks||[]).find(m=>m.id===id);if(!mask)return;
 stateUI.editorMaskActiveId=id;stateUI.reviewBlur={x:mask.x,y:mask.y,w:mask.w,h:mask.h};
 const start=Number($('#reviewStart').value)||0;stateUI.editorMaskStart=start;
 stateUI.reviewBlurKeyframes=(mask.keyframes||[]).map(k=>({at:start+Number(k.t||0),x:k.x,y:k.y,w:k.w,h:k.h}));
 stateUI.reviewBlurDirty=false;renderEditorMasks();renderBlurKeyframes();updateEditorPreview();
}
function addEditorMask(){
 if(!timelineCanEdit()||activeTimelineTrack()?.type==='audio'||activeTimelineTrack()?.locked)throw Error('Выбери незаблокированный видеоклип или слой эффектов.');
 if(stateUI.timelineSelected>=0)timelinePushHistory();
 const effect=$('#editorMaskEffect').value||'blur',id='mask-'+Math.random().toString(36).slice(2,10);
 const mask={id,name:effect==='blur'?'Маска размытия':effect==='pixelate'?'Пикселизация':effect==='tint'?'Серый фильтр':'Цветная заливка',effect,
  shape:$('#editorMaskShape').value||'rect',x:effect==='tint'?0:.36,y:effect==='tint'?0:.32,w:effect==='tint'?1:.28,h:effect==='tint'?1:.28,opacity:effect==='tint'?.08:1,feather:effect==='tint'?0:(Number($('#editorMaskFeather').value)||0)/100,
  strength:Number($('#reviewBlurStrength').value)||18,color:effect==='tint'?'#808080':$('#editorMaskColor').value||'#111111',enabled:true,keyframes:[]};
 stateUI.editorMasks=stateUI.editorMasks||[];if(stateUI.editorMasks.length>=16)throw Error('В предпросмотре поддерживается до 16 масок.');
 stateUI.editorMasks.push(mask);stateUI.editorMaskActiveId=id;stateUI.reviewBlur={x:mask.x,y:mask.y,w:mask.w,h:mask.h};stateUI.reviewBlurKeyframes=[];stateUI.reviewBlurDirty=false;
 stateUI.editorMaskStart=Number($('#reviewStart').value)||0;$('#enableBlur').checked=true;renderEditorMasks();renderBlurKeyframes();syncSelectedClipEffectsFromEditor(false);updateEditorPreview();
}
function deleteEditorMask(){
 const id=stateUI.editorMaskActiveId;if(!id)return;if(stateUI.timelineSelected>=0)timelinePushHistory();
 stateUI.editorMasks=(stateUI.editorMasks||[]).filter(m=>m.id!==id);stateUI.editorMaskActiveId=stateUI.editorMasks[0]?.id||'';
 if(stateUI.editorMaskActiveId)setActiveEditorMask(stateUI.editorMaskActiveId);else{stateUI.reviewBlur=null;stateUI.reviewBlurKeyframes=[];$('#enableBlur').checked=false;renderEditorMasks();renderBlurKeyframes();updateEditorPreview();}
 if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);
}
function syncActiveMaskControls(){
 const mask=editorActiveMask();if(!mask)return;
 const previous=mask.effect;mask.effect=$('#editorMaskEffect').value;if(mask.effect==='tint'&&previous!=='tint'){$('#editorMaskOpacity').value=8;$('#editorMaskColor').value='#808080';}mask.opacity=Number($('#editorMaskOpacity').value)/100;mask.shape=$('#editorMaskShape').value;mask.strength=Number($('#reviewBlurStrength').value)||18;
 mask.feather=(Number($('#editorMaskFeather').value)||0)/100;mask.color=$('#editorMaskColor').value||'#111111';
 mask.enabled=$('#enableBlur').checked;
 renderEditorMasks();updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);
}
function activeBlurOptions(){
 const masks=JSON.parse(JSON.stringify(stateUI.editorMasks||[]));
 const active=masks.find(m=>m.id===stateUI.editorMaskActiveId);
 const start=Number($('#reviewStart').value)||0,end=Number($('#reviewEnd').value)||0;
 if(active){
  const rect=stateUI.reviewBlur;if(rect){active.x=rect.x;active.y=rect.y;active.w=rect.w;active.h=rect.h;}
  active.enabled=$('#enableBlur').checked;
  active.effect=$('#editorMaskEffect')?.value||active.effect;active.shape=$('#editorMaskShape')?.value||active.shape;
  active.strength=Number($('#reviewBlurStrength')?.value)||active.strength||18;
  active.opacity=Number($('#editorMaskOpacity')?.value??100)/100;active.feather=(Number($('#editorMaskFeather')?.value)||0)/100;active.color=$('#editorMaskColor')?.value||active.color||'#111111';
  active.keyframes=(stateUI.reviewBlurKeyframes||[]).map(k=>({t:Number(Math.max(0,k.at-start).toFixed(6)),x:k.x,y:k.y,w:k.w,h:k.h})).filter(k=>k.t<=end-start+.05);
 }
 if(!masks.length&&$('#enableBlur').checked){
  const rect=stateUI.reviewBlur;if(!rect)throw Error('Создай маску и нарисуй область на превью.');
  masks.push({id:'mask-legacy',name:'Маска размытия',effect:'blur',shape:'rect',...rect,strength:Number($('#reviewBlurStrength').value)||18,feather:0,enabled:true,keyframes:(stateUI.reviewBlurKeyframes||[]).map(k=>({t:Number(Math.max(0,k.at-start).toFixed(6)),x:k.x,y:k.y,w:k.w,h:k.h}))});
 }
 return {blur:null,blur_keyframes:[],masks};
}
function addBlurKeyframe(){
 const video=$('#reviewVideo'),bounds=reviewBounds(),mask=editorActiveMask();
 if(!mask||!$('#enableBlur').checked)throw Error('Сначала создай и включи маску.');
 const rect=stateUI.reviewBlurDirty?stateUI.reviewBlur:(editorBlurRectAt(video?.currentTime??bounds.start)||stateUI.reviewBlur);
 if(!rect||rect.w<.01||rect.h<.01)throw Error('Сначала выдели область на превью.');
 const rawAt=Math.max(bounds.start,Math.min(bounds.end,video?.currentTime??bounds.start));
 const selectedClip=stateUI.timelineSelected>=0?timelineClips[stateUI.timelineSelected]:null;
 const at=selectedClip?snapSourceSeconds(Number(selectedClip.source_in??selectedClip.start)+snapTimelineSeconds(rawAt-Number(selectedClip.source_in??selectedClip.start),true),selectedClip.source_id):snapSourceSeconds(rawAt,reviewInfo()?.source_id);
 if(stateUI.timelineSelected>=0)timelinePushHistory();
 const keys=stateUI.reviewBlurKeyframes||(stateUI.reviewBlurKeyframes=[]),fixed=keys[0]||{w:rect.w,h:rect.h};
 const item={at:Number(at.toFixed(6)),x:rect.x,y:rect.y,w:fixed.w,h:fixed.h};
 if(!keys.length)keys.push({...item,at:Number(bounds.start.toFixed(6))});
 const existingIndex=keys.findIndex(k=>Math.abs(k.at-item.at)<.0005);if(existingIndex>=0)keys[existingIndex]=item;else keys.push(item);
 keys.sort((a,b)=>a.at-b.at);mask.keyframes=keys.map(k=>({t:Number((k.at-bounds.start).toFixed(6)),x:k.x,y:k.y,w:k.w,h:k.h}));
 stateUI.reviewBlur={...item};stateUI.reviewBlurDirty=false;drawBlurSelection();renderBlurKeyframes();renderEditorMasks();
 $('#reviewBlurCoordinates').textContent=`Ключевых кадров маски: ${keys.length}. Позиция интерполируется по времени.`;
 if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);
}
$('#editorMaskAdd').addEventListener('click',()=>{try{addEditorMask();}catch(e){toast(e.message,true);}});
$('#editorMaskDelete').addEventListener('click',deleteEditorMask);
$('#editorMaskList').addEventListener('click',e=>{const item=e.target.closest('[data-editor-mask]');if(item)setActiveEditorMask(item.dataset.editorMask);});
$('#editorMaskList').addEventListener('contextmenu',e=>{const item=e.target.closest('[data-editor-mask]');if(item){e.preventDefault();setActiveEditorMask(item.dataset.editorMask);if(confirm('Удалить выбранную маску?'))deleteEditorMask();}});
$('#editorMaskOpacity').addEventListener('input',syncActiveMaskControls);$('#editorMaskEffect').addEventListener('change',syncActiveMaskControls);$('#editorMaskShape').addEventListener('change',syncActiveMaskControls);
$('#reviewBlurStrength').addEventListener('input',syncActiveMaskControls);$('#editorMaskFeather').addEventListener('input',syncActiveMaskControls);$('#editorMaskColor').addEventListener('input',syncActiveMaskControls);
$('#reviewSource').addEventListener('change',e=>chooseReviewMaterial(e.target.value));
$('#enableBlur').addEventListener('change',()=>{
 if(stateUI.timelineSelected>=0)timelinePushHistory();const active=editorActiveMask();if(active)active.enabled=$('#enableBlur').checked;
 if($('#enableBlur').checked&&!stateUI.reviewBlur){$('#reviewBlurCoordinates').textContent='Нарисуй область на превью, затем добавляй ключевые кадры.';}
 renderEditorMasks();renderBlurKeyframes();updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);
});
$('#reviewAspect').addEventListener('change',updateEditorPreview);
$('#reviewFraming').addEventListener('change',()=>{syncSelectedClipEffectsFromEditor();updateEditorPreview();});
$('#reviewMirror').addEventListener('change',()=>{if(stateUI.timelineSelected>=0)timelinePushHistory();updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);});
$('#reviewZoom').addEventListener('pointerdown',()=>{if(stateUI.timelineSelected>=0)timelinePushHistory();},{once:false});
$('#reviewZoom').addEventListener('input',()=>{updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);});
$('#reviewPositionX').addEventListener('pointerdown',()=>{if(stateUI.timelineSelected>=0)timelinePushHistory();});
$('#reviewPositionX').addEventListener('input',()=>{updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);});
$('#reviewPositionY').addEventListener('pointerdown',()=>{if(stateUI.timelineSelected>=0)timelinePushHistory();});
$('#reviewPositionY').addEventListener('input',()=>{updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);});
$('#reviewBlurStrength').addEventListener('pointerdown',()=>{if(stateUI.timelineSelected>=0)timelinePushHistory();});
$('#reviewBlurStrength').addEventListener('input',()=>{updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);});
window.addEventListener('resize',updateEditorPreview);
$('#reviewStart').addEventListener('input',()=>{updateEditorSummary();renderBlurKeyframes();});
$('#reviewEnd').addEventListener('input',updateEditorSummary);
$('#blurKeyframeAdd').addEventListener('click',()=>{try{addBlurKeyframe();}catch(e){toast(e.message,true);}});
$('#blurKeyframeReset').addEventListener('click',()=>{
 if(stateUI.timelineSelected>=0)timelinePushHistory();
 stateUI.reviewBlurKeyframes=[];const active=editorActiveMask();if(active)active.keyframes=[];renderBlurKeyframes();renderEditorMasks();updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);toast('Ключевые кадры удалены. Текущая область останется статичной.');
});
$('#editorTransformReset').addEventListener('click',()=>{ $('#reviewZoom').value='100';$('#reviewPositionX').value='0';$('#reviewPositionY').value='0';updateEditorPreview();if(typeof syncSelectedClipEffectsFromEditor==='function')syncSelectedClipEffectsFromEditor(false);});
$('#editorPreviewFit').addEventListener('click',()=>{ $('#reviewZoom').value='100';$('#reviewPositionX').value='0';$('#reviewPositionY').value='0';updateEditorPreview();});
$('#editorAIMomentRefresh').addEventListener('click',loadEditorAIMoments);
$('#timelineClipVolume').addEventListener('pointerdown',()=>{if(stateUI.timelineSelected>=0)timelinePushHistory();});
$('#timelineClipOpacity').addEventListener('pointerdown',()=>{if(stateUI.timelineSelected>=0)timelinePushHistory();});
$('#timelineClipVolume').addEventListener('input',e=>{const clip=timelineClips[stateUI.timelineSelected];if(!clip)return;clip.volume=Number(e.target.value)/100;$('#timelineClipVolumeValue').textContent=`${e.target.value}%`;});
$('#timelineClipOpacity').addEventListener('input',e=>{const clip=timelineClips[stateUI.timelineSelected];if(!clip)return;clip.opacity=Number(e.target.value)/100;$('#timelineClipOpacityValue').textContent=`${e.target.value}%`;});
$('#timelineClipAudioEnabled').addEventListener('change',e=>{const clip=timelineClips[stateUI.timelineSelected];if(clip){timelinePushHistory();clip.audio_enabled=e.target.checked;}});
$('#timelineClipApply').addEventListener('click',()=>{try{applyEditorSettingsToSelectedClip();}catch(e){toast(e.message,true);}});
$('#timelineClipRemove').addEventListener('click',()=>removeSelectedTimelineClip());
$('#timelineClipDuplicate').addEventListener('click',()=>duplicateSelectedTimelineClip());
$('#timelineClipTitle').addEventListener('change',()=>{if(stateUI.timelineSelected>=0){timelinePushHistory();timelineClips[stateUI.timelineSelected].title=$('#timelineClipTitle').value.slice(0,100);renderTimeline();}});
$('#timelineClipTransition').addEventListener('change',updateSelectedTransition);
$('#timelineClipTransitionDuration').addEventListener('change',updateSelectedTransition);
$('#timelineTransitionPreview').addEventListener('click',previewSelectedTransition);
$('#timelineTransitionAll').addEventListener('click',applyTrackTransitions);
for(const id of ['timelineAutoTransitions','timelineAutoTransitionType','timelineAutoTransitionSeconds'])$('#'+id).addEventListener('change',changeAutomaticTransitions);
$('#timelineAutoApplyExisting').addEventListener('click',()=>{timelinePushHistory();for(const track of timelineTracks)if(track.type==='video'&&!track.locked)for(const c of track.clips)if(c.transition==='cut'||c.transition_auto)c.transition_auto=true;renderTimeline();renderEditorFrame();toast('Автопресет назначен обычным склейкам.');});
$('#blurKeyframeList').addEventListener('click',e=>{
 const remove=e.target.closest('[data-blur-keyframe-remove]');
 if(remove){
  stateUI.reviewBlurKeyframes.splice(Number(remove.dataset.blurKeyframeRemove),1);
  renderBlurKeyframes();toast('Ключевой кадр удалён.');return;
 }
 const chip=e.target.closest('[data-blur-keyframe]');if(!chip)return;
 const key=stateUI.reviewBlurKeyframes[Number(chip.dataset.blurKeyframe)];if(!key)return;
 const video=$('#reviewVideo');if(video){video.pause();video.currentTime=key.at;}
 stateUI.reviewBlur={...key};drawBlurSelection();
});
$('#markReviewStart').addEventListener('click',()=>{const v=$('#reviewVideo');if(v){const c=typeof timelineClips!=='undefined'?timelineClips[stateUI.timelineSelected]:null;const at=stateUI.timelinePreviewActive&&c?Number(c.source_in??c.start)+Math.min(timelineClipDuration(c),Math.max(0,(stateUI.timelineOutputTime||0)-timelineClipStart(c))):v.currentTime;$('#reviewStart').value=at.toFixed(3);updateEditorSummary();}});
$('#markReviewEnd').addEventListener('click',()=>{const v=$('#reviewVideo');if(v){const c=typeof timelineClips!=='undefined'?timelineClips[stateUI.timelineSelected]:null;const at=stateUI.timelinePreviewActive&&c?Number(c.source_in??c.start)+Math.min(timelineClipDuration(c),Math.max(0,(stateUI.timelineOutputTime||0)-timelineClipStart(c))):v.currentTime;$('#reviewEnd').value=at.toFixed(3);updateEditorSummary();}});
$('#loadVodInfo').addEventListener('click',async()=>{const info=reviewInfo();if(info?.kind!=='vod')return toast('Выбери Twitch VOD.',true);await doAction('/api/jobs/vod-info',{source_id:info.source_id},'Получение метаданных поставлено в очередь.');});
$('#downloadSection').addEventListener('click',async()=>{
 try{const info=reviewInfo();if(info?.kind!=='vod')throw Error('Выбери Twitch VOD.');
 await doAction('/api/jobs/section',{source_id:info.source_id,...reviewBounds()},'Загрузка выбранного фрагмента Twitch VOD поставлена в очередь.');
 switchPage('jobs');}catch(e){toast(e.message,true);}
});
$('#remoteScanMode').addEventListener('change',updateRemoteMode);
$('#remoteBackend').addEventListener('change',updateRemoteMode);
function updateRemoteMode(){
 const visual=['visual','multimodal'].includes($('#remoteBackend').value);
 if(visual&&$('#remoteScanMode').value==='fast_audio')$('#remoteScanMode').value='legacy_chunks';
 $('#remoteModeHelp').textContent=$('#remoteScanMode').value==='fast_audio'
  ?'Потоковый анализ речи и звука. Видеоряд предварительно не распознаётся.'
  :'Совместимый режим получает временные видеофрагменты и может учитывать смены кадров; медленнее и создаёт временные MP4.';
}
$('#startRemoteAuto').addEventListener('click',async()=>{
 try{
  const info=reviewInfo();if(info?.kind!=='vod')throw Error('Выбери Twitch VOD.');
  const backend=$('#remoteBackend').value;
  if(['speech','multimodal'].includes(backend)&&!appState.dependencies.faster_whisper)
   throw Error('Для распознавания речи установи faster-whisper или выбери только звук/кадры.');
  await api('/api/jobs/remote-auto',{source_id:info.source_id,backend,
   target_minutes:Number($('#remoteMinutes').value),min_score:Number($('#remoteScore').value),
   factory_mode:$('#remoteFactoryMode').value,assembly_mode:$('#remoteAssemblyMode').value,
   scan_mode:$('#remoteScanMode').value,fast_chunk_seconds:120,chunk_seconds:Number($('#remoteChunk').value),
   whisper_model:$('#remoteWhisper').value,language:'auto',aspect:$('#reviewAspect').value,
   short_aspect:$('#remoteShortAspect').value,framing:$('#remoteFraming').value,quality:$('#remoteQuality').value,
   short_count:Number($('#remoteShortCount').value),short_min_seconds:Number($('#remoteShortMin').value),
   short_max_seconds:Number($('#remoteShortMax').value),
   review_ollama:$('#remoteSemantic').checked&&['speech','multimodal'].includes(backend),
   ollama_model:$('#remoteOllamaModel').value});
  toast($('#remoteScanMode').value==='fast_audio'
   ?'Запущен потоковый анализ Twitch VOD.'
   :'Запущен совместимый анализ Twitch VOD с временными видеофрагментами.');
  switchPage('jobs');await refresh();
 }catch(e){toast(e.message,true);}
});
$('#saveReviewEdit').addEventListener('click',async()=>{
 try{
  const info=reviewInfo();if(!info?.local)throw Error('Для экспорта выбери локальный файл или готовый AI-клип.');
  const bounds=reviewBounds(),blur=activeBlurOptions();
  await api('/api/jobs/edit',{
   source_id:info.source_id,input_job_id:info.job_id||'',input_export_id:info.export_id||'',
   ...bounds,...blur,aspect:$('#reviewAspect').value,framing:$('#reviewFraming').value,
   mirror:$('#reviewMirror').checked,blur_strength:Number($('#reviewBlurStrength').value)||18,
   scale:editorTransformValues().scale,position_x:editorTransformValues().x,position_y:editorTransformValues().y,
   fps:projectFpsPair(),quality:$('#editorExportQuality').value||'balanced'
  });
  toast('Экспорт поставлен в очередь. Превью можно продолжать настраивать.');
  switchPage('jobs');await refresh();
 }catch(e){toast(e.message,true);}
});
/* v0.27.0 — rational timebase and independent multi-track project model. */
let timelineTracks=[];
let timelineClips=[]; // active track clip array; kept as a compatibility surface for older tools
let timelineActiveTrackId='video-1';
let timelineKey='';
let timelineDrag=-1;
let timelineTrimSnapshot='';
stateUI.timelinePreviewPlayers=stateUI.timelinePreviewPlayers||new Map();
stateUI.waveformCache=stateUI.waveformCache||new Map();
stateUI.timelinePreviewActive=Boolean(stateUI.timelinePreviewActive);
stateUI.timelineLastFps=$('#timelineFps')?.value||'30/1';
stateUI.timelineLastSnap=$('#timelineSnap')?.checked!==false;

function projectFpsPair(){
 const value=$('#timelineFps')?.value||'30/1';const [num,den]=value.split('/').map(Number);
 return {num:num||30,den:den||1,label:({ '24000/1001':'23.976','24/1':'24','25/1':'25','30000/1001':'29.97','30/1':'30','50/1':'50','60000/1001':'59.94','60/1':'60'})[value]||value};
}
function projectFps(){const p=projectFpsPair();return p.num/p.den;}
function projectFrameSeconds(){const p=projectFpsPair();return p.den/p.num;}
function projectFrameTicks(){const p=projectFpsPair();return EDITOR_TICKS_PER_SECOND*p.den/p.num;}
function secondsToProjectTicks(seconds){return Math.max(0,Math.round((Number(seconds)||0)*EDITOR_TICKS_PER_SECOND));}
function snapTicksToProjectFrame(ticks){const step=projectFrameTicks();return Math.max(0,Math.round(Number(ticks||0)/step)*step);}
function ticksToProjectFrame(ticks){return Math.max(0,Math.round(Number(ticks||0)/projectFrameTicks()));}
function syncTimelineClipTimebase(clip){
 const start=Number(clip.source_in??clip.start??0),end=Number(clip.source_out??clip.end??start),fps=projectFps();
 clip.source_in=start;clip.source_out=end;clip.start=start;clip.end=end;
 clip.source_in_ticks=secondsToProjectTicks(start);clip.source_out_ticks=secondsToProjectTicks(end);
 clip.timeline_start=snapTimelineSeconds(Math.max(0,Number(clip.timeline_start)||0));clip.timeline_start_ticks=secondsToProjectTicks(clip.timeline_start);
 clip.duration_frames=Math.max(1,Math.round(Math.max(0,end-start)*fps));
 clip.duration_ticks=Math.round(clip.duration_frames*projectFrameTicks());clip.duration=clip.duration_frames/fps;return clip;
}
function setTimelineClipStart(clip,seconds){clip.timeline_start=snapTimelineSeconds(seconds);clip.timeline_start_ticks=secondsToProjectTicks(clip.timeline_start);}
function sourceFrameSeconds(sourceId=reviewInfo()?.source_id){const source=sourceMap(sourceId);const n=Number(source?.fps_num)||30,d=Number(source?.fps_den)||1;return d/n;}
function snapSourceSeconds(seconds,sourceId=reviewInfo()?.source_id){
 const source=sourceMap(sourceId),num=Number(source?.fps_num)||30,den=Number(source?.fps_den)||1;
 const frameTicks=EDITOR_TICKS_PER_SECOND*den/num,ticks=secondsToProjectTicks(seconds);
 return Math.max(0,Math.round(ticks/frameTicks)*frameTicks/EDITOR_TICKS_PER_SECOND);
}
function createDefaultTimelineTracks(){
 return [
  {id:'video-1',type:'video',name:'Видео 1',muted:false,locked:false,solo:false,clips:[]},
  {id:'audio-1',type:'audio',name:'Аудио 1',muted:false,locked:false,solo:false,clips:[]},
  {id:'effects-1',type:'effects',name:'Эффекты 1',muted:false,locked:false,solo:false,clips:[]}
 ];
}
function activeTimelineTrack(){return timelineTracks.find(t=>t.id===timelineActiveTrackId)||timelineTracks.find(t=>t.type==='video')||timelineTracks[0]||null;}
function rebindTimelineClips(){const track=activeTimelineTrack();timelineClips=track?.clips||[];if(track)timelineActiveTrackId=track.id;}
function ensureTimelineProject(){if(!Array.isArray(timelineTracks)||!timelineTracks.length)timelineTracks=createDefaultTimelineTracks();for(const t of timelineTracks){if(!Array.isArray(t.clips))t.clips=[];}rebindTimelineClips();}
ensureTimelineProject();
function makeTimelineClip(start,end,title,options={}){
 const sourceId=options.source_id||reviewInfo()?.source_id||'',sourceStart=snapSourceSeconds(Number(options.source_in??start),sourceId),sourceEnd=snapSourceSeconds(Number(options.source_out??end),sourceId);
 const clip={id:options.id||('clip-'+Math.random().toString(36).slice(2,10)),source_id:options.source_id||reviewInfo()?.source_id||'',
  start:sourceStart,end:sourceEnd,source_in:sourceStart,source_out:sourceEnd,
  timeline_start:snapTimelineSeconds(Number(options.timeline_start)||0),duration:Number(options.duration)||Math.max(projectFrameSeconds(),Math.round(Math.max(0,sourceEnd-sourceStart)/projectFrameSeconds())*projectFrameSeconds()),
  title:title||'Сцена',transition:options.transition||'cut',transition_seconds:Number(options.transition_seconds)||.35,transition_auto:options.transition_auto??!Object.prototype.hasOwnProperty.call(options,'transition'),
  blur:options.blur||null,blur_keyframes:Array.isArray(options.blur_keyframes)?options.blur_keyframes.map(k=>({...k})):[],
  masks:Array.isArray(options.masks)?JSON.parse(JSON.stringify(options.masks)):[],
  mirror:Boolean(options.mirror),scale:Number(options.scale)||1,position_x:Number(options.position_x)||0,position_y:Number(options.position_y)||0,
  opacity:Number(options.opacity??1),volume:Number(options.volume??1),audio_fx:options.audio_fx?{...options.audio_fx}:undefined,audio_envelope:options.audio_envelope?JSON.parse(JSON.stringify(options.audio_envelope)):undefined,audio_enabled:options.audio_enabled!==false,muted:Boolean(options.muted),
  blur_strength:Number(options.blur_strength)||18,framing:options.framing||'',webcam:options.webcam?JSON.parse(JSON.stringify(options.webcam)):null};
 return syncTimelineClipTimebase(clip);
}
function normalizeTimelineClip(clip,index,cursor=0,track=null){
 const start=Number(clip.source_in??clip.start??0),end=Number(clip.source_out??clip.end??start+1);
 const normalized=makeTimelineClip(start,end,clip.title||`Клип ${index+1}`,{...clip,id:clip.id||undefined,
  source_id:track?.type==='effects'?'':(clip.source_id||reviewInfo()?.source_id||''),timeline_start:clip.timeline_start??(clip.timeline_start_ticks!=null?clip.timeline_start_ticks/EDITOR_TICKS_PER_SECOND:cursor),
  duration:clip.duration??(end-start),audio_enabled:clip.audio_enabled??(track?.type==='audio'||(track?.type==='video'&&index===0))});
 if(track?.type==='effects')normalized.source_id='';return normalized;
}
function timelineCanEdit(){return !!reviewInfo()?.local;}
function timelineProjectReady(){
 const video=timelineTracks.filter(t=>t.type==='video').flatMap(t=>t.clips||[]),clips=timelineTracks.flatMap(t=>t.type==='effects'?[]:(t.clips||[]));
 return video.length>0&&clips.length>0&&clips.every(c=>{const s=sourceMap(c.source_id);return !!(s?.local_path);});
}
// Move speech annotations with their source clip only if the mapping is unambiguous.
// An ordinary split keeps absolute timestamps; overlapping audio is not guessed.
function syncSpeechAfterClipEdit(snapshot){
 const previous=JSON.parse(snapshot);
 if(!previous.subtitles?.length&&!previous.censorRanges?.length)return;
 function audible(tracks){
  const media=tracks.filter(t=>t.type!=='effects'),solo=media.some(t=>t.solo);
  return media.filter(t=>!t.muted&&(!solo||t.solo)).flatMap(t=>(t.clips||[]).filter(c=>
   c.audio_enabled!==false&&sourceMap(c.source_id)?.audio).map(c=>({id:c.id,source:c.source_id,start:timelineClipStart(c),end:timelineClipStart(c)+timelineClipDuration(c),from:Number(c.source_in??c.start),to:Number(c.source_out??c.end)}))).sort((a,b)=>a.start-b.start);
 }
 const old=audible(previous.tracks),now=audible(timelineTracks),total=timelineDurationSeconds();
 const overlaps=rows=>rows.some((r,i)=>i&&r.start<rows[i-1].end-.001);
 const unambiguous=old.length&&!overlaps(old)&&!overlaps(now);
 const translate=items=>items.flatMap(c=>{
  let start=c.start,end=c.end;
  if(unambiguous){
   const owner=old.filter(r=>start>=r.start-.001&&end<=r.end+.001);
   if(owner.length===1){
    const o=owner[0],n=now.find(r=>r.id===o.id&&r.source===o.source);
    if(!n){if(timelineTracks.some(t=>t.clips.some(x=>x.id===o.id)))return end-start>=.025&&start<total?[CaptionStudio.shiftCue(c,start,Math.min(total,end),0)]:[];return [];}
    const lo=Math.max(n.from,o.from+start-o.start),hi=Math.min(n.to,o.from+end-o.start);
    start=n.start+lo-n.from;end=Math.min(n.end,n.start+hi-n.from);
   }
  }
  start=Math.max(0,start);end=Math.min(total,end);
  return end-start>=.025?[CaptionStudio.shiftCue(c,start,end,start-c.start)]:[];
 }).sort((a,b)=>a.start-b.start);
 stateUI.editorCaptions=translate(previous.subtitles||[]);
 stateUI.editorCensorRanges=normalizeEditorCensorRanges(translate(previous.censorRanges||[]));
 stateUI.editorCaptionIndex=null;stateUI.editorCensorIndex=null;
 renderEditorCaptions();renderEditorCensorRanges();
}
function timelineAutoConfig(raw=stateUI.timelineAutoTransitionConfig){
 const presets=['dissolve','fade','dip_black','dip_white','slideleft','slideright','wipeleft','wiperight'];
 return {enabled:raw?.enabled!==false,preset:presets.includes(raw?.preset)?raw.preset:'dissolve',seconds:timelineTransitionDuration(raw?.seconds??.25)};
}
function syncAutoTransitionControls(){
 const cfg=timelineAutoConfig(),checkbox=$('#timelineAutoTransitions'),preset=$('#timelineAutoTransitionType'),seconds=$('#timelineAutoTransitionSeconds');
 if(!checkbox)return;
 checkbox.checked=cfg.enabled;preset.value=cfg.preset;seconds.value=cfg.seconds;
 preset.disabled=seconds.disabled=!cfg.enabled;
}
function applyAutoTransitions(){
 const cfg=timelineAutoConfig(),tolerance=projectFrameSeconds()*.51;
 for(const track of timelineTracks){
  if(track.type!=='video')continue;
  const rows=track.clips.filter(c=>!c.muted).slice().sort((a,b)=>timelineClipStart(a)-timelineClipStart(b)||String(a.id).localeCompare(String(b.id)));
  const eligible=new Set();
  for(let i=1;i<rows.length;i++){
   const c=rows[i],p=rows[i-1],at=timelineClipStart(c),prevEnd=timelineClipStart(p)+timelineClipDuration(p);
   if(at<=timelineClipStart(p)+tolerance||prevEnd<at-tolerance)continue;
   const contiguous=p.source_id===c.source_id&&Math.abs(Number(p.source_out??p.end)-Number(c.source_in??c.start))<=Math.max(sourceFrameSeconds(c.source_id),tolerance)+.001&&Math.abs(prevEnd-at)<=tolerance;
   if(!contiguous)eligible.add(c.id);
  }
  for(const c of track.clips)if(c.transition_auto===true){c.transition=cfg.enabled&&eligible.has(c.id)?cfg.preset:'cut';c.transition_seconds=cfg.seconds;}
 }
}
function changeAutomaticTransitions(){
 timelinePushHistory();
 stateUI.timelineAutoTransitionConfig=timelineAutoConfig({enabled:$('#timelineAutoTransitions').checked,preset:$('#timelineAutoTransitionType').value,seconds:Number($('#timelineAutoTransitionSeconds').value)});
 syncAutoTransitionControls();renderTimeline();renderEditorFrame();
}
function timelineSnapshot(){return JSON.stringify({tracks:timelineTracks,autoTransitions:timelineAutoConfig(),subtitles:stateUI.editorCaptions||[],captionScale:stateUI.editorCaptionScale||100,captionDesign:CaptionStudio.normalize(stateUI.editorCaptionDesign),captionCensor:stateUI.editorCaptionCensor!==false,censorRanges:stateUI.editorCensorRanges||[],active:timelineActiveTrackId,fps:$('#timelineFps')?.value||'30/1',snap:$('#timelineSnap')?.checked!==false});}
function restoreTimelineSnapshot(raw){
 const parsed=JSON.parse(raw);stateUI.timelineAutoTransitionConfig=timelineAutoConfig(parsed.autoTransitions||{enabled:true});stateUI.editorCaptions=parsed.subtitles||[];stateUI.editorCaptionScale=parsed.captionScale||100;stateUI.editorCaptionDesign=CaptionStudio.normalize(parsed.captionDesign||{size:stateUI.editorCaptionScale});stateUI.editorCaptionCensor=parsed.captionCensor!==false;stateUI.editorCensorRanges=parsed.censorRanges||[];stateUI.editorCensorIndex=null;stateUI.editorCaptionIndex=null;renderEditorCaptions();renderEditorCensorRanges();stateUI.timelineSelection=new Set();timelineTracks=Array.isArray(parsed.tracks)?parsed.tracks:createDefaultTimelineTracks();
 timelineActiveTrackId=parsed.active||timelineTracks.find(t=>t.type==='video')?.id||timelineTracks[0]?.id;
 if($('#timelineFps')&&parsed.fps)$('#timelineFps').value=parsed.fps;stateUI.timelineLastFps=parsed.fps||stateUI.timelineLastFps;
 if($('#timelineSnap'))$('#timelineSnap').checked=parsed.snap!==false;stateUI.timelineSnap=parsed.snap!==false;stateUI.timelineLastSnap=parsed.snap!==false;
 rebindTimelineClips();stateUI.timelineSelected=Math.min(stateUI.timelineSelected,timelineClips.length-1);
}
function timelinePushHistory(){
 const current=timelineSnapshot(),last=stateUI.timelineHistory[stateUI.timelineHistory.length-1];
 if(last===current)return;
 stateUI.timelineHistory.push(current);if(stateUI.timelineHistory.length>100)stateUI.timelineHistory.shift();
 stateUI.timelineRedo=[];updateTimelineHistoryButtons();
}
function timelineRecordBefore(snapshot){if(snapshot===timelineSnapshot())return;stateUI.timelineHistory.push(snapshot);if(stateUI.timelineHistory.length>100)stateUI.timelineHistory.shift();stateUI.timelineRedo=[];updateTimelineHistoryButtons();}
function updateTimelineHistoryButtons(){$('#timelineUndo').disabled=!stateUI.timelineHistory.length;$('#timelineRedo').disabled=!stateUI.timelineRedo.length;}
function timelineUndo(){if(!stateUI.timelineHistory.length)return;stateUI.timelineRedo.push(timelineSnapshot());restoreTimelineSnapshot(stateUI.timelineHistory.pop());renderTimeline();updateTimelineHistoryButtons();}
function timelineRedo(){if(!stateUI.timelineRedo.length)return;stateUI.timelineHistory.push(timelineSnapshot());restoreTimelineSnapshot(stateUI.timelineRedo.pop());renderTimeline();updateTimelineHistoryButtons();}
function resetTimeline(key){
 if(key===timelineKey)return;timelineKey=key;ensureTimelineProject();
 // Source selection must not destroy an in-progress multi-source project.
 stateUI.timelineSelected=-1;stateUI.timelinePlayback=false;renderTimeline();updateTimelineHistoryButtons();
}
function setActiveTimelineTrack(id){
 stateUI.editorCensorIndex=null;
 const track=timelineTracks.find(t=>t.id===id);if(!track)return;
 timelineActiveTrackId=id;rebindTimelineClips();stateUI.timelineSelected=-1;stateUI.timelineSelection=new Set();renderTimeline();renderEditorAIMoments();
}
function addTimelineTrack(type){
 if(!['video','audio','effects'].includes(type))return;
 const count=timelineTracks.filter(t=>t.type===type).length+1;
 const id=`${type}-${Date.now().toString(36)}-${count}`;
 timelinePushHistory();
 const last=timelineTracks.findLastIndex(track=>track.type===type);
 timelineTracks.splice(last===-1?timelineTracks.length:last+1,0,{
  id,type,name:`${type==='video'?'Видео':type==='audio'?'Аудио':'Эффекты'} ${count}`,muted:false,locked:false,solo:false,clips:[],
 });
 setActiveTimelineTrack(id);
 const label=$('[data-track-label="'+id+'"]'),scroll=$('#timelineScroll');
 const viewport=scroll.getBoundingClientRect(),row=label.getBoundingClientRect();
 if(row.bottom>viewport.bottom)scroll.scrollTop+=row.bottom-viewport.bottom+8;
 toast('Добавлена дорожка.');
}
function moveTimelineTrack(id,direction){
 const index=timelineTracks.findIndex(track=>track.id===id);if(index<0)return;
 const track=timelineTracks[index],sameType=timelineTracks.map((item,i)=>item.type===track.type?i:-1).filter(i=>i>=0);
 const slot=sameType.indexOf(index),targetIndex=sameType[slot+direction];if(targetIndex===undefined)return;
 timelinePushHistory();[timelineTracks[index],timelineTracks[targetIndex]]=[timelineTracks[targetIndex],timelineTracks[index]];
 renderTimeline();toast(track.type==='video'?'Порядок видеослоёв изменён.':'Порядок дорожек изменён.');
}
function moveTimeline(from,to){
 if(from<0||to<0||from>=timelineClips.length||to>=timelineClips.length||from===to)return;
 const track=activeTimelineTrack();if(track?.locked)return;
 timelinePushHistory();const item=timelineClips.splice(from,1)[0];timelineClips.splice(to,0,item);stateUI.timelineSelected=to;renderTimeline();
}
function timelineClipDuration(clip){if(Number.isFinite(Number(clip.duration_ticks)))return Math.max(0,Number(clip.duration_ticks)/EDITOR_TICKS_PER_SECOND);if(Number.isFinite(Number(clip.duration_frames)))return Math.max(0,Number(clip.duration_frames)*projectFrameSeconds());return Math.max(0,Number(clip.duration??(Number(clip.end)-Number(clip.start)))||0);}
function timelineClipStart(clip,index=0){return Math.max(0,Number(clip.timeline_start_ticks??secondsToProjectTicks(clip.timeline_start??0))/EDITOR_TICKS_PER_SECOND);}
function timelineOutputStarts(){return timelineClips.map((clip,i)=>timelineClipStart(clip,i));}
function timelineDurationSeconds(){
 let max=0;for(const track of timelineTracks)for(const clip of track.clips||[])max=Math.max(max,timelineClipStart(clip)+timelineClipDuration(clip));return max;
}
function timelineMaskAt(mask,localTime){
 const keys=(mask.keyframes||[]).slice().sort((a,b)=>a.t-b.t);let rect={x:Number(mask.x)||0,y:Number(mask.y)||0,w:Number(mask.w)||.2,h:Number(mask.h)||.2};
 if(keys.length){
  if(localTime<=keys[0].t)rect={...keys[0]};
  else if(localTime>=keys[keys.length-1].t)rect={...keys[keys.length-1]};
  else for(let i=0;i<keys.length-1;i++){const a=keys[i],b=keys[i+1];if(localTime>=a.t&&localTime<=b.t){const f=(localTime-a.t)/Math.max(.0001,b.t-a.t);rect={x:a.x+(b.x-a.x)*f,y:a.y+(b.y-a.y)*f,w:a.w+(b.w-a.w)*f,h:a.h+(b.h-a.h)*f};break;}}
 }
 return {...mask,rect};
}
function timelineClipMasksAt(clip,localTime){
 let masks=Array.isArray(clip.masks)?clip.masks:[];
 if(!masks.length&&clip.blur)masks=[{id:'legacy-blur',effect:'blur',shape:'rect',...clip.blur,strength:clip.blur_strength||18,feather:0,enabled:true,keyframes:(clip.blur_keyframes||[]).map(k=>({...k}))}];
 return masks.filter(mask=>mask.enabled!==false).map(mask=>{const m=timelineMaskAt(mask,localTime);if(clip.id===stateUI.editorPreviewClipId&&mask.id===stateUI.editorMaskActiveId&&stateUI.reviewBlurDirty&&stateUI.reviewBlur)m.rect={...stateUI.reviewBlur};return m;});
}
function timelinePreviewPlayerFor(clip){
 const sourceId=clip.source_id||reviewInfo()?.source_id;if(!sourceId)return null;
 const source=sourceMap(sourceId);if(!source?.local_path)return null;
 const map=stateUI.timelinePreviewPlayers||(stateUI.timelinePreviewPlayers=new Map());
 let player=map.get(clip.id);
 if(player&&player.sourceId!==sourceId){disposeTimelinePreviewPlayer(player);map.delete(clip.id);player=null;}
 if(!player){
  const video=document.createElement(source.kind==='editor_audio'?'audio':'video');video.className='timeline-preview-media';video.playsInline=true;video.preload='auto';video.muted=false;
  video.setAttribute('aria-hidden','true');video.style.cssText='position:fixed;left:-4px;top:-4px;width:2px;height:2px;opacity:0;pointer-events:none;z-index:-1';
  const url=`/api/sources/${encodeURIComponent(sourceId)}/preview`;
  video.src=url;document.body.appendChild(video);
  player={clipId:clip.id,sourceId,video,sourceNode:null,gainNode:null,targetTime:0,lastUsed:Date.now()};map.set(clip.id,player);
  video.addEventListener('loadedmetadata',()=>{try{video.currentTime=Math.max(0,player.targetTime||0);}catch(_){};if(stateUI.timelinePreviewActive)renderEditorFrame();});
  for(const event of ['loadeddata','seeked','canplay'])video.addEventListener(event,()=>{if(stateUI.timelinePreviewActive&&!stateUI.timelinePlayback)renderEditorFrame();});
  video.addEventListener('error',()=>{player.failed=true;if(stateUI.timelinePreviewActive)renderEditorFrame();});
 }
 player.lastUsed=Date.now();return player;
}
function disposeTimelinePreviewPlayer(player){
 try{player.sourceNode?.disconnect();player.gainNode?.disconnect();}catch(_){}
 player.video.pause();player.video.removeAttribute('src');player.video.load();player.video.remove();
}
function timelinePlayerSetGain(player,gain,trackId=null){
 const video=player.video,amount=Math.max(0,Math.min(8,Number(gain)||0));
 if(amount<=0&&!player.gainNode){video.muted=true;return;}
 try{
  const AudioContextClass=window.AudioContext||window.webkitAudioContext;
  if(AudioContextClass){
   if(!stateUI.timelineAudioContext)stateUI.timelineAudioContext=new AudioContextClass();
   const context=stateUI.timelineAudioContext;
   if(!player.sourceNode){player.sourceNode=context.createMediaElementSource(video);player.gainNode=context.createGain();player.sourceNode.connect(player.gainNode);video.volume=1;video.muted=false;}
   if(trackId)player.audioTrackId=trackId;const target=typeof wbAudioBus==='function'?wbAudioBus(context,player.audioTrackId):context.destination;
   if(player.audioTarget!==target){player.gainNode.disconnect();player.gainNode.connect(target);player.audioTarget=target;}
   player.gainNode.gain.setTargetAtTime(amount,context.currentTime,.015);
   return;
  }
 }catch(_){/* Native volume fallback below. */}
 video.muted=amount<=0;video.volume=Math.min(1,amount);
}
function timelineTransitionPlan(track){
 const frame=projectFrameSeconds(),tol=frame*.51,rows=track.clips.filter(c=>!c.muted).slice().sort((a,b)=>timelineClipStart(a)-timelineClipStart(b)||String(a.id).localeCompare(String(b.id)));
 const incoming=new Map(),holds=new Map(),outgoing=new Map();
 const reveals=new Set(['dissolve','slideleft','slideright','wipeleft','wiperight']);
 for(let i=0;i<rows.length;i++){
  const c=rows[i],kind=c.transition||'cut';if(kind==='cut')continue;
  const start=timelineClipStart(c),duration=timelineClipDuration(c),prev=rows[i-1],prevEnd=prev?timelineClipStart(prev)+timelineClipDuration(prev):-1;
  const linked=!!prev&&timelineClipStart(prev)<start-tol&&prevEnd>=start-tol;
  let limit=Math.min(Number(c.transition_seconds)||.35,duration*.45);
  if(linked)limit=Math.min(limit,timelineClipDuration(prev)*.45);
  const frames=Math.floor((limit+1e-8)/frame);if(frames<1)continue;
  let seconds=frames*frame;
  if(kind==='dip_black'||kind==='dip_white'){
   if(linked&&Math.abs(prevEnd-start)<=tol){seconds=Math.max(frame,Math.floor(frames/2)*frame);outgoing.set(prev.id,{kind,seconds});}
  }else if(reveals.has(kind)&&linked){
   const extension=start+seconds-prevEnd;if(extension>tol)holds.set(prev.id,Math.max(holds.get(prev.id)||0,extension));
  }
  incoming.set(c.id,{kind,seconds,linked});
 }
 return {incoming,holds,outgoing};
}
function timelineTransitionDuration(value){
 const n=Number(value);return Number.isFinite(n)?Math.max(.1,Math.min(1.5,n)):.35;
}
function updateSelectedTransition(){
 const track=activeTimelineTrack(),clip=timelineClips[stateUI.timelineSelected];
 if(!clip||track?.type!=='video'||track.locked)return;
 timelinePushHistory();const choice=$('#timelineClipTransition').value;clip.transition_auto=choice==='auto';
 if(!clip.transition_auto){clip.transition=choice;clip.transition_seconds=timelineTransitionDuration($('#timelineClipTransitionDuration').value);}
 renderTimeline();renderEditorFrame();
}
function previewSelectedTransition(){
 const track=activeTimelineTrack(),clip=timelineClips[stateUI.timelineSelected];
 if(!clip||track?.type!=='video'||clip.transition==='cut')return;
 const start=timelineClipStart(clip),seconds=timelineTransitionDuration(clip.transition_seconds);
 timelineSeekOutput(Math.max(0,start-Math.max(.35,seconds*.55+.15)));
 stateUI.transitionPreviewUntil=Math.min(timelineDurationSeconds(),start+seconds+.35);
 startTimelinePlayback();
}
function applyTrackTransitions(){
 const track=activeTimelineTrack(),clip=timelineClips[stateUI.timelineSelected];if(!clip||track?.type!=='video'||track.locked)return;
 const rows=track.clips.filter(c=>!c.muted).slice().sort((a,b)=>timelineClipStart(a)-timelineClipStart(b)||String(a.id).localeCompare(String(b.id)));
 const targets=rows.filter((c,i)=>i>0&&timelineClipStart(c)>timelineClipStart(rows[i-1])+projectFrameSeconds()*.51&&timelineClipStart(rows[i-1])+timelineClipDuration(rows[i-1])>=timelineClipStart(c)-projectFrameSeconds()*.51);
 if(!targets.length){toast('На дорожке нет соседних склеек.',true);return;}
 timelinePushHistory();for(const c of targets){c.transition_auto=clip.transition_auto===true;c.transition=clip.transition||'cut';c.transition_seconds=timelineTransitionDuration(clip.transition_seconds);}
 renderTimeline();renderEditorFrame();toast('Переход применён к '+targets.length+' склейкам. Ctrl+Z — отменить.');
}

function syncTimelinePreviewPlayers(time,playing=false){
 const map=stateUI.timelinePreviewPlayers||(stateUI.timelinePreviewPlayers=new Map()),layers=[],globalMasks=[],activeIds=new Set();let globalSelection=null;
 const soloTypes=new Set(timelineTracks.filter(track=>track.solo&&!track.muted).map(track=>track.type));
 const videoSolo=soloTypes.has('video'),audioSolo=soloTypes.has('audio');
 const videoTrackOrder=new Map(timelineTracks.filter(track=>track.type==='video').map((track,index)=>[track.id,index]));
 const frameTolerance=playing?.35:Math.max(.035,projectFrameSeconds()*1.5);let backgroundDrawn=false,pending=0,failed=0;
 for(const track of timelineTracks){
  if(track.muted||(soloTypes.has(track.type)&&!track.solo))continue;
  const clips=[...(track.clips||[])].sort((a,b)=>timelineClipStart(a)-timelineClipStart(b)||String(a.id).localeCompare(String(b.id)));
  const transitions=track.type==='video'?timelineTransitionPlan(track):null;
  for(const clip of clips){
   const start=timelineClipStart(clip),duration=timelineClipDuration(clip),end=start+duration;
   const held=track.type==='video'&&time>=end-.0005&&time<end+(transitions?.holds.get(clip.id)||0)-.0005;
   if(time<start-.0005||(!held&&time>=end-.0005)||clip.muted)continue;
   const local=held?Math.max(0,duration-projectFrameSeconds()):Math.max(0,Math.min(duration,time-start));
   const masks=track.type==='audio'?[]:timelineClipMasksAt(clip,local);
   if(track.type==='effects'){globalMasks.push(...masks);if(clip.id===stateUI.editorPreviewClipId&&$('#enableBlur')?.checked)globalSelection=masks.find(m=>m.id===stateUI.editorMaskActiveId)?.rect||null;continue;}
   const player=timelinePreviewPlayerFor(clip);if(!player){failed++;continue;}
   activeIds.add(clip.id);const video=player.video,sourceIn=Number(clip.source_in??clip.start)||0,target=Math.max(0,sourceIn+local);
   player.targetTime=target;
   if(!video.seeking&&video.readyState>=1&&Math.abs((video.currentTime||0)-target)>frameTolerance){try{video.currentTime=target;}catch(_){}}
   const seekTolerance=held?Math.max(.02,projectFrameSeconds()*.8):frameTolerance;
   if(held&&!video.paused)video.pause();
   if(held&&!video.seeking&&video.readyState>=1&&Math.abs(video.currentTime-target)>seekTolerance){try{video.currentTime=target;}catch(_){}}
   const ready=video.readyState>=2&&!video.seeking&&Math.abs(video.currentTime-target)<=seekTolerance;
   if(player.failed)failed++;else if(!ready)pending++;
   const videoAudioAllowed=track.type==='video'&&clip.audio_enabled&&(!(videoSolo||audioSolo)||(videoSolo&&track.solo));
   const audioTrackAllowed=track.type==='audio'&&clip.audio_enabled!==false&&(!(videoSolo||audioSolo)||(audioSolo&&track.solo));
   const gain=(videoAudioAllowed||audioTrackAllowed)&&!censorMutedAt(time)?(typeof wbTimelineAudioGain==='function'?wbTimelineAudioGain(clip,track,local):Number(clip.volume??1)*Math.pow(10,Number(clip.audio_fx?.gain_db||0)/20)):0;
   timelinePlayerSetGain(player,playing&&ready&&!held?gain:0,track.id);
   if(playing&&ready&&!held){if(video.paused&&!player.failed)video.play().catch(()=>{});}
   else if(!video.paused)video.pause();
   if(track.type==='video'&&ready&&!player.failed){
    const explicitFraming=Boolean(clip.framing);
    const framing=clip.framing||(videoTrackOrder.get(track.id)===0?($('#reviewFraming')?.value||'blur_background'):'contain');
    const transition=transitions?.incoming.get(clip.id),outro=transitions?.outgoing.get(clip.id);
    const progress=transition&&!held?Math.min(1,local/transition.seconds):1;
    const drawBackground=framing==='blur_background'&&(videoTrackOrder.get(track.id)===0||explicitFraming)&&(!backgroundDrawn||Boolean(transition&&progress<1));
    if(drawBackground)backgroundDrawn=true;
    const selectedTrack=activeTimelineTrack(),selectedClip=selectedTrack?.clips?.[stateUI.timelineSelected];
    let selection=null;
    if(selectedClip?.id===clip.id&&$('#enableBlur')?.checked){
     const activeMask=masks.find(mask=>mask.id===stateUI.editorMaskActiveId)||masks[0];selection=activeMask?.rect||null;
    }
    const kind=transition?.kind||'cut';
    const transitionGain=['fade','dissolve'].includes(kind)?progress:1;
    let dip=0,dipColor=0;
    if(kind==='dip_black'||kind==='dip_white'){dip=1-progress;dipColor=kind==='dip_white'?1:0;}
    if(outro){const amount=Math.min(1,Math.max(0,(local-(duration-outro.seconds-projectFrameSeconds()))/outro.seconds));if(amount>dip){dip=amount;dipColor=outro.kind==='dip_white'?1:0;}}
    layers.push({video,clip,framing,drawBackground,mirror:Boolean(clip.mirror),scale:Number(clip.scale)||1,
     offsetX:Number(clip.position_x)||0,offsetY:Number(clip.position_y)||0,opacity:Math.max(0,Math.min(1,Number(clip.opacity??1)*transitionGain)),
     transitionKind:kind,transitionProgress:progress,dip,dipColor,masks,selection});
   }
  }
 }
 for(const [id,player] of map){
  if(activeIds.has(id))continue;
  if(!player.video.paused)player.video.pause();timelinePlayerSetGain(player,0);
 }
 if(map.size>8){
  const stale=[...map.values()].filter(player=>!activeIds.has(player.clipId)).sort((a,b)=>a.lastUsed-b.lastUsed);
  for(const player of stale.slice(0,map.size-6)){disposeTimelinePreviewPlayer(player);map.delete(player.clipId);}
 }
 if(pending){for(const id of activeIds){const p=map.get(id);p?.video.pause();}}
 return {layers,globalMasks,globalSelection,pending,failed};
}
function renderTimelineComposite(time,playing=false){
 const canvas=$('#editorCanvas');if(!canvas)return false;
 const [width,height]=editorCanvasDimensions($('#reviewAspect')?.value||'9:16');
 const data=stateUI.timelinePreviewFrameData?.data||syncTimelinePreviewPlayers(time,playing);
 if(!stateUI.editorGpuAttempted){stateUI.editorGpuAttempted=true;stateUI.editorGpu=window.ClipperGpuCompositor?new window.ClipperGpuCompositor(canvas):null;}
 if(stateUI.editorGpu?.ready&&!data.layers.some(l=>l.clip?.webcam?.enabled)){
  const ok=stateUI.editorGpu.renderComposite(data.layers,{width,height,globalMasks:data.globalMasks,selection:data.globalSelection,bgBlur:8,background:'#080a10'});
  if(ok&&stateUI.editorGpu.lastLayerCount===data.layers.length)return true;
 }
 return false;
}
function drawTimelineMasks2D(ctx,sourceCanvas,masks,width,height){
 const snapshot=stateUI.editorCompositeSnapshotCanvas||(stateUI.editorCompositeSnapshotCanvas=document.createElement('canvas'));
 const effectCanvas=stateUI.editorMaskEffectCanvas||(stateUI.editorMaskEffectCanvas=document.createElement('canvas'));
 const matteCanvas=stateUI.editorMaskMatteCanvas||(stateUI.editorMaskMatteCanvas=document.createElement('canvas'));
 const pixelCanvas=stateUI.editorMaskPixelCanvas||(stateUI.editorMaskPixelCanvas=document.createElement('canvas'));
 for(const canvas of [snapshot,effectCanvas,matteCanvas])if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
 const snap=snapshot.getContext('2d'),effect=effectCanvas.getContext('2d'),matte=matteCanvas.getContext('2d');
 snap.clearRect(0,0,width,height);snap.drawImage(sourceCanvas,0,0);
 for(const mask of masks||[]){
  const r=mask.rect||mask,x=Math.max(0,r.x*width),y=Math.max(0,r.y*height),w=Math.max(1,r.w*width),h=Math.max(1,r.h*height);
  effect.clearRect(0,0,width,height);effect.filter='none';effect.globalCompositeOperation='source-over';
  if(mask.effect==='solid'||mask.effect==='tint'){
   effect.globalAlpha=Number(mask.opacity??1);effect.fillStyle=mask.color||'#111111';effect.fillRect(0,0,width,height);effect.globalAlpha=1;
  }else if(mask.effect==='pixelate'){
   const cell=Math.max(3,Number(mask.strength)||18),sw=Math.max(1,Math.ceil(width/cell)),sh=Math.max(1,Math.ceil(height/cell));
   if(pixelCanvas.width!==sw||pixelCanvas.height!==sh){pixelCanvas.width=sw;pixelCanvas.height=sh;}
   const px=pixelCanvas.getContext('2d');px.imageSmoothingEnabled=true;px.clearRect(0,0,sw,sh);px.drawImage(snapshot,0,0,sw,sh);
   effect.imageSmoothingEnabled=false;effect.drawImage(pixelCanvas,0,0,width,height);effect.imageSmoothingEnabled=true;
  }else{
   effect.filter=`blur(${Math.max(1,Number(mask.strength)||18)}px)`;effect.drawImage(snapshot,0,0);effect.filter='none';
  }
  matte.clearRect(0,0,width,height);matte.save();
  const feather=Math.max(0,Number(mask.feather)||0);
  const featherPx=mask.shape==='ellipse'
   ?feather*Math.min(w,h)*.5
   :feather*Math.min(width,height);
  if(featherPx>.25)matte.filter=`blur(${Math.min(48,featherPx)}px)`;
  matte.fillStyle='#fff';matte.beginPath();
  if(mask.shape==='ellipse')matte.ellipse(x+w/2,y+h/2,w/2,h/2,0,0,Math.PI*2);else matte.rect(x,y,w,h);
  matte.fill();matte.restore();matte.filter='none';
  effect.globalCompositeOperation='destination-in';effect.drawImage(matteCanvas,0,0);effect.globalCompositeOperation='source-over';
  ctx.drawImage(effectCanvas,0,0);snap.clearRect(0,0,width,height);snap.drawImage(sourceCanvas,0,0);
 }
}

function renderTimelineComposite2D(time){
 const canvas=$('#editorCanvas');if(!canvas)return false;const [width,height]=editorCanvasDimensions($('#reviewAspect')?.value||'9:16');
 if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
 const cached=stateUI.timelinePreviewFrameData,data=cached&&Math.abs(Number(cached.time)-Number(time))<.001?cached.data:syncTimelinePreviewPlayers(time,Boolean(stateUI.timelinePlayback)),ctx=canvas.getContext('2d');if(!ctx)return false;
 const layerCanvas=stateUI.editorCompositeLayerCanvas||(stateUI.editorCompositeLayerCanvas=document.createElement('canvas'));
 if(layerCanvas.width!==width||layerCanvas.height!==height){layerCanvas.width=width;layerCanvas.height=height;}
 const lctx=layerCanvas.getContext('2d');ctx.fillStyle='#080a10';ctx.fillRect(0,0,width,height);
 let first=true;
 for(const layer of data.layers){
  lctx.clearRect(0,0,width,height);const video=prepareEditorWebcamSource(layer);
  if(layer.framing==='blur_background'&&layer.drawBackground){lctx.save();lctx.filter='blur(26px) brightness(.62) saturate(.9)';editorDrawVideoLayer(lctx,video,width,height,'cover',layer.mirror,1,0,0,1.16);lctx.restore();lctx.fillStyle='rgba(0,0,0,.12)';lctx.fillRect(0,0,width,height);editorDrawVideoLayer(lctx,video,width,height,'contain',layer.mirror,layer.scale,layer.offsetX,layer.offsetY,1);}
  else editorDrawVideoLayer(lctx,video,width,height,layer.framing==='crop'?'cover':'contain',layer.mirror,layer.scale,layer.offsetX,layer.offsetY,1);
  drawEditorWebcam(lctx,layer,width,height);drawTimelineMasks2D(lctx,layerCanvas,layer.masks,width,height);
  if(layer.dip>0){lctx.save();lctx.globalCompositeOperation='source-atop';lctx.globalAlpha=layer.dip;lctx.fillStyle=layer.dipColor?'#fff':'#000';lctx.fillRect(0,0,width,height);lctx.restore();}
  const progress=layer.transitionProgress??1,kind=layer.transitionKind;
  ctx.save();ctx.globalAlpha=Math.max(0,Math.min(1,layer.opacity));
  if(kind==='wipeleft'||kind==='wiperight'){ctx.beginPath();ctx.rect(kind==='wipeleft'?width*(1-progress):0,0,width*progress,height);ctx.clip();}
  const dx=kind==='slideleft'?width*(1-progress):kind==='slideright'?-width*(1-progress):0;
  ctx.drawImage(layerCanvas,dx,0);ctx.restore();if(layer.selection)editorDrawBlurSelection(ctx,layer.selection,width,height);first=false;
 }
 if(data.globalMasks.length){const globalSource=stateUI.editorCompositeGlobalSourceCanvas||(stateUI.editorCompositeGlobalSourceCanvas=document.createElement('canvas'));if(globalSource.width!==width||globalSource.height!==height){globalSource.width=width;globalSource.height=height;}const sc=globalSource.getContext('2d');sc.clearRect(0,0,width,height);sc.drawImage(canvas,0,0);drawTimelineMasks2D(ctx,globalSource,data.globalMasks,width,height);}
 if(data.globalSelection)editorDrawBlurSelection(ctx,data.globalSelection,width,height);
 return true;
}
function timelineTimeToPixels(seconds,zoom=stateUI.timelineZoom||1){const ticks=Math.round(Math.max(0,Number(seconds)||0)*EDITOR_TICKS_PER_SECOND);return (ticks/EDITOR_TICKS_PER_SECOND)*EDITOR_BASE_TIMELINE_PIXELS_PER_SECOND*zoom;}
function timelinePixelsToSeconds(pixels,zoom=stateUI.timelineZoom||1){return pixels/(EDITOR_BASE_TIMELINE_PIXELS_PER_SECOND*zoom);}
function timelinePointerTime(clientX){
 return timelinePixelsToSeconds(clientX-$('#timelineRuler').getBoundingClientRect().left);
}
function timelineLabelWidth(){return $('.timeline-label-column').offsetWidth;}
function timelineVisibleWidth(){return Math.max(1,$('#timelineScroll').clientWidth-timelineLabelWidth());}
function timelineClipLayout(track){
 const positions=track.clips.map(clip=>({
  left:timelineTimeToPixels(timelineClipStart(clip)),
  width:Math.max(1,timelineTimeToPixels(timelineClipDuration(clip))),
 }));
 const laneEnds=[];
 for(const position of [...positions].sort((a,b)=>a.left-b.left)){
  let lane=laneEnds.findIndex(end=>end<=position.left+.01);
  if(lane<0)lane=laneEnds.length;
  laneEnds[lane]=position.left+position.width;
  position.top=5+lane*EDITOR_CLIP_LANE_HEIGHT;
 }
 return {positions,height:EDITOR_MIN_TRACK_HEIGHT+Math.max(0,laneEnds.length-1)*EDITOR_CLIP_LANE_HEIGHT};
}
function snapPixelToDeviceGrid(pixel,dpr=window.devicePixelRatio||1){const safe=Number.isFinite(dpr)&&dpr>0?dpr:1;return Math.round(pixel*safe)/safe;}
function snapTimelineSeconds(seconds,force=false){
 const ticks=secondsToProjectTicks(seconds);if(!stateUI.timelineSnap&&!force)return ticks/EDITOR_TICKS_PER_SECOND;
 return snapTicksToProjectFrame(ticks)/EDITOR_TICKS_PER_SECOND;
}
function timelineRulerConfig(pixelsPerSecond,fps=projectFps()){
 const labelFrames=[2,3,5,10,15,30],tickFrames=[1,2,3,5,10,15],seconds=[1,2,3,5,10,15,30,60,120,300,600,900,1800,3600];
 const pixelsPerFrame=pixelsPerSecond/fps;
 const choose=(frames,minPx)=>{for(const n of frames)if(pixelsPerFrame*n>=minPx)return n/fps;for(const sec of seconds)if(pixelsPerSecond*sec>=minPx)return sec;return 60;};
 const label=choose(labelFrames,120),tick=choose(tickFrames,18);
 if(label<1){const labelCount=Math.max(1,Math.round(label*fps));for(const n of tickFrames)if(labelCount%n===0&&pixelsPerFrame*n>=18)return {label,tick:n/fps};}
 return {label,tick:Math.min(label,tick)};
}
function formatTimelineRuler(seconds){
 const pair=projectFpsPair(),fps=pair.num/pair.den;let frame=Math.max(0,Math.round(seconds*fps)),nominal=Math.round(fps),separator=':';
 if(pair.num===30000&&pair.den===1001||pair.num===60000&&pair.den===1001){
  const drop=nominal===60?4:2,framesPer10=nominal*600-drop*9,framesPerMinute=nominal*60-drop;
  const ten=Math.floor(frame/framesPer10),remainder=frame%framesPer10;
  frame+=drop*9*ten;if(remainder>drop)frame+=drop*Math.floor((remainder-drop)/framesPerMinute);separator=';';
 }
 const whole=Math.floor(frame/nominal),ff=frame-whole*nominal,h=Math.floor(whole/3600),m=Math.floor((whole%3600)/60),sec=whole%60;
 return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}${separator}${String(ff).padStart(2,'0')}`;
}
function renderTimelineRuler(){
 const ruler=$('#timelineRuler'),scroll=$('#timelineScroll');if(!ruler||!scroll)return;
 const zoom=stateUI.timelineZoom||1,pps=EDITOR_BASE_TIMELINE_PIXELS_PER_SECOND*zoom;
 const {label,tick}=timelineRulerConfig(pps),left=scroll.scrollLeft||0,view=timelineVisibleWidth();
 const start=Math.max(0,Math.floor(Math.max(0,left-100)/pps/tick)*tick),end=(left+view+100)/pps;
 const total=Math.max(1,timelineDurationSeconds()+3),bits=[];
 for(let t=start;t<=Math.min(total,end);t+=tick){const x=snapPixelToDeviceGrid(timelineTimeToPixels(t,zoom));const isLabel=Math.abs(t/label-Math.round(t/label))<.0001;bits.push(`<div class="timeline-ruler-tick ${isLabel?'major':'minor'}" style="left:${x}px"><span>${isLabel?formatTimelineRuler(t):''}</span></div>`);}
 ruler.innerHTML=bits.join('');
}
function renderTimelinePlayhead(){
 const playhead=$('#timelinePlayhead');if(!playhead)return;
 const time=snapTimelineSeconds(stateUI.timelineOutputTime||0,true),frame=ticksToProjectFrame(secondsToProjectTicks(time));
 playhead.style.left=`${timelineTimeToPixels(time)}px`;$('#timelineDurationMeta').textContent=dur(timelineDurationSeconds());
 const readout=$('#timelineFrameReadout');if(readout)readout.textContent=`TC ${formatTimelineRuler(time)} · кадр ${frame}`;updateEditorPlayback();
}
function updateTimelineInspector(){
 const i=stateUI.timelineSelected,clip=i>=0?timelineClips[i]:null,track=activeTimelineTrack();
 const scope=$('#editorSelectionScope');if(scope)scope.textContent=clip?'Выбрано: '+selectedTimelineIds().size+' · '+clip.title:'Исходный материал · отрезок для монтажа';
 updateEditorWebcamControls();
 $('.editor-clip-inspector').hidden=!clip;
 $('#timelineClipTitle').disabled=!clip||track?.locked;$('#timelineClipTransition').disabled=!clip||track?.type!=='video'||track?.locked;$('#timelineClipTransitionDuration').disabled=!clip||track?.type!=='video'||track?.locked||(clip.transition||'cut')==='cut';
 $('#timelineTransitionPreview').disabled=!clip||track?.type!=='video'||(clip.transition||'cut')==='cut';
 $('#timelineTransitionAll').disabled=!clip||track?.type!=='video'||track?.locked||(track?.clips?.length||0)<2;
 $('#timelineTransitionHint').textContent=clip&&track?.type==='video'?'Переход перед клипом · длительность ограничена короткими соседними сценами. Длина монтажа не меняется.':'Выбери видеоклип на шкале.';
 $('#timelineClipApply').disabled=!clip||track?.type==='effects'||track?.locked;$('#timelineClipRemove').disabled=!clip||track?.locked;$('#timelineClipDuplicate').disabled=!clip||track?.locked;
 $('#timelineClipVolume').disabled=!clip||track?.type==='effects'||track?.locked;$('#timelineClipOpacity').disabled=!clip||track?.type!=='video'||track?.locked;
 $('#timelineClipAudioEnabled').disabled=!clip||track?.type!=='video'||track?.locked;
 if(clip){$('#timelineClipTitle').value=clip.title||'';$('#timelineClipTransition').value=clip.transition_auto===true?'auto':clip.transition||'cut';$('#timelineClipTransitionDuration').disabled=track?.type!=='video'||track?.locked||clip.transition_auto===true;$('#timelineClipTransitionDuration').value=Number(clip.transition_seconds||.35).toFixed(2);
  $('#timelineClipVolume').value=String(Math.round(Number(clip.volume??1)*100));$('#timelineClipVolumeValue').textContent=`${$('#timelineClipVolume').value}%`;
  $('#timelineClipOpacity').value=String(Math.round(Number(clip.opacity??1)*100));$('#timelineClipOpacityValue').textContent=`${$('#timelineClipOpacity').value}%`;
  $('#timelineClipAudioEnabled').checked=Boolean(clip.audio_enabled);
 }
 $('#timelineExtractAudio').disabled=!clip||track?.type!=='video'||track?.locked||!clip.audio_enabled||!sourceMap(clip.source_id)?.audio;
 $('#timelineSplit').disabled=!clip||track?.type==='effects'||track?.locked;$('#timelineDuplicate').disabled=!clip||track?.locked;$('#timelineDelete').disabled=!(Number.isInteger(stateUI.editorCensorIndex)&&(stateUI.editorCensorRanges||[])[stateUI.editorCensorIndex])&&!timelineTracks.some(t=>!t.locked&&t.clips.some(c=>selectedTimelineIds().has(c.id)));
}
async function getTimelineWaveform(sourceId){
 const cache=stateUI.waveformCache;if(cache.has(sourceId))return cache.get(sourceId);
 const pending=api(`/api/sources/${encodeURIComponent(sourceId)}/waveform?bins=1800`,null,'GET').catch(error=>({ok:false,error:error.message}));
 cache.set(sourceId,pending);const result=await pending;
 if(!result?.ok){cache.delete(sourceId);return null;}
 cache.set(sourceId,Promise.resolve(result));return result;
}
async function renderTimelineWaveforms(){
 const canvases=[...document.querySelectorAll('.timeline-waveform[data-waveform-source]')];
 const ids=[...new Set(canvases.map(canvas=>canvas.dataset.waveformSource).filter(Boolean))];
 const waveforms=new Map();await Promise.all(ids.map(async id=>waveforms.set(id,await getTimelineWaveform(id))));
 for(const canvas of canvases){
  if(!canvas.isConnected)continue;
  const data=waveforms.get(canvas.dataset.waveformSource);if(!data?.has_audio||!data.bins?.length)continue;
  const rect=canvas.getBoundingClientRect(),dpr=Math.max(1,window.devicePixelRatio||1),width=Math.max(1,Math.round(rect.width*dpr)),height=Math.max(1,Math.round(rect.height*dpr));
  if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
  const ctx=canvas.getContext('2d');if(!ctx)continue;ctx.clearRect(0,0,width,height);
  const sourceIn=Number(canvas.dataset.sourceIn)||0,sourceOut=Number(canvas.dataset.sourceOut)||data.duration;
  const from=Math.max(0,Math.floor(sourceIn/Math.max(.001,data.duration)*data.bins.length));
  const to=Math.max(from+1,Math.min(data.bins.length,Math.ceil(sourceOut/Math.max(.001,data.duration)*data.bins.length)));
  const visible=data.bins.slice(from,to),step=width/Math.max(1,visible.length);ctx.fillStyle=getComputedStyle(canvas).color||'#7bcbb0';
  for(let i=0;i<visible.length;i++){const peak=Math.max(.035,Math.min(1,Number(visible[i])||0)),bar=peak*height*.82;ctx.fillRect(i*step,height/2-bar/2,Math.max(1,step*.68),bar);}
 }
}
function renderTimeline(){
 ensureTimelineProject();applyAutoTransitions();syncAutoTransitionControls();
 const inner=$('#timelineInner'),labels=$('#timelineTrackLabels'),rows=$('#timelineTrackRows'),scroll=$('#timelineScroll');
 if(!inner||!labels||!rows||!scroll)return;
 const duration=timelineDurationSeconds(),layouts=timelineTracks.map(timelineClipLayout);
 const contentWidth=timelineLabelWidth()+Math.max(timelineVisibleWidth(),Math.ceil(timelineTimeToPixels(duration+5))+50);
 inner.style.width=`${contentWidth}px`;
 labels.innerHTML=timelineTracks.map((track,trackIndex)=>{
  const active=track.id===timelineActiveTrackId||track.clips.some(c=>stateUI.timelineSelection?.has(c.id)),kind=track.type==='video'?'ВИДЕО':track.type==='audio'?'АУДИО':'ЭФФЕКТЫ';
  return `<div class="timeline-track-label ${active?'active':''}" data-track-label="${escapeHtml(track.id)}" style="--track-height:${layouts[trackIndex].height}px">
   <div class="track-tools">${track.type==='video'?`<button type="button" data-track-action="move-up" data-track-id="${escapeHtml(track.id)}" title="Поднять видеослой">↑</button><button type="button" data-track-action="move-down" data-track-id="${escapeHtml(track.id)}" title="Опустить видеослой">↓</button>`:''}<button type="button" data-track-action="mute" data-track-id="${escapeHtml(track.id)}" class="${track.muted?'active':''}" title="Вкл/выкл дорожку">M</button><button type="button" data-track-action="solo" data-track-id="${escapeHtml(track.id)}" class="${track.solo?'active':''}" title="Соло">S</button><button type="button" data-track-action="lock" data-track-id="${escapeHtml(track.id)}" class="${track.locked?'active':''}" title="Заблокировать">⌑</button></div>
   <span class="track-kind">${kind}${track.muted?' · ВЫКЛ':track.solo?' · СОЛО':''}${track.locked?' · ЗАМОК':''}</span><b class="track-name">${escapeHtml(track.name)}</b>
  </div>`;
 }).join('');
 rows.innerHTML=timelineTracks.map((track,trackIndex)=>{
  const layout=layouts[trackIndex];
  const active=track.id===timelineActiveTrackId;
  const blocks=(track.clips||[]).map((clip,index)=>{
   const duration=timelineClipDuration(clip),{left,width,top}=layout.positions[index];
   const selected=(active&&index===stateUI.timelineSelected)||stateUI.timelineSelection?.has(clip.id);
   const isEffect=track.type==='effects',isAudio=track.type==='audio';
   const detail=isEffect?`${(clip.masks||[]).length} масок`:isAudio?`${Number(clip.volume??1).toFixed(1)}×`: `${formatTimelineRuler(clip.start)} → ${formatTimelineRuler(clip.end)}`;
   const handles=isEffect?'':`<span class="timeline-trim-handle left" data-trim-side="left" data-trim-index="${index}" data-track-id="${escapeHtml(track.id)}" title="Обрезать начало"></span>`;
   const right=isEffect?'':`<span class="timeline-trim-handle right" data-trim-side="right" data-trim-index="${index}" data-track-id="${escapeHtml(track.id)}" title="Обрезать конец"></span>`;
   const thumb=!isEffect&&!isAudio&&width>100&&sourceMap(clip.source_id)?.local_path?`<img class="wb-clip-thumb" alt="" loading="lazy" draggable="false" src="/api/sources/${escapeHtml(clip.source_id)}/thumbnail?t=${Math.max(0,Number(clip.source_in??clip.start)||0).toFixed(1)}">`:'';
   const waveform=(isAudio||(!isEffect&&clip.audio_enabled&&width>100&&sourceMap(clip.source_id)?.audio))?`<canvas class="timeline-waveform" data-waveform-source="${escapeHtml(clip.source_id||'')}" data-source-in="${Number(clip.source_in??clip.start)||0}" data-source-out="${Number(clip.source_out??clip.end)||0}" aria-hidden="true"></canvas>`:'';
   const audioMarkers=typeof wbAudioMarkers==='function'&&!isEffect?wbAudioMarkers(clip):'';
   const transitionMark=!isAudio&&!isEffect&&clip.transition&&clip.transition!=='cut'?'<span class="timeline-transition-mark" title="Переход перед клипом">◆</span>':'';
   return `<div class="timeline-clip multi-track-clip ${track.type} ${selected?'selected':''} ${track.locked?'locked':''} ${clip.muted?'muted':''}" data-clip-index="${index}" data-track-id="${escapeHtml(track.id)}" style="left:${left}px;width:${width}px;--handle-width:${Math.min(10,width*.23)}px;--clip-top:${top}px" title="${escapeHtml(clip.title||'Клип')} · ${dur(duration)}">
    ${handles}${thumb}${waveform}${transitionMark}${audioMarkers}<div class="timeline-clip-main"><b>${escapeHtml(clip.title||`Клип ${index+1}`)}</b><small>${detail} · ${duration.toFixed(2)} c</small></div>${right}
   </div>`;
  }).join('');
  return `<div class="timeline-track-row multi-track-row ${track.type} ${active?'active-track':''} ${track.muted?'muted':''} ${track.locked?'locked':''}" data-track-row="${escapeHtml(track.id)}" style="--track-height:${layout.height}px">${blocks||'<div class="timeline-empty-track">Перетащи клип сюда или выбери дорожку и добавь отрезок</div>'}</div>`;
 }).join('');
 renderTimelineEffectsLanes();
 renderTimelineWaveforms();
 const totalClips=timelineTracks.reduce((n,t)=>n+(t.clips?.length||0),0),videoClips=timelineTracks.filter(t=>t.type==='video').reduce((n,t)=>n+t.clips.length,0);
 $('#timelineTotal').textContent=`${videoClips} видео · ${timelineTracks.length+2} дорожки · ${dur(duration)}`;
 $('#editorAnalyzeSource').disabled=!reviewInfo()?.source_id;
 const activeTrack=activeTimelineTrack(),canAdd=timelineCanEdit()&&activeTrack?.type!=='effects'&&!activeTrack?.locked;
 $('#timelineAdd').disabled=!canAdd;
 $('#timelineImport').disabled=!canAdd||!stateUI.editorAIMoments?.length;
 $('#timelineRender').disabled=!timelineProjectReady()||(typeof wbExportBusy==='function'&&wbExportBusy());$('#timelineSave').disabled=!timelineProjectReady();
 $('#timelineClear').disabled=!totalClips;$('#timelinePreviewFirst').disabled=!timelineTracks.some(track=>track.type==='video'&&(track.clips||[]).length);
 $('#timelineZoomValue').textContent=`${Math.round((stateUI.timelineZoom||1)*100)}%`;
 if(!totalClips)$('#timelineHint').textContent='Добавь AI-моменты или отрезки на независимые видео- и аудиодорожки.';
 else if(selectedTimelineIds().size)$('#timelineHint').textContent=`Выбрано клипов: ${selectedTimelineIds().size}. Ctrl/Shift + клик: выделить несколько. Delete: удалить.`;
 else $('#timelineHint').textContent='Клик: выбрать клип. Ctrl/Shift + клик: выбрать несколько. Перетащи между дорожками.';
 updateTimelineInspector();updateTimelineHistoryButtons();renderTimelineRuler();renderTimelinePlayhead();if(typeof wbSyncEditor==='function')wbSyncEditor();
}
function selectTimelineClip(index,seekTime=null){if(index<0||index>=timelineClips.length)return;stateUI.editorCensorIndex=null;stateUI.timelineSelected=index;loadTimelineClipIntoEditor(index,seekTime);renderTimeline();}
function loadTimelineClipIntoEditor(index,seekTime=null){
 const clip=timelineClips[index];if(!clip)return;stateUI.timelineSelected=index;stateUI.editorPreviewClipId=clip.id;
 const sourceId=clip.source_id||reviewInfo()?.source_id;
 if(sourceId&&reviewInfo()?.source_id!==sourceId){stateUI.reviewSelected='s:'+sourceId;$('#reviewSource').value='s:'+sourceId;loadReviewChoice('s:'+sourceId);stateUI.timelineSelected=index;rebindTimelineClips();}
 const start=Number(clip.source_in??clip.start)||0,end=Number(clip.source_out??clip.end)||start+1;stateUI.editorMaskStart=start;
 if(activeTimelineTrack()?.type==='video'&&clip.framing)$('#reviewFraming').value=clip.framing;
 $('#reviewStart').value=start.toFixed(3);$('#reviewEnd').value=end.toFixed(3);
 $('#reviewMirror').checked=Boolean(clip.mirror);$('#reviewZoom').value=String(Math.round((Number(clip.scale)||1)*100));
 $('#reviewPositionX').value=String(Math.round((Number(clip.position_x)||0)*100));$('#reviewPositionY').value=String(Math.round((Number(clip.position_y)||0)*100));
 $('#reviewBlurStrength').value=String(Number(clip.blur_strength)||18);
 stateUI.editorMasks=Array.isArray(clip.masks)?JSON.parse(JSON.stringify(clip.masks)):[];
 if(!stateUI.editorMasks.length&&clip.blur){stateUI.editorMasks=[{id:'legacy-blur',effect:'blur',shape:'rect',...clip.blur,strength:clip.blur_strength||18,feather:0,enabled:true,keyframes:(clip.blur_keyframes||[]).map(k=>({t:k.t,x:k.x,y:k.y,w:k.w,h:k.h}))}];}
 stateUI.editorMaskActiveId=stateUI.editorMasks[0]?.id||'';
 const active=stateUI.editorMasks[0];stateUI.reviewBlur=active?{x:active.x,y:active.y,w:active.w,h:active.h}:null;
 stateUI.reviewBlurKeyframes=(active?.keyframes||[]).map(k=>({at:start+Number(k.t||0),x:k.x,y:k.y,w:k.w,h:k.h}));
 stateUI.reviewBlurDirty=false;$('#enableBlur').checked=Boolean(active&&active.enabled!==false);
 const video=$('#reviewVideo');if(video&&activeTimelineTrack()?.type!=='effects'){const target=seekTime===null?start:Math.max(start,Math.min(end,seekTime));const seek=()=>{try{video.pause();video.currentTime=target;}catch(_){}};if(video.readyState>=1)seek();else video.addEventListener('loadedmetadata',seek,{once:true});}
 $('#reviewBlurCoordinates').textContent=active?`Масок: ${stateUI.editorMasks.length}. Выбрана: ${active.name||active.effect}.`:'Добавь маску в инспекторе.';
 renderEditorMasks();renderBlurKeyframes();updateTimelineInspector();
 updateEditorWebcamControls();stateUI.timelinePreviewActive=true;stateUI.wbRawSource=false;timelineSeekOutput(timelineClipStart(clip)+Math.max(0,seekTime===null?0:seekTime-start));updateEditorPreview();
}

function syncSelectedClipEffectsFromEditor(push=true){
 const i=stateUI.timelineSelected,clip=i>=0?timelineClips[i]:null,track=activeTimelineTrack();if(!clip||track?.type==='audio'||track.locked)return;
 let options;try{options=activeBlurOptions();}catch(e){if($('#enableBlur').checked)throw e;options={masks:[]};}
 if(push)timelinePushHistory();clip.masks=options.masks;clip.blur=null;clip.blur_keyframes=[];
 if(track.type==='effects'){if(!clip.masks.length){track.clips.splice(i,1);stateUI.timelineSelected=-1;}renderTimeline();renderEditorFrame();return;}
 const transform=editorTransformValues();Object.assign(clip,{mirror:$('#reviewMirror').checked,scale:transform.scale,
  position_x:transform.x,position_y:transform.y,blur_strength:Number($('#reviewBlurStrength').value)||18,
  framing:$('#reviewFraming').value});renderTimeline();renderEditorFrame();
}
function applyEditorSettingsToSelectedClip(){
 const i=stateUI.timelineSelected,clip=i>=0?timelineClips[i]:null,track=activeTimelineTrack();
 if(!clip||track?.type==='effects')throw Error('Сначала выбери видео- или аудиоклип.');
 const bounds=reviewBounds();if(bounds.end-bounds.start<.2||bounds.end-bounds.start>14400)throw Error('Длина клипа должна быть от 0.2 секунды до 4 часов.');
 if(track.locked)throw Error('Дорожка заблокирована.');
 const visual=track.type==='video'?{masks:activeBlurOptions().masks,transform:editorTransformValues()}:null;
 const before=timelineSnapshot();timelinePushHistory();
 clip.source_in=clip.start=snapSourceSeconds(bounds.start,clip.source_id);
 clip.source_out=clip.end=snapSourceSeconds(bounds.end,clip.source_id);
 clip.title=$('#timelineClipTitle').value.trim()||clip.title;
 clip.volume=Number($('#timelineClipVolume').value??100)/100;
 if(visual)Object.assign(clip,{masks:visual.masks,blur:null,blur_keyframes:[],
  mirror:$('#reviewMirror').checked,scale:visual.transform.scale,position_x:visual.transform.x,position_y:visual.transform.y,
  opacity:Number($('#timelineClipOpacity').value??100)/100,audio_enabled:$('#timelineClipAudioEnabled').checked,
  framing:$('#reviewFraming').value,blur_strength:Number($('#reviewBlurStrength').value)||18});
 syncTimelineClipTimebase(clip);
 if(track.type!=='effects')syncSpeechAfterClipEdit(before);
 renderTimeline();toast('Параметры выбранного клипа применены.');
}
function removeSelectedTimelineClip(){
 if(Number.isInteger(stateUI.editorCensorIndex)&&(stateUI.editorCensorRanges||[])[stateUI.editorCensorIndex]){deleteCensorEffect(stateUI.editorCensorIndex);return;}
 const i=stateUI.timelineSelected,track=activeTimelineTrack();if(!selectedTimelineIds().size)return;
 const before=timelineSnapshot();timelinePushHistory();const ids=selectedTimelineIds();for(const t of timelineTracks)if(!t.locked)t.clips=t.clips.filter(c=>!ids.has(c.id));rebindTimelineClips();syncSpeechAfterClipEdit(before);stateUI.timelineSelection=new Set();stateUI.timelineSelected=-1;renderTimeline();renderEditorFrame();
}
function duplicateSelectedTimelineClip(){
 const i=stateUI.timelineSelected,track=activeTimelineTrack();if(i<0||!timelineClips[i]||track?.locked)return;
 timelinePushHistory();const clone=JSON.parse(JSON.stringify(timelineClips[i]));clone.id='clip-'+Math.random().toString(36).slice(2,10);
 clone.title=(clone.title||'Клип')+' · копия';setTimelineClipStart(clone,timelineClipStart(clone)+timelineClipDuration(clone));track.clips.push(clone);
 rebindTimelineClips();stateUI.timelineSelected=timelineClips.length-1;renderTimeline();
}
function timelineClipBlurAt(clip,localTime){
 const keys=(clip.blur_keyframes||[]).slice().sort((a,b)=>a.t-b.t);
 if(!keys.length)return clip.blur?{...clip.blur}:null;
 if(localTime<=keys[0].t)return {...keys[0]};if(localTime>=keys[keys.length-1].t)return {...keys[keys.length-1]};
 for(let i=0;i<keys.length-1;i++){const a=keys[i],b=keys[i+1];if(localTime>=a.t&&localTime<=b.t){const t=(localTime-a.t)/Math.max(.0001,b.t-a.t);return {x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t,w:a.w+(b.w-a.w)*t,h:a.h+(b.h-a.h)*t};}}
 return {...keys[keys.length-1]};
}
function splitSelectedTimelineClip(){
 const track=activeTimelineTrack();if(track?.type==='effects'||track?.locked)return;
 if(stateUI.timelineSelected<0||!timelineClips[stateUI.timelineSelected])return;
 const i=stateUI.timelineSelected,clip=timelineClips[i];
 const sourceIn=Number(clip.source_in??clip.start),sourceOut=Number(clip.source_out??clip.end),timelineStart=timelineClipStart(clip);
 const localOutput=Math.max(0,Math.min(timelineClipDuration(clip),snapTimelineSeconds(stateUI.timelineOutputTime??0,true)-timelineStart));
 const split=snapSourceSeconds(sourceIn+localOutput,clip.source_id);
 const sourceFrame=sourceFrameSeconds(clip.source_id);
 if(split<sourceIn+sourceFrame*.5||split>sourceOut-sourceFrame*.5){toast('Поставь курсор минимум на один исходный кадр от края клипа.',true);return;}
 timelinePushHistory();const left=JSON.parse(JSON.stringify(clip)),right=JSON.parse(JSON.stringify(clip));
 left.id='clip-'+Math.random().toString(36).slice(2,10);right.id='clip-'+Math.random().toString(36).slice(2,10);
 left.source_out=left.end=split;left.duration=split-sourceIn;
 right.source_in=right.start=split;right.duration=sourceOut-split;syncTimelineClipTimebase(left);syncTimelineClipTimebase(right);
 if(left.audio_envelope)left.audio_envelope.fade_out=0;if(right.audio_envelope)right.audio_envelope.fade_in=0;
 setTimelineClipStart(right,timelineStart+left.duration);syncTimelineClipTimebase(right);
 right.transition='cut';right.transition_auto=true;
 for(const part of [left,right]){
  part.masks=(part.masks||[]).map(mask=>({...mask,keyframes:(mask.keyframes||[]).filter(k=>part===left?k.t<=left.duration:k.t>=left.duration).map(k=>({...k,t:part===left?k.t:Number((k.t-left.duration).toFixed(6))}))}));
 }
 timelineClips.splice(i,1,left,right);stateUI.timelineSelected=i+1;renderTimeline();loadTimelineClipIntoEditor(i+1);toast('Клип разделён по точному кадру.');
}
function timelineSeekOutput(seconds){
 const time=Math.min(timelineDurationSeconds(),snapTimelineSeconds(seconds,true));
 stateUI.timelineOutputTime=time;
 stateUI.timelinePreviewActive=true;stateUI.wbRawSource=false;
 stopTimelinePlayback(false);
 const main=$('#reviewVideo');if(main&&!main.paused)main.pause();
 syncTimelinePreviewPlayers(time,false);
 renderEditorFrame();
 renderTimelinePlayhead();
}
function stopTimelinePlayback(render=true){
 stateUI.transitionPreviewUntil=null;
 stateUI.timelinePlayback=false;
 for(const player of (stateUI.timelinePreviewPlayers||new Map()).values()){if(!player.video.paused)player.video.pause();timelinePlayerSetGain(player,0);}
 const button=$('#timelinePreviewFirst');if(button)button.textContent='Воспроизвести монтаж';
 if(render){renderTimelinePlayhead();renderEditorFrame();}updateEditorPlayback();
}
function startTimelinePlayback(){
 if(!timelineTracks.some(track=>track.type==='video'&&(track.clips||[]).length))return;
 const total=timelineDurationSeconds(),frame=projectFrameSeconds();let start=Math.max(0,Number(stateUI.timelineOutputTime)||0);
 if(start>=total-frame*.5)start=0;
 stateUI.timelineOutputTime=snapTimelineSeconds(start,true);stateUI.timelinePreviewActive=true;stateUI.timelinePlayback=true;
 stateUI.timelinePlaybackStartTime=stateUI.timelineOutputTime;stateUI.timelinePlaybackWallStart=performance.now();
 const main=$('#reviewVideo');if(main&&!main.paused)main.pause();
 syncTimelinePreviewPlayers(stateUI.timelineOutputTime,true);
 try{const C=window.AudioContext||window.webkitAudioContext;if(C&&!stateUI.timelineAudioContext)stateUI.timelineAudioContext=new C();if(stateUI.timelineAudioContext?.state==='suspended')stateUI.timelineAudioContext.resume().catch(()=>{});}catch(_){}
 const button=$('#timelinePreviewFirst');if(button)button.textContent='Пауза монтажа';
 renderTimelinePlayhead();updateEditorPlayback();editorRenderLoop();
}
function handleTimelinePlaybackTimeUpdate(video){
 if(stateUI.timelinePreviewActive)return;
 if(stateUI.timelinePlayback){
  const i=stateUI.timelineCurrentClipIndex,clip=timelineClips[i];if(!clip){stateUI.timelinePlayback=false;return;}
  const sourceOut=Number(clip.source_out??clip.end);
  if(video.currentTime>=sourceOut-projectFrameSeconds()*.5){
   const next=timelineClips.findIndex((c,n)=>n>i&&timelineClipStart(c)>=timelineClipStart(clip)+timelineClipDuration(clip)-.001);
   if(next>=0){stateUI.timelineCurrentClipIndex=next;stateUI.timelineSelected=next;video.currentTime=Number(timelineClips[next].source_in??timelineClips[next].start);updateTimelineInspector();}
   else{stateUI.timelinePlayback=false;video.pause();stateUI.timelineOutputTime=timelineClipStart(clip)+timelineClipDuration(clip);renderTimelinePlayhead();}
   return;
  }
  stateUI.timelineOutputTime=timelineClipStart(clip)+Math.max(0,video.currentTime-Number(clip.source_in??clip.start));renderTimelinePlayhead();
 }else if(stateUI.timelineSelected>=0){
  const clip=timelineClips[stateUI.timelineSelected];if(!clip)return;
  const a=Number(clip.source_in??clip.start),b=Number(clip.source_out??clip.end);
  if(clip&&video.currentTime>=a-.02&&video.currentTime<=b+.02){stateUI.timelineOutputTime=timelineClipStart(clip)+Math.max(0,video.currentTime-a);renderTimelinePlayhead();}
 }
}
function handleTimelinePlaybackEnded(video){
 if(!stateUI.timelinePlayback)return;const next=stateUI.timelineCurrentClipIndex+1;
 if(next<timelineClips.length){stateUI.timelineCurrentClipIndex=next;stateUI.timelineSelected=next;video.currentTime=Number(timelineClips[next].source_in??timelineClips[next].start);video.play().catch(()=>{});}
 else{stateUI.timelinePlayback=false;renderTimelinePlayhead();}
}
function timelinePayload(){
 applyAutoTransitions();
 const primary=reviewInfo();if(!timelineProjectReady())throw Error('На монтажной шкале нужен локальный видеоклип. Отдельная аудиодорожка не обязательна.');
 const fps=projectFpsPair();
 const tracks=timelineTracks.map(track=>({...track,clips:(track.clips||[]).map(clip=>{
  if(track.type==='effects')return {...clip,source_id:'',duration:timelineClipDuration(clip),duration_frames:Math.max(1,Math.round(timelineClipDuration(clip)*fps.num/fps.den)),timeline_start_ticks:secondsToProjectTicks(timelineClipStart(clip))};
  const sourceStart=Number(clip.source_in??clip.start),sourceEnd=Number(clip.source_out??clip.end);
  const media=track.type==='audio'?{...clip,masks:[],effects:[],blur:null,blur_keyframes:[]}:clip;
  return {...media,source_id:clip.source_id||primary?.source_id,source_in:sourceStart,source_out:sourceEnd,
   source_in_ticks:secondsToProjectTicks(sourceStart),source_out_ticks:secondsToProjectTicks(sourceEnd),
   timeline_start:timelineClipStart(clip),timeline_start_ticks:secondsToProjectTicks(timelineClipStart(clip)),duration_frames:Math.max(1,Math.round((sourceEnd-sourceStart)*fps.num/fps.den)),
   audio_enabled:clip.audio_enabled!==false};
 })}));
 const sourceId=tracks.filter(t=>t.type==='video').flatMap(t=>t.clips).find(c=>c.source_id)?.source_id||primary?.source_id;
 return {source_id:sourceId,project:{version:2,auto_transitions:timelineAutoConfig(),fps:{num:fps.num,den:fps.den},aspect:$('#reviewAspect').value,
  framing:$('#reviewFraming').value,quality:$('#timelineQuality').value,snap:$('#timelineSnap').checked,subtitles:{cues:stateUI.editorCaptions||[],style:CaptionStudio.normalize(stateUI.editorCaptionDesign).style,size:stateUI.editorCaptionScale||100,design:CaptionStudio.normalize({...stateUI.editorCaptionDesign,size:stateUI.editorCaptionScale||100}),censor_text:stateUI.editorCaptionCensor!==false},censor_ranges:normalizeEditorCensorRanges(stateUI.editorCensorRanges||[]),tracks}};
}
function timelineAppendPosition(track){
 const end=track.clips.reduce((last,clip)=>Math.max(last,timelineClipStart(clip)+timelineClipDuration(clip)),0);
 return snapTimelineSeconds(Math.max(end,Number(stateUI.timelineOutputTime)||0));
}
function requireTrackMedia(track,sourceId){
 if(track.locked)throw Error('Дорожка заблокирована.');
 if(track.type==='video'&&sourceMap(sourceId)?.kind==='editor_audio')throw Error('Аудиофайл нужно добавить на аудиодорожку.');
 if(track.type==='audio'&&!sourceMap(sourceId)?.audio)throw Error('В исходном файле нет звуковой дорожки.');
}
function appendAnalyzedClip(item,source){
 const track=timelineTracks.find(item=>item.type==='video'&&!item.locked);
 if(!track)throw Error('Для добавления отрезка нужна разблокированная видеодорожка.');
 timelinePushHistory();
 const position=timelineAppendPosition(track);
 const clip=makeTimelineClip(item.start,item.end,item.title||'AI-момент',{
  source_id:source.id,timeline_start:position,audio_enabled:track.id==='video-1',
  framing:track.id==='video-1'?$('#reviewFraming').value:'contain',
 });
 track.clips.push(clip);
 timelineActiveTrackId=track.id;
 rebindTimelineClips();
 stateUI.timelineOutputTime=position;
 selectTimelineClip(track.clips.length-1);
}
function addCurrentRangeToTimeline(){
 const info=reviewInfo(),track=activeTimelineTrack();if(!info?.local)throw Error('Выбери локальный файл или готовый AI-клип.');
 if(!track||track.type==='effects')throw Error('Выбери видео- или аудиодорожку.');
 const {start,end}=reviewBounds();if(end-start<.2||end-start>14400)throw Error('Длина клипа должна быть от 0.2 секунды до 4 часов.');
 requireTrackMedia(track,info.source_id);
 const position=timelineAppendPosition(track),options={source_id:info.source_id,timeline_start:position,audio_enabled:track.type==='audio'||track.id==='video-1'};
 if(track.type==='video'){
  const transform=editorTransformValues();
  Object.assign(options,{masks:activeBlurOptions().masks,mirror:$('#reviewMirror').checked,scale:transform.scale,
   position_x:transform.x,position_y:transform.y,framing:track.id==='video-1'?$('#reviewFraming').value:'contain',
   blur_strength:Number($('#reviewBlurStrength').value)||18});
 }
 timelinePushHistory();
 const clip=makeTimelineClip(start,end,`Фрагмент ${track.clips.length+1}`,options);
 track.clips.push(clip);stateUI.timelineSelected=track.clips.length-1;stateUI.timelineOutputTime=position;rebindTimelineClips();renderTimeline();loadTimelineClipIntoEditor(stateUI.timelineSelected);toast(`Отрезок добавлен на дорожку «${track.name}».`);
}
function addEffectClipToTimeline(){
 let track=activeTimelineTrack();if(!track||track.type!=='effects'){track=timelineTracks.find(t=>t.type==='effects');if(!track){addTimelineTrack('effects');track=activeTimelineTrack();}}
 requireTrackMedia(track);
 const options=activeBlurOptions();if(!options.masks.length)options.masks=[{id:'mask-'+Date.now(),effect:'tint',name:'Серый фильтр',shape:'rect',x:0,y:0,w:1,h:1,opacity:.08,color:'#808080',strength:18,enabled:true,keyframes:[]}];
 const position=0,duration=timelineDurationSeconds();for(const m of options.masks)m.keyframes=(m.keyframes||[]).filter(k=>k.t<=duration);if(!duration)throw Error('Сначала добавь видео.');timelinePushHistory();
 const clip={id:'effect-'+Math.random().toString(36).slice(2,10),title:'Маски и эффекты',source_id:'',start:0,end:duration,duration,
  timeline_start:snapTimelineSeconds(position),timeline_start_ticks:secondsToProjectTicks(position),duration_frames:Math.max(1,Math.round(duration*projectFps())),duration_ticks:Math.round(Math.max(1,Math.round(duration*projectFps()))*projectFrameTicks()),masks:options.masks,volume:0,opacity:1};
 track.clips.push(clip);setActiveTimelineTrack(track.id);stateUI.timelineSelected=track.clips.length-1;renderTimeline();loadTimelineClipIntoEditor(stateUI.timelineSelected);document.querySelector('[data-inspector-tab=masks]').click();toast('Маска на весь монтаж. Можно изменить её область и длительность.');
}
async function loadEditorAIMoments(){
 const host=$('#editorAIMomentList');if(!host)return;
 const info=reviewInfo();if(!info?.source_id){stateUI.editorAIMoments=[];renderEditorAIMoments();return;}
 if(stateUI.editorAIMomentSource===info.source_id&&stateUI.editorAIMoments?.length){renderEditorAIMoments();return;}
 if(stateUI.editorAIMomentSource!==info.source_id){stateUI.editorAIMoments=[];stateUI.editorAIMomentSource=info.source_id;$('#editorAIMomentCount').textContent='0';$('#timelineImport').disabled=true;}
 host.innerHTML='<div class="editor-bin-empty"><b>Загружаю AI-моменты…</b><span>Проверяю результаты анализа выбранного источника.</span></div>';
 try{const r=await api('/api/highlights?source_id='+encodeURIComponent(info.source_id),null,'GET');if(reviewInfo()?.source_id!==info.source_id)return;stateUI.editorAIMoments=r.highlights||[];stateUI.editorAIMomentSource=info.source_id;renderEditorAIMoments();}
 catch(e){host.innerHTML=`<div class="editor-bin-empty"><b>Не удалось загрузить моменты</b><span>${escapeHtml(e.message)}</span></div>`;}
}
function renderEditorAIMoments(){
 const host=$('#editorAIMomentList');if(!host)return;const items=stateUI.editorAIMoments||[],track=activeTimelineTrack();
 const local=timelineCanEdit()&&track?.type!=='effects'&&!track?.locked;
 $('#editorAIMomentCount').textContent=String(items.length);
 if(!items.length){host.innerHTML='<div class="editor-bin-empty"><b>AI-моменты не найдены</b><span>Запусти поиск на вкладке «Анализ».</span></div>';$('#timelineImport').disabled=true;return;}
 const existing=new Set((track?.clips||[]).map(c=>`${c.source_id||''}:${Number(c.source_in??c.start).toFixed(2)}:${Number(c.source_out??c.end).toFixed(2)}`));
 host.innerHTML=[...items].sort((a,b)=>a.start-b.start).map((c)=>{
  const key=`${reviewInfo()?.source_id||''}:${Number(c.start).toFixed(2)}:${Number(c.end).toFixed(2)}`,added=existing.has(key);
  const title=c.title||c.transcript||'AI-момент';
  return `<article class="editor-ai-moment" draggable="false" data-editor-ai-drag="${escapeHtml(c.id)}"><div class="editor-ai-moment-main"><b title="${escapeHtml(title)}">${escapeHtml(title)}</b><small>${formatTimelineRuler(c.start)} – ${formatTimelineRuler(c.end)} · ${(Number(c.end)-Number(c.start)).toFixed(1)} сек</small><em>Оценка ${Math.round(Number(c.score)||0)}/100</em></div><div class="editor-ai-moment-actions"><button type="button" data-editor-preview-moment="${escapeHtml(c.id)}" data-help="Посмотреть момент в исходнике">Просмотр</button><button type="button" class="${added?'added':''}" data-editor-add-moment="${escapeHtml(c.id)}" data-help="Добавить этот эпизод после последнего клипа на активной дорожке" ${added||!local?'disabled':''}>${added?'Добавлено':'＋ Добавить'}</button></div></article>`;
 }).join('');
 $('#timelineImport').disabled=!local;
}
function addEditorAIMoment(id,targetTrackId=null,timelinePosition=null){
 const item=(stateUI.editorAIMoments||[]).find(c=>c.id===id),info=reviewInfo();if(!item)throw Error('AI-момент не найден.');
 if(!info?.local)throw Error('Сначала скачай локальную копию Twitch VOD.');
 const track=targetTrackId?timelineTracks.find(t=>t.id===targetTrackId):activeTimelineTrack();
 if(!track||track.type==='effects')throw Error('AI-момент можно добавить только на видео- или аудиодорожку.');
 requireTrackMedia(track,info.source_id);
 const existing=track.clips.findIndex(c=>c.source_id===info.source_id&&Math.abs(Number(c.source_in??c.start)-Number(item.start))<.02&&Math.abs(Number(c.source_out??c.end)-Number(item.end))<.02);
 if(existing>=0){setActiveTimelineTrack(track.id);selectTimelineClip(existing);return;}
 timelinePushHistory();
 const position=timelinePosition===null?timelineAppendPosition(track):snapTimelineSeconds(Math.max(0,Number(timelinePosition)||0));
 const clip=makeTimelineClip(item.start,item.end,item.title||item.transcript||`AI-момент ${track.clips.length+1}`,{
  source_id:info.source_id,timeline_start:position,audio_enabled:track.type==='audio'||(track.type==='video'&&track.id==='video-1'),
  framing:track.type==='video'&&track.id==='video-1'?$('#reviewFraming').value:'contain'});
 track.clips.push(clip);setActiveTimelineTrack(track.id);stateUI.timelineSelected=track.clips.length-1;stateUI.timelineOutputTime=position;
 renderTimeline();loadTimelineClipIntoEditor(stateUI.timelineSelected);renderEditorAIMoments();
}
function importAllEditorAIMoments(){
 const info=reviewInfo(),track=activeTimelineTrack();if(!info?.local)throw Error('Сначала скачай локальную копию Twitch VOD.');
 if(!track||track.type==='effects')throw Error('Выбери видео- или аудиодорожку для импорта AI-моментов.');
 const ordered=[...(stateUI.editorAIMoments||[])].sort((a,b)=>a.start-b.start);if(!ordered.length)throw Error('У этого источника нет найденных сцен.');
 requireTrackMedia(track,info.source_id);
 const rangeKey=(a,b)=>`${secondsToProjectTicks(snapSourceSeconds(a,info.source_id))}:${secondsToProjectTicks(snapSourceSeconds(b,info.source_id))}`;
 const existing=new Set(track.clips.filter(c=>c.source_id===info.source_id).map(c=>rangeKey(c.source_in??c.start,c.source_out??c.end)));
 const additions=ordered.filter(c=>{
  const key=rangeKey(c.start,c.end);
  if(existing.has(key))return false;
  existing.add(key);return true;
 });if(!additions.length){toast('Все найденные AI-моменты уже добавлены.');return;}
 timelinePushHistory();let position=timelineAppendPosition(track);
 for(const c of additions){const clip=makeTimelineClip(c.start,c.end,c.title||c.transcript||'AI-момент',{source_id:info.source_id,timeline_start:position,
  audio_enabled:track.type==='audio'||(track.type==='video'&&track.id==='video-1'),framing:track.type==='video'&&track.id==='video-1'?$('#reviewFraming').value:'contain'});track.clips.push(clip);position+=clip.duration;}
 setActiveTimelineTrack(track.id);stateUI.timelineSelected=track.clips.length-additions.length;stateUI.timelineOutputTime=timelineClipStart(timelineClips[stateUI.timelineSelected]);renderTimeline();loadTimelineClipIntoEditor(stateUI.timelineSelected);renderEditorAIMoments();toast(`Добавлено AI-моментов: ${additions.length}.`);
}
$('#editorAIMomentList').addEventListener('click',e=>{
 const add=e.target.closest('[data-editor-add-moment]');if(add){try{addEditorAIMoment(add.dataset.editorAddMoment);}catch(ex){toast(ex.message,true);}return;}
 const preview=e.target.closest('[data-editor-preview-moment]');if(preview){if(typeof wbSetMonitor==='function')wbSetMonitor('source');const item=(stateUI.editorAIMoments||[]).find(c=>c.id===preview.dataset.editorPreviewMoment);if(!item)return;$('#reviewStart').value=Number(item.start).toFixed(3);$('#reviewEnd').value=Number(item.end).toFixed(3);const v=$('#reviewVideo');if(v){v.pause();v.currentTime=Number(item.start);}updateEditorSummary();return;}
});
// Pointer-based drag/drop works consistently in Chromium and does not rely
// on native HTML5 drag payloads (which some embedded browsers suppress).
stateUI.aiMomentDrag=null;
$('#editorAIMomentList').addEventListener('pointerdown',e=>{
 const card=e.target.closest('[data-editor-ai-drag]');if(!card||e.target.closest('button')||e.button!==0)return;
 stateUI.aiMomentDrag={id:card.dataset.editorAiDrag,card,startX:e.clientX,startY:e.clientY,active:false,target:null};
});
document.addEventListener('pointermove',e=>{
 const drag=stateUI.aiMomentDrag;if(!drag)return;
 if(!drag.active&&Math.hypot(e.clientX-drag.startX,e.clientY-drag.startY)>7){drag.active=true;drag.card.classList.add('dragging');document.body.classList.add('ai-moment-dragging');}
 if(!drag.active)return;
 const row=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-track-row]');
 const track=row?timelineTracks.find(t=>t.id===row.dataset.trackRow):null;
 const next=track&&track.type!=='effects'&&!track.locked?row:null;
 if(drag.target&&drag.target!==next)drag.target.classList.remove('drop-target');
 drag.target=next;if(next)next.classList.add('drop-target');
});
document.addEventListener('pointerup',e=>{
 const drag=stateUI.aiMomentDrag;if(!drag)return;stateUI.aiMomentDrag=null;
 drag.card.classList.remove('dragging');document.body.classList.remove('ai-moment-dragging');
 if(drag.target)drag.target.classList.remove('drop-target');
 if(!drag.active)return;
 const row=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-track-row]');
 const track=row?timelineTracks.find(t=>t.id===row.dataset.trackRow):null;
 if(!track||track.type==='effects'||track.locked)return;
 const at=Math.max(0,timelinePointerTime(e.clientX));
 try{addEditorAIMoment(drag.id,track.id,at);toast('AI-момент добавлен в точку перетаскивания.');}catch(ex){toast(ex.message,true);}
});
document.addEventListener('pointercancel',()=>{const drag=stateUI.aiMomentDrag;if(!drag)return;drag.card.classList.remove('dragging');drag.target?.classList.remove('drop-target');document.body.classList.remove('ai-moment-dragging');stateUI.aiMomentDrag=null;});
$('#timelineAdd').addEventListener('click',()=>{try{addCurrentRangeToTimeline();}catch(e){toast(e.message,true);}});
$('#timelineImport').addEventListener('click',()=>{try{importAllEditorAIMoments();}catch(e){toast(e.message,true);}});
$('#timelineAddVideoTrack').addEventListener('click',()=>addTimelineTrack('video'));
$('#timelineAddAudioTrack').addEventListener('click',()=>addTimelineTrack('audio'));
$('#timelineAddEffectsTrack').addEventListener('click',()=>addTimelineTrack('effects'));
$('#timelineAddEffectClip').addEventListener('click',()=>{try{addEffectClipToTimeline();}catch(e){toast(e.message,true);}});
function clearTimelineProject(){
 if(!timelineTracks.some(t=>t.clips.length)&&!(stateUI.editorCaptions||[]).length&&!(stateUI.editorCensorRanges||[]).length)return false;
 stopTimelinePlayback(false);timelinePushHistory();timelineTracks.forEach(t=>t.clips=[]);stateUI.editorCaptions=[];stateUI.editorCensorRanges=[];stateUI.editorCensorIndex=null;stateUI.editorCaptionIndex=null;stateUI.timelineSelection=new Set();rebindTimelineClips();stateUI.timelineSelected=-1;stateUI.timelineOutputTime=0;stateUI.timelinePreviewActive=false;renderEditorCaptions();renderEditorCensorRanges();renderTimeline();renderEditorFrame();return true;
}
$('#timelineClear').addEventListener('click',clearTimelineProject);
$('#timelineUndo').addEventListener('click',timelineUndo);$('#timelineRedo').addEventListener('click',timelineRedo);
$('#timelineSplit').addEventListener('click',splitSelectedTimelineClip);$('#timelineDuplicate').addEventListener('click',duplicateSelectedTimelineClip);$('#timelineDelete').addEventListener('click',removeSelectedTimelineClip);
$('#timelinePreviewFirst').addEventListener('click',()=>stateUI.timelinePlayback?stopTimelinePlayback():startTimelinePlayback());
function changeTimelineZoom(factor){
 const scroll=$('#timelineScroll'),view=timelineVisibleWidth();
 const head=timelineTimeToPixels(stateUI.timelineOutputTime||0)-scroll.scrollLeft;
 const anchor=head>=0&&head<=view?head:view*.5;
 const time=timelinePixelsToSeconds(scroll.scrollLeft+anchor);
 stateUI.timelineZoom=Math.max(.1,Math.min(10,(stateUI.timelineZoom||1)*factor));
 renderTimeline();
 scroll.scrollLeft=Math.max(0,timelineTimeToPixels(time)-anchor);
}
$('#timelineZoomIn').addEventListener('click',()=>changeTimelineZoom(1.25));
$('#timelineZoomOut').addEventListener('click',()=>changeTimelineZoom(1/1.25));
$('#timelineZoomFit').addEventListener('click',()=>{const scroll=$('#timelineScroll'),duration=Math.max(1,timelineDurationSeconds());stateUI.timelineZoom=Math.max(.1,Math.min(10,(timelineVisibleWidth()-30)/(duration*EDITOR_BASE_TIMELINE_PIXELS_PER_SECOND)));if(scroll)scroll.scrollLeft=0;renderTimeline();});
$('#timelineSnap').addEventListener('change',e=>{stateUI.timelineSnap=e.target.checked;});
$('#timelineSnap').addEventListener('change',()=>{
 const previous=stateUI.timelineLastSnap!==false;
 timelineRecordBefore(JSON.stringify({tracks:timelineTracks,autoTransitions:timelineAutoConfig(),subtitles:stateUI.editorCaptions||[],captionScale:stateUI.editorCaptionScale||100,captionDesign:CaptionStudio.normalize(stateUI.editorCaptionDesign),captionCensor:stateUI.editorCaptionCensor!==false,censorRanges:stateUI.editorCensorRanges||[],active:timelineActiveTrackId,fps:$('#timelineFps').value,snap:previous}));
 stateUI.timelineLastSnap=$('#timelineSnap').checked;toast(stateUI.timelineLastSnap?'Привязка к кадру включена.':'Привязка отключена при перемещении; экспорт всё равно выводится покадрово.');
});
$('#timelineFps').addEventListener('change',()=>{
 const previous=stateUI.timelineLastFps||'30/1';
 timelineRecordBefore(JSON.stringify({tracks:timelineTracks,autoTransitions:timelineAutoConfig(),subtitles:stateUI.editorCaptions||[],captionScale:stateUI.editorCaptionScale||100,captionDesign:CaptionStudio.normalize(stateUI.editorCaptionDesign),captionCensor:stateUI.editorCaptionCensor!==false,censorRanges:stateUI.editorCensorRanges||[],active:timelineActiveTrackId,fps:previous,snap:stateUI.timelineLastSnap!==false}));
 stateUI.timelineLastFps=$('#timelineFps').value;
 const fps=projectFps();
 for(const track of timelineTracks)for(const clip of track.clips||[]){
  setTimelineClipStart(clip,timelineClipStart(clip));
  if(track.type==='effects'){
   clip.duration_frames=Math.max(1,Math.round(Number(clip.duration||1)*fps));
   clip.duration_ticks=Math.round(clip.duration_frames*projectFrameTicks());clip.duration=clip.duration_frames/fps;
  }else syncTimelineClipTimebase(clip);
 }
 renderTimeline();toast(`FPS проекта: ${projectFpsPair().label}. Все позиции и длительности пересчитаны по кадрам.`);
});
$('#timelineScroll').addEventListener('scroll',()=>{renderTimelineRuler();renderTimelinePlayhead();});
$('#timelineTrack').addEventListener('click',e=>{
 if(stateUI.suppressCensorClickUntil>performance.now()){e.stopPropagation();return;}
 if(e.target.closest('[data-censor-add]')){addManualCensor(stateUI.timelineOutputTime||0);return;}
 const effect=e.target.closest('[data-effect-kind]');
 if(effect){
  const i=Number(effect.dataset.effectIndex);
  if(effect.dataset.effectKind==='caption'){stateUI.editorCensorIndex=null;openCaptionEditor(i);}
  else selectCensorEffect(i);
  return;
 }
 const lane=e.target.closest('[data-effect-lane]');
 if(lane){stateUI.editorCensorIndex=null;renderTimelineEffectsLanes();updateTimelineInspector();if(typeof wbTogglePanel==='function')wbTogglePanel('inspector',true);switchInspectorTab(lane.dataset.effectLane==='caption'?$('#editorTabCaptions'):$('#editorTabAudio'));if(lane.classList.contains('timeline-effect-row'))timelineSeekOutput(timelinePointerTime(e.clientX));return;}
 const action=e.target.closest('[data-track-action]');if(action){const track=timelineTracks.find(t=>t.id===action.dataset.trackId);if(!track)return;
  if(action.dataset.trackAction==='move-up'){moveTimelineTrack(track.id,-1);return;}if(action.dataset.trackAction==='move-down'){moveTimelineTrack(track.id,1);return;}
  timelinePushHistory();if(action.dataset.trackAction==='mute')track.muted=!track.muted;else if(action.dataset.trackAction==='solo')track.solo=!track.solo;else if(action.dataset.trackAction==='lock')track.locked=!track.locked;
  renderTimeline();return;}
 const additive=e.ctrlKey||e.metaKey||e.shiftKey;
 const label=e.target.closest('[data-track-label]');if(label){
  const prev=new Set(additive?selectedTimelineIds():[]);setActiveTimelineTrack(label.dataset.trackLabel);
  if(additive){for(const clip of timelineClips)prev.add(clip.id);stateUI.timelineSelection=prev;if(timelineClips.length){stateUI.timelineSelected=0;loadTimelineClipIntoEditor(0);}renderTimeline();}
  return;
 }
 const block=e.target.closest('[data-clip-index]');if(block){
  const trackId=block.dataset.trackId,index=Number(block.dataset.clipIndex),prev=new Set(additive?selectedTimelineIds():[]);
  if(trackId!==timelineActiveTrackId)setActiveTimelineTrack(trackId);
  const clip=timelineClips[index];if(!clip)return;
  if(additive&&prev.has(clip.id)){prev.delete(clip.id);stateUI.timelineSelected=-1;const fallback=timelineTracks.find(t=>t.clips.some(c=>prev.has(c.id)));if(fallback){timelineActiveTrackId=fallback.id;rebindTimelineClips();stateUI.timelineSelected=timelineClips.findIndex(c=>prev.has(c.id));stateUI.timelineSelection=prev;loadTimelineClipIntoEditor(stateUI.timelineSelected);}else stateUI.timelineSelection=prev;renderTimeline();return;}
  prev.add(clip.id);stateUI.timelineSelection=prev;selectTimelineClip(index);return;
 }
 const row=e.target.closest('[data-track-row]');if(row){setActiveTimelineTrack(row.dataset.trackRow);timelineSeekOutput(timelinePointerTime(e.clientX));}
});
$('#timelineRuler').addEventListener('pointerdown',e=>{
 if(e.button!==0)return;
 const ruler=e.currentTarget;
 ruler.setPointerCapture(e.pointerId);
 timelineSeekOutput(Math.max(0,timelinePointerTime(e.clientX)));
 e.preventDefault();
});
$('#timelineRuler').addEventListener('pointermove',e=>{
 if(e.currentTarget.hasPointerCapture(e.pointerId))timelineSeekOutput(Math.max(0,timelinePointerTime(e.clientX)));
});
function timelineDropTrack(event,sourceTrack){
 const row=document.elementFromPoint(event.clientX,event.clientY)?.closest('[data-track-row]');
 const track=row?timelineTracks.find(item=>item.id===row.dataset.trackRow):null;
 if(!track||track.locked)return null;
 const extract=sourceTrack.type==='video'&&track.type==='audio';
 return track.type===sourceTrack.type||extract?{row,track,extract}:null;
}
function timelineDropTime(target,drag,event){
 const time=Math.max(0,timelinePointerTime(event.clientX)-drag.grab);
 if(!stateUI.timelineSnap||event.altKey)return snapTimelineSeconds(time);
 const duration=timelineClipDuration(drag.clip),threshold=timelinePixelsToSeconds(8);
 let best=time,distance=threshold;
 for(const clip of target.track.clips){
  if(clip===drag.clip)continue;
  const start=timelineClipStart(clip),end=start+timelineClipDuration(clip);
  for(const candidate of [start,end,start-duration,end-duration]){
   const gap=Math.abs(time-candidate);
   if(candidate>=0&&gap<distance){best=candidate;distance=gap;}
  }
 }
 return snapTimelineSeconds(best);
}
function extractTimelineAudio(clip,track,at){
 requireTrackMedia(track,clip.source_id);
 const existing=track.clips.find(other=>other.source_id===clip.source_id&&
  other.source_in===clip.source_in&&other.source_out===clip.source_out&&
  secondsToProjectTicks(timelineClipStart(other))===secondsToProjectTicks(at));
 if(existing){clip.audio_enabled=false;return existing;}
 const audio=makeTimelineClip(clip.source_in??clip.start,clip.source_out??clip.end,clip.title,{
  source_id:clip.source_id,timeline_start:at,volume:clip.volume,audio_fx:clip.audio_fx?{...clip.audio_fx}:undefined,audio_envelope:clip.audio_envelope?JSON.parse(JSON.stringify(clip.audio_envelope)):undefined,audio_enabled:true,
 });
 track.clips.push(audio);
 clip.audio_enabled=false;
 return audio;
}
function finishTimelineClipDrag(drag,event){
 const target=timelineDropTrack(event,drag.track);
 if(!target)return;
 const {track,extract}=target,{clip}=drag,at=timelineDropTime(target,drag,event);
 if(!drag.track.clips.includes(clip))return;
 const before=timelineSnapshot();let selected=clip;
 if(extract){
  requireTrackMedia(track,clip.source_id);
  timelinePushHistory();
  selected=extractTimelineAudio(clip,track,at);
  toast('Звук вынесен на отдельную дорожку.');
 }else{
  if(track!==drag.track||at!==drag.initialStart)timelinePushHistory();
  setTimelineClipStart(clip,at);
  if(track!==drag.track){
   drag.track.clips.splice(drag.track.clips.indexOf(clip),1);
   track.clips.push(clip);
  }
  if(track.type!=='effects')syncSpeechAfterClipEdit(before);
 }
 timelineActiveTrackId=track.id;
 rebindTimelineClips();
 stateUI.timelineSelected=track.clips.indexOf(selected);
 loadTimelineClipIntoEditor(stateUI.timelineSelected);
 timelineSeekOutput(at);
}
$('#timelineExtractAudio').addEventListener('click',()=>{
 const clip=timelineClips[stateUI.timelineSelected],videoTrack=activeTimelineTrack();
 if(!clip||videoTrack?.type!=='video'||videoTrack.locked)return;
 try{
  // Prefer an empty audio interval, creating a new track only if necessary.
  const start=timelineClipStart(clip),end=start+timelineClipDuration(clip);
  let track=timelineTracks.find(t=>t.type==='audio'&&!t.locked&&!t.muted&&
   t.clips.every(c=>timelineClipStart(c)>=end||timelineClipStart(c)+timelineClipDuration(c)<=start));
  const before=timelineSnapshot();
  if(!track){
   const count=timelineTracks.filter(t=>t.type==='audio').length+1;
   track={id:'audio-'+Date.now().toString(36)+'-'+count,type:'audio',name:'Аудио '+count,clips:[],locked:false,muted:false,solo:false};
   const last=timelineTracks.findLastIndex(t=>t.type==='audio');
   timelineTracks.splice(last<0?timelineTracks.length:last+1,0,track);
  }
  const audio=extractTimelineAudio(clip,track,start);
  timelineRecordBefore(before);
  timelineActiveTrackId=track.id;
  rebindTimelineClips();
  stateUI.timelineSelected=track.clips.indexOf(audio);
  loadTimelineClipIntoEditor(stateUI.timelineSelected);
  timelineSeekOutput(start);
  renderTimeline();
  toast('Звук вынесен на '+track.name+'.');
 }catch(error){toast(error.message,true);}
});
$('#timelineTrack').addEventListener('pointerdown',e=>{
 const block=e.target.closest('[data-clip-index]');
 if(e.button!==0||!block)return;
 const track=timelineTracks.find(item=>item.id===block.dataset.trackId);
 const clip=track?.clips[Number(block.dataset.clipIndex)];
 if(!clip||track.locked)return;
 const pointer=e.pointerId,host=e.currentTarget,initialStart=timelineClipStart(clip);
 const startX=e.clientX,startY=e.clientY;
 const initialClip={...clip};
 const before=timelineSnapshot(),side=e.target.closest('[data-trim-side]')?.dataset.trimSide;
 const drag={clip,track,initialStart,grab:timelinePointerTime(startX)-initialStart};
 let moved=false,highlighted=null,latestEvent=null,scrollFrame=0;
 const ghost=document.createElement('div');
 const clearTarget=()=>{
  highlighted?.classList.remove('drop-target');
  highlighted=null;
  ghost.remove();
 };
 const scroll=$('#timelineScroll');
 const autoScroll=()=>{
  if(!latestEvent)return;
  const rect=scroll.getBoundingClientRect(),{clientX:x,clientY:y}=latestEvent;
  if(x>=rect.left&&x<=rect.right&&y>=rect.top&&y<=rect.bottom){
   const edge=28,left=rect.left+timelineLabelWidth(),top=rect.top+30;
   const shift=(point,low,high)=>point<low+edge?-Math.min(16,(low+edge-point)*.45):
    point>high-edge?Math.min(16,(point-high+edge)*.45):0;
   const beforeX=scroll.scrollLeft,beforeY=scroll.scrollTop;
   scroll.scrollBy(shift(x,left,rect.right),shift(y,top,rect.bottom));
   if(scroll.scrollLeft!==beforeX||scroll.scrollTop!==beforeY)move(latestEvent);
  }
  scrollFrame=requestAnimationFrame(autoScroll);
 };
 const move=event=>{
  if(event.pointerId!==pointer)return;
  const dx=event.clientX-startX,dy=event.clientY-startY;
  if(!moved&&Math.hypot(dx,dy)<=4)return;
  if(!moved){
   moved=true;
   host.setPointerCapture(pointer);
   document.body.classList.add('timeline-dragging');
   if(!side)scrollFrame=requestAnimationFrame(autoScroll);
  }
  latestEvent=event;
  if(side){
   const delta=timelinePixelsToSeconds(dx),source=sourceMap(clip.source_id),frame=sourceFrameSeconds(clip.source_id);
   if(side==='left'){
    const next=snapSourceSeconds(Math.max(0,initialClip.source_in-initialStart,Math.min(initialClip.source_out-frame,initialClip.source_in+delta)),clip.source_id);
    clip.source_in=clip.start=next;
    clip.timeline_start=initialStart+next-initialClip.source_in;
   }else{
    const next=snapSourceSeconds(Math.max(initialClip.source_in+frame,Math.min(Number(source?.duration)||Infinity,initialClip.source_out+delta)),clip.source_id);
    clip.source_out=clip.end=next;
   }
   syncTimelineClipTimebase(clip);
   renderTimeline();
   return;
  }
  clearTarget();
  block.classList.add('dragging');
  const target=timelineDropTrack(event,track);
  if(!target||target.extract&&!sourceMap(clip.source_id)?.audio)return;
  highlighted=target.row;
  highlighted.classList.add('drop-target');
  ghost.className=target.extract?'timeline-drop-preview audio':'timeline-drop-preview';
  ghost.style.left=timelineTimeToPixels(timelineDropTime(target,drag,event))+'px';
  ghost.textContent=target.extract?'Вынести звук':'Переместить';
  ghost.style.width=Math.max(24,timelineTimeToPixels(timelineClipDuration(clip)))+'px';
  highlighted.append(ghost);
 };
 const end=event=>{
  if(event.pointerId!==pointer)return;
  cancelAnimationFrame(scrollFrame);
  latestEvent=null;
  document.removeEventListener('pointermove',move);
  document.removeEventListener('pointerup',end);
  document.removeEventListener('pointercancel',end);
  clearTarget();
  block.classList.remove('dragging');
  document.body.classList.remove('timeline-dragging');
  if(!moved)return;
  if(side){
   if(event.type==='pointercancel')Object.assign(clip,initialClip);
   else{
    timelineRecordBefore(before);
    if(track.type!=='effects')syncSpeechAfterClipEdit(before);
    timelineActiveTrackId=track.id;
    rebindTimelineClips();
    selectTimelineClip(track.clips.indexOf(clip));
   }
  }else if(event.type!=='pointercancel'){
   try{finishTimelineClipDrag(drag,event);}catch(error){toast(error.message,true);}
  }
  renderTimeline();
 };
 document.addEventListener('pointermove',move);
 document.addEventListener('pointerup',end);
 document.addEventListener('pointercancel',end);
 e.preventDefault();
});
$('#timelineLoad').addEventListener('click',async()=>{try{
 const info=reviewInfo();if(!info?.local)throw Error('Выбери локальное видео.');
 const r=await api('/api/director/plan?source_id='+encodeURIComponent(info.source_id),null,'GET');
 const project=r.latest?.options?.project||r.latest?.plan?.project;
 if(!project?.tracks&&!r.latest?.plan?.scenes)throw Error('Для этого источника нет сохранённого монтажного проекта.');
 timelinePushHistory();
 const fps=project?.fps??{num:30,den:1};
 $('#timelineFps').value=`${fps.num}/${fps.den}`;
 stateUI.timelineLastFps=$('#timelineFps').value;
 $('#timelineSnap').checked=project?.snap!==false;
 stateUI.timelineLastSnap=stateUI.timelineSnap=$('#timelineSnap').checked;
 if(project?.tracks){
  stateUI.timelineAutoTransitionConfig=timelineAutoConfig(project.auto_transitions||{enabled:true});
  stateUI.editorCaptions=project.subtitles?.cues||[];stateUI.editorCaptionScale=project.subtitles?.size||100;stateUI.editorCaptionDesign=CaptionStudio.normalize(project.subtitles?.design||{style:project.subtitles?.style||'clean',position:project.subtitles?.position||'bottom',size:stateUI.editorCaptionScale});stateUI.editorCaptionCensor=project.subtitles?.censor_text!==false;stateUI.editorCensorRanges=project.censor_ranges||[];stateUI.editorCensorIndex=null;stateUI.editorCaptionIndex=null;renderEditorCaptions();renderEditorCensorRanges();
  $('#reviewAspect').value=project.aspect||'9:16';
  $('#reviewFraming').value=project.framing||'blur_background';
  $('#timelineQuality').value=project.quality||'balanced';
  timelineTracks=project.tracks.map(track=>{let cursor=0;return {...track,clips:(track.clips||[]).map((clip,i)=>{const normalized=normalizeTimelineClip(clip,i,cursor,track);cursor=Math.max(cursor,timelineClipStart(normalized)+timelineClipDuration(normalized));return normalized;})};});
 }else{
  const clips=[];let cursor=0;for(let i=0;i<r.latest.plan.scenes.length;i++){const c=normalizeTimelineClip(r.latest.plan.scenes[i],i,cursor,{type:'video'});c.source_id=info.source_id;setTimelineClipStart(c,cursor);clips.push(c);cursor+=timelineClipDuration(c);}
  timelineTracks=createDefaultTimelineTracks();timelineTracks[0].clips=clips;
 }
 timelineActiveTrackId=timelineTracks.find(t=>t.type==='video')?.id||timelineTracks[0].id;rebindTimelineClips();stateUI.timelineSelected=timelineClips.length?0:-1;renderTimeline();if(stateUI.timelineSelected>=0)loadTimelineClipIntoEditor(0);toast('Многодорожечный проект загружен.');
 }catch(e){toast(e.message,true);}});
$('#timelineSave').addEventListener('click',async()=>{try{await api('/api/timeline/save',timelinePayload());toast('Монтажный план сохранён.');if(typeof wbMarkSaved==='function')wbMarkSaved();}catch(e){toast(e.message,true);}});
$('#timelineRender').addEventListener('click',()=>wbStartExport());
document.addEventListener('keydown',e=>{
 if(stateUI.page!=='review'||document.querySelector('dialog[open]')||e.target.matches('input,textarea,select,[contenteditable="true"]'))return;
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();e.shiftKey?timelineRedo():timelineUndo();return;}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='y'){e.preventDefault();timelineRedo();return;}
 if(e.code==='Space'&&!e.target.closest('button')){e.preventDefault();$('#editorPlayToggle')?.click();return;}
 if(e.key.toLowerCase()==='s'&&!e.ctrlKey&&!e.metaKey){e.preventDefault();splitSelectedTimelineClip();return;}
 if((e.key==='Delete'||e.key==='Backspace')&&(Number.isInteger(stateUI.editorCensorIndex)||selectedTimelineIds().size)){e.preventDefault();removeSelectedTimelineClip();}
});
/* v0.8: Honest speech density and editorial review queue. */
stateUI.monologueSource='';stateUI.reviewQueueKey='';stateUI.reviewItems=[];
function fillMonologueSources(){
 const select=$('#monologueSource');if(!select)return;
 const old=stateUI.monologueSource||stateUI.highlightSource||select.value;
 const items=appState.sources||[];
 select.innerHTML='<option value="">Выберите источник</option>'+items.map(s=>`<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} (${s.kind==='vod'?'Twitch':'файл'})</option>`).join('');
 if(items.some(s=>s.id===old))select.value=old;
 stateUI.monologueSource=select.value;
}
async function loadReviewQueue(){
 const host=$('#reviewQueueItems');if(!host)return;
 fillMonologueSources();
 const id=stateUI.monologueSource;
 if(!id){host.innerHTML='<div class="empty-state">Сначала добавьте и выберите источник.</div>';return;}
 try{
  const response=await api('/api/review?source_id='+encodeURIComponent(id),null,'GET');
  if(stateUI.monologueSource!==id)return;
  stateUI.reviewItems=response.items||[];
  const filter=$('#reviewQueueFilter').value,kind=$('#reviewQueueKind').value;
  const items=stateUI.reviewItems.filter(r=>(filter==='all'||r.decision===filter)&&(kind==='all'||r.kind===kind));
  $('#reviewQueueCount').textContent=String(items.length);
  const counts=response.counts||{};
  $('#reviewQueueCounts').textContent=`На проверке ${counts.pending||0} · Одобрено ${counts.approved||0} · Отклонено ${counts.rejected||0}`;
  host.innerHTML=items.length?items.map(r=>{
   const signals=r.confidence||{};
   const diagnostics=['activity','speaker','boundary','context','editorial'].map(k=>signals[k]===null||signals[k]===undefined?`${k}: нет данных`:`${k}: ${(Number(signals[k])*100).toFixed(0)} (эвристика)`).join(' · ');
   const flags=(r.issues||[]).map(x=>`<li>${escapeHtml(x)}</li>`).join('');
   return `<div class="highlight-card review-episode" data-review-episode="${escapeHtml(r.id)}">
     <div class="highlight-score">${r.kind==='monologue'?'◉':'✦'}<small>${r.kind==='monologue'?'Речь':'AI-сцена'}</small></div>
     <div class="highlight-main"><h3>${r.kind==='monologue'?'Длинный речевой эпизод':escapeHtml(r.title||'AI-сцена')} · ${escapeHtml(dur(r.start))} — ${escapeHtml(dur(r.end))}</h3>
     <div class="highlight-details">Длительность ${escapeHtml(dur(r.duration))} · Статус: ${r.decision==='approved'?'Одобрено':r.decision==='rejected'?'Отклонено':'Ожидает оценки'}${r.density!==undefined?' · Плотность речи '+Math.round(r.density*100)+'%':''}</div>
     <p class="highlight-signals">${escapeHtml(diagnostics)}</p><p>${escapeHtml((r.transcript||'Расшифровка недоступна').slice(0,700))}</p>
     ${flags?`<ul class="review-warnings">${flags}</ul>`:''}
     <div class="review-actions"><button class="small-button primary" data-review-decision="approved" data-item="${r.id}">Одобрить</button><button class="small-button" data-review-decision="rejected" data-item="${r.id}">Отклонить</button><button class="small-button" data-review-decision="pending" data-item="${r.id}">Сбросить</button><button class="small-button" data-review-seek="${r.id}">Открыть в редакторе</button></div>
     </div>
   </div>`;
  }).join(''):'<div class="empty-state">В выбранной категории эпизодов нет.</div>';
 }catch(e){host.textContent='Ошибка загрузки очереди: '+e.message;}
}
$('#monologueSource').addEventListener('change',e=>{stateUI.monologueSource=e.target.value;stateUI.reviewQueueKey='';loadReviewQueue();});
$('#reviewQueueFilter').addEventListener('change',loadReviewQueue);
$('#reviewQueueKind').addEventListener('change',loadReviewQueue);
$('#monologueRefresh').addEventListener('click',loadReviewQueue);
$('#monologueStart').addEventListener('click',async()=>{
 try{
  const id=stateUI.monologueSource;if(!id)throw Error('Выберите источник.');
  const opts={source_id:id,method:$('#monologueMethod').value,min_seconds:Number($('#monologueMin').value),
    density:Number($('#monologueDensity').value)/100,max_pause:Number($('#monologuePause').value),
    whisper_model:$('#analysisWhisper').value,language:$('#analysisLanguage').value};
  await api('/api/jobs/monologues',opts);
  toast('Поиск речевых эпизодов добавлен в очередь.');switchPage('jobs');await refresh();
 }catch(e){toast(e.message,true);}
});
$('#reviewQueueItems').addEventListener('click',async e=>{
 const choice=e.target.closest('[data-review-decision]');
 if(choice){
  const item=stateUI.reviewItems.find(r=>r.id===choice.dataset.item);if(!item)return;
  try{await api('/api/review/decision',{source_id:stateUI.monologueSource,kind:item.kind,
      item_id:item.id,decision:choice.dataset.reviewDecision});
    toast('Редакторское решение сохранено.');await loadReviewQueue();
  }catch(ex){toast(ex.message,true);}
  return;
 }
 const seek=e.target.closest('[data-review-seek]');if(seek){
  const item=stateUI.reviewItems.find(r=>r.id===seek.dataset.reviewSeek);
  if(!item)return;
  const src=sourceMap(stateUI.monologueSource);
  if(!src){toast('Источник не найден.',true);return;}
  stateUI.reviewSelected='s:'+src.id;
  switchPage('review');
  $('#reviewSource').value='s:'+src.id;
  loadReviewChoice('s:'+src.id);
  $('#reviewStart').value=Number(item.start).toFixed(2);
  $('#reviewEnd').value=Number(item.end).toFixed(2);
  const player=$('#reviewVideo');if(player)player.currentTime=item.start;
  if(src.local_path && item.end-item.start<=600 && item.end-item.start>=1){
    try{
     appendAnalyzedClip({...item,title:item.title||(item.kind==='monologue'?'Речевой эпизод':'AI-сцена')},src);
     toast('Эпизод добавлен на монтажную дорожку.');
    }catch(error){toast(error.message,true);}
  }else toast(src.local_path?'Эпизод открыт. Для монтажа уточните границы: максимум 600 секунд на сцену.':'Открыт встроенный Twitch-плеер. Перемотайте VOD до указанного таймкода, либо скачайте этот отрезок.');
 }
});


/* v0.20 — Batch Creator: equal segmentation, portrait layout preview, webcam lift and local subtitles. */
stateUI.batchSource='';
stateUI.batchSourceCurrent='';
stateUI.batchMode='duration';
stateUI.batchAspect='9:16';
stateUI.batchLayout='blur';
stateUI.batchWebcamCrop=null;
stateUI.batchSelectingWebcam=false;
stateUI.batchVideoFrame=0;
stateUI.batchSmartJobId='';stateUI.batchSmartResult=null;

function batchSource(){
 return sourceMap(stateUI.batchSource||$('#batchSource')?.value||'');
}
function batchSetCanvasSize(canvas,aspect){
 if(!canvas)return;
 const dims=aspect==='16:9'?[1280,720]:aspect==='1:1'?[720,720]:[720,1280];
 if(canvas.width!==dims[0]||canvas.height!==dims[1]){canvas.width=dims[0];canvas.height=dims[1];}
}
function batchDrawCover(ctx,img,x,y,w,h){
 const iw=img.videoWidth||img.width,ih=img.videoHeight||img.height;
 if(!iw||!ih)return;
 const scale=Math.max(w/iw,h/ih),sw=w/scale,sh=h/scale,sx=(iw-sw)/2,sy=(ih-sh)/2;
 ctx.drawImage(img,sx,sy,sw,sh,x,y,w,h);
}
function batchDrawContain(ctx,img,x,y,w,h){
 const iw=img.videoWidth||img.width,ih=img.videoHeight||img.height;
 if(!iw||!ih)return;
 const scale=Math.min(w/iw,h/ih),dw=iw*scale,dh=ih*scale;
 ctx.drawImage(img,x+(w-dw)/2,y+(h-dh)/2,dw,dh);
}
function batchDrawPreview(){
 const video=$('#batchSourceVideo'),main=$('#batchLayoutCanvas');
 if(!main)return;
 const aspect=stateUI.batchAspect||'9:16';
 batchSetCanvasSize(main,aspect);
 const ctx=main.getContext('2d'),W=main.width,H=main.height;
 ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,W,H);ctx.fillStyle='#080a10';ctx.fillRect(0,0,W,H);
 const ready=video&&video.readyState>=2&&video.videoWidth>0;
 if(!ready){
  ctx.fillStyle='#a5afc0';ctx.textAlign='center';ctx.font='600 25px Arial';
  ctx.fillText('ПРЕДПРОСМОТР',W/2,H/2-12);ctx.font='16px Arial';ctx.fillText('Выбери локальное видео',W/2,H/2+24);
  return;
 }
 const sw=video.videoWidth,sh=video.videoHeight;
 if($('#batchMirrorVideo')?.checked){ctx.translate(W,0);ctx.scale(-1,1);}
 let source=stateUI.batchSourceCanvas;
 if(!source||source.width!==sw||source.height!==sh){source=document.createElement('canvas');source.width=sw;source.height=sh;stateUI.batchSourceCanvas=source;}
 const sctx=source.getContext('2d');sctx.drawImage(video,0,0,sw,sh);
 const crop=stateUI.batchWebcamCrop;
 const webcamOn=$('#batchWebcamEnabled')?.checked&&crop;
 if(webcamOn&&$('#batchWebcamMask')?.checked){
  const x=Math.max(0,Math.round(crop.x*sw)),y=Math.max(0,Math.round(crop.y*sh));
  const cw=Math.max(2,Math.min(sw-x,Math.round(crop.w*sw))),ch=Math.max(2,Math.min(sh-y,Math.round(crop.h*sh)));
  let patch=stateUI.batchPatchCanvas;
  if(!patch||patch.width!==cw||patch.height!==ch){patch=document.createElement('canvas');patch.width=cw;patch.height=ch;stateUI.batchPatchCanvas=patch;}
  const pctx=patch.getContext('2d');pctx.clearRect(0,0,cw,ch);pctx.filter='blur(12px)';pctx.drawImage(video,x,y,cw,ch,0,0,cw,ch);pctx.filter='none';
  sctx.drawImage(patch,x,y,cw,ch);
 }
 if(stateUI.batchLayout==='blur'){
  ctx.save();ctx.filter='blur(22px)';batchDrawCover(ctx,source,0,0,W,H);ctx.restore();
  batchDrawContain(ctx,source,0,0,W,H);
 }else if(stateUI.batchLayout==='crop')batchDrawCover(ctx,source,0,0,W,H);
 else if(stateUI.batchLayout==='smart_crop'){
  const keyframes=stateUI.batchSmartResult?.keyframes||[];
  let cx=.5,cy=.5;
  if(keyframes.length){
   const t=Number(video.currentTime||0),after=keyframes.findIndex(k=>Number(k.time)>=t);
   if(after===0){cx=Number(keyframes[0].cx);cy=Number(keyframes[0].cy);}
   else if(after<0){const k=keyframes[keyframes.length-1];cx=Number(k.cx);cy=Number(k.cy);}
   else{const a=keyframes[after-1],b=keyframes[after],f=Math.max(0,Math.min(1,(t-a.time)/Math.max(.001,b.time-a.time)));cx=a.cx+(b.cx-a.cx)*f;cy=a.cy+(b.cy-a.cy)*f;}
  }
  const target=W/H,srcAspect=sw/sh;let cw,ch;if(srcAspect>target){ch=sh;cw=sh*target;}else{cw=sw;ch=sw/target;}
  const sx=Math.max(0,Math.min(sw-cw,cx*sw-cw/2)),sy=Math.max(0,Math.min(sh-ch,cy*sh-ch/2));
  ctx.drawImage(source,sx,sy,cw,ch,0,0,W,H);
 }else batchDrawContain(ctx,source,0,0,W,H);
 if(webcamOn){
  const x=Math.max(0,Math.round(crop.x*sw)),y=Math.max(0,Math.round(crop.y*sh));
  const cw=Math.max(2,Math.min(sw-x,Math.round(crop.w*sw))),ch=Math.max(2,Math.min(sh-y,Math.round(crop.h*sh)));
  let dw=Math.round(W*Number($('#batchWebcamSize').value||28)/100),dh=Math.round(dw*ch/cw);
  if(dh>H*.34){dh=Math.round(H*.34);dw=Math.round(dh*cw/ch);}
  const margin=Math.max(12,Math.round(W*.025)),pos=$('#batchWebcamPosition').value;
  const dx=pos.includes('left')?margin:W-dw-margin,dy=pos.startsWith('top')?margin:H-dh-margin;
  ctx.save();ctx.shadowColor='rgba(0,0,0,.5)';ctx.shadowBlur=14;ctx.drawImage(video,x,y,cw,ch,dx,dy,dw,dh);ctx.restore();
  ctx.strokeStyle='rgba(255,255,255,.92)';ctx.lineWidth=Math.max(2,W*.004);ctx.strokeRect(dx,dy,dw,dh);
 }
 const tint=Number($('#batchGrayTint')?.value||0);
 if(tint>0){ctx.fillStyle=`rgba(128,128,128,${Math.max(0,Math.min(10,tint))/100})`;ctx.fillRect(0,0,W,H);}

}
function batchDrawLoop(){
 if(stateUI.page!=='batch-studio')return;
 const video=$('#batchSourceVideo'),now=performance.now();
 if(video&&!video.paused&&!video.ended){
  if(now-(stateUI.batchLastPreviewAt||0)>100){stateUI.batchLastPreviewAt=now;batchDrawPreview();}
  requestAnimationFrame(batchDrawLoop);
 }
}
function batchRenderSourceStage(){
 const src=batchSource(),video=$('#batchSourceVideo'),overlay=$('#batchSourceOverlay');
 if(!video||!overlay)return;
 const local=!!(src&&src.local_path);
 stateUI.batchStagePath=src?.local_path||'';
 stateUI.batchSelectingWebcam=false;$('#batchSourceOverlay').classList.remove('selecting');$('#batchWebcamSelection').style.display='none';
 $('#batchVisuals').hidden=!local;
 $('#batchEmptyPreview').hidden=local;
 $('#batchEmptyPreview b').textContent=src&&!local?'Локальный предпросмотр недоступен':'Добавьте исходное видео';
 $('#batchEmptyPreview p').textContent=src&&!local?'VOD можно нарезать по таймкодам. Для визуальной настройки скачайте его в медиатеке.':'Откройте локальный файл или выберите запись из медиатеки.';
 $('#batchWebcamPanel').open=false;
 $('#page-batch-studio').classList.toggle('no-source',!src);
 $('#batchStageHint').classList.toggle('hidden',local);
 $('#batchStageHint').textContent=local?'':'Для переноса вебки нужен локальный предпросмотр. Скачай VOD или добавь файл.';
 $('#batchSelectWebcam').disabled=!local;
 $('#batchWebcamEnabled').disabled=!local;
 if(!local){
  if(video.getAttribute('src')){video.pause();video.removeAttribute('src');video.load();}
  stateUI.batchSourceCurrent=src?.id||'';stateUI.batchWebcamCrop=null;stateUI.batchSmartResult=null;$('#batchWebcamEnabled').checked=false;
  $('#batchRangeStart').value='00:00:00';$('#batchRangeEnd').value=batchFormatTime(src?.duration||0);
  $('#batchWebcamRegionHint').textContent='Для выбора области нужна локальная копия видео.';
  $('#batchSmartStatus').textContent='Скачай VOD или добавь локальный файл, чтобы использовать Smart Reframing.';
  $('#batchApplyWebcamSuggestion').disabled=true;$('#batchLayoutChoices [data-batch-layout=smart_crop]').disabled=true;
 }else{
  stateUI.batchSourceCurrent=src.id;
  video.src=`/api/sources/${src.id}/preview`;video.load();
  if(video.requestVideoFrameCallback)video.requestVideoFrameCallback(()=>batchDrawPreview());
  $('#batchStageHint').classList.add('hidden');
  $('#batchRangeStart').value='00:00:00';$('#batchRangeEnd').value=batchFormatTime(src.duration||0);
  stateUI.batchWebcamCrop=null;stateUI.batchSmartResult=null;$('#batchWebcamEnabled').checked=false;
  $('#batchWebcamRegionHint').textContent='Область не выбрана.';$('#batchSmartStatus').textContent='Выбери локальный файл и запусти поиск лица.';
  $('#batchApplyWebcamSuggestion').disabled=true;$('#batchLayoutChoices [data-batch-layout=smart_crop]').disabled=true;
 }
 batchDrawPreview();
}
function renderBatchSources(){
 const select=$('#batchSource');if(!select)return;
 const old=stateUI.batchSource||select.value;
 const choices=appState.sources||[];
 select.innerHTML='<option value="">Выбери видео из медиатеки</option>'+choices.map(s=>
  `<option value="${escapeHtml(s.id)}">${escapeHtml(s.kind==='vod'?'Twitch VOD':'Локально')} · ${escapeHtml(s.name||'Без названия')}${s.local_path?'':' · без локальной копии'}</option>`).join('');
 const keep=choices.some(s=>s.id===old)?old:(choices[0]?.id||'');
 select.value=keep;stateUI.batchSource=keep;
 if(keep!==stateUI.batchSourceCurrent||!stateUI.batchStageInitialized||stateUI.batchStagePath!==(batchSource()?.local_path||'')){stateUI.batchStageInitialized=true;batchRenderSourceStage();}
 const src=batchSource();
 const info=$('#batchSourceInfo');
 if(src){
  const durText=src.duration>0?timecode(src.duration):'длительность неизвестна';
  info.textContent=`${durText} · ${src.local_path?'Локальный файл':'Twitch VOD'}`;
  $('#batchLoadDuration').classList.toggle('hidden',src.kind!=='vod'||Number(src.duration)>0);
  $('#batchLoadDuration').disabled=(appState.jobs||[]).some(j=>j.source_id===src.id&&j.kind==='vod_info'&&['queued','running'].includes(j.status));
  if(src.duration>0&&$('#batchRangeEnd').value==='00:00:00')$('#batchRangeEnd').value=batchFormatTime(src.duration);
 }else{
  info.textContent='Добавь видео в медиатеку или выбери существующий файл.';
  $('#batchLoadDuration').classList.add('hidden');
 }
 batchUpdateSmartAvailability();
 batchUpdateSummary();
}
function batchUpdateSmartAvailability(){
 const src=batchSource(),local=!!(src&&src.local_path),available=!!appState.dependencies.opencv;
 $('#batchSmartScan').disabled=!local||!available;
 $('#batchSmartScan').hidden=!available;
 $('#batchApplyWebcamSuggestion').hidden=!stateUI.batchSmartResult?.suggested_webcam_crop;
 $('#batchSmartScan').title=!available?'Установи OpenCV в AI-компонентах':!local?'Нужна локальная копия видео':'';
 if(!available)$('#batchSmartStatus').textContent='Для автоматического поиска лица нужен OpenCV. Ручное выделение вебки доступно.';
 $('#batchLayoutChoices [data-batch-layout=smart_crop]').disabled=!stateUI.batchSmartResult?.keyframes?.length||stateUI.batchAspect==='16:9';
}
function batchFormatTime(seconds){
 const value=Math.max(0,Math.round((Number(seconds)||0)*1000));
 const millis=value%1000;
 return timecode(value/1000)+(millis?'.'+String(millis).padStart(3,'0'):'');
}
function batchRangeOptions(){
 const src=batchSource();
 if(!src?.duration)throw Error('Сначала выберите видео с известной длительностью.');
 return {source_id:src.id,split_mode:stateUI.batchMode,
  segment_seconds:Number($('#batchSegmentMinutes').value)*60,
  segment_count:Number($('#batchSegmentNumber').value),
  overlap_seconds:Number($('#batchOverlap').value)||0,
  range_start_seconds:batchTimeValue('batchRangeStart',0),
  range_end_seconds:batchTimeValue('batchRangeEnd',src.duration)||src.duration};
}
function batchRenderPlan(){
 const src=batchSource(),rows=stateUI.batchPlan||[],count=rows.length;
 const error=stateUI.batchPlanError||'';
 const subtitle=$('#batchSubtitleMode').value;
 const valid=!!src&&count>0&&!stateUI.batchPlanPending;
 const smartMissing=stateUI.batchLayout==='smart_crop'&&!stateUI.batchSmartResult?.keyframes?.length;
 $('#batchSegmentCount').textContent=count||'—';
 $('#batchSummary').hidden=!count;
 $('#batchWebcamOptions').hidden=!$('#batchWebcamEnabled').checked;
 $('#batchSummaryCount').textContent=count||'—';
 $('#batchSummaryDuration').textContent=count?dur(rows[0].duration)+(count>1&&Math.abs(rows.at(-1).duration-rows[0].duration)>.1?' · последняя '+dur(rows.at(-1).duration):''):'—';
 $('#batchSummarySubtitles').textContent=subtitle==='none'?'Выкл.':subtitle==='burn'?'Встроенные':'SRT';
 $('#batchStageAspect').textContent=stateUI.batchAspect;
 $('#batchSourceContext').textContent=src?.name||'';
 $('#batchCalculation').textContent=error|| (stateUI.batchPlanPending?'Расчёт…':count?`${count} MP4 · ${dur(rows.reduce((sum,row)=>sum+row.duration,0))}`:'Выберите исходник.');
 $('#batchCalculation').classList.toggle('invalid',!!error);
 $('#batchStart').disabled=!valid||smartMissing||(subtitle!=='none'&&!appState.dependencies.faster_whisper)||($('#batchWebcamEnabled').checked&&!stateUI.batchWebcamCrop);
 $('#batchToTimeline').disabled=!valid||!src?.local_path||count>300;
 const blocked=subtitle!=='none'&&!appState.dependencies.faster_whisper;
 $('#batchStartHint').textContent=blocked?'Для субтитров установите Faster Whisper.':
  smartMissing?'Выполните поиск лица для Smart Crop.':!src?'Выберите исходник.':error|| (valid?'Исходник сохранится.':'Укажите диапазон.');
 $('#batchOutputHint').textContent=`${count||0} MP4${subtitle==='sidecar'?' + SRT':''} · ${stateUI.batchAspect}`;
 const parts=$('#batchPartList');
 parts.hidden=!count;
 const signature=JSON.stringify(rows);
 if(parts.dataset.signature!==signature){
  parts.dataset.signature=signature;
  parts.innerHTML=count?`<div class="panel-top"><h3>Границы частей</h3><span class="workspace-context">${count}</span></div>
   <div class="batch-part-rows">${rows.map(row=>`<button type="button" data-batch-seek="${row.start}" title="Открыть начало части в предпросмотре"><b>Часть ${row.index}</b><span>${batchFormatTime(row.start)} — ${batchFormatTime(row.end)}</span><small>${dur(row.duration)}</small></button>`).join('')}</div>`:'';
 }
}
let batchPlanTimer;
function batchUpdateSummary(){
 let options;
 try{options=batchRangeOptions();}
 catch(error){
  clearTimeout(batchPlanTimer);
  stateUI.batchPlanKey='';stateUI.batchPlan=[];stateUI.batchPlanPending=false;
  stateUI.batchPlanError=batchSource()?error.message:'';
  batchRenderPlan();return;
 }
 const key=JSON.stringify(options);
 if(key!==stateUI.batchPlanKey){
  stateUI.batchPlanKey=key;stateUI.batchPlan=[];stateUI.batchPlanError='';stateUI.batchPlanPending=true;
  clearTimeout(batchPlanTimer);
  batchPlanTimer=setTimeout(async()=>{
   try{
    const result=await api('/api/batch/plan',options);
    if(stateUI.batchPlanKey!==key)return;
    stateUI.batchPlan=result.ranges;
   }catch(error){
    if(stateUI.batchPlanKey!==key)return;
    stateUI.batchPlanError=error.message;
   }finally{
    if(stateUI.batchPlanKey===key){stateUI.batchPlanPending=false;batchRenderPlan();}
   }
  },120);
 }
 batchRenderPlan();
}
function batchSetMode(mode){
 stateUI.batchMode=mode;
 $$('[data-batch-mode]').forEach(b=>b.classList.toggle('selected',b.dataset.batchMode===mode));
 $('#batchDurationFields').classList.toggle('hidden',mode!=='duration');
 $('#batchCountFields').classList.toggle('hidden',mode!=='count');
 batchUpdateSummary();
}
function batchSetAspect(aspect){
 if(aspect==='16:9'&&stateUI.batchLayout==='smart_crop')batchSetLayout('blur');
 stateUI.batchAspect=aspect;
 $$('[data-batch-aspect]').forEach(b=>b.classList.toggle('selected',b.dataset.batchAspect===aspect));
 batchDrawPreview();batchUpdateSummary();
}
function batchSetLayout(layout){
 if(layout==='smart_crop'&&!stateUI.batchSmartResult?.keyframes?.length){toast('Сначала выполни поиск лица автоматически.',true);return;}
 if(layout==='smart_crop'&&$('#batchWebcamEnabled').checked){$('#batchWebcamEnabled').checked=false;toast('Smart Crop использует лицо как центр кадра. Для переноса вебки выбери «Центр + Blur».');}
 stateUI.batchLayout=layout;
 $$('[data-batch-layout]').forEach(b=>b.classList.toggle('selected',b.dataset.batchLayout===layout));
 batchDrawPreview();batchUpdateSummary();
}
function batchTimeValue(id,fallback){
 const raw=$('#'+id).value.trim();
 if(!raw)return fallback;
 const match=/^(\d{1,3}):(\d{2}):(\d{2})(?:[.,](\d{1,3}))?$/.exec(raw);
 if(match&&Number(match[2])<60&&Number(match[3])<60)
  return Number(match[1])*3600+Number(match[2])*60+Number(match[3])+Number('0.'+(match[4]||'0'));
 return parseTimecode(raw);
}
function openBatchSource(id,range=null,aspect=null){
 stateUI.batchSource=id||stateUI.batchSource;
 if(id&&stateUI.batchSourceCurrent!==id)stateUI.batchStageInitialized=false;
 switchPage('batch-studio');
 if(range){
  $('#batchRangeStart').value=batchFormatTime(range.start);
  $('#batchRangeEnd').value=batchFormatTime(range.end);
 }else if(id){
  $('#batchRangeStart').value='00:00:00';
  $('#batchRangeEnd').value=batchFormatTime(batchSource()?.duration||0);
 }
 if(aspect){
  batchSetAspect(aspect);
 }
 batchUpdateSummary();
}
$('#openBatchFromEditor').addEventListener('click',()=>{
 const info=reviewInfo();let range=null;
 if(info?.duration){try{range=reviewBounds();}catch{}}
 openBatchSource(info?.source_id,range,$('#reviewAspect').value);
});
$('#openEditorFromBatch').addEventListener('click',()=>{
 const src=batchSource();
 if(src?.local_path)stateUI.reviewSelected='s:'+src.id;
 switchPage('review');
 if(src?.local_path){
  try{
   const options=batchRangeOptions();
   $('#reviewStart').value=options.range_start_seconds;
   $('#reviewEnd').value=options.range_end_seconds;
   updateEditorPreview();
  }catch{}
 }
});
$('#batchOpenFile').addEventListener('click',openVideoCommand);
$('#batchPartList').addEventListener('click',event=>{
 const part=event.target.closest('[data-batch-seek]');
 const video=$('#batchSourceVideo');
 if(part&&video.readyState>0)video.currentTime=Number(part.dataset.batchSeek);
});
$('#batchToTimeline').addEventListener('click',()=>{
 try{
  const source=batchSource(),rows=stateUI.batchPlan||[];
  if(!source?.local_path||!rows.length)throw Error('Выберите локальный исходник и рассчитайте части.');
  const count=timelineTracks.reduce((sum,track)=>sum+track.clips.length,0);
  const track=timelineTracks.find(t=>t.type==='video'&&!t.locked&&t.clips.length+rows.length<=300);
  if(!track||count+rows.length>600)throw Error('Недостаточно места на разблокированной видеодорожке (300 клипов / 600 на проект).');
  stateUI.reviewSelected='s:'+source.id;
  switchPage('review');
  if(!count){$('#reviewAspect').value=stateUI.batchAspect;updateEditorPreview();}
  const from=track.clips.length;
  let position=snapTimelineSeconds(timelineDurationSeconds());const first=position;
  const clips=rows.map(row=>{
   const clip=makeTimelineClip(row.start,row.end,`Часть ${row.index}`,{source_id:source.id,timeline_start:position,audio_enabled:!!source.audio});
   position=snapTimelineSeconds(position+timelineClipDuration(clip));
   return clip;
  });
  timelinePushHistory();track.clips.push(...clips);
  timelineActiveTrackId=track.id;rebindTimelineClips();
  stateUI.timelineOutputTime=first;selectTimelineClip(from);renderTimeline();
  toast(`${clips.length} частей добавлены на монтажную шкалу.`);
 }catch(error){toast(error.message,true);}
});
$('#batchSource').addEventListener('change',e=>{
 stateUI.batchSource=e.target.value;stateUI.batchSourceCurrent='';stateUI.batchPresetSource=stateUI.batchSource;
 loadExportPresets('batch',stateUI.batchSource,true);batchRenderSourceStage();renderBatchSources();
});
$('#batchLoadDuration').addEventListener('click',async()=>{
 const src=batchSource();if(!src||src.kind!=='vod')return;
 try{await api('/api/jobs/vod-info',{source_id:src.id});toast('Получение длительности добавлено в очередь.');switchPage('jobs');await refresh();}
 catch(e){toast(e.message,true);}
});
$$('[data-batch-mode]').forEach(b=>b.addEventListener('click',()=>batchSetMode(b.dataset.batchMode)));
$$('[data-batch-aspect]').forEach(b=>b.addEventListener('click',()=>batchSetAspect(b.dataset.batchAspect)));
$$('[data-batch-layout]').forEach(b=>b.addEventListener('click',()=>batchSetLayout(b.dataset.batchLayout)));
['batchSegmentMinutes','batchSegmentNumber','batchOverlap','batchRangeStart','batchRangeEnd','batchSubtitleMode'].forEach(id=>{
 $('#'+id).addEventListener('input',batchUpdateSummary);$('#'+id).addEventListener('change',batchUpdateSummary);
});
$('#batchQuality').addEventListener('change',batchUpdateSummary);
['batchSubtitleStyle','batchWhisperModel','batchSubtitleLanguage','batchSubtitlePosition'].forEach(id=>{const field=$('#'+id);field.disabled=true;field.closest('.field').hidden=true;});
$('#batchSubtitleMode').addEventListener('change',()=>{
 const on=$('#batchSubtitleMode').value!=='none';
 ['batchSubtitleStyle','batchWhisperModel','batchSubtitleLanguage','batchSubtitlePosition'].forEach(id=>{const field=$('#'+id);field.disabled=!on;field.closest('.field').hidden=!on;});
 batchUpdateSummary();
});
$('#batchWebcamEnabled').addEventListener('change',()=>{if($('#batchWebcamEnabled').checked&&stateUI.batchLayout==='smart_crop'){ $('#batchWebcamEnabled').checked=false;toast('Для переноса вебки переключись на «Центр + Blur».',true); }batchDrawPreview();batchUpdateSummary();});
$('#batchWebcamMask').addEventListener('change',batchDrawPreview);
$('#batchMirrorVideo').addEventListener('change',batchDrawPreview);
$('#batchGrayTint').addEventListener('input',()=>{
 $('#batchGrayTintValue').textContent=`${Number($('#batchGrayTint').value)||0}%`;
 batchDrawPreview();
});
$('#quickExportGrayTint').addEventListener('input',()=>{
 $('#quickExportGrayTintValue').textContent=`${Number($('#quickExportGrayTint').value)||0}%`;
});
$('#quickExportSubtitle').addEventListener('change',()=>{
 const on=$('#quickExportSubtitle').value!=='none';$('#quickExportSubtitleStyle').disabled=!on;$('#quickExportSubtitlePosition').disabled=!on;
});
$('#quickExportPresetApply').addEventListener('click',()=>{const preset=selectedExportPreset('quickExport');if(!preset)return toast('Выбери пресет.',true);applyQuickExportPreset(preset);});
$('#quickExportPresetSave').addEventListener('click',async()=>{try{await saveExportPreset('quickExport',quickCurrentPresetOptions());}catch(e){toast(e.message,true);}});
$('#quickExportPresetDefault').addEventListener('click',async()=>{try{await setSelectedPresetDefault('quickExport');}catch(e){toast(e.message,true);}});
$('#quickExportPresetDelete').addEventListener('click',async()=>{try{await deleteSelectedPreset('quickExport');}catch(e){toast(e.message,true);}});
$('#batchWebcamPosition').addEventListener('change',batchDrawPreview);
$('#batchWebcamSize').addEventListener('input',()=>{
 $('#batchWebcamSizeValue').textContent=$('#batchWebcamSize').value+'% ширины';batchDrawPreview();
});
$('#batchSelectWebcam').addEventListener('click',()=>{
 stateUI.batchSelectingWebcam=!stateUI.batchSelectingWebcam;
 $('#batchSourceOverlay').classList.toggle('selecting',stateUI.batchSelectingWebcam);
 $('#batchSelectWebcam').textContent=stateUI.batchSelectingWebcam?'Выдели область на видео…':'Выделить вебку мышью';
 if(stateUI.batchSelectingWebcam)toast('Зажми левую кнопку и обведи вебку на исходном кадре.');
});
(function bindBatchWebcamSelection(){
 const overlay=$('#batchSourceOverlay'),selection=$('#batchWebcamSelection');if(!overlay||!selection)return;
 let origin=null;
 const point=e=>{const r=overlay.getBoundingClientRect();return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};};
 overlay.addEventListener('pointerdown',e=>{
  if(!stateUI.batchSelectingWebcam)return;
  origin=point(e);overlay.setPointerCapture(e.pointerId);e.preventDefault();
 });
 overlay.addEventListener('pointermove',e=>{
  if(!origin)return;
  const p=point(e),box={x:Math.min(p.x,origin.x),y:Math.min(p.y,origin.y),w:Math.abs(p.x-origin.x),h:Math.abs(p.y-origin.y)};
  selection.style.display='block';selection.style.left=box.x*100+'%';selection.style.top=box.y*100+'%';
  selection.style.width=box.w*100+'%';selection.style.height=box.h*100+'%';
  stateUI.batchWebcamCrop=box;batchDrawPreview();
 });
 overlay.addEventListener('pointerup',()=>{
  if(!origin)return;origin=null;stateUI.batchSelectingWebcam=false;overlay.classList.remove('selecting');
  const c=stateUI.batchWebcamCrop;
  if(c&&c.w>=.02&&c.h>=.02){
   $('#batchWebcamEnabled').checked=true;$('#batchWebcamRegionHint').textContent=`Область выбрана · ${Math.round(c.w*100)} × ${Math.round(c.h*100)}%`;
   $('#batchSelectWebcam').textContent='Выделить заново';toast('Вебка выделена. Выбери положение в вертикальном макете.');
  }else{
   stateUI.batchWebcamCrop=null;selection.style.display='none';$('#batchWebcamRegionHint').textContent='Область слишком маленькая. Попробуй ещё раз.';
  }
  batchDrawPreview();batchUpdateSummary();
 });
})();
$('#batchSourceVideo').addEventListener('loadedmetadata',()=>{
 const v=$('#batchSourceVideo'),src=batchSource();
 if(v.videoWidth&&v.videoHeight)$('#batchSourceStage').style.setProperty('--source-aspect',String(v.videoWidth/v.videoHeight));
 if(Number.isFinite(v.duration)&&v.duration>0){
  if(src&&(!src.duration||src.duration<=0))$('#batchRangeEnd').value=batchFormatTime(v.duration);
  batchUpdateSummary();batchDrawPreview();
 }
});
$('#batchSourceVideo').addEventListener('loadeddata',()=>{
 batchDrawPreview();
 requestAnimationFrame(batchDrawPreview);
 setTimeout(batchDrawPreview,250);
});
$('#batchSourceVideo').addEventListener('timeupdate',batchDrawPreview);
$('#batchSourceVideo').addEventListener('seeked',batchDrawPreview);
$('#batchSourceVideo').addEventListener('pause',batchDrawPreview);
$('#batchSourceVideo').addEventListener('play',batchDrawLoop);
$('#batchPresetApply').addEventListener('click',()=>{const preset=selectedExportPreset('batch');if(!preset)return toast('Выбери пресет.',true);applyBatchExportPreset(preset);});
$('#batchPresetSave').addEventListener('click',async()=>{try{await saveExportPreset('batch',batchCurrentPresetOptions());}catch(e){toast(e.message,true);}});
$('#batchPresetDefault').addEventListener('click',async()=>{try{await setSelectedPresetDefault('batch');}catch(e){toast(e.message,true);}});
$('#batchPresetDelete').addEventListener('click',async()=>{try{await deleteSelectedPreset('batch');}catch(e){toast(e.message,true);}});
async function batchPollSmartReframe(){
 const id=stateUI.batchSmartJobId;if(!id)return;
 try{
  const state=await api('/api/state',null,'GET');
  const job=(state.jobs||[]).find(j=>j.id===id);
  if(!job){$('#batchSmartStatus').textContent='Задача анализа не найдена.';clearInterval(stateUI.batchSmartTimer);stateUI.batchSmartTimer=null;stateUI.batchSmartJobId='';batchUpdateSmartAvailability();return;}
  $('#batchSmartStatus').textContent=`${job.message||'Анализ лица'} · ${Math.max(0,Math.min(100,Number(job.progress)||0))}%`;
  if(['queued','running'].includes(job.status))return;
  clearInterval(stateUI.batchSmartTimer);stateUI.batchSmartTimer=null;stateUI.batchSmartJobId='';
  if(job.status!=='completed'){ $('#batchSmartStatus').textContent='Не удалось выполнить анализ: '+(job.error||job.message||'ошибка');batchUpdateSmartAvailability();return;}
  const response=await api('/api/jobs/'+id+'/smart-reframe',null,'GET');
  stateUI.batchSmartResult=response.result||null;
  const result=stateUI.batchSmartResult;
  $('#batchSmartStatus').textContent=result?.faces_found?`${result.message} · ${result.keyframes.length} ключевых кадров.`:'Лицо не найдено. Используй ручное выделение вебки.';
  $('#batchLayoutChoices [data-batch-layout=smart_crop]').disabled=!result?.keyframes?.length||stateUI.batchAspect==='16:9';
  const suggestion=result?.suggested_webcam_crop;
  $('#batchApplyWebcamSuggestion').disabled=!suggestion;
  if(suggestion)$('#batchApplyWebcamSuggestion').title=`Найдено в ${Math.round(suggestion.coverage*100)}% кадров · ${suggestion.confidence} confidence`;
  batchUpdateSmartAvailability();batchDrawPreview();batchUpdateSummary();
 }catch(e){$('#batchSmartStatus').textContent='Ошибка Smart Reframing: '+e.message;batchUpdateSmartAvailability();}
}
$('#batchSmartScan').addEventListener('click',async()=>{
 try{
  const src=batchSource();if(!src?.local_path)throw Error('Для автоанализа нужна локальная копия видео.');
  const duration=Number(src.duration||$('#batchSourceVideo').duration||0);
  const start=batchTimeValue('batchRangeStart',0),end=batchTimeValue('batchRangeEnd',duration)||duration;
  if(!(end>start))throw Error('Проверь временной диапазон.');
  const response=await api('/api/jobs/smart-reframe',{source_id:src.id,start_seconds:start,end_seconds:end,sample_interval:2});
  stateUI.batchSmartJobId=response.id;stateUI.batchSmartResult=null;
  $('#batchSmartScan').disabled=true;$('#batchSmartStatus').textContent='Анализ поставлен в очередь…';
  if(stateUI.batchSmartTimer)clearInterval(stateUI.batchSmartTimer);
  stateUI.batchSmartTimer=setInterval(batchPollSmartReframe,1100);batchPollSmartReframe();
 }catch(e){toast(e.message,true);batchUpdateSmartAvailability();}
});
$('#batchApplyWebcamSuggestion').addEventListener('click',()=>{
 const crop=stateUI.batchSmartResult?.suggested_webcam_crop;if(!crop)return;
 if(stateUI.batchLayout==='smart_crop')batchSetLayout('blur');
 stateUI.batchWebcamCrop={x:crop.x,y:crop.y,w:crop.w,h:crop.h};
 $('#batchWebcamEnabled').checked=true;$('#batchWebcamRegionHint').textContent=`Автоматически найдено · ${Math.round(crop.coverage*100)}% кадров`;
 const selection=$('#batchWebcamSelection');selection.style.display='block';selection.style.left=crop.x*100+'%';selection.style.top=crop.y*100+'%';selection.style.width=crop.w*100+'%';selection.style.height=crop.h*100+'%';
 batchDrawPreview();batchUpdateSummary();toast('Область вебки добавлена. Проверь её на предпросмотре.');
});
$('#batchStart').addEventListener('click',async()=>{
 try{
  if(stateUI.batchPlanPending||!stateUI.batchPlan?.length)throw Error('Дождитесь корректного расчёта частей.');
  const src=batchSource();if(!src)throw Error('Выбери исходное видео.');
  let duration=Number(src.duration||$('#batchSourceVideo').duration||0);
  if(!duration)throw Error('Сначала получи длительность исходного видео.');
  const start=batchTimeValue('batchRangeStart',0),end=batchTimeValue('batchRangeEnd',duration)||duration;
  if(end<=start||end>duration+.05)throw Error('Проверь временной диапазон: он должен находиться внутри исходника.');
  const subtitleMode=$('#batchSubtitleMode').value;
  if(subtitleMode!=='none'&&!appState.dependencies.faster_whisper)throw Error('Установи Faster Whisper в разделе AI-компоненты.');
  const webcamEnabled=$('#batchWebcamEnabled').checked;
  if(webcamEnabled&&!stateUI.batchWebcamCrop)throw Error('Сначала выдели область вебки на исходном кадре.');
  const payload={source_id:src.id,split_mode:stateUI.batchMode,segment_seconds:Number($('#batchSegmentMinutes').value)*60,
   segment_count:Number($('#batchSegmentNumber').value),overlap_seconds:Number($('#batchOverlap').value)||0,
   range_start_seconds:start,range_end_seconds:end,aspect:stateUI.batchAspect,layout:stateUI.batchLayout,
   quality:$('#batchQuality').value,subtitle_mode:subtitleMode,subtitle_style:$('#batchSubtitleStyle').value,
   subtitle_position:$('#batchSubtitlePosition').value,
   mirror:$('#batchMirrorVideo').checked,gray_tint:Number($('#batchGrayTint').value)||0,
   smart_reframe:stateUI.batchSmartResult?{keyframes:stateUI.batchSmartResult.keyframes||[],time_offset:0}:{},
   whisper_model:$('#batchWhisperModel').value,language:$('#batchSubtitleLanguage').value,
   webcam:{enabled:webcamEnabled,crop:stateUI.batchWebcamCrop,position:$('#batchWebcamPosition').value,
    size:Number($('#batchWebcamSize').value)/100,mask_original:$('#batchWebcamMask').checked}};
  const r=await api('/api/jobs/segment-batch',payload);
  toast('Пакетная нарезка добавлена в очередь.');switchPage('jobs');await refresh();
 }catch(e){toast(e.message,true);}
});

const editorDivider=$('#editorTimelineDivider');
const editorWindow=$('#page-review');
const editorGrid=$('.creator-editor-grid');
const timelineScroll=$('#timelineScroll');
let editorTimelineSize=null;

function setEditorFocus(mode){
 const preview=mode==='preview',timeline=mode==='timeline';
 editorWindow.classList.toggle('focus-preview',preview);
 editorWindow.classList.toggle('focus-timeline',timeline);
 $('#editorPreviewFocus').setAttribute('aria-pressed',String(preview));
 $('#editorPreviewFocus').setAttribute('aria-label',preview?'Вернуть обычный предпросмотр':'Развернуть предпросмотр');
 $('#editorPreviewFocus').dataset.help=preview?'Вернуть монтажный стол · Esc':'Развернуть предпросмотр на всё окно · Esc для выхода';
 $('#timelineExpand').setAttribute('aria-pressed',String(timeline));
 $('#timelineExpand').textContent=timeline?'Вернуть предпросмотр':'Развернуть шкалу';
 $('#timelineExpand').dataset.help=timeline?'Вернуть обычный монтажный стол':'Развернуть монтажную шкалу, чтобы видеть больше дорожек';
 requestAnimationFrame(()=>{if(stateUI.page==='review'){updateEditorPreview();renderTimeline();}});
}
$('#editorPreviewFocus').addEventListener('click',()=>setEditorFocus(editorWindow.classList.contains('focus-preview')?'':'preview'));
$('#timelineExpand').addEventListener('click',()=>setEditorFocus(editorWindow.classList.contains('focus-timeline')?'':'timeline'));
document.addEventListener('keydown',event=>{
 if(stateUI.page==='review'&&event.key==='Escape'&&(editorWindow.classList.contains('focus-preview')||editorWindow.classList.contains('focus-timeline')))setEditorFocus('');
});

function resizeEditorTimeline(height){
 const available=dividerDrag?.available||Math.max(222+42,editorGrid.getBoundingClientRect().height+timelineScroll.clientHeight);
 const next=height===null?null:Math.round(Math.max(42,Math.min(available-222,height)));
 editorTimelineSize=next;editorWindow.classList.toggle('timeline-compact',next!==null&&next<85);
 if(next===null){
  editorWindow.style.removeProperty('--editor-timeline-height');
  editorWindow.style.removeProperty('--editor-preview-height');editorWindow.style.removeProperty('--wb-timeline-h');
 }else{
  editorWindow.style.setProperty('--editor-timeline-height',next+'px');
  editorWindow.style.setProperty('--editor-preview-height',Math.max(222,available-next)+'px');const overhead=$('#timelineStudio').getBoundingClientRect().height-timelineScroll.clientHeight;editorWindow.style.setProperty('--wb-timeline-h',Math.round(next+overhead)+'px');
 }
 editorDivider.setAttribute('aria-valuemin','42');
 editorDivider.setAttribute('aria-valuemax',String(available-222));
 editorDivider.setAttribute('aria-valuenow',String(next??206));
}
let dividerDrag=null;
editorDivider.addEventListener('pointerdown',event=>{
 if(event.button!==0)return;
 dividerDrag={pointer:event.pointerId,y:event.clientY,height:editorTimelineSize??timelineScroll.clientHeight,available:editorGrid.getBoundingClientRect().height+timelineScroll.clientHeight};
 editorDivider.setPointerCapture(event.pointerId);
 event.preventDefault();
});
editorDivider.addEventListener('pointermove',event=>{
 if(dividerDrag?.pointer===event.pointerId)resizeEditorTimeline(dividerDrag.height+dividerDrag.y-event.clientY);
});
editorDivider.addEventListener('lostpointercapture',()=>{dividerDrag=null;});
editorDivider.addEventListener('dblclick',()=>resizeEditorTimeline(null));
editorDivider.addEventListener('keydown',event=>{
 const change={ArrowUp:24,ArrowDown:-24,Home:0}[event.key];
 if(change===undefined)return;
 event.preventDefault();
 resizeEditorTimeline(change===0?null:(editorTimelineSize??timelineScroll.clientHeight)+change);
});
new ResizeObserver(()=>{
 if(stateUI.page!=='review')return;
 updateEditorPreview();
 renderTimelineRuler();
}).observe(editorGrid);
new ResizeObserver(()=>{
 if(stateUI.page==='review')renderTimelineRuler();
}).observe(timelineScroll);

if(new URLSearchParams(location.search).get('desktop')==='1'){
 window.clipperDesktop=Object.freeze({
  setTheme:setAppTheme,
  showPage(page){
   if(document.getElementById('page-'+page))switchPage(page);
  },
  async importFile(path){
   try{
    const genre=$('#addGenre').value;
    const {source}=await api(stateUI.page==='review'?'/api/editor/import-local':'/api/sources/local',{path,genre});
    await refresh();
    appState.sources=[source,...appState.sources.filter(item=>item.id!==source.id)];
    if(stateUI.page==='create'){
     selectProductionSource(source.id);
    }else if(stateUI.page==='studio'){
     stateUI.selected=source.id;stateUI.studioAutoSource=source.id;$('#studioAutoSource').value='';
     renderStudio();
    }else if(stateUI.page==='batch-studio'){
     openBatchSource(source.id);
    }else if(stateUI.page==='sources'){
     renderSources();
    }else{
     stateUI.reviewSelected='s:'+source.id;
     switchPage('review');
    }
    toast('Видео добавлено без копирования файла.');
   }catch(error){toast(error.message,true);}
  },
 });
}

/* v0.32: selection, captions and webcam are project data, not a separate export mode. */
function selectedTimelineIds(){
 const ids=new Set(stateUI.timelineSelection||[]),clip=timelineClips[stateUI.timelineSelected];if(clip)ids.add(clip.id);return ids;
}
$('#editorMaskApplySelected').addEventListener('click',()=>{
 const mask=editorActiveMask();if(!mask)return toast('Выбери маску.',true);
 const ids=selectedTimelineIds(),targets=timelineTracks.filter(t=>t.type==='video'&&!t.locked).flatMap(t=>t.clips.filter(c=>ids.has(c.id)&&c.id!==timelineClips[stateUI.timelineSelected]?.id));
 if(!targets.length)return toast('Выдели несколько видеоклипов через Ctrl или Shift.',true);
 timelinePushHistory();let count=0;
 for(const c of targets){c.masks=c.masks||[];if(c.masks.length>=16)continue;c.masks.push({...JSON.parse(JSON.stringify(mask)),id:'mask-'+Math.random().toString(36).slice(2),keyframes:(mask.keyframes||[]).filter(k=>k.t<=timelineClipDuration(c))});count++;}
 renderTimeline();renderEditorFrame();toast('Маска добавлена: '+count+' клипов.');
});
function selectedEditorVideoClip(){
 const t=activeTimelineTrack();return t?.type==='video'&&!t.locked?t.clips[stateUI.timelineSelected]:null;
}
function updateEditorWebcamControls(){
 const clip=selectedEditorVideoClip(),cam=clip?.webcam;
 $('#editorWebcamEnabled').checked=Boolean(cam?.enabled);
 $('#editorWebcamPosition').value=cam?.position||'top-center';$('#editorWebcamSize').value=Math.round((cam?.size||.78)*100);$('#editorWebcamBlur').checked=cam?.mask_original!==false;
 for(const id of ['editorWebcamDraw','editorWebcamEnabled','editorWebcamPosition','editorWebcamSize','editorWebcamBlur','editorWebcamDelete'])$('#'+id).disabled=!clip;
}
function setEditorGuide(enabled){stateUI.editorSourceGuide=enabled;stateUI.editorWebcamDrawing=false;stateUI.editorWebcamDraft=null;$('#editorSourceGuide').textContent=enabled?'Результат':'Исходник + рамка';updateEditorPreview();}
$('#editorSourceGuide').addEventListener('click',()=>{if(!stateUI.timelinePreviewActive&&timelineDurationSeconds()>0)timelineSeekOutput(stateUI.timelineOutputTime||0);if(!stateUI.timelinePreviewActive)return toast('Добавь видеоклип на шкалу.',true);setEditorGuide(!stateUI.editorSourceGuide);});
function renderEditorSourceGuide(layer){
 const canvas=ensureEditorCanvas2D(),v=layer.video;if(!canvas||!v.videoWidth)return;
 const ratio=Math.min(1,1280/Math.max(v.videoWidth,v.videoHeight)),w=Math.round(v.videoWidth*ratio),h=Math.round(v.videoHeight*ratio);
 stateUI.editorGuideSize=[w,h];if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
 const frame=canvas.parentElement,shell=frame.parentElement,controls=shell.querySelector('.editor-player-controls'),fit=Math.min(shell.clientWidth/w,Math.max(80,shell.clientHeight-(controls?.offsetHeight||0)-8)/h);
 frame.style.width=Math.round(w*fit)+'px';frame.style.height=Math.round(h*fit)+'px';frame.style.aspectRatio=w+' / '+h;
 const ctx=canvas.getContext('2d');ctx.drawImage(v,0,0,w,h);
 const [ow,oh]=editorCanvasDimensions($('#reviewAspect').value),aspect=ow/oh,scale=Number(layer.scale)||1;
 const rw=Math.min(w,h*aspect)/scale,rh=rw/aspect,x=(w-rw)/2-(layer.offsetX||0)*rw,y=(h-rh)/2-(layer.offsetY||0)*rh;
 if(!stateUI.editorWebcamDrawing){ctx.fillStyle='rgba(0,0,0,.43)';ctx.fillRect(0,0,w,h);ctx.save();ctx.beginPath();ctx.rect(x,y,rw,rh);ctx.clip();ctx.drawImage(v,0,0,w,h);ctx.restore();ctx.strokeStyle='#80e3d1';ctx.lineWidth=3;ctx.strokeRect(x,y,rw,rh);}
 const crop=stateUI.editorWebcamDraft||layer.clip?.webcam?.crop;if(crop)editorDrawBlurSelection(ctx,crop,w,h);
}
$('#editorWebcamDraw').addEventListener('click',()=>{const clip=selectedEditorVideoClip();if(!clip)return toast('Выбери видеоклип.',true);stopTimelinePlayback(false);setEditorGuide(true);stateUI.editorWebcamDrawing=true;timelineSeekOutput(Math.max(timelineClipStart(clip),Math.min(timelineClipStart(clip)+timelineClipDuration(clip)-projectFrameSeconds(),stateUI.timelineOutputTime||0)));toast('Обведи вебку мышью на исходнике.');});
function finishEditorWebcamDraw(){
 const clip=selectedEditorVideoClip(),r=stateUI.editorWebcamDraft;if(!clip||!r||r.w<.01||r.h<.01)return;
 timelinePushHistory();clip.webcam={enabled:true,crop:r,position:$('#editorWebcamPosition').value,size:Number($('#editorWebcamSize').value)/100,mask_original:$('#editorWebcamBlur').checked};
 setEditorGuide(false);updateEditorWebcamControls();renderTimeline();renderEditorFrame();
}
for(const id of ['editorWebcamEnabled','editorWebcamPosition','editorWebcamSize','editorWebcamBlur'])$('#'+id).addEventListener('change',()=>{
 const clip=selectedEditorVideoClip();if(!clip)return;if(!clip.webcam?.crop){updateEditorWebcamControls();return toast('Сначала выдели вебку.',true);}
 timelinePushHistory();Object.assign(clip.webcam,{enabled:$('#editorWebcamEnabled').checked,position:$('#editorWebcamPosition').value,size:Number($('#editorWebcamSize').value)/100,mask_original:$('#editorWebcamBlur').checked});renderEditorFrame();});
$('#editorWebcamDelete').addEventListener('click',()=>{const clip=selectedEditorVideoClip();if(!clip)return;timelinePushHistory();clip.webcam=null;updateEditorWebcamControls();renderEditorFrame();});
function prepareEditorWebcamSource(layer){
 const v=layer.video,cam=layer.clip?.webcam;if(!cam?.enabled||!cam.mask_original)return v;
 const c=stateUI.webcamSourceCanvas||(stateUI.webcamSourceCanvas=document.createElement('canvas')),ratio=Math.min(1,1280/Math.max(v.videoWidth,v.videoHeight)),w=Math.round(v.videoWidth*ratio),h=Math.round(v.videoHeight*ratio);
 if(c.width!==w||c.height!==h){c.width=w;c.height=h;}const ctx=c.getContext('2d');ctx.drawImage(v,0,0,w,h);
 const r=cam.crop,x=r.x*w,y=r.y*h,rw=r.w*w,rh=r.h*h;const low=stateUI.webcamBlurCanvas||(stateUI.webcamBlurCanvas=document.createElement('canvas'));low.width=16;low.height=16;const lc=low.getContext('2d');lc.drawImage(v,r.x*v.videoWidth,r.y*v.videoHeight,r.w*v.videoWidth,r.h*v.videoHeight,0,0,16,16);
 ctx.save();ctx.beginPath();ctx.rect(x,y,rw,rh);ctx.clip();ctx.filter='blur(10px)';ctx.drawImage(low,x-12,y-12,rw+24,rh+24);ctx.restore();return c;
}
function drawEditorWebcam(ctx,layer,w,h){
 const cam=layer.clip?.webcam,v=layer.video;if(!cam?.enabled)return;
 const r=cam.crop,sw=r.w*v.videoWidth,sh=r.h*v.videoHeight,fit=Math.min(w*cam.size/sw,h*.34/sh),dw=sw*fit,dh=sh*fit,margin=Math.max(8,w*.025),x=cam.position==='top-center'?(w-dw)/2:cam.position.endsWith('left')?margin:w-dw-margin,y=cam.position.startsWith('top')?margin:h-dh-margin;
 ctx.save();ctx.translate(x+dw/2,y+dh/2);if(layer.mirror)ctx.scale(-1,1);ctx.drawImage(v,r.x*v.videoWidth,r.y*v.videoHeight,sw,sh,-dw/2,-dh/2,dw,dh);ctx.restore();
}
// Same token rules as clipper/profanity.py; preview masks without destroying editable text.
function maskEditorCaption(text){
 if(stateUI.editorCaptionCensor===false)return String(text||'');
 return String(text||'').replace(/[A-Za-zА-Яа-яЁё]+/g,word=>{
  let token=word.toLowerCase().replace(/ё/g,'е');
  if(EDITOR_PROFANITY_EN.test(token))return '*'.repeat(word.length);
  if(/[а-я]/.test(token)){token=token.replace(/[a-z]/g,x=>EDITOR_PROFANITY_HOMO[x]||x);if(EDITOR_PROFANITY_RU.test(token))return '*'.repeat(word.length);}
  return word;
 });
}
function captionCueAt(time){
 const cues=stateUI.editorCaptions||[];let best=-1;
 for(let i=0;i<cues.length;i++){const c=cues[i];if(time>=c.start&&time<c.end&&(best<0||c.start>=cues[best].start))best=i;}
 return best;
}
function showCaptionCensorPreview(){const text=$('#wbCaptionEditText').value;$('#wbCaptionCensorPreview').textContent=stateUI.editorCaptionCensor===false?'Автоцензура выключена.':'На видео: '+maskEditorCaption(text);}
function openCaptionEditor(i){
 const cue=(stateUI.editorCaptions||[])[i];if(!cue)return;
 selectCaptionEffect(i);stateUI.captionDialogTarget=cue;
 $('#wbCaptionEditStart').value=cue.start;$('#wbCaptionEditEnd').value=cue.end;$('#wbCaptionEditText').value=cue.text;
 showCaptionCensorPreview();$('#wbCaptionEditDialog').showModal();$('#wbCaptionEditText').focus();
}
function saveCaptionEditor(){
 const rows=stateUI.editorCaptions||[],i=rows.indexOf(stateUI.captionDialogTarget);
 const start=Number($('#wbCaptionEditStart').value),end=Number($('#wbCaptionEditEnd').value),text=$('#wbCaptionEditText').value.trim();
 if(i<0)return toast('Субтитр изменился. Закрой окно и выбери его заново.',true);
 if(!text||text.length>500||!Number.isFinite(start)||!Number.isFinite(end)||start<0||end<=start||end>timelineDurationSeconds()+.001||end-start>120)return toast('Проверь текст и время в пределах монтажа.',true);
 timelinePushHistory();rows[i]={start,end,text};rows.sort((a,b)=>a.start-b.start);
 stateUI.editorCaptionIndex=null;$('#wbCaptionEditDialog').close();renderEditorCaptions();renderEditorFrame();toast('Субтитр сохранён.');
}
function addManualCensor(time){
 const total=timelineDurationSeconds();if(total<.025)return toast('Добавь материал в монтаж.',true);
 const span=Math.min(.2,total),start=Math.max(0,Math.min(total-span,Number(time||0)-span/2)),end=start+span;
 timelinePushHistory();stateUI.editorCensorRanges=normalizeEditorCensorRanges([...(stateUI.editorCensorRanges||[]),{start,end}]);
 renderEditorCensorRanges();const index=stateUI.editorCensorRanges.findIndex(r=>r.start<=start+.001&&r.end>=end-.001);
 if(index>=0)selectCensorEffect(index);else renderEditorFrame();
 toast('Приглушение добавлено · '+start.toFixed(2)+'–'+end.toFixed(2)+' с.');
}

function updateEditorCaptionOverlay(){
 const el=$('#editorCaptionOverlay');if(!el)return;
 const time=stateUI.timelineOutputTime||0,index=captionCueAt(time),cue=(stateUI.editorCaptions||[])[index];
 el.hidden=stateUI.editorSourceGuide||!stateUI.timelinePreviewActive||!cue;
 el.dataset.captionEdit=String(index);el.title='Нажми, чтобы изменить субтитр';
 if(!el.hidden)CaptionStudio.paint(el,cue,{...stateUI.editorCaptionDesign,size:Number($('#editorCaptionScale')?.value||stateUI.editorCaptionScale||100)},time,el.parentElement,maskEditorCaption(cue.text));
}
$('#editorCaptionScale').addEventListener('input',()=>{
 $('#editorCaptionScaleValue').textContent=$('#editorCaptionScale').value+'%';updateEditorCaptionOverlay();
});
$('#editorCaptionScale').addEventListener('change',()=>{
 timelinePushHistory();stateUI.editorCaptionScale=Number($('#editorCaptionScale').value)||100;stateUI.editorCaptionDesign=CaptionStudio.normalize({...stateUI.editorCaptionDesign,size:stateUI.editorCaptionScale});$('#editorCaptionDesignLabel').textContent=CaptionStudio.summary(stateUI.editorCaptionDesign);
 updateEditorCaptionOverlay();
});
$('#editorCaptionDesign').addEventListener('click',()=>CaptionStudio.open({...stateUI.editorCaptionDesign,size:stateUI.editorCaptionScale||100},d=>{
 timelinePushHistory();stateUI.editorCaptionDesign=d;stateUI.editorCaptionScale=d.size;renderEditorCaptions();
}));
function renderEditorCaptions(){
 $('#editorCaptionDesignLabel').textContent=CaptionStudio.summary({...stateUI.editorCaptionDesign,size:stateUI.editorCaptionScale||100});
 const el=$('#editorCaptionList');if(!el)return;const cues=stateUI.editorCaptions||[];
 $('#editorCaptionCensor').checked=stateUI.editorCaptionCensor!==false;
 $('#editorCaptionScale').value=stateUI.editorCaptionScale||100;$('#editorCaptionScaleValue').textContent=$('#editorCaptionScale').value+'%';
 el.innerHTML=cues.length?cues.map((c,i)=>'<div class="caption-row"><button type="button" data-caption-edit="'+i+'">'+escapeHtml(maskEditorCaption(c.text))+'<small>'+c.start.toFixed(2)+' – '+c.end.toFixed(2)+' c</small></button><button type="button" data-caption-delete="'+i+'" title="Удалить субтитр">×</button></div>').join(''):'<p class="input-hint">Субтитров пока нет.</p>';
 updateEditorCaptionOverlay();renderTimelineEffectsLanes();
}
$('#editorCaptionAtCursor').addEventListener('click',()=>{const t=Number(stateUI.timelineOutputTime)||0;$('#editorCaptionStart').value=t.toFixed(2);$('#editorCaptionEnd').value=Math.min(t+2,timelineDurationSeconds()).toFixed(2);stateUI.editorCaptionIndex=null;});
$('#editorCaptionAdd').addEventListener('click',()=>{
 const start=Number($('#editorCaptionStart').value),end=Number($('#editorCaptionEnd').value),text=$('#editorCaptionText').value.trim();
 if(!text||start<0||end<=start||end>timelineDurationSeconds()+.001||end-start>120)return toast('Проверь текст и тайминг в пределах монтажа.',true);
 timelinePushHistory();const a=stateUI.editorCaptions||(stateUI.editorCaptions=[]);const i=stateUI.editorCaptionIndex;
 if(Number.isInteger(i)&&a[i])a[i]={start,end,text};else a.push({start,end,text});a.sort((a,b)=>a.start-b.start);stateUI.editorCaptionIndex=null;$('#editorCaptionText').value='';renderEditorCaptions();});
$('#editorCaptionList').addEventListener('click',e=>{
 const del=e.target.closest('[data-caption-delete]'),edit=e.target.closest('[data-caption-edit]');
 if(del){timelinePushHistory();stateUI.editorCaptions.splice(Number(del.dataset.captionDelete),1);stateUI.editorCaptionIndex=null;renderEditorCaptions();}
 if(edit)selectCaptionEffect(Number(edit.dataset.captionEdit));
});
$('#editorCaptionImport').addEventListener('change',async e=>{
 const file=e.target.files?.[0];if(!file)return;
 try{if(file.size>2000000)throw Error('SRT слишком большой.');const raw=await file.text(),time=t=>{const a=t.replace(',','.').split(':').map(Number);return a[0]*3600+a[1]*60+a[2];};
 const cues=raw.trim().split(/\r?\n\s*\r?\n/).map(b=>{const rows=b.split(/\r?\n/),i=rows.findIndex(r=>r.includes('-->'));if(i<0)return null;const t=rows[i].split('-->');return {start:time(t[0].trim()),end:time(t[1].trim()),text:rows.slice(i+1).join('\n').trim()};}).filter(c=>c&&Number.isFinite(c.start)&&Number.isFinite(c.end)&&c.start>=0&&c.end>c.start&&c.end<=timelineDurationSeconds()+.01&&c.end-c.start<=120&&c.text&&c.text.length<=500);
 if(!cues.length)throw Error('Нет подходящих строк в пределах монтажа.');timelinePushHistory();stateUI.editorCaptions=[...(stateUI.editorCaptions||[]),...cues].sort((a,b)=>a.start-b.start);stateUI.editorCaptionIndex=null;renderEditorCaptions();toast('Импортировано строк: '+cues.length);}
 catch(error){toast(error.message,true);}finally{e.target.value='';}
});
renderEditorCaptions();updateEditorWebcamControls();

function editorAudioSignature(){
 return JSON.stringify(timelineTracks.filter(t=>t.type!=='effects').map(t=>[t.id,t.type,t.muted,t.solo,t.gain_db,t.clips.map(c=>[c.id,c.source_id,c.source_in,c.source_out,c.timeline_start,c.audio_enabled,c.volume,c.audio_fx,c.audio_envelope,c.muted])]));
}
$('#editorCaptionComponents').addEventListener('click',()=>switchPage('components'));
async function startEditorSpeech(action){
 const censor=action==='censor';
 const status=$(censor?'#editorCensorJobStatus':'#editorCaptionJobStatus'),button=$(censor?'#editorCensorAuto':'#editorCaptionAuto');
 if(stateUI.editorCaptionJobId||button.disabled)return;
 $('#editorCaptionAuto').disabled=true;$('#editorCensorAuto').disabled=true;stateUI.editorSpeechAction=action;
 try{
  const hasMedia=timelineTracks.some(t=>t.type!=='effects'&&(t.clips||[]).length);
  if(!hasMedia){
   const info=reviewInfo();
   if(info?.export_id||info?.job_id){
    await chooseReviewMaterial(info.export_id?'e:'+info.export_id:'j:'+info.job_id);
    if(!timelineTracks.some(t=>t.type==='video'&&(t.clips||[]).length))throw Error('Не удалось открыть готовый видеоролик.');
   }else{
    const source=info?.local?sourceMap(info.source_id):null;
    if(!source?.local_path)throw Error('Открой готовый MP4 или локальный файл для распознавания речи.');
    placeLocalMediaInTimeline(source);
   }
  }
  const payload=timelinePayload();payload.speech_action=action;
  const model=$(censor?'#editorCensorModel':'#editorCaptionModel');
  const cached=appState.components?.whisper_models||[];
  if(cached.length&&!cached.includes(model.value))model.value=cached.find(x=>[...model.options].some(o=>o.value===x))||model.value;
  payload.whisper_model=model.value;payload.language=censor?'auto':$('#editorCaptionLanguage').value;
  stateUI.editorCaptionAudioSignature=editorAudioSignature();
  status.textContent='Подготовка звука текущего монтажа…';
  const r=await api('/api/jobs/timeline-subtitles',payload);stateUI.editorCaptionJobId=r.id;status.textContent='В очереди';await refresh();
 }catch(e){status.textContent=e.message;toast(e.message,true);}
 finally{if(!stateUI.editorCaptionJobId){$('#editorCaptionAuto').disabled=false;$('#editorCensorAuto').disabled=false;}}
}
$('#editorCaptionAuto').addEventListener('click',()=>startEditorSpeech('captions'));
$('#editorCensorAuto').addEventListener('click',()=>startEditorSpeech('censor'));
async function pollEditorCaptionJob(){
 const id=stateUI.editorCaptionJobId;if(!id||stateUI.editorCaptionPollBusy)return;
 const j=appState.jobs.find(j=>j.id===id);if(!j)return;
 const censor=stateUI.editorSpeechAction==='censor',status=$(censor?'#editorCensorJobStatus':'#editorCaptionJobStatus');status.textContent=j.message+' · '+(j.progress||0)+'%';
 if(['queued','running'].includes(j.status))return;
 stateUI.editorCaptionPollBusy=true;
 try{
  if(j.status!=='completed')throw Error(j.error||j.message||'Распознавание не завершено.');
  const r=await api('/api/jobs/'+id+'/timeline-subtitles',null,'GET');
  if(editorAudioSignature()!==stateUI.editorCaptionAudioSignature)throw Error('Монтаж изменился во время распознавания. Запусти его заново.');
  if(censor){
   timelinePushHistory();stateUI.editorCensorRanges=normalizeEditorCensorRanges([...(stateUI.editorCensorRanges||[]),...(r.result.censor_ranges||[])]);stateUI.editorCensorIndex=null;
   renderEditorCensorRanges();renderEditorFrame();
   status.textContent=stateUI.editorCensorRanges.length?'Приглушено участков: '+stateUI.editorCensorRanges.length:'Мат не обнаружен.';
   return;
  }
  const cues=r.result.cues||[],existing=stateUI.editorCaptions||[];
  if(cues.length){
   timelinePushHistory();
   // Newly recognized cues replace overlapping ones instead of stacking duplicated captions.
   stateUI.editorCaptions=[...existing.filter(c=>!cues.some(n=>n.start<c.end&&n.end>c.start)),...cues].sort((a,b)=>a.start-b.start);
   renderEditorCaptions();
  }
  status.textContent=cues.length?'Распознано строк: '+cues.length:'Речь не обнаружена.';
 }catch(e){status.textContent=e.message;toast(e.message,true);}
 finally{stateUI.editorCaptionJobId='';stateUI.editorCaptionPollBusy=false;$('#editorCaptionAuto').disabled=false;$('#editorCensorAuto').disabled=false;}
}

function normalizeEditorCensorRanges(rows){
 const duration=timelineDurationSeconds(),valid=(rows||[]).map(r=>({start:Math.max(0,Math.min(duration,Number(r.start))),end:Math.max(0,Math.min(duration,Number(r.end)))}))
  .filter(r=>Number.isFinite(r.start)&&Number.isFinite(r.end)&&r.end-r.start>=.025).sort((a,b)=>a.start-b.start);
 const merged=[];
 for(const r of valid){
  const last=merged[merged.length-1];if(last&&r.start<=last.end+.035)last.end=Math.max(last.end,r.end);else merged.push(r);
 }
 return merged;
}
function censorMutedAt(time){
 // Binary search: preview stays fast even on a long timeline.
 const rows=stateUI.editorCensorRanges||[];
 let l=0,h=rows.length;
 while(l<h){const m=(l+h)>>1;if(rows[m].start<=time)l=m+1;else h=m;}
 return l>0&&time<rows[l-1].end;
}
function renderEditorCensorRanges(){
 const el=$('#editorCensorRanges');if(!el)return;
 const rows=stateUI.editorCensorRanges||[];
 $('#editorCensorClear').disabled=!rows.length;$('#editorCensorDeleteSelected').disabled=!Number.isInteger(stateUI.editorCensorIndex)||!rows[stateUI.editorCensorIndex];
 el.innerHTML=rows.length?rows.map((r,i)=>'<div class="caption-row"><button type="button" data-censor-seek="'+i+'">Тишина <small>'+r.start.toFixed(2)+' – '+r.end.toFixed(2)+' с</small></button><button type="button" data-censor-remove="'+i+'" title="Вернуть звук">×</button></div>').join(''):'<p class="input-hint">Участков приглушения пока нет.</p>';
 renderTimelineEffectsLanes();
}
$('#editorCensorRanges').addEventListener('click',e=>{
 const del=e.target.closest('[data-censor-remove]'),seek=e.target.closest('[data-censor-seek]');
 if(del){deleteCensorEffect(Number(del.dataset.censorRemove));return;}
 if(seek)selectCensorEffect(Number(seek.dataset.censorSeek));
});
$('#editorCensorDeleteSelected').addEventListener('click',()=>deleteCensorEffect(stateUI.editorCensorIndex));
$('#editorCensorAtCursor').addEventListener('click',()=>addManualCensor(stateUI.timelineOutputTime||0));
$('#editorCensorClear').addEventListener('click',()=>{
 if(!(stateUI.editorCensorRanges||[]).length)return;
 timelinePushHistory();stateUI.editorCensorRanges=[];stateUI.editorCensorIndex=null;renderTimeline();renderEditorCensorRanges();renderEditorFrame();
});
renderEditorCensorRanges();

function renderTimelineEffectsLanes(){
 const labels=$('#timelineTrackLabels'),rows=$('#timelineTrackRows');if(!labels||!rows)return;
 const selectedMute=$('#editorCensorDeleteSelected');if(selectedMute)selectedMute.disabled=!Number.isInteger(stateUI.editorCensorIndex)||!(stateUI.editorCensorRanges||[])[stateUI.editorCensorIndex];
 labels.querySelectorAll('[data-effect-lane]').forEach(n=>n.remove());
 rows.querySelectorAll('[data-effect-lane]').forEach(n=>n.remove());
 const specs=[{kind:'caption',name:'Субтитры',type:'ТЕКСТ',items:stateUI.editorCaptions||[]},
              {kind:'censor',name:'Приглушение мата',type:'ЗВУК',items:stateUI.editorCensorRanges||[]}];
 for(const spec of specs){
  const label=document.createElement('div');label.className='timeline-track-label timeline-effect-label';label.dataset.effectLane=spec.kind;label.style.setProperty('--track-height','38px');
  label.innerHTML='<span class="track-kind">'+spec.type+' · '+spec.items.length+'</span><b class="track-name">'+spec.name+'</b>'+(spec.kind==='censor'?'<button type="button" class="timeline-censor-add" data-censor-add title="Приглушить 0,2 с по курсору" aria-label="Добавить приглушение">+</button>':'');labels.appendChild(label);
  const row=document.createElement('div');row.className='timeline-track-row multi-track-row timeline-effect-row '+spec.kind;row.dataset.effectLane=spec.kind;row.style.setProperty('--track-height','38px');
  for(let i=0;i<spec.items.length;i++){
   const c=spec.items[i];if(!Number.isFinite(c.start)||!Number.isFinite(c.end)||c.end<=c.start)continue;
   const el=document.createElement('button');el.type='button';el.className='timeline-effect-block '+spec.kind;el.dataset.effectKind=spec.kind;el.dataset.effectIndex=i;if(spec.kind==='censor'&&stateUI.editorCensorIndex===i){el.classList.add('selected');el.setAttribute('aria-pressed','true');}
   el.style.left=timelineTimeToPixels(c.start)+'px';el.style.width=Math.max(4,timelineTimeToPixels(c.end-c.start))+'px';
   el.title=(spec.kind==='caption'?maskEditorCaption(c.text):'Приглушение · перетащи для перемещения, Delete для удаления')+' · '+c.start.toFixed(2)+'–'+c.end.toFixed(2)+' c';
   el.textContent=spec.kind==='caption'?maskEditorCaption(c.text):'×';row.appendChild(el);
  }
  if(!spec.items.length){const empty=document.createElement('span');empty.className='timeline-empty-track';empty.textContent='Нет '+(spec.kind==='caption'?'субтитров':'приглушений');row.appendChild(empty);}
  rows.appendChild(row);
 }
}
function selectCaptionEffect(i){
 const c=(stateUI.editorCaptions||[])[i];if(!c)return;
 stateUI.editorCaptionIndex=i;if(typeof wbTogglePanel==='function')wbTogglePanel('inspector',true);switchInspectorTab($('#editorTabCaptions'));
 $('#editorCaptionStart').value=c.start;$('#editorCaptionEnd').value=c.end;$('#editorCaptionText').value=c.text;timelineSeekOutput(c.start);
}
function selectCensorEffect(i){
 const c=(stateUI.editorCensorRanges||[])[i];if(!c)return;
 stateUI.editorCensorIndex=i;stateUI.editorCaptionIndex=null;stateUI.timelineSelected=-1;stateUI.timelineSelection=new Set();if(typeof wbTogglePanel==='function')wbTogglePanel('inspector',true);switchInspectorTab($('#editorTabAudio'));
 $('#editorCensorStart').value=c.start.toFixed(3);$('#editorCensorEnd').value=c.end.toFixed(3);renderTimeline();renderEditorCensorRanges();timelineSeekOutput(c.start);
}
function deleteCensorEffect(i){
 const rows=stateUI.editorCensorRanges||[];if(!Number.isInteger(i)||!rows[i])return;
 timelinePushHistory();rows.splice(i,1);stateUI.editorCensorIndex=null;
 renderTimeline();renderEditorCensorRanges();renderEditorFrame();toast('Звук на участке восстановлен.');
}
function moveCensorEffect(i,start){
 const rows=stateUI.editorCensorRanges||[],old=rows[i];if(!old)return;
 const length=old.end-old.start,total=timelineDurationSeconds();
 if(!Number.isFinite(start)||length>total+.001)return;
 start=Math.round(Math.max(0,Math.min(Math.max(0,total-length),start))*1000)/1000;
 const end=Math.min(total,start+length);
 if(Math.abs(start-old.start)<.0005){selectCensorEffect(i);return;}
 timelinePushHistory();const next=rows.slice();next[i]={start,end};
 stateUI.editorCensorRanges=normalizeEditorCensorRanges(next);
 const selected=stateUI.editorCensorRanges.findIndex(r=>r.start<=start+.001&&r.end>=end-.001);
 if(selected>=0)selectCensorEffect(selected);else{stateUI.editorCensorIndex=null;renderTimeline();renderEditorCensorRanges();}
 renderEditorFrame();
}
$('#timelineTrack').addEventListener('pointerdown',e=>{
 const block=e.target.closest('[data-effect-kind="censor"]');if(!block||e.button!==0)return;
 const index=Number(block.dataset.effectIndex),old=(stateUI.editorCensorRanges||[])[index];if(!old)return;
 const host=e.currentTarget,pointer=e.pointerId,origin=e.clientX,grab=timelinePointerTime(origin)-old.start;
 let moved=false,target=old.start;
 const finish=(ev,cancel=false)=>{
  if(ev.pointerId!==pointer)return;
  host.removeEventListener('pointermove',onMove);host.removeEventListener('pointerup',onUp);host.removeEventListener('pointercancel',onCancel);host.removeEventListener('lostpointercapture',onCancel);
  try{if(host.hasPointerCapture(pointer))host.releasePointerCapture(pointer);}catch(_){}
  block.classList.remove('dragging');block.style.left=timelineTimeToPixels(old.start)+'px';
  if(cancel)return;
  stateUI.suppressCensorClickUntil=performance.now()+120;
  if(moved)moveCensorEffect(index,target);else selectCensorEffect(index);
 };
 function onMove(ev){
  if(ev.pointerId!==pointer)return;
  if(Math.abs(ev.clientX-origin)>3)moved=true;if(!moved)return;
  let at=timelinePointerTime(ev.clientX)-grab;
  if(stateUI.timelineSnap&&!ev.altKey)at=snapTimelineSeconds(at);
  target=Math.max(0,Math.min(Math.max(0,timelineDurationSeconds()-(old.end-old.start)),at));
  block.classList.add('dragging');block.style.left=timelineTimeToPixels(target)+'px';
 }
 const onUp=ev=>finish(ev),onCancel=ev=>finish(ev,true);
 host.addEventListener('pointermove',onMove);host.addEventListener('pointerup',onUp);host.addEventListener('pointercancel',onCancel);host.addEventListener('lostpointercapture',onCancel);
 host.setPointerCapture(pointer);e.preventDefault();
});
$('#editorCensorSave').addEventListener('click',()=>{
 const start=Number($('#editorCensorStart').value),end=Number($('#editorCensorEnd').value);
 if(!Number.isFinite(start)||!Number.isFinite(end)||start<0||end-start<.025||end>timelineDurationSeconds()+.001)return toast('Проверь границы участка в пределах монтажа.',true);
 timelinePushHistory();const ranges=[...(stateUI.editorCensorRanges||[])],i=stateUI.editorCensorIndex;
 if(Number.isInteger(i)&&ranges[i])ranges[i]={start,end};else ranges.push({start,end});
 stateUI.editorCensorRanges=normalizeEditorCensorRanges(ranges);
 const selected=stateUI.editorCensorRanges.findIndex(r=>r.start<=start+.001&&r.end>=end-.001);
 if(selected>=0)selectCensorEffect(selected);else{stateUI.editorCensorIndex=null;renderTimeline();renderEditorCensorRanges();}renderEditorFrame();
});

$('#editorCaptionCensor').addEventListener('change',()=>{timelinePushHistory();stateUI.editorCaptionCensor=$('#editorCaptionCensor').checked;renderEditorCaptions();renderEditorFrame();});
$('#wbCaptionEditText').addEventListener('input',showCaptionCensorPreview);
$('#wbCaptionEditSave').addEventListener('click',saveCaptionEditor);
$('#wbCaptionEditText').addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();saveCaptionEditor();}});
document.addEventListener('click',e=>{const el=e.target.closest('#editorCaptionOverlay');if(el&&!el.hidden)openCaptionEditor(Number(el.dataset.captionEdit));});
$('#timelineTrack').addEventListener('dblclick',e=>{const lane=e.target.closest('[data-effect-lane="censor"].timeline-effect-row');if(lane&&!e.target.closest('[data-effect-kind]'))addManualCensor(timelinePointerTime(e.clientX));});
$('#settingPortableExport').addEventListener('click',async()=>{try{const r=await api('/api/settings/portable-export',{});appState.settings=r.settings;$('#settingOutput').value=r.settings.output_dir;toast('Новые экспорты будут в папке Export рядом с приложением.');}catch(e){toast(e.message,true);}});
