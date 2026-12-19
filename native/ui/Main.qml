import "EditRange.js" as EditRange
import QtQuick
import QtQuick.Window
import "PreviewMath.js" as PreviewMath
import "StudioStyle.js" as StudioStyle
import "StudioTheme.js" as Theme
import QtQml.Models
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtMultimedia

ApplicationWindow {
    id: win
    property real pageOpacity: 1
    visible: true
    flags: Qt.Window | Qt.FramelessWindowHint
    function toggleMaximized(){if(visibility===Window.Maximized)showNormal();else showMaximized()}
    width: Math.max(960,Math.min(1440,Screen.desktopAvailableWidth-42))
    height: Math.max(640,Math.min(940,Screen.desktopAvailableHeight-46))
    minimumWidth: 960
    minimumHeight: 640
    title: "Clipper · 1.0.11"
    color: Theme.color("window",backend.lightTheme)
    palette.window: Theme.color("window",backend.lightTheme)
    palette.windowText: Theme.color("text",backend.lightTheme)
    palette.base: Theme.color("panel",backend.lightTheme)
    palette.alternateBase: Theme.color("raised",backend.lightTheme)
    palette.text: Theme.color("text",backend.lightTheme)
    palette.placeholderText: Theme.color("muted",backend.lightTheme)
    palette.mid: Theme.color("border",backend.lightTheme)
    palette.dark: Theme.color("borderStrong",backend.lightTheme)
    palette.light: Theme.color("muted",backend.lightTheme)
    palette.button: Theme.color("button",backend.lightTheme)
    palette.buttonText: Theme.color("text",backend.lightTheme)
    palette.highlight: Theme.color("accent",backend.lightTheme)
    palette.highlightedText: Theme.color("accentText",backend.lightTheme)
    property bool uiReady:false
    function restoreUi(){let p=backend.uiPreferences;mediaWidth=Number(p.media_width||220);inspectorWidth=Number(p.inspector_width||330);timelineRatio=Number(p.timeline_ratio||.36);editorMediaVisible=p.media_visible===true;editorInspectorVisible=p.inspector_visible===true;let collapsed={};for(let id of (p.collapsed_production||[]))collapsed[id]=true;collapsedProduction=collapsed;productionFilter=Number(p.production_filter||0);galleryMode=p.gallery_mode===true;libraryFilter=Number(p.library_filter||0);exportFilter=Number(p.export_filter||0);uiReady=true}
    function storeUi(){backend.saveUiPreferences({media_width:mediaWidth,inspector_width:inspectorWidth,timeline_ratio:timelineRatio,media_visible:editorMediaVisible,inspector_visible:editorInspectorVisible,collapsed_production:Object.keys(collapsedProduction).filter(id=>collapsedProduction[id]).slice(-300),production_filter:productionFilter,gallery_mode:galleryMode,library_filter:libraryFilter,export_filter:exportFilter})}
    function scheduleUi(){if(uiReady)uiSaveTimer.restart()}
    Component.onCompleted:{restoreUi();Qt.callLater(focusVod)}
    function focusVod(){if(win.page===0&&win.produceTab===0&&sourceMode.currentIndex===0&&vod.visible)vod.forceActiveFocus()}
    readonly property bool profileReady:prefsReceived&&(defaultsApplied||Object.keys(backend.productionPreferences).length>0)
    property string preferenceError:""
    function loadProfile(){
        preferenceError=""
        backend.loadProductionPreferences()
        backend.refreshSettings()
    }
    function runFromUrl(){
        if(!launchProduction.enabled){
            validation.text=backend.busy?"Запрос уже выполняется.":!backend.connected?"Подключение к движку…":"Загрузка сохранённых настроек…"
            return
        }
        launchProduction.clicked()
    }
    onProfileReadyChanged:if(profileReady&&validation.text==="Загрузка сохранённых настроек…")validation.text=""
    onMediaWidthChanged:scheduleUi()
    onInspectorWidthChanged:scheduleUi()
    onTimelineRatioChanged:scheduleUi()
    onEditorMediaVisibleChanged:scheduleUi()
    onEditorInspectorVisibleChanged:scheduleUi()
    onCollapsedProductionChanged:scheduleUi()
    onProductionFilterChanged:scheduleUi()
    onLibraryFilterChanged:scheduleUi()
    onExportFilterChanged:scheduleUi()
    onClosing:if(uiSaveTimer.running)storeUi()
    Timer{id:uiSaveTimer;interval:500;onTriggered:win.storeUi()}
    property int page: 0
    property var navHistory:[0]
    readonly property bool welcome:editorTimeline.emptyProject&&!batchMode&&!previewId&&!editorTimeline.undoStack.length&&!editorTimeline.recoveryPending
    function openLocal(url) {
        navigate(2);batchMode=false
        if(String(url).toLowerCase().endsWith(".clipper.json"))editorTimeline.askProject(url)
        else editorTimeline.startMedia(url)
    }
    property int navIndex:0
    property bool batchMode:false
    property int analysisTool:0
    property string subtitleExportId:""
    function prepareEditor(){batchMode=false;timelineExpanded=false;editorMediaVisible=true;navigate(2)}
    function openLibrarySource(s){
        prepareEditor();showPreview(s.id,s.name,false)
        if(editorTimeline.recoveryPending){editorTimeline.message="Сначала восстановите или отклоните черновик.";return}
        if(["saved_short","saved_short_unpinned"].includes(s.kind)&&!editorTimeline.emptyProject){editorTimeline.message="Для редактирования мастера сохраните текущий проект и очистите шкалу. Исходник доступен в медиабраузере.";return}
        editorTimeline.addSource(s,false)
    }
    function openResultForEdit(id){prepareEditor();player.pause();composition.stop();compositionMode=true;editorTimeline.importResult(id,true)}
    property int batchRequestSerial:0
    property string batchRequestToken:""
    function openBatchSource(id){if(!id)return;player.pause();composition.stop();batchMode=true;timelineExpanded=false;navigate(2);batchPage.openSource(id)}
    function openBatchResult(id){if(!backend.connected||backend.busy||!id)return;batchRequestToken=String(++batchRequestSerial);backend.resultForBatch(id,batchRequestToken)}
    function openSubtitleEditor(id){if(subtitlePage.dirty&&subtitleExportId!==id){subtitlePage.askSwitch(id);return}subtitleExportId=id;navigate(8)}
    property string librarySearch: ""
    property int libraryFilter: 0
    readonly property var librarySources:backend.sources.filter(s=>matchesLibrary(s,librarySearch,libraryFilter))
    function matchesLibrary(s,q,mode){
        let vod=["vod","twitch","twitch_vod"].includes(String(s.kind||"").toLowerCase())||/^https?:\/\/(www\.)?twitch\.tv\//i.test(String(s.url||s.original||""))
        return String(s.name||s.id||"").toLowerCase().includes(q.trim().toLowerCase())&&(mode===0||(mode===1?!!s.local_path:vod))
    }
    function iconUrl(name,ink){return StudioStyle.iconUrl(name,ink)}
    function taskPercent(v){return v===null||v===undefined||v===""||!Number.isFinite(Number(v))?-1:Math.max(0,Math.min(100,Math.round(Number(v))))}
    function taskRows(jobs,comp,sessions){
        let labels=win.jobLabels
        let rows=jobs.filter(j=>["running","queued"].includes(j.status)).map(j=>({id:j.id,title:labels[j.kind]||j.kind||"Задача",message:j.message|| (j.status==="queued"?"В очереди":"В работе"),percent:taskPercent(j.progress),page:3,priority:j.status==="running"?0:2}))
        if(["running","checking"].includes(comp.phase))rows.push({id:"components",title:"AI · "+(comp.model||comp.current||"Компоненты"),message:comp.message||"Подготовка",percent:taskPercent(comp.progress),page:4,priority:1})
        for(let s of (sessions||[]))if(s.status==="capturing")rows.push({id:s.id,title:"Live Scout · "+(s.channel||"Twitch"),message:s.capture_started_at?"Наблюдение за эфиром":"Ожидание подключения вкладки",percent:-1,page:5,priority:1})
        return rows.sort((a,b)=>a.priority-b.priority)
    }
    readonly property var activeTasks:taskRows(backend.jobs,backend.components,backend.liveSessions)
    function openTask(t){if(!t)return;if(t.page===3)queueJobId=t.id;else if(t.page===5&&backend.liveSelected!==t.id&&!backend.liveBusy)backend.selectLive(t.id);navigate(t.page)}
    property string queueJobId:""
    property int productionFilter: 0
    property bool galleryMode:false
    onGalleryModeChanged:scheduleUi()
    property var collapsedProduction: ({})
    property string exportSearch:""
    property int exportFilter:0
    function jobOptions(j){try{return typeof j.options==="string"?JSON.parse(j.options||"{}"):j.options||{}}catch(e){return {}}}
    readonly property var jobLabels:({local_auto:"Автонарезка",remote_auto:"Поиск Twitch",timeline:"Экспорт монтажа",segment_batch:"Пакетная нарезка",timeline_subtitles:"Субтитры",subtitle_render:"Экспорт субтитров",smart_reframe_scan:"Поиск вебки",live_fingerprint_align:"Синхронизация Live Scout",live_recover:"Live Scout",monologues:"Монологи",analyze:"Анализ",download:"Загрузка VOD"})
    property int queueFilter:0
    readonly property var queueEntries:backend.jobs.filter(j=>queueFilter===0||(queueFilter===1?["running","queued"].includes(j.status):queueFilter===2?j.status==="completed":["failed","interrupted","cancelled"].includes(j.status)))
    property int produceTab:0
    property int libraryMode:0
    function showProduceStep(index){
        produceTab=index
        if(index===0)Qt.callLater(focusVod)
        Qt.callLater(()=>productionScroll.contentItem.contentY=0)
    }
    function isProductionJob(j){return ["remote_auto","local_auto","batch","compilation"].includes(j.kind)&&!jobOptions(j).discovery_only}
    readonly property var productionJobs:backend.jobs.filter(j=>isProductionJob(j))
    function toggleProduction(id){let next=Object.assign({},collapsedProduction);if(next[id])delete next[id];else next[id]=true;collapsedProduction=next}
    function sourceKind(s){return ({vod:"Twitch VOD",saved_short:"Закреплённый Shorts",saved_short_unpinned:"Shorts",editor_audio:"Аудио",editor_image:"Изображение"})[s.kind]||"Видео"}
    function sourceStatus(s){return ({ready:"Готов",remote:"Удалённый",downloading:"Загрузка",pending:"Ожидает",failed:"Ошибка"})[s.status]||s.status||"—"}
    function sourceMeta(s){let out=[sourceKind(s),sourceDuration(s)];if(s.width&&s.height)out.push(s.width+"×"+s.height);if(Number(s.size)>0)out.push((s.size/1048576).toFixed(s.size>=104857600?0:1)+" МБ");return out.join(" · ")}
    function sourceBusy(id){return backend.jobs.some(j=>j.source_id===id&&["queued","running"].includes(j.status))}
    function canRemoveSource(id){return !editorTimeline.recoveryPending&&!editorTimeline.tracks.some(t=>t.clips.some(c=>c.source_id===id))&&!sourceBusy(id)}
    property var libraryMenuSource:({})
    property var libraryMenuExport:({})
    property string exportTargetId:""
    property string removeSourceId:""
    function selectProductionSource(s,opts){if(!s||!s.id)return;reactionMode=false;mixedMode=false;navigate(0);showProduceStep(0);sourceMode.currentIndex=1;selectedId=s.id;let i=sourceSelect.indexOfValue(s.id);if(i>=0)sourceSelect.currentIndex=i;else {validation.text="Исходник недоступен для автонарезки.";return}vod.text="";startTime.text="";endTime.text="";if(opts)applyPreferences(opts);validation.text="Проверьте параметры и запустите новую нарезку."}
    function sourceAnalysis(s){if(!s||!s.id)return;analysisTool=s.local_path?1:0;analysisPage.selectSource(s.id);navigate(7)}
    function statsText(j){let st=j.production_result||{},times=st.phase_seconds||{},labels={analysis:"Анализ",analysis_and_selection:"Анализ и отбор",render:"Монтаж",censor:"Цензура",fast_stream_scan:"Анализ потока",legacy_chunk_scan:"Анализ частей",ranking_and_llm:"Отбор / AI",digest_selection:"Выжимка",selection_and_export:"Отбор и экспорт",hq_download_and_render:"Загрузка и монтаж",prefetch_wait_s:"Предзагрузка",verification:"Проверка"};return Object.keys(labels).filter(k=>Number.isFinite(times[k])).map(k=>labels[k]+": "+timecode(times[k]*1000)).join(" · ")}
    function resultMeta(e){let out=[e.kind==="short"?"9:16 · Shorts":"Видео"];let seconds=Number(e.duration||backend.exportDurations[e.id]||0);if(seconds>0)out.push(seconds<1?"< 1 с":timecode(seconds*1000));if(e.width&&e.height)out.push(e.width+"×"+e.height);if(e.subtitles)out.push("SRT");let pace=e.short_pacing;if(pace&&pace.status==="applied"&&Number(pace.removed_seconds)>0)out.push("−"+timecode(pace.removed_seconds*1000)+" пауз");if(e.performance&&Number.isFinite(e.performance.wall_s))out.push("Обработка "+timecode(e.performance.wall_s*1000));if(backend.savedIds.includes(e.id))out.push("Сохранено");return out.join(" · ")}
    function exportResult(e){if(!e||!e.id)return;win.exportTargetId=e.id;let url=backend.exportFileUrl(e.id);if(!url||url.toString()===""){backend.refresh();return}exportFileDialog.currentFile=url;exportFileDialog.open()}
    function syncSourcePlayback(positionMs){
        if(page!==2||batchMode||compositionMode||!previewId||!Number.isFinite(Number(positionMs)))return
        let seconds=Math.max(0,Number(positionMs)/1000),candidate=null,selected=editorTimeline.selection
        if(selected&&selected.track.type==="video"&&selected.clip.source_id===previewId)candidate=selected.clip
        if(!candidate){
            let distance=Infinity
            for(let tr of editorTimeline.tracks)if(tr.type==="video")for(let c of tr.clips)if(c.source_id===previewId){
                let at=c.timeline_start+Math.max(0,Math.min(c.source_out-c.source_in,seconds-c.source_in)),d=Math.abs(at-editorTimeline.cursor)
                if(d<distance){distance=d;candidate=c}
            }
        }
        if(candidate){let next=editorTimeline.frame(candidate.timeline_start+Math.max(0,Math.min(candidate.source_out-candidate.source_in,seconds-candidate.source_in)));if(Math.abs(next-editorTimeline.cursor)>.0001)editorTimeline.cursor=next}
    }
    function resultShortage(j,rows){if(j.status!=="completed"||!jobOptions(j).production)return false;let o=jobOptions(j),st=j.production_result||{},n=rows.filter(e=>e.kind==="short").length;return (Number(o.short_count)>n)||(o.include_long!==false&&o.production_output!=="shorts"&&(!rows.some(e=>e.kind==="long")||(Number(st.long_duration)>0&&Number(o.target_minutes)>0&&st.long_duration+5<o.target_minutes*54)))}

    function jobTitle(j){let o=jobOptions(j);if(o.mixed_shorts)return "Реакции и истории · до "+o.short_count+(o.include_long?" + 16:9":"");if(o.long_mode==="digest")return "Выжимка стрима · до "+(o.target_minutes||20)+" мин";if(o.long_mode==="conversation")return "Разговорный монтаж · "+(o.retain_percent||70)+"%";let mode=o.production_output||(o.include_long===false?"shorts":o.short_count?"both":"long");return mode==="shorts"?"Shorts · до "+(o.short_count||5)+" шт.":mode==="both"?"Нарезка · "+(o.target_minutes||20)+" мин + Shorts":"Нарезка · цель "+(o.target_minutes||20)+" мин"}
    function jobStatus(s){return ({completed:"Готово",running:"В работе",queued:"Ожидает",failed:"Ошибка",interrupted:"Прервано",cancelled:"Отменено"})[s]||s||"—"}
    function jobFiles(j,exports){
        const rows=exports.filter(e=>e.job_id===j.id),stats=j.production_result||{}
        // Qt exposes nested arrays as QVariantList, not always as a JS Array.
        if(stats.schema===2&&stats.files&&typeof stats.files.filter==="function"){
            const byId=new Map(rows.map(e=>[e.id,e]))
            return stats.files.filter(e=>e&&e.id&&byId.has(e.id)).map(e=>Object.assign({},byId.get(e.id),e))
        }
        if(jobOptions(j).production&&j.status!=="completed")return []
        const seen=new Set()
        return rows.filter(e=>{const key=e.path||e.id;if(seen.has(key))return false;seen.add(key);return true})
    }
    function eligibleShorts(rows){return rows.filter(e=>e.kind==="short"&&e.id&&!backend.savedIds.includes(e.id)).map(e=>e.id)}
    function saveJobShorts(rows){let ids=eligibleShorts(rows).filter(id=>selectedShorts.includes(id));if(ids.length)backend.saveShorts(ids.slice(0,100))}
    function selectJobShorts(rows){let ids=eligibleShorts(rows),all=ids.length&&ids.every(id=>selectedShorts.includes(id));selectedShorts=all?selectedShorts.filter(id=>!ids.includes(id)):Array.from(new Set(selectedShorts.concat(ids)))}
    readonly property var filteredExports:backend.exports.filter(e=>String(e.title||e.name||e.path||e.id||"").toLowerCase().includes(exportSearch.trim().toLowerCase())&&(exportFilter===0||(exportFilter===1?e.kind==="short":exportFilter===2?e.kind!=="short":backend.savedIds.includes(e.id))))

    property bool rangeExpanded: false
    property bool editorMediaVisible: false
    property real mediaWidth:220
    property real inspectorWidth:330
    property real timelineRatio:.30
    property bool editorInspectorVisible: false
    property bool timelineExpanded: false
    readonly property bool tallCaptions: width>=1280&&showInfo&&inspectorMode===2&&!timelineExpanded&&!batchMode&&!welcome
    readonly property real captionMargin: tallCaptions?inspectorFrame.width+72:0
    property int editorTool: 0
    property string mediaSearch: ""
    property int mediaTab:0
    property string momentSource:""
    property string deleteJobId:""
    property real sourceIn:0
    property real sourceOut:0
    property bool toolsCompact:width<1250
    readonly property var visibleJobs: productionJobs.filter(j=>productionFilter===0 || (productionFilter===1 ? ["queued","running"].includes(j.status) : j.status==="completed"))
    function chooseTool(i) {
        editorTimeline.forceActiveFocus();editorTool=i;editorInspectorVisible=true;if(width<=1110)editorMediaVisible=false
        inspectorMode=i===2?1:i===5?2:0
    }
    function openTwitch() {
        let url=vod.text.trim()
        if (!/^https:\/\/(?:(?:www|m)\.)?twitch\.tv\/(?:videos\/|[a-z0-9_]+\/v\/)\d+\/*(?:\?[^#]*)?$/i.test(url)) {validation.text="Введите ссылку Twitch VOD.";return}
        Qt.openUrlExternally(url)
    }
    property bool initialPrefs: false
    property bool prefsReceived: false
    property bool defaultsApplied: false
    function applyDefaultsIfNeeded(){
        if(!prefsReceived||defaultsApplied||Object.keys(backend.productionPreferences).length||!backend.settings.output_dir)return
        defaultsApplied=true;let s=backend.settings
        applyPreferences({short_min_seconds:s.short_min_s,short_max_seconds:s.short_max_s,target_minutes:s.long_target_min,genre:s.default_genre,quality:s.quality,short_framing:s.default_framing,long_framing:s.default_framing})
    }
    property var productionDesign: ({})
    property string preferredQwen: ""
    property bool loadingPrefs: false
    function indexOfValue(values,value,old){let n=values.indexOf(value);return n<0?old:n}
    function applyPreferences(p) {
        if(!p)return
        loadingPrefs=true
        output.currentIndex=indexOfValue(["shorts","long","both"],p.output,output.currentIndex)
        analysis.currentIndex=indexOfValue(["auto","fast","speech","semantic","balanced","sparse"],p.analysis,analysis.currentIndex)
        longMode.currentIndex=indexOfValue(["highlights","digest","conversation"],p.long_mode,longMode.currentIndex)
        focus.currentIndex=p.conversation_focus==="talk_game"?1:0
        genre.currentIndex=indexOfValue(["mixed","gaming","talk","auto"],p.genre,genre.currentIndex)
        quality.currentIndex=indexOfValue(["fast","balanced","high"],p.quality,quality.currentIndex)
        encoder.currentIndex=indexOfValue(["auto","cpu","amd","nvidia","intel"],p.encoder,encoder.currentIndex)
        whisper.currentIndex=indexOfValue(["","tiny","base","small","medium"],p.whisper_model,whisper.currentIndex)
        preferredQwen=p.ollama_model||"";qwen.currentIndex=Math.max(0,qwen.find(preferredQwen))
        if(p.target_minutes!==undefined)minutes.value=p.target_minutes
        if(p.short_count!==undefined&&p.short_count>0)count.value=p.short_count
        if(p.short_min_seconds!==undefined)minShort.value=p.short_min_seconds
        if(p.short_max_seconds!==undefined)maxShort.value=p.short_max_seconds
        if(p.retain_percent!==undefined)retain.value=p.retain_percent
        if(p.min_score!==undefined)score.value=p.min_score
        if(p.resolution!==undefined)resolution.currentIndex=p.resolution===720?0:1
        if(p.short_framing!==undefined)shortFraming.currentIndex=p.short_framing==="contain"?1:0
        if(p.long_framing!==undefined)longFraming.currentIndex=p.long_framing==="crop"?1:0
        if(p.short_subtitles!==undefined)captions.checked=p.short_subtitles
        if(p.short_pacing!==undefined)pacing.checked=p.short_pacing
        if(p.censor_profanity!==undefined)censor.checked=p.censor_profanity
        if(p.caption_censor!==undefined)textCensor.checked=p.caption_censor
        if(p.webcam_mode!==undefined){webcam.checked=p.webcam_mode!=="off";webcamPosition.currentIndex=Math.max(0,["auto","top-left","top-right","bottom-left","bottom-right","middle-left","middle-right","top-center","bottom-center"].indexOf(p.webcam_mode))}
        if(p.webcam_size!==undefined)webcamSize.value=p.webcam_size
        if(p.webcam_split_screen!==undefined)split.checked=p.webcam_split_screen
        if(p.webcam_trim_borders!==undefined)trimWebcam.checked=p.webcam_trim_borders
        if(p.combine_shorts!==undefined)combine.checked=p.combine_shorts
        if(p.mirror!==undefined)mirror.checked=p.mirror
        if(p.editorial_brief!==undefined)brief.text=p.editorial_brief
        if(p.gray_tint!==undefined){gray.checked=Number(p.gray_tint)>0;grayStrength.value=Math.round((p.gray_tint||p.gray_strength||2)*10)}
        productionDesign=p.caption_design||productionDesign
        refreshAnalysis.checked=false
        if(sourceMode.currentIndex===2){output.currentIndex=1;longMode.currentIndex=2}
        loadingPrefs=false
    }
    // Keep inactive controls in the editable preset. The launch payload still depends on output mode.
    // Temporary selection mode. No saved field is replaced by the reaction range.
    property bool reactionMode: false
    property bool mixedMode: false
    readonly property bool mixed: mixedMode && sourceMode.currentIndex !== 2
    readonly property bool reactions: (reactionMode || mixedMode) && sourceMode.currentIndex !== 2
    readonly property bool withLong: mixed ? mixedLong.checked : !reactions && output.currentIndex!==0
    function selectRange(kind) {
        mixedMode=kind===2
        reactionMode=kind===1
    }
    readonly property bool forShorts: reactions || output.currentIndex !== 1
    readonly property string shortDescription: (count.value===1 ? "1 Short" : "До " + count.value + " Shorts") +
        (count.value===1 ? "  ·  " : " по ") + (reactions ? "5–15" : minShort.value + "–" + maxShort.value) + " с"
    readonly property string cutDescription: !profileReady ? "Загрузка параметров…" :
        mixed ? "До " + mixedCount.value + " Shorts  ·  5–15 и " + storyMin.value + "–" + storyMax.value + " с" + (withLong ? " + 16:9" : "") :
        reactions ? shortDescription :
        (output.currentIndex !== 0 ? "Видео до " + minutes.value + " мин" : "") +
        (output.currentIndex === 2 ? "  +  " : "") + (forShorts ? shortDescription : "")
    function launchOptions() {
        let p = productionOptions()
        if (reactions) {
            Object.assign(p, {output:withLong?"both":"shorts", analysis:"auto", long_mode:"highlights",
                mixed_shorts:mixed, short_count:mixed?mixedCount.value:count.value,
                short_min_seconds:mixed?storyMin.value:5, short_max_seconds:mixed?storyMax.value:15, short_subtitles:captions.checked,
                short_pacing:false, combine_shorts:false, editorial_brief:"",
                webcam_split_screen:split.checked,
                webcam_mode:webcam.checked ? ["auto","top-left","top-right","bottom-left","bottom-right","middle-left","middle-right","top-center","bottom-center"][webcamPosition.currentIndex] : "off"})
            delete p.ollama_model
        }
        return p
    }
    function profileOptions(){
        let p=productionOptions()
        p.long_mode=["highlights","digest","conversation"][longMode.currentIndex]
        p.short_subtitles=captions.checked
        p.short_pacing=pacing.checked
        p.webcam_split_screen=split.checked
        p.webcam_mode=webcam.checked?["auto","top-left","top-right","bottom-left","bottom-right","middle-left","middle-right","top-center","bottom-center"][webcamPosition.currentIndex]:"off"
        p.editorial_brief=brief.text
        return p
    }
    function productionOptions(){
        let p={output:["shorts","long","both"][output.currentIndex],
            analysis:["auto","fast","speech","semantic","balanced","sparse"][analysis.currentIndex],
            long_mode:output.currentIndex===1?["highlights","digest","conversation"][longMode.currentIndex]:"highlights",
            retain_percent:retain.value,conversation_focus:focus.currentIndex?"talk_game":"talk",
            genre:["mixed","gaming","talk","auto"][genre.currentIndex],quality:["fast","balanced","high"][quality.currentIndex],
            min_score:score.value,short_framing:shortFraming.currentIndex?"contain":"crop",long_framing:longFraming.currentIndex?"crop":"contain",
            combine_shorts:combine.checked,caption_censor:textCensor.checked,mirror:mirror.checked,
            gray_tint:gray.checked?grayStrength.value/10:0,gray_strength:grayStrength.value/10,refresh_analysis:refreshAnalysis.checked,
            webcam_split_screen:output.currentIndex!==1&&split.checked,webcam_size:webcamSize.value,webcam_trim_borders:trimWebcam.checked,webcam_layout_revision:2,
            target_minutes:minutes.value,short_count:count.value,short_min_seconds:minShort.value,short_max_seconds:maxShort.value,
            resolution:resolution.currentIndex?1080:720,encoder:["auto","cpu","amd","nvidia","intel"][encoder.currentIndex],
            short_subtitles:output.currentIndex!==1&&captions.checked,short_pacing:output.currentIndex!==1&&pacing.checked,censor_profanity:censor.checked,
            webcam_mode:output.currentIndex!==1&&webcam.checked?["auto","top-left","top-right","bottom-left","bottom-right","middle-left","middle-right","top-center","bottom-center"][webcamPosition.currentIndex]:"off",
            editorial_brief:analysis.currentIndex===3?brief.text:"",caption_design:productionDesign}
        if(whisper.currentIndex>0)p.whisper_model=whisper.currentText
        if(qwen.currentIndex>0)p.ollama_model=qwen.currentText
        return p
    }
    property string selectedId: ""
    property var selectedShorts: []
    property string folderPath: ""
    property bool advanced: false
    property string previewId: ""
    property bool previewExport: false
    property string previewTitle: ""
    property real pendingSeek: -1
    property bool compositionMode: true
    property int inspectorMode: 0
    property string unpinSourceId: ""
    property var productionCrop: null
    property string productionCropKey: ""
    readonly property color accent: Theme.color("accent",backend.lightTheme)
    readonly property color muted: Theme.color("muted",backend.lightTheme)
    readonly property color panel: Theme.color("panel",backend.lightTheme)
    readonly property color borderColor: Theme.color("border",backend.lightTheme)

    component SectionTitle: RowLayout {
        id:sectionTitle
        property string number: ""
        property string heading: ""
        property string description: ""
        Layout.fillWidth:true;spacing:10
        Rectangle {width:27;height:27;radius:5;color:(Theme.color("selected",backend.lightTheme));StudioLabel{anchors.centerIn:parent;text:sectionTitle.number;color:Theme.color("text",backend.lightTheme);font.bold:true}}
        ColumnLayout {Layout.fillWidth:true;spacing:2;StudioLabel{text:sectionTitle.heading;font.pixelSize:16;font.bold:true} Hint{text:sectionTitle.description;Layout.fillWidth:true}}
    }
    function sourceDuration(s){let n=Number(s.duration||0);return n>0?win.timecode(n*1000):"Длительность неизвестна"}
    function editorKeysAllowed(){
        let item=win.activeFocusItem
        for(let owner=item;owner;owner=owner.parent)if(owner===Overlay.overlay)return false
        return win.page===2&&!win.batchMode&&(!item||!(item instanceof TextInput)&&!(item instanceof TextEdit)&&!(item instanceof ComboBox)&&!(item instanceof SpinBox)&&(!(item instanceof AbstractButton)||(!item.visualFocus&&!String(item.objectName).startsWith("tool")&&!String(item.objectName).startsWith("page")))&&!(item instanceof Slider))}
    function stepMonitor(dir){
        reviewStop.stop()
        if(!compositionMode){sourceStep(dir);return}
        let t=editorTimeline
        if(!t.duration)return
        composition.stop()
        let last=Math.max(0,Math.ceil(t.duration*t.fpsValue-.00001)-1)
        let at=Math.round(t.cursor*t.fpsValue)
        t.cursor=Math.max(0,Math.min(last,at+dir))/t.fpsValue
    }
    function playMonitor(){
        reviewStop.stop()
        if(compositionMode){backend.stopDsp();composition.toggle()}
        else if(previewId){if(player.playbackState===MediaPlayer.PlayingState)player.pause();else player.play()}
    }
    function markSource(edge){if(win.compositionMode||!win.previewId||!player.seekable)return;if(edge==="in")win.sourceIn=player.position/1000;else win.sourceOut=player.position/1000}
    function sourceStep(dir){if(!player.seekable)return;player.pause();let s=editorTimeline.source(win.previewId),fps=s&&Number(s.fps_num)>0?Number(s.fps_num)/Math.max(1,Number(s.fps_den)||1):30;player.position=Math.round(Math.max(0,Math.min(player.duration,player.position+dir*1000/fps)))}
    component StudioTab: Button {
        id: tab
        property bool selected: false
        property string counter: ""
        implicitHeight: 36
        leftPadding: 1; rightPadding: 1
        Accessible.name: text+" "+counter
        Accessible.role: Accessible.PageTab
        Accessible.checked: selected
        background: Rectangle {
            color: "transparent"; radius: 4
            border.width: tab.visualFocus ? 1 : 0; border.color: win.accent
            Rectangle {
                height: 2; radius: 1; anchors.bottom: parent.bottom
                width: parent.width; color: tab.selected ? win.accent : tab.hovered ? win.muted : "transparent"
                Behavior on color { ColorAnimation { duration: 100 } }
            }
        }
        contentItem: Row {
            spacing: 6
            StudioLabel {
                anchors.verticalCenter: parent.verticalCenter; text: tab.text
                font.pixelSize: 13; font.weight: tab.selected ? Font.DemiBold : Font.Medium
                color: tab.selected || tab.hovered ? win.palette.windowText : win.muted
            }
            StudioLabel {
                anchors.verticalCenter: parent.verticalCenter; text: tab.counter
                visible: text.length > 0; color: tab.selected ? win.accent : win.muted
            }
        }
    }
    component ChoiceButton: Button {
        id: choice
        property string help:StudioStyle.explain(text)
        ToolTip.visible:hovered&&help.length>0
        ToolTip.delay:450
        ToolTip.text:help
        property bool selected:false
        property string detail:""
        property int ratioStyle:0
        implicitHeight:ratioStyle?82:detail?51:31
        Layout.fillWidth:true
        background:Rectangle {radius:5;color:choice.selected?Theme.color("selected",backend.lightTheme):choice.hovered?Theme.color("hover",backend.lightTheme):Theme.color("button",backend.lightTheme);border.color:choice.selected?win.accent:win.borderColor}
        contentItem:ColumnLayout {spacing:3;Item{visible:choice.ratioStyle>0;Layout.alignment:Qt.AlignHCenter;Layout.preferredWidth:36;Layout.preferredHeight:26;Rectangle{anchors.centerIn:parent;width:choice.ratioStyle===2?14:32;height:choice.ratioStyle===2?24:18;radius:2;color:"transparent";border.width:2;border.color:choice.selected?win.accent:win.muted}Rectangle{visible:choice.ratioStyle===3;anchors.right:parent.right;anchors.bottom:parent.bottom;width:12;height:22;radius:2;color:win.panel;border.width:2;border.color:choice.selected?win.accent:win.muted}}StudioLabel{text:choice.text;Layout.fillWidth:true;horizontalAlignment:Text.AlignHCenter;color:choice.selected?win.accent:(Theme.color("text",backend.lightTheme));font.bold:true;wrapMode:Text.WordWrap}
            StudioLabel{visible:choice.detail!=="";text:choice.detail;Layout.fillWidth:true;horizontalAlignment:Text.AlignHCenter;font.pixelSize:11;color:win.muted;wrapMode:Text.WordWrap}}
    }
    component Heading: StudioLabel {
        font.pixelSize: 21
        font.weight: Font.DemiBold
        color: Theme.color("text",backend.lightTheme)
    }
    component Hint: StudioLabel {
        color: win.muted
        font.pixelSize: 13
        wrapMode: Text.WordWrap
    }
    component ActionButton: StudioButton {
        implicitHeight:30
        font.pixelSize:12
        leftPadding:iconOnly?0:win.toolsCompact?6:9
        rightPadding:leftPadding
    }
    function editorRegressionSmoke(){
        let t=editorTimeline,original=t.snapshot(),originalTrack=t.activeTrack,originalCursor=t.cursor,originalDirty=t.dirty,originalUndo=t.undoStack,originalRedo=t.redoStack,originalClipboard=t.clipClipboard
        function check(ok,label){if(!ok)throw Error("Editor regression: "+label)}
        function clip(id,start){return {id:id,source_id:"",title:id,source_in:0,source_out:2,timeline_start:start,masks:[]}}
        try{
            page=2;batchMode=false;compositionMode=false;t.snap=false;t.projectFps="30";t.selectOnly("");t.undoStack=[];t.redoStack=[];t.censorRanges=[];t.subtitles={cues:[]};t.tracks=[{id:"e1",type:"effects",name:"Effects 1",clips:[clip("a",0),clip("b",2)]},{id:"e2",type:"effects",name:"Effects 2",clips:[]},{id:"v1",type:"video",name:"Video",clips:[]}];t.activeTrack="e1"
            t.selectAll();check(t.selectionIds.length===2&&t.selectedRows.length===2&&t.canGroupEdit,"select all")
            t.selectClip("e1","a",Qt.ControlModifier);check(t.selectionIds.length===1&&t.selected==="b","ctrl toggle")
            t.selectOnly("a");t.selectClip("e1","b",Qt.ShiftModifier);check(t.selectionIds.length===2,"shift range")
            t.moveGroup(1,1);check(t.tracks[0].clips.length===0&&t.tracks[1].clips.length===2&&t.tracks[1].clips[0].timeline_start===1,"group move")
            t.undo();check(t.tracks[0].clips.length===2&&t.tracks[1].clips.length===0,"undo move")
            t.redo();check(t.tracks[1].clips.length===2,"redo move")
            t.selectAll();check(t.copySelection()&&t.canPaste,"copy");t.cursor=6;t.activeTrack="e1";t.pasteSelection();check(t.tracks[0].clips.length===2&&t.tracks[0].clips[0].timeline_start===6,"paste")
            t.cutSelection();check(t.tracks[0].clips.length===0&&t.clipClipboard.rows.length===2,"cut");t.undo();check(t.tracks[0].clips.length===2,"undo cut")
            t.selectAll();t.toggleTrack("e2","locked");check(!t.canGroupEdit,"locked group");let before=t.snapshot();t.removeSelected();check(t.snapshot()===before,"locked deletion rejected")
            t.toggleTrack("e2","locked");t.selectOnly("");t.cursor=1;t.addCensor();check(t.censorRanges.length===1&&t.censorLaneVisible&&t.censorRanges[0].start===.8&&t.censorRanges[0].end===1.2,"censor insert")
            t.editCensor(0,{start:1.2,end:1.4});check(t.censorRanges[0].start===1.2&&t.selectedCensor===0,"censor edit");t.deleteSelection();check(t.censorLaneVisible&&t.censorRanges.length===0,"censor lane persists after delete");t.undo();check(t.censorRanges.length===1,"censor undo")
            console.log("Editor regression actions passed");return true
        }catch(e){console.error(String(e));return false}
        finally{t.restore(original);t.activeTrack=originalTrack;t.cursor=originalCursor;t.dirty=originalDirty;t.undoStack=originalUndo;t.redoStack=originalRedo;t.clipClipboard=originalClipboard;t.selectOnly("");compositionMode=false;page=0}
    }
    function uiSmoke(){
        page=0;sourceMode.currentIndex=1;output.currentIndex=0
        let shorts=productionOptions();sourceMode.currentIndex=0;output.currentIndex=1;longMode.currentIndex=1
        let savedProfile = JSON.stringify(profileOptions())
        reactionSwitch.clicked()
        let temporary = launchOptions()
        let reactionOk = reactions && temporary.output==="shorts" && temporary.analysis==="auto" &&
            temporary.short_min_seconds===5 && temporary.short_max_seconds===15 &&
            !temporary.combine_shorts && !temporary.short_pacing && !temporary.ollama_model &&
            JSON.stringify(profileOptions())===savedProfile
        reactionSwitch.clicked()
        reactionOk = reactionOk && !reactions && JSON.stringify(launchOptions())===JSON.stringify(productionOptions())
        mixedSwitch.clicked()
        let mix=launchOptions()
        reactionOk = reactionOk && mix.mixed_shorts && mix.analysis==="auto" && mix.short_min_seconds>=15 &&
            mix.short_count>=2 && mix.short_max_seconds>=mix.short_min_seconds && !mix.combine_shorts && !mix.short_pacing
        mixedLong.checked=true
        reactionOk = reactionOk && launchOptions().output==="both" && JSON.stringify(profileOptions())===savedProfile
        mixedLong.checked=Qt.binding(function(){return output.currentIndex===2})
        mixedSwitch.clicked()
        reactionOk = reactionOk && !reactions && JSON.stringify(launchOptions())===JSON.stringify(productionOptions())
        let longOptions=productionOptions();page=2;batchMode=true;timelineExpanded=true;prepareEditor();let editorRouteOk=!batchMode&&!timelineExpanded&&page===2;chooseTool(2);let sound=inspectorMode===1;chooseTool(5);let captionsOk=inspectorMode===2;chooseTool(0)
        page=4;let aiOk=page===4;page=7;let toolsOk=page===7;page=8;let subtitlesOk=page===8;page=5;let liveOk=page===5;page=0
        let oldTheme=backend.lightTheme;backend.saveUiPreferences({theme:"light"});let lightOk=backend.lightTheme;backend.saveUiPreferences({theme:oldTheme?"light":"dark"});
        let testRows=taskRows([{id:"queued",status:"queued",progress:null},{id:"active",status:"running",progress:42}],{phase:"running",progress:15});let activityOk=testRows.length===3&&testRows[0].id==="active"&&testRows[1].page===4&&testRows[2].percent===-1
        let timelineUiOk=editorTimeline.rulerTime(3661)==="1:01:01"&&editorTimeline.destinationTrack(28,"video")==="video-1"&&editorTimeline.destinationTrack(28,"audio")===""
        let libraryOk=matchesLibrary({name:"Test VOD",kind:"vod"},"test",2)&&!matchesLibrary({name:"Test VOD",kind:"vod"},"test",1)&&matchesLibrary({name:"Test VOD",kind:"vod",local_path:"local.mp4"},"test",1)
        let manifestOk=jobFiles({id:"j",production_result:{schema:2,files:[{id:"new"}]}},[{id:"old",job_id:"j"},{id:"new",job_id:"j"}]).map(e=>e.id).join(",")==="new"&&isProductionJob({kind:"local_auto",options:"{}"})&&!isProductionJob({kind:"remote_auto",options:'{"discovery_only":true}'})
        let statsOk=statsText({production_result:{phase_seconds:{analysis:61}}})==="Анализ: 1:01"&&sourceKind({kind:"vod"})==="Twitch VOD"&&resultShortage({status:"completed",options:{production:true,production_output:"shorts",short_count:3,include_long:false}},[{kind:"short"}])
        let oldCollapse=backend.uiPreferences.collapsed_production||[];backend.saveUiPreferences({collapsed_production:["123456abcdef","invalid"]});let persistOk=(backend.uiPreferences.collapsed_production||[]).length===1;backend.saveUiPreferences({collapsed_production:oldCollapse})
        let testTracks=[{id:"v",clips:[{id:"a",timeline_start:0,source_in:0,source_out:2},{id:"b",timeline_start:2,source_in:0,source_out:2},{id:"c",timeline_start:8,source_in:0,source_out:2}]}];let moved=PreviewMath.groupPlacement(testTracks,["a","b"],3,30,false,[]);let groupOk=!!moved&&moved.tracks[0].clips.find(c=>c.id==="a").timeline_start===3&&!PreviewMath.groupPlacement(testTracks,["a","b"],5,30,false,[])&&!!PreviewMath.groupPlacement(testTracks,["a","b"],4,30,true,["d","e"])&&testTracks[0].clips[0].timeline_start===0
        let cb=PreviewMath.censorBounds(1,2,.2),ce=PreviewMath.censorBounds(2,2,.2);let censorOk=cb.start===.9&&cb.end===1.1&&ce.start===1.8&&ce.end===2&&!!PreviewMath.editedCensor([], -1,cb,2)&&!PreviewMath.editedCensor([], -1,{start:1,end:3},2)
        let vertical=[{id:"v1",type:"video",clips:[{id:"a",source_id:"s",timeline_start:0,source_in:0,source_out:2}]},{id:"v2",type:"video",clips:[]},{id:"a1",type:"audio",clips:[]}],shifted=PreviewMath.groupPlacement(vertical,["a"],0,30,false,[],1),cbData={origin:0,rows:[{trackId:"v1",kind:"video",clip:vertical[0].clips[0]}]},pasted=PreviewMath.clipboardPlacement(vertical,cbData,3,30,["p"],"v2",id=>id==="s");let clipboardOk=!!shifted&&shifted.tracks[0].clips.length===0&&shifted.tracks[1].clips[0].id==="a"&&!PreviewMath.groupPlacement(vertical,["a"],0,30,false,[],2)&&!!pasted&&pasted.tracks[1].clips[0].timeline_start===3&&!PreviewMath.clipboardPlacement(vertical,cbData,0,30,["p"],"v1",()=>true)&&!PreviewMath.clipboardPlacement(vertical,cbData,3,30,["p"],"v2",()=>false)
        let aiModelsOk=aiPage.whisperReady("all")===["tiny","base","small"].every(n=>aiPage.whisperModels.includes(n))&&aiPage.compatibility(false,[]).includes("без моделей")&&!aiPage.progressKnown(null)&&aiPage.progressKnown(0)
        let liveKeyOk=liveScoutPage.recoveryKey("a",{},15,"",25,60,100,5,8,false,[])!==liveScoutPage.recoveryKey("a",{},16,"",25,60,100,5,8,false,[])&&liveScoutPage.recoveryKey("a",{},15,"",25,60,100,5,8,false,[])!==liveScoutPage.recoveryKey("a",{},15,"3",25,60,100,5,8,false,[])&&taskRows([],{},[{id:"l",status:"capturing"}])[0].page===5&&liveScoutPage.matchesEvent({kind:"manual_marker",evidence:{manual_note:"test"}},"test",1)
        let batchOk=batchPage.seconds(61)==="1:01"&&batchPage.segmentOptions()===null
        let editorActionsOk=editorRegressionSmoke()
        return reactionOk&&editorActionsOk&&batchOk&&liveKeyOk&&aiModelsOk&&clipboardOk&&censorOk&&groupOk&&statsOk&&persistOk&&timelineUiOk&&manifestOk&&activityOk&&libraryOk&&editorRouteOk&&lightOk&&shorts.output==="shorts"&&longOptions.output==="long"&&longOptions.long_mode==="digest"&&sound&&captionsOk&&aiOk&&toolsOk&&subtitlesOk&&liveOk
    }
    function navigate(p) {
        if (p !== 2) { cinema=false;player.pause(); composition.stop(); backend.stopDsp() }
        if(page!==p){navHistory=navHistory.slice(0,navIndex+1).concat([p]);navIndex=navHistory.length-1}
        page = p
    }
    function goHistory(step){let next=navIndex+step;if(next<0||next>=navHistory.length)return;player.pause();composition.stop();backend.stopDsp();navIndex=next;page=navHistory[next]}
    Shortcut{sequence:"Alt+Left";onActivated:win.goHistory(-1)}
    Shortcut{sequence:"Alt+Right";onActivated:win.goHistory(1)}
    function showPreview(id, name, output) {
        composition.stop()
        compositionMode = false
        player.stop()
        pendingSeek = -1
        previewId = id
        previewTitle = name
        previewExport = output
        sourceIn=0;sourceOut=0
        batchMode=false; navigate(2)
    }
    function timecode(value) {
        let s = Math.max(0, Math.floor(value / 1000))
        let h=Math.floor(s/3600),m=Math.floor(s/60)%60
        return (h?h+":"+String(m).padStart(2,"0"):String(Math.floor(s/60)))+":"+String(s%60).padStart(2,"0")
    }
    function framingThumbnail(){
        if(sourceMode.currentIndex===2)return ""
        const key=cameraKey()
        const match=backend.sources.find(s=>sourceMode.currentIndex===1?s.id===sourceSelect.currentValue:
              key&&s.kind==="vod"&&String(s.original||"").replace(/\/+$/,"").endsWith("/videos/"+key.slice(4)))
        return match&&match.local_path&&match.width>0&&Math.abs(match.width/match.height-16/9)<.02?backend.thumbnailUrl(match.id):""
    }
    function cameraKey() {
        if (sourceMode.currentIndex === 0) {
            let match = vod.text.trim().match(/twitch\.tv\/(?:videos\/|[a-z0-9_]+\/v\/)(\d+)/i)
            return match ? "vod:" + match[1] : ""
        }
        if (sourceMode.currentIndex === 1) {
            let id = String(sourceSelect.currentValue || "")
            let source = backend.sources.find(s => s.id === id)
            if (source && source.kind === "vod" && !source.local_path) {
                let match = String(source.original || "").match(/twitch\.tv\/videos\/(\d+)/i)
                if (match)
                    return "vod:" + match[1]
            }
            return source ? "source:" + source.id : ""
        }
        return ""
    }
    function rangeValue(value) {
        let t = value.trim()
        if (!t.length) return null
        if (!/^\d+(?::[0-5]?\d){0,2}$/.test(t)) return NaN
        let n = 0
        for (let part of t.split(":")) n = n * 60 + Number(part)
        return n
    }
    FileDialog {
        id: fileDialog
        title: "Добавить видео"
        nameFilters: ["Видео (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts)", "Все файлы (*)"]
        onAccepted: backend.importLocal(selectedFile)
    }
    StudioDialog {
        id:unpinDialog;title:"Снять закрепление Shorts?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel
        onAccepted:backend.unpin(win.unpinSourceId)
        StudioLabel{text:"Файл и исходные данные сохранятся. Материал больше не будет закреплён.";wrapMode:Text.WordWrap;width:330}
    }
    Menu{id:sourceActions
        MenuItem{text:"Анализ моментов";enabled:!!win.libraryMenuSource.id&&!!win.libraryMenuSource.local_path&&!["editor_audio","editor_image"].includes(win.libraryMenuSource.kind);onTriggered:win.sourceAnalysis(win.libraryMenuSource)}
        MenuItem{text:"Создать нарезку";enabled:!!win.libraryMenuSource.id&&!["editor_audio","editor_image"].includes(win.libraryMenuSource.kind)&&(win.libraryMenuSource.kind==="vod"||win.libraryMenuSource.status==="ready"&&!!win.libraryMenuSource.local_path);onTriggered:win.selectProductionSource(win.libraryMenuSource,null)}
        MenuItem{text:"Скачать VOD полностью";enabled:backend.connected&&!backend.busy&&win.libraryMenuSource.kind==="vod"&&!win.libraryMenuSource.local_path&&!win.sourceBusy(win.libraryMenuSource.id);onTriggered:backend.analysisJob("download",{source_id:win.libraryMenuSource.id})}
        MenuSeparator{}
        MenuItem{text:"Пакетная нарезка";enabled:!!win.libraryMenuSource.id&&!["editor_audio","editor_image"].includes(win.libraryMenuSource.kind)&&(win.libraryMenuSource.kind==="vod"||!!win.libraryMenuSource.local_path&&win.libraryMenuSource.duration>0);onTriggered:win.openBatchSource(win.libraryMenuSource.id)}
        MenuItem{text:"Сведения";onTriggered:sourceInfo.open()}
        MenuItem{text:win.libraryMenuSource.kind==="saved_short"?"Снять закрепление":"Удалить из медиатеки";enabled:backend.connected&&!backend.busy&&!!win.libraryMenuSource.id&&win.canRemoveSource(win.libraryMenuSource.id);onTriggered:{if(win.libraryMenuSource.kind==="saved_short"){win.unpinSourceId=win.libraryMenuSource.id;unpinDialog.open()}else{win.removeSourceId=win.libraryMenuSource.id;removeSourceDialog.open()}}}
    }
    StudioDialog{id:sourceInfo;title:"Сведения об исходнике";modal:true;standardButtons:Dialog.Ok;ColumnLayout{width:420;StudioLabel{Layout.fillWidth:true;wrapMode:Text.WordWrap;font.bold:true;text:win.libraryMenuSource.name||""}Hint{Layout.fillWidth:true;text:win.sourceMeta(win.libraryMenuSource)}Hint{Layout.fillWidth:true;text:"Статус: "+win.sourceStatus(win.libraryMenuSource)}TextArea{Layout.fillWidth:true;readOnly:true;selectByMouse:true;wrapMode:TextEdit.WrapAnywhere;text:win.libraryMenuSource.local_path||win.libraryMenuSource.original||win.libraryMenuSource.url||"Путь недоступен"}}}
    StudioDialog{id:removeSourceDialog;title:"Удалить исходник из медиатеки?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:if(win.canRemoveSource(win.removeSourceId))backend.deleteSource(win.removeSourceId);StudioLabel{width:360;wrapMode:Text.WordWrap;text:"Файл останется на диске. Другие сохранённые проекты, использующие этот исходник, могут потребовать повторного импорта."}}
    Menu{id:exportActions
        MenuItem{text:"Пакетная нарезка готового видео";enabled:backend.connected&&!backend.busy&&!!win.libraryMenuExport.id;onTriggered:win.openBatchResult(win.libraryMenuExport.id)}
        MenuItem{text:"Папка результата";enabled:!!win.libraryMenuExport.job_id&&backend.connected;onTriggered:backend.openFolder("job",win.libraryMenuExport.job_id)}
        MenuItem{text:"Сведения о файле";onTriggered:exportInfo.open()}
    }
    StudioDialog{id:exportInfo;title:"Сведения о результате";modal:true;standardButtons:Dialog.Ok;ColumnLayout{width:420;StudioLabel{Layout.fillWidth:true;font.bold:true;wrapMode:Text.WordWrap;text:win.libraryMenuExport.title||win.libraryMenuExport.name||""}Hint{Layout.fillWidth:true;text:win.resultMeta(win.libraryMenuExport)}TextArea{Layout.fillWidth:true;readOnly:true;selectByMouse:true;wrapMode:TextEdit.WrapAnywhere;text:win.libraryMenuExport.path||"Путь недоступен"}}}
    FileDialog{id:exportFileDialog;title:"Сохранить готовое видео";fileMode:FileDialog.SaveFile;nameFilters:["Видео MP4 (*.mp4)","Все файлы (*)"];defaultSuffix:"mp4";onAccepted:{if(win.exportTargetId)backend.copyExport(win.exportTargetId,selectedFile);win.exportTargetId=""}onRejected:win.exportTargetId=""}
    ProductionPlan {id:planDialog}
    StudioDialog{id:keysDialog;title:"Горячие клавиши";modal:true;standardButtons:Dialog.Ok;StudioLabel{width:350;wrapMode:Text.WordWrap;text:"Ctrl+O — открыть видео\nCtrl+G — перейти ко времени\nI и O — начало и конец\nShift+Delete — убрать выделенный фрагмент\nCtrl+K — разделить клип\nCtrl+E — сохранить видео\nCtrl+S — сохранить проект\nCtrl+Z / Ctrl+Y — отмена / повтор\nCtrl+D — дублировать выделение\nCtrl+C / Ctrl+X / Ctrl+V — копировать / вырезать / вставить клипы\nCtrl+A — выделить все клипы\nCtrl+клик — добавить / снять выделение\nShift+клик — диапазон на дорожке\nDelete — удалить выделение\nCtrl+B — приглушить 0,4 с\nEsc — снять выделение\nAlt+Left / Alt+Right — навигация\n← / → или J / L — кадр\nI / O — границы исходника\nПробел или K — воспроизведение и пауза\nF — увеличить или вернуть кадр\nCtrl+колесо — масштаб шкалы"}}
    Shortcut{sequence:"Ctrl+O";enabled:backend.connected&&!backend.busy;onActivated:win.page===2?editorTimeline.openImport():fileDialog.open()}
    Shortcut{sequences:["Left","J"];enabled:win.editorKeysAllowed();onActivated:win.stepMonitor(-1)}
    Shortcut{sequences:["Right","L"];enabled:win.editorKeysAllowed();onActivated:win.stepMonitor(1)}
    Shortcut{sequence:"I";enabled:win.editorKeysAllowed();onActivated:win.compositionMode?editorTimeline.markPoint(true,editorTimeline.cursor):win.markSource("in")}
    Shortcut{sequence:"O";enabled:win.editorKeysAllowed();onActivated:win.compositionMode?editorTimeline.markPoint(false,editorTimeline.cursor):win.markSource("out")}
    Shortcut{sequences:["Space","K"];autoRepeat:false;enabled:win.editorKeysAllowed();onActivated:win.playMonitor()}
    component CleanupButton: StudioButton {
        text:"Очистить всё…";glyph:""
        help:"Проверить старые задачи, видео и журналы перед удалением"
        enabled:backend.connected&&!backend.busy&&!backend.recording&&!editorTimeline.exportToken&&!editorTimeline.speechToken
        onClicked:historyDialog.start()
    }
    HistoryDialog{
        id:historyDialog
        onCleaned:{
            win.queueJobId=""
            win.collapsedProduction={}
            win.deleteJobId=""
            win.libraryMenuExport={}
            editorTimeline.finishedJob=""
            if(media){
                win.selectedShorts=[]
                if(win.previewExport){player.stop();win.previewId="";win.previewExport=false}
            }
        }
    }
    StudioDialog{id:deleteJobDialog;title:"Удалить работу и её файлы?";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel;onAccepted:backend.deleteProduction(win.deleteJobId);StudioLabel{width:350;wrapMode:Text.WordWrap;text:"Будут удалены результаты этой работы. Закреплённые Shorts сохраняются в общей медиатеке."}}
    StudioDialog {
        id:productionStyle;title:"Оформление Shorts";modal:true;standardButtons:Dialog.Ok|Dialog.Cancel
        property var draft:({})
        onOpened:{draft=Object.assign({},win.productionDesign);backend.refreshCaptionCatalog()}
        onAccepted:win.productionDesign=draft
        ColumnLayout {
            width:330
            StudioCombo {Layout.fillWidth:true;model:backend.captionPresets;textRole:"name";onActivated:if(backend.captionPresets[currentIndex])productionStyle.draft=backend.captionPresets[currentIndex].design}
            StudioCombo {Layout.fillWidth:true;model:backend.captionFonts;textRole:"name";currentIndex:Math.max(0,backend.captionFonts.findIndex(f=>f.id===(productionStyle.draft.font_id||"legacy")));onActivated:if(backend.captionFonts[currentIndex])productionStyle.draft=Object.assign({},productionStyle.draft,{font_id:backend.captionFonts[currentIndex].id})}
            RowLayout{StudioLabel{text:"Размер, %"} StudioSpinBox{from:50;to:150;value:Math.round(productionStyle.draft.size||100);onValueModified:productionStyle.draft=Object.assign({},productionStyle.draft,{size:value})}}
            RowLayout{Layout.fillWidth:true
                Rectangle{Layout.preferredWidth:135;Layout.preferredHeight:240;radius:6;color:"#171d28";clip:true
                    QtObject{id:sampleTimeline;property real cursor:0;property string captionAnchor:"sample";function timingSignature(){return "sample"}property var subtitles:({design:productionStyle.draft,cues:[{start:0,end:3,text:"Вот это\nсильный момент!",words:[{start:0,end:.65},{start:.65,end:1.35},{start:1.35,end:2.15},{start:2.15,end:3}]}]})}
                    Timer{interval:40;repeat:true;running:productionStyle.visible;onTriggered:sampleTimeline.cursor=(sampleTimeline.cursor+.04)%3.6}
                    CaptionOverlay{anchors.fill:parent;timeline:sampleTimeline}
                }
                ColumnLayout{Layout.fillWidth:true
                    GridLayout{Layout.fillWidth:true;columns:2
                        StudioLabel{text:"Стиль"}StudioCombo{Layout.fillWidth:true;model:["Обычный","Жирный","Подложка"];currentIndex:Math.max(0,["clean","bold","boxed"].indexOf(productionStyle.draft.style||"clean"));onActivated:productionStyle.draft=Object.assign({},productionStyle.draft,{style:["clean","bold","boxed"][currentIndex]})}
                        StudioLabel{text:"Положение"}StudioCombo{Layout.fillWidth:true;model:["Низ","Центр","Верх"];currentIndex:Math.max(0,["bottom","center","top"].indexOf(productionStyle.draft.position||"bottom"));onActivated:productionStyle.draft=Object.assign({},productionStyle.draft,{position:["bottom","center","top"][currentIndex]})}
                        StudioLabel{text:"Анимация"}StudioCombo{Layout.fillWidth:true;model:["Нет","Fade","Pop"];currentIndex:Math.max(0,["none","fade","pop"].indexOf(productionStyle.draft.animation||"none"));onActivated:productionStyle.draft=Object.assign({},productionStyle.draft,{animation:["none","fade","pop"][currentIndex]})}
                        StudioLabel{text:"Обводка, %"}StudioSpinBox{from:0;to:15;value:Math.round(productionStyle.draft.outline===undefined?6.5:productionStyle.draft.outline);onValueModified:productionStyle.draft=Object.assign({},productionStyle.draft,{outline:value})}
                        StudioLabel{text:"Тень, %"}StudioSpinBox{from:0;to:10;value:Math.round(productionStyle.draft.shadow||0);onValueModified:productionStyle.draft=Object.assign({},productionStyle.draft,{shadow:value})}
                        Repeater{model:[{key:"color",label:"Текст",fallback:"#ffffff"},{key:"accent",label:"Акцент",fallback:"#ffdb35"},{key:"outline_color",label:"Обводка",fallback:"#000000"}];delegate:RowLayout{required property var modelData;Layout.columnSpan:2;Layout.fillWidth:true;StudioLabel{text:modelData.label;Layout.fillWidth:true}StudioField{Layout.preferredWidth:100;text:productionStyle.draft[modelData.key]||modelData.fallback;maximumLength:7;validator:RegularExpressionValidator{regularExpression:/^#[0-9a-fA-F]{6}$/}
 onEditingFinished:if(acceptableInput){let patch={};patch[modelData.key]=text;productionStyle.draft=Object.assign({},productionStyle.draft,patch)}}}}
                    }
                    StudioCheckBox{text:"Подсветка слова";checked:!!productionStyle.draft.highlight;onClicked:productionStyle.draft=Object.assign({},productionStyle.draft,{highlight:checked})}
                }
            }
            Hint{text:"Предпросмотр стиля приблизительный. Итоговый текст рендерится FFmpeg.";Layout.fillWidth:true}
        }
    }
    CameraDialog {
        id: productionCamera
        requestOwner: "production"
        onCropConfirmed: function(key, crop) { win.productionCropKey = key; win.productionCrop = crop; webcam.checked = true }
    }
    FolderDialog { id: folderDialog; title: "Папка записей"; onAccepted: win.folderPath = backend.localFolder(selectedFolder) }
    Connections {
        target: backend
        function onStateChanged(){
            if(backend.connected){let available=new Set(backend.exports.filter(e=>e.kind==="short"&&!backend.savedIds.includes(e.id)).map(e=>e.id));win.selectedShorts=win.selectedShorts.filter(id=>available.has(id))}
            if(backend.connected&&!win.initialPrefs){win.initialPrefs=true;win.loadProfile()}
        }
        function onProductionPreferencesChanged(){win.prefsReceived=true;win.applyPreferences(backend.productionPreferences);win.applyDefaultsIfNeeded()}
        function onSettingsChanged(){win.applyDefaultsIfNeeded()}
        function onPreferencesUnavailable(reason){if(!win.profileReady)win.preferenceError=reason}
        function onProductionSubmitted(error){
            if(error){validation.text=error;return}
            validation.text=""
            win.productionFilter=0
            productionList.positionViewAtBeginning()
        }
        function onComponentsChanged(){if(win.preferredQwen){let n=qwen.find(win.preferredQwen);if(n>=0)qwen.currentIndex=n}}
        function onShortsSaved(ids) { win.selectedShorts = win.selectedShorts.filter(x => ids.indexOf(x) < 0) }
        function onBatchSourceReady(token,source,error){if(token!==win.batchRequestToken)return;win.batchRequestToken="";if(!error&&source.id)win.openBatchSource(source.id)}
        function onImported(sourceId) {
            if(win.page!==2){win.selectedId = sourceId;sourceMode.currentIndex = 1}
        }
    }
    component WindowControl: Button {
        id:wc
        property bool closeControl:false
        property string help:""
        implicitWidth:36;implicitHeight:30
        ToolTip.visible:hovered&&help!=="";ToolTip.delay:450;ToolTip.text:help
        background:Rectangle{radius:4;color:wc.down?(wc.closeControl?"#b42d38":(backend.lightTheme?"#c6cfdd":"#3f4651")):wc.hovered?(wc.closeControl?"#d9434e":(backend.lightTheme?"#dce4ef":"#333944")):"transparent"}
        contentItem:Text{text:wc.text;font.pixelSize:17;color:wc.closeControl&&wc.hovered?"#ffffff":win.palette.windowText;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter}
    }
    component WindowDrag: MouseArea {
        acceptedButtons:Qt.LeftButton
        onPressed:mouse=>win.startSystemMove()
        onDoubleClicked:win.toggleMaximized()
    }
    readonly property bool inEdit:page===2&&!batchMode&&!welcome
    property bool cinema:false
    readonly property bool enlarged:inEdit&&cinema
    readonly property bool wideRail: width>=1280 && !inEdit
    readonly property real railWidth:enlarged?0:wideRail?164:74
    readonly property string sectionName:["Нарезка","Медиатека","Монтаж","Очередь","Компоненты AI","Live Scout","Настройки","Анализ","Субтитры"][page]||""
    readonly property bool showFiles:editorMediaVisible&&(!editorInspectorVisible||width>=1210)&&!enlarged
    readonly property bool showInfo:editorInspectorVisible&&!enlarged
    function toggleCinema(){
        if(!inEdit)return
        timelineExpanded=false;cinema=!cinema;editorTimeline.forceActiveFocus()
    }
    function selectPage(k){
        if(k===2)batchMode=false
        if(k===0)showProduceStep(0)
        if(k===7)analysisTool=0
        navigate(k)
    }
    Shortcut{sequence:"F";enabled:win.inEdit&&win.editorKeysAllowed();onActivated:win.toggleCinema()}
    component HeaderIcon:StudioButton{
        iconOnly:true;quiet:true;implicitWidth:30;implicitHeight:30
    }
    header:Rectangle{
        height:win.inEdit?44:50;color:Theme.color("surface",backend.lightTheme)
        Rectangle{anchors.bottom:parent.bottom;width:parent.width;height:1;color:win.borderColor}
        RowLayout{
            anchors.fill:parent;anchors.leftMargin:14;anchors.rightMargin:4;spacing:4
            Rectangle{implicitWidth:26;implicitHeight:26;color:win.accent;radius:7
                Image{anchors.centerIn:parent;width:18;height:18;sourceSize.width:36;sourceSize.height:36;source:StudioStyle.iconUrl("split",Theme.color("accentText",backend.lightTheme))}
                WindowDrag{anchors.fill:parent}
            }
            StudioLabel{text:"Clipper";font.pixelSize:18; font.letterSpacing:-.45;font.weight:Font.Bold;Layout.leftMargin:3;Layout.rightMargin:win.wideRail?56:10;WindowDrag{anchors.fill:parent}}
            HeaderIcon{visible:win.width>=1090;text:"Назад";glyph:"left";help:"Назад · Alt+←";enabled:win.navIndex>0;onClicked:win.goHistory(-1)}
            HeaderIcon{visible:win.width>=1090;text:"Вперёд";glyph:"right";help:"Вперёд · Alt+→";enabled:win.navIndex<win.navHistory.length-1;onClicked:win.goHistory(1)}
            Rectangle{implicitWidth:1;implicitHeight:18;color:win.borderColor;Layout.leftMargin:4;Layout.rightMargin:8}
            StudioLabel{
                Layout.fillWidth:true;Layout.minimumWidth:32;elide:Text.ElideMiddle
                text:win.inEdit?((editorTimeline.tracks.find(t=>t.type==="video"&&t.clips.length)?.clips[0]?.title||"Проект")+(editorTimeline.dirty?"  •":"")):win.page===2&&win.batchMode?"Пакетная нарезка":win.sectionName
                color:win.inEdit?Theme.color("text",backend.lightTheme):win.muted;font.weight:Font.DemiBold
                WindowDrag{anchors.fill:parent}
                ToolTip.visible:projectHover.hovered&&win.inEdit;ToolTip.text:editorTimeline.dirty?"В проекте есть несохранённые изменения":"Проект";HoverHandler{id:projectHover}
            }
            Item{Layout.fillWidth:true;Layout.minimumWidth:12;Layout.fillHeight:true;WindowDrag{anchors.fill:parent}}
                ActionButton{id:activityButton;visible:win.activeTasks.length>0;enabled:win.activeTasks.length>0;text:enabled?(win.activeTasks[0].percent<0?"…":win.activeTasks[0].percent+"%"):"—";glyph:"activity";help:enabled?win.activeTasks[0].title+" · "+win.activeTasks[0].message:"Нет активных процессов";onClicked:win.openTask(win.activeTasks[0])}
                ActionButton{text:"+"+Math.max(0,win.activeTasks.length-1);visible:win.activeTasks.length>1;help:"Все активные процессы";onClicked:activityMenu.open()
                    Menu{id:activityMenu
                        Instantiator{model:win.activeTasks;delegate:MenuItem{required property var modelData;text:modelData.title+" · "+(modelData.percent<0?"…":modelData.percent+"%");onTriggered:win.openTask(modelData)}
                            onObjectAdded:(index,object)=>activityMenu.insertItem(index,object)
                            onObjectRemoved:(index,object)=>activityMenu.removeItem(object)}
                    }
                }
            HeaderIcon{objectName:"switchTheme";glyph:backend.lightTheme?"moon":"sun";text:"Тема";help:backend.lightTheme?"Тёмная тема":"Светлая тема";onClicked:backend.saveUiPreferences({theme:backend.lightTheme?"dark":"light"})}
            HeaderIcon{text:"Инструменты";glyph:"more";help:"Поиск Twitch, анализ, субтитры и пакетная нарезка";onClicked:toolsMenu.popup();Menu{id:toolsMenu
                        MenuItem{text:"Ручной поиск Twitch";onTriggered:{win.analysisTool=0;win.navigate(7)}}MenuItem{text:"Анализ моментов";onTriggered:{win.analysisTool=1;win.navigate(7)}}MenuItem{text:"Монологи и отбор";onTriggered:{win.analysisTool=2;win.navigate(7)}}MenuItem{text:"AI Director";onTriggered:{win.analysisTool=3;win.navigate(7)}}MenuItem{text:"Пакетная нарезка";onTriggered:{win.batchMode=true;win.navigate(2)}}MenuItem{text:"Субтитры готовых видео";onTriggered:win.navigate(8)}MenuItem{text:"Папка данных";enabled:backend.connected;onTriggered:backend.openFolder("data","")}}}
            HeaderIcon{visible:win.inEdit;text:"Клавиши";glyph:"keyboard";help:"Горячие клавиши";onClicked:keysDialog.open()}
            StudioButton{text:"Связь";visible:!backend.connected;onClicked:backend.refresh()}
            StudioButton{visible:win.inEdit;text:win.width>=1170?"Добавить файл":"Файл";glyph:"plus";enabled:backend.connected&&!backend.busy;onClicked:editorTimeline.openImport()}
            StudioButton{visible:win.page===2&&win.batchMode;text:"В монтаж";glyph:"back";onClicked:win.batchMode=false}
            HeaderIcon{visible:win.inEdit;objectName:"reopen";text:"Открыть проект";glyph:"folder";help:"Открыть проект";onClicked:editorTimeline.openSaved()}
            HeaderIcon{visible:win.inEdit;objectName:"saveEdit";text:"Сохранить проект";glyph:"save";help:"Сохранить проект · Ctrl+S";onClicked:editorTimeline.saveCurrent()}
            StudioButton{objectName:"saveVideo";visible:win.inEdit;text:"Экспорт";glyph:"export";primary:true;help:editorTimeline.cannotExport||"Сохранить видео · Ctrl+E";onClicked:editorTimeline.openExport()}
                ActionButton{visible:win.page===0||win.page===7;text:"Импорт";glyph:"plus";help:"Открыть файл · Ctrl+O";primary:win.page!==0;enabled:backend.connected&&!backend.busy;onClicked:win.page===2?editorTimeline.openImport():fileDialog.open()}
                Rectangle{Layout.preferredWidth:1;Layout.preferredHeight:24;color:win.borderColor}
                WindowControl{text:"−";help:"Свернуть";onClicked:win.showMinimized()}
                WindowControl{text:win.visibility===Window.Maximized?"❐":"□";help:win.visibility===Window.Maximized?"Восстановить":"Развернуть";onClicked:win.toggleMaximized()}
                WindowControl{text:"×";closeControl:true;help:"Закрыть";onClicked:win.close()}
        }
    }
    Rectangle{
        id:railBlock;visible:!win.enlarged
        width:win.railWidth;anchors.top:parent.top;anchors.bottom:parent.bottom
        color:Theme.color("surface",backend.lightTheme)
        Rectangle{width:1;anchors.right:parent.right;height:parent.height;color:win.borderColor}
        ToolShelf{
            id:places;prefix:"page";current:win.page;divideAt:3;standardHeight:win.wideRail?40:54
            anchors.fill:parent;anchors.leftMargin:win.wideRail?10:5;anchors.rightMargin:win.wideRail?10:6;anchors.topMargin:win.wideRail?24:10;anchors.bottomMargin:65
            entries:[{k:0,t:"Нарезка",i:"wand",h:"Создать Shorts и длинные видео"},{k:2,t:"Монтаж",i:"film"},{k:1,t:"Медиа",i:"media",h:"Медиатека и экспортированные видео"},
                {k:3,t:"Очередь",i:"list"},{k:7,t:"Анализ",i:"activity",h:"Найти моменты и монологи"},{k:8,t:win.wideRail?"Субтитры":"SRT",i:"text",h:"Субтитры готовых видео"},
                {k:5,t:"Эфир",i:"radio",h:"Live Scout"},{k:4,t:win.wideRail?"Модели AI":"AI",i:"cpu",h:"Компоненты AI"}]
            onInvoked:key=>win.selectPage(key)
        }
        ToolShelf{prefix:"prefs";standardHeight:win.wideRail?40:54;current:win.page;anchors.left:parent.left;anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:win.wideRail?10:5;height:66
            entries:[{k:6,t:"Настройки",i:"settings"}];onInvoked:key=>win.navigate(key)}
    }

    Timer {id:pageFadeTimer;interval:12;onTriggered:win.pageOpacity=1}
    Connections{target:win;function onPageChanged(){win.pageOpacity=.84;pageFadeTimer.restart();if(win.page===0)Qt.callLater(win.focusVod)}}

    StackLayout {
        opacity: win.pageOpacity
        Behavior on opacity { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        anchors.fill: parent
        anchors.margins:win.page===2||win.page===0?0:14
        anchors.leftMargin:win.railWidth+(win.page===2||win.page===0?0:14)
        currentIndex: win.page
        RowLayout {
            id: creation
            spacing: 0
            readonly property int workspaceWidth: win.width - win.railWidth
            readonly property int gutter: workspaceWidth < 1070 ? 16 : workspaceWidth < 1450 ? 28 : 40
            Rectangle {
                Layout.preferredWidth: Math.max(420, creation.workspaceWidth * .55)
                Layout.minimumWidth:420
                Layout.fillWidth: true; Layout.fillHeight: true
                color: win.color
                RowLayout {
                    id: createHeader
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                    anchors.margins: creation.gutter
                    Heading { text: "Новая нарезка"; font.pixelSize: win.toolsCompact ? 22 : 26; font.letterSpacing: -.55; Layout.fillWidth: true }
                    ActionButton { text: "Пакетная нарезка"; glyph: "layers"; quiet: true; onClicked: { win.batchMode=true; win.navigate(2) } }
                }
                RowLayout {
                    id: steps
                    anchors.top: createHeader.bottom; anchors.topMargin: 8
                    anchors.left: parent.left; anchors.right: parent.right; anchors.leftMargin: creation.gutter; anchors.rightMargin: creation.gutter
                    spacing: win.toolsCompact ? 16 : 24
                    Repeater {
                        model: ["Источник", "Формат", "Обработка"]
                        delegate: StudioTab {
                            required property int index
                            required property string modelData
                            objectName: "stage"+index; text: modelData
                            selected: index===win.produceTab
                            onClicked: win.showProduceStep(index)
                        }
                    }
                    Item { Layout.fillWidth: true }
                    HeaderIcon { objectName:"saveProfile"; text:"Сохранить"; glyph:"save"; help:"Запомнить настройки нарезки для следующего запуска"; enabled:backend.connected&&!backend.busy&&win.profileReady&&!win.reactions; onClicked:backend.saveProductionPreferences(win.profileOptions()) }
                }
                Rectangle { anchors.bottom: steps.bottom; anchors.left: steps.left; anchors.right: steps.right; height: 1; color: win.borderColor; z: -1 }
                ScrollView {
                    id:productionScroll
                    anchors.top:steps.bottom; anchors.bottom:stepFooter.top
                    anchors.left:parent.left; anchors.right:parent.right
                    anchors.leftMargin: creation.gutter; anchors.rightMargin: creation.gutter-14
                    anchors.topMargin: win.height<730 ? 12 : 20; anchors.bottomMargin: 8
                    rightPadding: 14; bottomPadding: 5
                    ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                    ScrollBar.vertical.policy:ScrollBar.AsNeeded
                    clip: true
                    contentWidth: availableWidth
                    ColumnLayout {
                        width: productionScroll.availableWidth
                        spacing: 12
                        RowLayout {
                            visible: win.produceTab!==0 && win.reactions
                            Layout.fillWidth: true
                            StudioLabel { text: win.mixed ? "Реакции и истории" : "Короткие реакции  ·  5–15 с"; color: win.accent; font.weight: Font.DemiBold; Layout.fillWidth: true }
                            ActionButton { text: "Обычный режим"; onClicked: win.selectRange(0) }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: win.height<760 ? 9 : 13; visible: win.produceTab===0
                            CutMonitor {
                                objectName: "quickFormat"
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.max(102,Math.min(246, creation.workspaceWidth*.20, (win.height-535)*.62))
                                property url wideThumbnail: win.framingThumbnail()
                                guideEnabled: String(wideThumbnail).length > 0
                                thumbnail: guideEnabled ? wideThumbnail :
                                    sourceMode.currentIndex===1 && sourceSelect.currentValue ? backend.thumbnailUrlAt(sourceSelect.currentValue,1) : ""
                                portrait: win.forShorts
                                contain: shortFraming.currentIndex===1
                                both: win.withLong && win.forShorts
                                flipped: mirror.checked
                                description: win.cutDescription
                                quality: resolution.currentText
                                onClicked: win.showProduceStep(1)
                            }
                            StudioCombo {
                                id:sourceMode;visible:false;model:["Twitch VOD","Медиатека","Папка записей"]
                                property var beforeFolder:null
                                onCurrentIndexChanged:{
                                    if(currentIndex===2){
                                        beforeFolder=[output.currentIndex,longMode.currentIndex]
                                        output.currentIndex=1;longMode.currentIndex=2
                                    }else if(beforeFolder){
                                        output.currentIndex=beforeFolder[0];longMode.currentIndex=beforeFolder[1];beforeFolder=null
                                    }
                                    if(win.uiReady&&currentIndex===0)Qt.callLater(win.focusVod)
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 6
                                Repeater {
                                    model:["Twitch VOD","Медиатека","Папка"]
                                    delegate: ActionButton {
                                        required property int index
                                        required property string modelData
                                        objectName: "inputMode"+index
                                        glyph: ["link","media","folder"][index]; text: modelData
                                        checked: sourceMode.currentIndex===index; quiet: true
                                        onClicked: { validation.text=""; sourceMode.currentIndex=index }
                                    }
                                }
                                Item { Layout.fillWidth: true }
                                HeaderIcon {
                                    visible: sourceMode.currentIndex===0 && vod.text.trim().length>0
                                    text: "В браузере"; glyph: "export"; help: "Проверить запись в браузере"; onClicked: win.openTwitch()
                                }
                            }
                            StudioField {
                                id:vod; objectName:"productionUrl"; Layout.fillWidth:true; Layout.minimumWidth:90
                                visible:sourceMode.currentIndex===0
                                implicitHeight:44; font.pixelSize:14; leftPadding:15
                                placeholderText:"Вставьте ссылку на запись Twitch"
                                help:"https://www.twitch.tv/videos/…   ·   Enter запускает нарезку"
                                selectByMouse:true
                                Accessible.name:"Ссылка Twitch VOD. Enter запускает нарезку"
                                onTextEdited:validation.text=""
                                onAccepted:win.runFromUrl()
                            }
                            ActionButton {
                                visible: sourceMode.currentIndex === 1
                                Layout.fillWidth: true
                                enabled: backend.connected && !backend.busy
                                text: "Добавить локальное видео"
                                onClicked: fileDialog.open()
                            }
                            StudioCombo {
                                id: sourceSelect
                                visible: sourceMode.currentIndex === 1
                                Layout.fillWidth: true
                                model: backend.sources.filter(s => s.kind === "vod" || (s.local_path && s.status === "ready" && s.kind !== "editor_audio" && s.kind !== "editor_image"))
                                textRole: "name"
                                valueRole: "id"
                                onActivated: win.selectedId = currentValue
                                onModelChanged: {
                                    let i = indexOfValue(win.selectedId)
                                    if (i >= 0) currentIndex = i
                                }
                            }
                            ActionButton { visible: sourceMode.currentIndex === 2; Layout.fillWidth: true; help:"Выбирает папку с локальными видеозаписями."; text: win.folderPath || "Выбрать папку записей"; onClicked: folderDialog.open() }
                            ActionButton{quiet:true;glyph:"crop";visible:sourceMode.currentIndex!==2;help:"Ограничивает анализ выбранным промежутком. Пустые поля означают, что будет обработана вся запись.";text:"Отрезок анализа  ·  "+(startTime.text||endTime.text?(startTime.text||"0")+" – "+(endTime.text||"конец"):"вся запись")+(win.rangeExpanded?"   −":"   +");onClicked:win.rangeExpanded=!win.rangeExpanded}
                            RowLayout {
                                visible: sourceMode.currentIndex !== 2 && win.rangeExpanded
                                StudioField { id: startTime; Layout.fillWidth: true; placeholderText: "Начало 00:00:00" }
                                StudioField { id: endTime; Layout.fillWidth: true; placeholderText: "Конец 00:00:00" }
                            }
                            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: win.borderColor }
                            RowLayout {
                                Layout.fillWidth: true
                                StudioLabel { text: "Параметры"; font.weight: Font.DemiBold; font.pixelSize: 16; Layout.fillWidth: true }
                                ActionButton { objectName:"quickProcess"; text:"Настроить"; quiet:true; glyph:"sliders"; onClicked:win.showProduceStep(2) }
                            }
                            StudioLabel {
                                objectName:"summaryProfile"; Layout.fillWidth:true; wrapMode:Text.WordWrap; color:win.muted; font.pixelSize:13
                                text: !win.profileReady ? "Загружаем настройки…" : (win.reactions?"Автоматически":analysis.currentText) +
                                    (win.forShorts&&captions.checked?"  ·  Субтитры":"") + (win.forShorts&&webcam.checked?"  ·  Камера":"") +
                                    (censor.checked?"  ·  Приглушение":"") + (win.forShorts&&!win.reactions&&pacing.checked?"  ·  Без пауз":"")
                            }
                            RowLayout {
                                visible: sourceMode.currentIndex!==2
                                Layout.fillWidth:true
                                spacing:6
                                ChoiceButton {
                                    text:"Профиль"; detail:"Мои настройки"; selected:!win.reactions
                                    onClicked:win.selectRange(0)
                                }
                                ChoiceButton {
                                    id:reactionSwitch; objectName:"reactionSwitch"
                                    text:"Реакции"; detail:"5–15 с"; selected:win.reactionMode
                                    Accessible.name:"Короткие реакции от пяти до пятнадцати секунд"
                                    onClicked:win.selectRange(win.reactionMode?0:1)
                                }
                                ChoiceButton {
                                    id:mixedSwitch; objectName:"mixedSwitch"
                                    text:"Реакции + истории"; detail:"Две длины за раз"; selected:win.mixed
                                    Accessible.name:"Реакции и истории за один анализ без Qwen"
                                    onClicked:win.selectRange(win.mixed?0:2)
                                }
                            }
                            Hint {
                                visible: win.reactions
                                Layout.fillWidth:true; wrapMode:Text.WordWrap
                                text:win.mixed ? "Один анализ без Qwen. Длину историй и видео 16:9 можно выбрать в «Формате»." :
                                                "Реплика и реакция без склейки и сокращения пауз. Профиль сохранится."
                            }
                            RowLayout {
                                Layout.fillWidth:true; visible:sourceMode.currentIndex!==2&&!win.reactions
                                StudioLabel{ text:"Пресет"; color:win.muted; Layout.rightMargin:8 }
                                StudioCombo {
                                    Layout.fillWidth:true;model:["Текущие параметры","Игровые Shorts","Разговорные Shorts","Выжимка VOD"]
                                    onActivated:{
                                        if(currentIndex===1)win.applyPreferences({output:"shorts",analysis:"auto",genre:"gaming",short_count:5,short_min_seconds:15,short_max_seconds:60,short_framing:"contain",short_subtitles:false,short_pacing:false})
                                        if(currentIndex===2)win.applyPreferences({output:"shorts",analysis:"speech",genre:"talk",short_count:5,short_min_seconds:15,short_max_seconds:60,short_framing:"contain",short_subtitles:true,short_pacing:true})
                                        if(currentIndex===3)win.applyPreferences({output:"long",long_mode:"digest",analysis:"speech",genre:"mixed",target_minutes:20})
                                        currentIndex=0
                                    }
                                }
                            }
                            }
                            ColumnLayout{
                                Layout.fillWidth:true;spacing:8;visible:win.produceTab===1
                                Heading{text:"Формат и длительность";font.pixelSize:17}
                            StudioCombo {id:output;visible:false;model:["Shorts · 9:16","Длинное видео · 16:9","Оба формата"];currentIndex:1;enabled:sourceMode.currentIndex!==2}
                            RowLayout{
                                Layout.fillWidth:true;spacing:6;visible:!win.reactions
                                Repeater{model:[{name:"Длинное видео",detail:"16:9 · нарезка",i:1},{name:"Shorts",detail:"9:16 · клипы",i:0},{name:"Оба формата",detail:"Видео + клипы",i:2}];delegate:ChoiceButton{required property var modelData;text:modelData.name;detail:modelData.detail;ratioStyle:modelData.i===1?1:modelData.i===0?2:3;selected:output.currentIndex===modelData.i;enabled:output.enabled||selected;onClicked:output.currentIndex=modelData.i}}
                            }
                            RowLayout {
                                visible: win.forShorts && !win.mixed
                                StudioLabel { text: "Количество Shorts" }
                                StudioSpinBox { id: count; from: 1; to: 200; value: 5; editable: true; help:"Можно запросить до 200 Shorts. Фактическое число зависит от найденных пригодных моментов." }
                            }
                            RowLayout {
                                visible: !win.reactions && win.forShorts
                                StudioLabel { text: "Длительность, сек." }
                                StudioSpinBox { id: minShort; from: 3; to: 600; value: 15; editable: true }
                                StudioLabel { text: "–" }
                                StudioSpinBox { id: maxShort; from: 3; to: 600; value: 60; editable: true }
                            }
                            RowLayout {
                                visible:win.mixed
                                StudioLabel {text:"Всего Shorts, до"}
                                StudioSpinBox {id:mixedCount; from:2; to:200; value:Math.max(2,count.value); editable:true}
                                Hint {text:"включая реакции"; Layout.fillWidth:true; wrapMode:Text.WordWrap}
                            }
                            RowLayout {
                                visible:win.mixed
                                StudioLabel {text:"Истории, сек."}
                                StudioSpinBox {id:storyMin; from:15; to:600; value:Math.max(15,minShort.value); editable:true}
                                StudioLabel {text:"–"}
                                StudioSpinBox {id:storyMax; from:storyMin.value; to:600; value:Math.max(storyMin.value,maxShort.value<15?60:maxShort.value); editable:true}
                            }
                            StudioCheckBox {
                                id:mixedLong; objectName:"mixedLong"; visible:win.mixed
                                text:"Также собрать длинное видео 16:9"; checked:output.currentIndex===2
                            }
                            Hint{visible:win.withLong;text:"Целевая длительность, мин."}
                            RowLayout {
                                Layout.fillWidth:true;visible:win.withLong
                                Repeater{model:[10,20,40];delegate:ChoiceButton{required property int modelData;text:modelData+" мин";selected:minutes.value===modelData;onClicked:minutes.value=modelData}}
                                StudioSpinBox{id:minutes;from:1;to:240;value:20;editable:true;Layout.preferredWidth:100}
                            }
                            StudioLabel { text: "Тип длинного монтажа"; visible: !win.reactions && output.currentIndex === 1; font.bold: true }
                            StudioCombo { id: longMode; Layout.fillWidth: true; visible: !win.reactions && output.currentIndex === 1; enabled: sourceMode.currentIndex !== 2; model: ["Лучшие моменты", "Умная выжимка всего стрима", "Разговорный монтаж"];currentIndex:1 }
                            RowLayout {
                                visible: !win.reactions && output.currentIndex === 1 && longMode.currentIndex === 2
                                StudioLabel { text: "Сохранить, %" }
                                StudioSpinBox { id: retain; from: 10; to: 100; value: 70; editable: true }
                                StudioCombo { id: focus; Layout.fillWidth: true; model: ["Речь", "Речь + игровые коллы"] }
                            }
                            Hint{text:"Кадрирование длинного видео";visible:win.withLong}
                            StudioCombo {id:longFraming;Layout.fillWidth:true;visible:win.withLong;model:["Вписать (размытый фон)","Заполнить"]}
                            StudioLabel {text:"Как поместить видео в Shorts · 9:16";visible:win.forShorts;font.bold:true}
                            ShortsFraming {
                                id:shortFraming;Layout.fillWidth:true;visible:win.forShorts
                                thumbnail:win.framingThumbnail()
                            }
                            RowLayout{Layout.fillWidth:true;StudioCheckBox{id:mirror;text:"Отзеркалить"}StudioCheckBox{id:gray;text:"Серый эффект"}StudioSpinBox{id:grayStrength;from:1;to:100;value:20;editable:true;visible:gray.checked}Hint{visible:gray.checked;text:"×0,1%"}}
                            }
                            ColumnLayout{
                                Layout.fillWidth:true;spacing:8;visible:win.produceTab===2
                                Heading{text:"Поиск и оформление";font.pixelSize:17}
                            RowLayout{
                                Layout.fillWidth:true
                                ColumnLayout{Layout.fillWidth:true;Hint{text:"Тип контента"}StudioCombo {id:genre;Layout.fillWidth:true;model:["Смешанный","Игры","Разговорный","Авто"]}}
                                ColumnLayout{Layout.fillWidth:true;visible:!win.reactions;Hint{text:"Метод"}StudioCombo {id:analysis;Layout.fillWidth:true;model:["Автоматически","Быстрый","Речь","Смысловой Qwen","Звук и кадры","Ключевые кадры"]}}
                            }
                            Hint{Layout.fillWidth:true;text:win.mixed?"Реакции 5–15 с и цельные истории без склеек. Для анализа речи нужен Whisper.":win.reactions?"Короткие клипы по 5–15 с. Поиск по речи при наличии Whisper, без Qwen.":analysis.currentIndex===0?"Авто учитывает речь, реакции и движение. Для анализа речи нужен Whisper.":analysis.currentIndex===3?"Whisper и Qwen: смысловая оценка речи.":"Используются сигналы выбранного метода анализа."}
                            StudioField { id: brief; Layout.fillWidth: true; visible: !win.reactions && analysis.currentIndex === 3; placeholderText: "Какие моменты искать (необязательно)"; maximumLength: 500 }
                            RowLayout {
                                StudioLabel { text: "Разрешение" }
                                StudioCombo { id: resolution; model: ["720p", "1080p"]; currentIndex: 1; Layout.fillWidth: true }
                            }
                            StudioCheckBox { id: captions; text: "Автоматические субтитры"; visible: win.forShorts }
                            ActionButton {text:"Стиль субтитров";visible:captions.visible&&captions.checked;onClicked:productionStyle.open()}
                            StudioCheckBox { id: pacing; text: "Убрать затянутые паузы"; visible: !win.reactions && win.forShorts }
                            StudioCheckBox { id: censor; text: "Приглушить ненормативную лексику" }
                            StudioCheckBox { id: webcam; text: "Вебкамера · автоматический поиск"; visible: win.forShorts }
                            Hint{Layout.fillWidth:true;visible:webcam.visible&&webcam.checked;text:win.productionCrop&&win.productionCropKey===win.cameraKey()?"Режим: точная ручная область.":"Режим: автоматический поиск лица и границ вебки по выборке кадров."}
                            RowLayout {
                                visible: win.forShorts && sourceMode.currentIndex !== 2 && webcam.checked
                                ActionButton {
                                    help:"Открывает кадр исходника. Протяни мышью прямоугольник вокруг веб-камеры и нажми OK. Координаты сохранятся для этой записи."
                                    glyph:"camera"
                                    text: win.productionCrop && win.productionCropKey === win.cameraKey() ? "Изменить область" : "Указать вручную"
                                    enabled: backend.connected && !backend.busy
                                    onClicked: {
                                        let key=win.cameraKey(), at=win.rangeValue(startTime.text)
                                        if (key === "vod:" || key === "source:" || !key || isNaN(at)) { validation.text="Выберите источник и корректный таймкод."; return }
                                        let hint=["auto","top-left","top-right","bottom-left","bottom-right","middle-left","middle-right","top-center","bottom-center"][webcamPosition.currentIndex]
                                        productionCamera.start(key, sourceMode.currentIndex===0?{url:vod.text.trim()}:{source_id:sourceSelect.currentValue}, at||0, hint, win.productionCropKey===key?win.productionCrop:null)
                                    }
                                }
                                ActionButton { text:"Автопоиск";help:"Удаляет ручную рамку и возвращает автоматическое определение веб-камеры.";glyph:"wand";primary:!(win.productionCrop&&win.productionCropKey===win.cameraKey());onClicked:{win.productionCrop=null;win.productionCropKey=""} }
                            }
                            GridLayout{Layout.fillWidth:true;columns:2;visible:win.forShorts&&webcam.checked
                                StudioLabel{text:"Область поиска"}
                                StudioCombo{id:webcamPosition;Layout.fillWidth:true;model:["Авто","Верх слева","Верх справа","Низ слева","Низ справа","Середина слева","Середина справа","Верх центр","Низ центр"]}
                                StudioLabel{text:"Размер вебки, %";visible:!split.checked}
                                StudioSpinBox{id:webcamSize;from:15;to:90;value:78;visible:!split.checked;editable:true}
                            }
                            StudioCheckBox { id: split; text: "Split Screen: вебка сверху"; visible: win.forShorts&&webcam.checked }
                            ActionButton { help:"Показывает расширенные параметры качества, кодировщика и AI-моделей."; text: win.advanced ? "Скрыть дополнительные настройки" : "Дополнительные настройки"; Layout.fillWidth: true; onClicked: win.advanced = !win.advanced }
                            GridLayout {
                                columns: 2; Layout.fillWidth: true; visible: win.advanced
                                StudioLabel { text: "Качество" }
                                StudioCombo { id: quality; Layout.fillWidth: true; model: ["Быстро", "Баланс", "Высокое"]; currentIndex: 1 }
                                StudioLabel { text: "Кодировщик" }
                                StudioCombo { id: encoder; Layout.fillWidth: true; model: ["Авто", "CPU", "AMD AMF", "NVIDIA NVENC", "Intel QSV"] }
                                Hint { Layout.columnSpan: 2; Layout.fillWidth: true; text: "Авто: при наличии AMD Radeon выбирается AMD AMF. Если AMF недоступен, будет CPU, а не проверка NVIDIA. Панели управления видеокартами не запускаются." }
                                StudioLabel { text: "Whisper" }
                                StudioCombo { id: whisper; Layout.fillWidth: true; model: ["Авто", "tiny", "base", "small", "medium"]; help: currentText==="Авто"?"Автовыбор: Medium, если скачана; иначе Small, Base или Tiny.":({"tiny":"Tiny · 39 млн параметров · около 75 МБ. Самая быстрая, но наименее точная.","base":"Base · 74 млн · около 145 МБ. Базовое качество распознавания.","small":"Small · 244 млн · около 484 МБ. Баланс скорости и точности.","medium":"Medium · 769 млн · около 1,53 ГБ. Выше точность, но дольше обработка."})[currentText]||"" }
                                StudioLabel { visible:!win.reactions; text: "Qwen" }
                                StudioCombo { id: qwen; visible:!win.reactions; Layout.fillWidth: true; model: ["Авто"].concat((backend.components.qwen_models || []).filter(n=>typeof n==="string"&&/^qwen[a-z0-9_.:-]*$/i.test(n))); onActivated:win.preferredQwen=currentIndex>0?currentText:"" }
                                StudioLabel { text: "Минимальный балл" }
                                StudioSpinBox { id: score; from: 0; to: 100; value: 15; editable: true }
                                StudioCheckBox { id: trimWebcam; text: "Убрать полосы вебки"; checked: true; Layout.columnSpan: 2; visible: win.forShorts && webcam.checked }
                                StudioCheckBox {
                                    id: combine
                                    text: "Объединять части одной истории"
                                    checked: false
                                    Layout.columnSpan: 2
                                    visible: !win.reactions && win.forShorts
                                }
                                StudioCheckBox { id: textCensor; text: "Цензура текста субтитров"; checked: true; Layout.columnSpan: 2 }
                                StudioCheckBox { id: refreshAnalysis; text: "Повторить анализ без кеша"; Layout.columnSpan: 2 }
                            }
                            }
                        }
                    }
                    ColumnLayout{
                        id:stepFooter;anchors.bottom:parent.bottom;anchors.left:parent.left;anchors.right:parent.right;anchors.margins:creation.gutter; anchors.bottomMargin:Math.min(20,creation.gutter)
                        RowLayout{
                            visible:!!win.preferenceError&&!win.profileReady;Layout.fillWidth:true
                            Hint{Layout.fillWidth:true;text:"Не удалось загрузить параметры. "+win.preferenceError;maximumLineCount:2;elide:Text.ElideRight}
                            ActionButton{text:"Повторить";onClicked:win.loadProfile()}
                        }
                        Hint{id:validation;objectName:"productionError";Layout.fillWidth:true;visible:text.length>0;color:Theme.color("warning",backend.lightTheme);text:"";maximumLineCount:3;elide:Text.ElideRight}
                        RowLayout{
                            Layout.fillWidth:true
                            ActionButton{visible:win.produceTab>0;text:"Назад";glyph:"back";onClicked:win.showProduceStep(win.produceTab-1)}
                            ActionButton{objectName:"nextStage";visible:win.produceTab<2;text:win.produceTab===0?"Формат":"Обработка";glyph:"sliders";implicitHeight:40;onClicked:win.showProduceStep(win.produceTab+1)}
                            ActionButton{
                                objectName:"quickProduce"; visible:win.produceTab<2; Layout.fillWidth:true; implicitHeight:40
                                text:backend.busy?"Запрос…":win.produceTab===0&&sourceMode.currentIndex===0?"Собрать нарезку    ↵":"Собрать нарезку"
                                font.pixelSize:14; glyph:""; primary:true; enabled:launchProduction.enabled
                                help:"Запустить с текущими параметрами · Enter в поле ссылки"; onClicked:launchProduction.clicked()
                            }

                            ActionButton {
                                visible:win.produceTab===2;Layout.fillWidth:true;implicitHeight:40;font.pixelSize:14
                                help:"Запускает полный цикл: анализ исходника, поиск и отбор эпизодов, монтаж, обработку звука и экспорт готовых файлов."
                                id:launchProduction
                                primary: true
                                text: backend.busy ? "Выполняется запрос…" : "Собрать нарезку"
                                enabled: backend.connected && !backend.busy && win.profileReady
                                onClicked: {
                                    validation.text = ""
                                    let a = sourceMode.currentIndex === 2 ? null : win.rangeValue(startTime.text), b = sourceMode.currentIndex === 2 ? null : win.rangeValue(endTime.text)
                                    if (isNaN(a) || isNaN(b) || (b !== null && b - (a || 0) < 3)) {
                                        validation.text = "Проверьте диапазон анализа."; return
                                    }
                                    if (!win.reactions && output.currentIndex !== 1 && minShort.value > maxShort.value) {
                                        validation.text = "Минимум больше максимума."; return
                                    }
                                    let p = win.launchOptions()
                                    if (p.webcam_mode !== "off" && win.productionCrop && win.productionCropKey === win.cameraKey()) p.webcam_crop = win.productionCrop
                                    if (whisper.currentIndex > 0) p.whisper_model = whisper.currentText
                                    if (!win.reactions && qwen.currentIndex > 0) p.ollama_model = qwen.currentText
                                    if (a !== null) p.range_start_seconds = a
                                    if (b !== null) p.range_end_seconds = b
                                    if (sourceMode.currentIndex === 0) {
                                        if (!vod.text.trim()) { validation.text = "Добавьте ссылку Twitch."; return }
                                    if (!/^https:\/\/(?:(?:www|m)\.)?twitch\.tv\/(?:videos\/|[a-z0-9_]+\/v\/)\d+\/*(?:\?[^#]*)?$/i.test(vod.text.trim())) {
                                        validation.text="Нужна ссылка на запись Twitch вида https://www.twitch.tv/videos/123456789."
                                        return
                                    }
                                    p.url = vod.text.trim()
                                    } else if (sourceMode.currentIndex === 2) {
                                        if (!win.folderPath) { validation.text = "Выберите папку."; return }
                                        p.folder_path = win.folderPath
                                    } else {
                                        if (!sourceSelect.currentValue) { validation.text = "Выберите видео из медиатеки."; return }
                                        p.source_id = sourceSelect.currentValue
                                    }
                                    backend.produce(p,win.reactions ? ({}) : win.profileOptions())
                                }
                            }
                        }
                    }
                }
            Rectangle {
                Layout.preferredWidth: Math.max(420, creation.workspaceWidth * .45)
                Layout.minimumWidth: 420
                Layout.fillWidth: true; Layout.fillHeight: true
                color: win.panel
                Rectangle{height:parent.height;width:1;color:win.borderColor}
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: creation.gutter; spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Heading{text:"Результаты";font.pixelSize:win.toolsCompact?21:23; font.letterSpacing:-.45; Layout.fillWidth:true}
                        HeaderIcon{text:"Папка видео";glyph:"folder";enabled:backend.connected;onClicked:backend.openFolder("exports","")}
                        ActionButton{text:"Очередь";quiet:true;onClicked:win.navigate(3)}
                    }
                    RowLayout {
                        id:resultFilters; Layout.fillWidth:true; spacing:width<440?12:22
                        Repeater {
                            model:["Все","В работе","Готово"]
                            delegate: StudioTab {
                                required property int index
                                required property string modelData
                                selected:win.productionFilter===index; text:modelData
                                counter: String(index===0 ? win.productionJobs.length : win.productionJobs.filter(j=>index===1?["running","queued"].includes(j.status):j.status==="completed").length)
                                onClicked:win.productionFilter=index
                            }
                        }
                        Item { Layout.fillWidth:true }
                        RowLayout {
                            spacing:3
                            HeaderIcon {
                                objectName:"listMode"; text:"Список"; glyph:"list"; checked:!win.galleryMode
                                help:"Показать задачи и файлы списком"
                                onClicked:win.galleryMode=false
                            }
                            ActionButton {
                                objectName:"galleryMode"; text:"Галерея"; glyph:"media"; checked:win.galleryMode
                                iconOnly:resultFilters.width<420
                                quiet:true; help:"Галерея клипов с предпросмотром при наведении"
                                onClicked:win.galleryMode=true
                            }
                        }
                    }
                    Rectangle { Layout.fillWidth:true; implicitHeight:1; color:win.borderColor; Layout.topMargin:-10 }
                    Item {
                        Layout.fillWidth:true; Layout.fillHeight:true; visible:win.visibleJobs.length===0
                        ColumnLayout {
                            anchors.centerIn: parent; width: Math.min(350,parent.width-24); spacing:9
                            Item {
                                Layout.alignment:Qt.AlignHCenter; Layout.bottomMargin:12; implicitWidth:290; implicitHeight:104
                                Repeater {
                                    model: 59
                                    delegate: Rectangle {
                                        required property int index
                                        anchors.verticalCenter:parent.verticalCenter; x: index*5; width:3
                                        height: 3 + (1-Math.abs(index-29)/30)*Math.abs(Math.sin(index*1.63)+Math.cos(index*.41))*34
                                        radius:2; color: index>=18&&index<39 ? win.accent : win.muted
                                        opacity:index>=18&&index<39 ? .88 : .28
                                    }
                                }
                                Rectangle {
                                    x:84; y:9; width:116; height:86; radius:8
                                    color:Qt.rgba(win.accent.r,win.accent.g,win.accent.b,.08)
                                    border.color:win.accent
                                    Repeater {
                                        model:2
                                        delegate:Rectangle {
                                            required property int index
                                            x:index?112:-3; y:28; width:7; height:30; radius:3; color:win.accent
                                        }
                                    }
                                }
                            }
                            StudioLabel {
                                Layout.alignment:Qt.AlignHCenter; font.pixelSize:19; font.weight:Font.DemiBold
                                text:win.productionFilter===1?"Нет активных задач":win.productionFilter===2?"Пока нет готовых видео":"Здесь появятся клипы"
                            }
                            Hint {
                                Layout.fillWidth:true; horizontalAlignment:Text.AlignHCenter
                                text:win.productionFilter!==0?"Переключитесь на все задачи, чтобы увидеть остальные работы.":
                                    "После запуска здесь можно следить за прогрессом, открыть клип в монтаже или сохранить его."
                            }
                            ActionButton { Layout.alignment:Qt.AlignHCenter; visible:win.productionFilter!==0; text:"Все задачи"; onClicked:win.productionFilter=0 }
                        }
                    }
                    // Pending jobs and errors are still accessible before a batch has any ready clips.
                    ListView {
                        id:productionList; objectName:"productionResults"
                        Layout.fillWidth:true; Layout.fillHeight:true; clip:true; spacing:10
                        ScrollBar.vertical:ScrollBar{policy:ScrollBar.AlwaysOn;interactive:true}
                        model:win.visibleJobs
                        visible:win.visibleJobs.length>0 && (!win.galleryMode || resultGallery.count===0)
                        delegate:ProductionJobCard{width:ListView.view.width-13}
                    }
                    ResultGallery {
                        id:resultGallery; objectName:"resultGallery"
                        Layout.fillWidth:true; Layout.fillHeight:true
                        studio:win; review:trimReview; jobs:win.visibleJobs; filterIndex:win.productionFilter
                        visible:win.galleryMode && resultGallery.count>0 && resultGallery.jobs.length>0
                        onMoreRequested: clip => {win.libraryMenuExport=clip;exportActions.popup()}
                    }
                    ResultReview {
                        id:trimReview; studio:win
                        onApplyRange: (id,start,end) => {
                            if(editorTimeline.recoveryPending) {
                                trimReview.warning="Восстановите или отклоните черновик в монтаже."
                                return
                            }
                            win.prepareEditor()
                            player.pause()
                            composition.stop()
                            win.compositionMode=true
                            editorTimeline.requestResult(id,true,{start:start,end:end})
                            trimReview.close()
                        }
                    }
                    RowLayout {
                        Layout.fillWidth:true
                        ActionButton { text:"Открыть медиатеку"; glyph:"media"; quiet:true; onClicked:win.navigate(1) }
                        Item { Layout.fillWidth:true }
                        CleanupButton{objectName:"clearProduction"; quiet:true}
                    }
                }
            }
        }
        Rectangle {
            color:"transparent"
            ColumnLayout {
                anchors.fill:parent;spacing:10
                RowLayout {
                    Heading { text: "Медиатека" }
                    Item { Layout.fillWidth: true }
                    CleanupButton{objectName:"clearLibrary"}
                    ActionButton{text:"Добавить Twitch VOD";onClicked:{win.analysisTool=0;win.navigate(7)}}
                    ActionButton { text: "Импорт видео"; primary: true; enabled: backend.connected && !backend.busy; onClicked: fileDialog.open() }
                }
                RowLayout{Layout.fillWidth:true
                    Repeater{model:["Всё","Исходники  "+win.librarySources.length,"Экспорт  "+win.filteredExports.length];delegate:ChoiceButton{required property int index;required property string modelData;Layout.maximumWidth:165;text:modelData;selected:win.libraryMode===index;onClicked:win.libraryMode=index}}
                    Item{Layout.fillWidth:true}
                }
                SplitView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Rectangle {
                        visible:win.libraryMode!==2
                        color:win.panel;radius:9
                        SplitView.fillWidth:win.libraryMode!==2;SplitView.minimumWidth:355
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 12
                            RowLayout{Layout.fillWidth:true;StudioLabel{text:"Исходники · "+win.librarySources.length; font.bold:true;Layout.fillWidth:true}StudioCombo{model:["Все типы","Локальные","Twitch VOD"];currentIndex:win.libraryFilter;onActivated:win.libraryFilter=currentIndex}}
                            StudioField{Layout.fillWidth:true;placeholderText:"Поиск по имени";text:win.librarySearch;onTextEdited:win.librarySearch=text}
                            Hint{Layout.fillWidth:true;visible:win.librarySources.length===0;text:backend.sources.length?"Нет материалов по фильтру":"Добавьте Twitch VOD или локальный файл."}
                                GridView{
                                    id:sourceGrid;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;model:win.librarySources
                                    cellWidth:(width-12)/Math.max(1,Math.floor((width-12)/292));cellHeight:218
                                    ScrollBar.vertical:ScrollBar{policy:ScrollBar.AsNeeded}
                                delegate: Rectangle {
                                    required property var modelData
                                    id:sourceCard
                                        width:Math.max(1,sourceGrid.cellWidth-8);height:sourceGrid.cellHeight-8;radius:8
                                        color:Theme.color(cardHover.hovered?"hover":"raised",backend.lightTheme)
                                        HoverHandler{id:cardHover}
                                        ColumnLayout{anchors.fill:parent;anchors.margins:6;spacing:4
                                            Rectangle{Layout.fillWidth:true;Layout.preferredHeight:111;radius:5;color:"#101117";clip:true
                                                Image{id:sourceThumb;anchors.fill:parent;source:!!sourceCard.modelData.local_path&&sourceCard.modelData.kind!=="editor_audio"?backend.thumbnailUrlAt(sourceCard.modelData.id,1):"";fillMode:Image.PreserveAspectCrop;asynchronous:true;cache:true;visible:status===Image.Ready}
                                                Image{anchors.centerIn:parent;width:25;height:25;source:win.iconUrl(sourceCard.modelData.kind==="editor_audio"?"audio":"film","#a1a9b5");visible:sourceThumb.status!==Image.Ready}
                                                MouseArea{anchors.fill:parent;enabled:backend.connected&&!backend.busy&&!!sourceCard.modelData.local_path&&(sourceCard.modelData.duration>0||sourceCard.modelData.kind==="editor_image");cursorShape:Qt.PointingHandCursor;onClicked:win.openLibrarySource(sourceCard.modelData);ToolTip.visible:containsMouse;hoverEnabled:true;ToolTip.text:"Открыть в монтаже";ToolTip.delay:420}
                                            }
                                            RowLayout{Layout.fillWidth:true
                                            ColumnLayout{Layout.fillWidth:true;spacing:2;StudioLabel{text:sourceCard.modelData.name||sourceCard.modelData.id;Layout.fillWidth:true;elide:Text.ElideRight;font.bold:true}Hint{text:win.sourceMeta(sourceCard.modelData);Layout.fillWidth:true;elide:Text.ElideRight}}
                                            StudioLabel{text:win.sourceStatus(sourceCard.modelData);font.pixelSize:11;color:sourceCard.modelData.status==="ready"?(Theme.color("success",backend.lightTheme)):win.muted}
                                        }
                                        RowLayout{Layout.fillWidth:true;spacing:4
                                            ActionButton{text:"В монтаж";glyph:"play";enabled:backend.connected&&!backend.busy&&!!sourceCard.modelData.local_path&&(sourceCard.modelData.duration>0||sourceCard.modelData.kind==="editor_image");onClicked:win.openLibrarySource(sourceCard.modelData)}
                                            ActionButton{text:sourceCard.modelData.local_path?"Анализ":"Нарезка";glyph:"wand";visible:!["editor_audio","editor_image"].includes(sourceCard.modelData.kind);enabled:backend.connected&&!backend.busy&&(!!sourceCard.modelData.local_path||sourceCard.modelData.kind==="vod");onClicked:sourceCard.modelData.local_path?win.sourceAnalysis(sourceCard.modelData):win.selectProductionSource(sourceCard.modelData,null)}
                                            Item{Layout.fillWidth:true}
                                            ActionButton{text:"⋯";help:"Действия с исходником";onClicked:{win.libraryMenuSource=sourceCard.modelData;sourceActions.popup()}}
                                        }
                                    }
                                    TapHandler{acceptedButtons:Qt.RightButton;onTapped:{win.libraryMenuSource=sourceCard.modelData;sourceActions.popup()}}
                                }
                            }
                        }
                    }
                    Rectangle {
                        visible:win.libraryMode!==1
                        color:win.panel;radius:9
                        SplitView.fillWidth:win.libraryMode===2
                        SplitView.preferredWidth:Math.min(win.width*.44,610);SplitView.minimumWidth:400
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 12
                            RowLayout {
                                StudioLabel { text: "Экспортированные видео"; font.bold: true; Layout.fillWidth: true }
                                ActionButton { text: "Сохранить (" + win.selectedShorts.length + ")"; primary: true; enabled: backend.connected && !backend.busy && win.selectedShorts.length > 0; onClicked: backend.saveShorts(win.selectedShorts) }
                            }
                            RowLayout{Layout.fillWidth:true;StudioField{Layout.fillWidth:true;placeholderText:"Найти результат";text:win.exportSearch;onTextEdited:win.exportSearch=text}StudioCombo{model:["Все","Shorts","Видео","Сохранённые"];currentIndex:win.exportFilter;onActivated:win.exportFilter=currentIndex}}
                            Hint{Layout.fillWidth:true;visible:win.filteredExports.length===0;text:backend.exports.length?"Нет результатов по фильтру":"Экспортированные видео появятся здесь."}
                            StableList {
                                id:exportList;objectName:"exportList"
                                Layout.fillWidth:true;Layout.fillHeight:true
                                rows:win.filteredExports;query:win.exportFilter+"|"+win.exportSearch.trim()
                                rowHeight:136;spacing:6
                                delegate:ExportCard{width:exportList.cardWidth}
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            color:Theme.color("window",backend.lightTheme)
            DropArea {
                id:dropVideo;anchors.fill:parent;z:100;enabled:win.page===2&&!win.batchMode
                onEntered:drag=>{drag.accepted=drag.hasUrls&&drag.urls.length===1}
                onDropped:drop=>{if(drop.hasUrls&&drop.urls.length===1){win.openLocal(drop.urls[0]);drop.acceptProposedAction()}}
                Rectangle{anchors.fill:parent;visible:dropVideo.containsDrag;radius:12;color:"#301b9977";border.color:win.accent;border.width:2}
            }
            StartDesk{visible:win.welcome;anchors.fill:parent;timeline:editorTimeline;workspace:win}
            ColumnLayout {
                visible:!win.welcome
                anchors.fill:parent;anchors.margins:win.batchMode?14:0;spacing:0
                BatchPage{id:batchPage;active:win.page===2&&win.batchMode;visible:win.batchMode;Layout.fillWidth:true;Layout.fillHeight:true;onBackToEditor:win.batchMode=false}
                RowLayout {
                    id:monitorBar
                    Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumHeight:95;visible:!win.timelineExpanded&&!win.batchMode
                    spacing:0
                    Rectangle {
                        visible:win.showFiles;Layout.preferredWidth:Math.min(win.mediaWidth,win.width*.30);Layout.minimumWidth:170;Layout.fillHeight:true;color:(Theme.color("surface",backend.lightTheme))
                        ColumnLayout{anchors.fill:parent;anchors.margins:8;spacing:8
                            RowLayout{StudioLabel{text:"Материалы";font.pixelSize:15;font.weight:Font.DemiBold;Layout.fillWidth:true}HeaderIcon{text:"Импорт";glyph:"plus";enabled:backend.connected&&!backend.busy;onClicked:editorTimeline.openImport()}}
                            RowLayout{Layout.fillWidth:true;spacing:16;StudioTab{text:"Файлы";selected:win.mediaTab===0;onClicked:win.mediaTab=0}StudioTab{text:"Моменты";selected:win.mediaTab===1;onClicked:{win.mediaTab=1;if(win.momentSource)backend.loadMoments(win.momentSource)}}Item{Layout.fillWidth:true}}
                            StudioField {visible:win.mediaTab===0;Layout.fillWidth:true;placeholderText:"Найти материал";onTextChanged:win.mediaSearch=text}
                            StudioCombo {visible:win.mediaTab===1;Layout.fillWidth:true;model:backend.sources.filter(s=>s.kind!=="editor_audio"&&s.kind!=="editor_image");textRole:"name";valueRole:"id";onCurrentValueChanged:{win.momentSource=String(currentValue||"");if(win.mediaTab===1&&win.momentSource)backend.loadMoments(win.momentSource)}}
                            ListView{visible:win.mediaTab===0;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:4;model:backend.sources.filter(s=>s.local_path&&s.duration>0&&String(s.name||"").toLowerCase().includes(win.mediaSearch.toLowerCase()))
                                delegate:Rectangle{
                                    id:mediaTile
                                    required property var modelData
                                    width:ListView.view.width
                                    height:Math.round(Math.min(width*9/16,128))+38
                                    color:"transparent"
                                    Button {
                                        id:dragTitle; anchors.left:parent.left; anchors.right:parent.right; anchors.top:parent.top
                                        height:parent.height-38; padding:0; clip:true; hoverEnabled:true
                                        text:mediaTile.modelData.name||mediaTile.modelData.id
                                        Accessible.name:"Посмотреть исходник "+text
                                        onClicked:win.showPreview(mediaTile.modelData.id,text,false)
                                        Drag.active:mediaDrag.active; Drag.dragType:Drag.Automatic; Drag.supportedActions:Qt.CopyAction
                                        Drag.mimeData:{"application/x-clipper-source-id":String(mediaTile.modelData.id)}
                                        DragHandler{id:mediaDrag;target:null}
                                        ToolTip.visible:hovered&&!mediaDrag.active;ToolTip.delay:450
                                        ToolTip.text:"Открыть в плеере или перетащить материал на дорожку"
                                        background:Rectangle { color:"#090b10" }
                                        contentItem: Item {
                                            Image {
                                                anchors.fill:parent
                                                source:mediaTile.modelData.kind==="editor_audio"?"":backend.thumbnailUrl(mediaTile.modelData.id)
                                                fillMode:Image.PreserveAspectFit; asynchronous:true; cache:true
                                            }
                                            Rectangle {
                                                anchors.fill:parent; color:dragTitle.hovered?"#26000000":"transparent"
                                                border.width:2; border.color:dragTitle.visualFocus||dragTitle.hovered||win.previewId===mediaTile.modelData.id?win.accent:"transparent"
                                            }
                                            Image {
                                                visible:dragTitle.hovered||mediaTile.modelData.kind==="editor_audio"; anchors.centerIn:parent
                                                width:22;height:22; source:win.iconUrl(mediaTile.modelData.kind==="editor_audio"?"audio":"play","#ffffff")
                                            }
                                            Rectangle {
                                                anchors.right:parent.right; anchors.bottom:parent.bottom; anchors.margins:6; radius:3
                                                width:stamp.implicitWidth+10;height:18;color:"#bf050a0d"
                                                StudioLabel{id:stamp; anchors.centerIn:parent; color:"white"; font.pixelSize:11; text:win.timecode(mediaTile.modelData.duration*1000)}
                                            }
                                        }
                                    }
                                    RowLayout {
                                        anchors.top:dragTitle.bottom; anchors.left:parent.left; anchors.right:parent.right; anchors.topMargin:3
                                        StudioLabel { Layout.fillWidth:true; text:dragTitle.text; elide:Text.ElideMiddle }
                                        HeaderIcon { text:"Добавить в монтаж"; glyph:"plus"; help:text; enabled:!!mediaTile.modelData.local_path&&mediaTile.modelData.duration>0;onClicked:editorTimeline.addSource(mediaTile.modelData,false) }
                                    }
                                }
                            }
                            ListView{visible:win.mediaTab===1;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:4;model:backend.moments
                                delegate:Rectangle{required property var modelData;width:ListView.view.width;height:88;radius:4;color:(Theme.color("raised",backend.lightTheme))
                                    ColumnLayout{anchors.fill:parent;anchors.margins:5
                                        StudioLabel{Layout.fillWidth:true;text:modelData.title||"Момент";elide:Text.ElideRight}
                                        Hint{text:win.timecode(modelData.start*1000)+" – "+win.timecode(modelData.end*1000)+" · "+Math.round(modelData.score||0)}
                                        RowLayout{ActionButton{text:"Добавить в монтаж";glyph:"play";enabled:!!editorTimeline.source(win.momentSource)&&!!editorTimeline.source(win.momentSource).local_path;onClicked:editorTimeline.addSegment(editorTimeline.source(win.momentSource),modelData.start,modelData.end)}}
                                    }
                                }
                            }
                            Hint{Layout.fillWidth:true;visible:win.mediaTab===1&&backend.moments.length===0;text:"Найденные при анализе эпизоды появятся здесь. Выберите проанализированный источник."}
                            Hint{Layout.fillWidth:true;visible:win.mediaTab===0;text:backend.sources.length?"Выберите файл для просмотра или перетащите на шкалу.":"Нет файлов. Импортируйте видео, чтобы начать монтаж."}
                            ActionButton{Layout.fillWidth:true;text:"Медиатека";onClicked:win.navigate(1)}
                        }
                    }
                    Rectangle{
                        visible:win.showFiles;Layout.preferredWidth:5;Layout.fillHeight:true;color:resizeLeft.containsMouse?(Theme.color("accent",backend.lightTheme)):(Theme.color("border",backend.lightTheme));radius:2
                        MouseArea{id:resizeLeft;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.SplitHCursor;property real origin:0;property real initial:0;onPressed:mouse=>{origin=mapToItem(win.contentItem,mouse.x,mouse.y).x;initial=win.mediaWidth}onPositionChanged:mouse=>{if(pressed)win.mediaWidth=Math.max(170,Math.min(win.width*.30,initial+mapToItem(win.contentItem,mouse.x,mouse.y).x-origin))}}
                    }
                    Rectangle {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        id:studioMonitor
                        color:"#090a0f";clip:true
                        VideoOutput{id:video;anchors.fill:parent;anchors.margins:4;fillMode:VideoOutput.PreserveAspectFit;visible:!win.compositionMode}
                    StudioLabel{anchors.centerIn:parent;visible:win.compositionMode&&!editorTimeline.duration;text:"Добавьте файл или отмените удаление";color:win.muted}
                        CompositionPreview {
                            id:composition;anchors.fill:parent;anchors.margins:5
                            frameMode:win.showInfo&&win.editorTool===1
                            cameraMode:win.showInfo&&win.editorTool===4
                            timeline:editorTimeline; active:win.page===2 && win.compositionMode&&!win.batchMode
                            visible:active
                        }
                        TapHandler{onDoubleTapped:win.toggleCinema();gesturePolicy:TapHandler.DragThreshold}
                        Rectangle{
                            visible:win.enlarged||monitorHover.hovered
                            anchors.right:parent.right;anchors.top:parent.top;anchors.margins:10
                            width:32;height:32;radius:7;color:"#bb1b1b25"
                            HeaderIcon{anchors.centerIn:parent;glyph:win.enlarged?"minimize":"maximize";text:"Размер просмотра";help:"Увеличить или вернуть кадр · F";onClicked:win.toggleCinema()}
                        }
                        HoverHandler{id:monitorHover}
                    }
                    Rectangle{
                        visible:win.showInfo;Layout.preferredWidth:5;Layout.fillHeight:true;color:resizeRight.containsMouse?(Theme.color("accent",backend.lightTheme)):(Theme.color("border",backend.lightTheme));radius:2
                        MouseArea{id:resizeRight;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.SplitHCursor;property real origin:0;property real initial:0;onPressed:mouse=>{origin=mapToItem(win.contentItem,mouse.x,mouse.y).x;initial=win.inspectorWidth}onPositionChanged:mouse=>{if(pressed)win.inspectorWidth=Math.max(230,Math.min(win.width*.35,initial+origin-mapToItem(win.contentItem,mouse.x,mouse.y).x))}}
                    }
                    Item {
                        id:inspectorFrame
                        visible:win.showInfo
                        Layout.preferredWidth:Math.min(win.inspectorWidth,win.tallCaptions?win.width-1060:win.width*.32)
                        Layout.minimumWidth:250;Layout.fillHeight:true
                        Rectangle {
                            width:parent.width
                            height:win.tallCaptions?editorTimeline.y+editorTimeline.height-monitorBar.y:parent.height
                            color:win.panel;clip:true
                            ColumnLayout {
                                id:inspectorBody
                                opacity:win.showInfo?1:0
                                onVisibleChanged:if(visible)revealPanel.restart()
                                NumberAnimation{id:revealPanel;target:inspectorBody;property:"opacity";from:.35;to:1;duration:130}
                                anchors.fill:parent;anchors.margins:8;spacing:5
                                RowLayout {
                                    Layout.fillWidth:true
                                visible:win.inspectorMode!==2
                                StudioLabel{text:["Клип","Кадр","Звук","Маски","Камера","Субтитры"][win.editorTool];font.weight:Font.DemiBold;Layout.fillWidth:true;font.pixelSize:15}
                                HeaderIcon{text:"Закрыть панель";glyph:"close";onClicked:win.editorInspectorVisible=false}
                                }
                                StackLayout {
                                    Layout.fillWidth:true;Layout.fillHeight:true;currentIndex:win.inspectorMode
                                    ColumnLayout{
                                        spacing:7
                                        ColumnLayout{visible:win.editorTool===0&&!win.compositionMode;Layout.fillWidth:true;spacing:5
                                            Hint{text:"Границы фрагмента";Layout.fillWidth:true}
                                            RowLayout{Layout.fillWidth:true;ActionButton{text:"Начало по курсору";Layout.fillWidth:true;enabled:!!win.previewId;onClicked:win.sourceIn=player.position/1000}ActionButton{text:"Конец";enabled:!!win.previewId;onClicked:win.sourceOut=player.position/1000}}
                                            RowLayout{Layout.fillWidth:true;StudioField {id:trimIn;Layout.fillWidth:true;text:win.sourceIn.toFixed(2);validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}
     onEditingFinished:if(acceptableInput)win.sourceIn=Number(text)}StudioField {id:trimOut;Layout.fillWidth:true;text:win.sourceOut.toFixed(2);validator:DoubleValidator{bottom:0;top:14400;decimals:3;locale:"C"}
     onEditingFinished:if(acceptableInput)win.sourceOut=Number(text)}}
                                            ActionButton{Layout.fillWidth:true;primary:true;text:"Добавить отрезок";enabled:!!win.previewId&&!win.previewExport&&win.sourceOut>win.sourceIn;onClicked:editorTimeline.addSegment(editorTimeline.source(win.previewId),win.sourceIn,win.sourceOut)}
                                        }
                                        ClipInspector {Layout.fillWidth:true;Layout.fillHeight:true;timeline:editorTimeline;section:win.editorTool===3?2:win.editorTool===4?1:win.editorTool===1?3:0}
                                    }
                                    AudioStudio {timeline:editorTimeline;monitorPlaying:win.compositionMode&&composition.playing;onToggleMonitor:{player.pause();backend.stopDsp();win.compositionMode=true;composition.toggle()}}
                                    CaptionStudio {id:captionPanel;timeline:editorTimeline}
                                }
                            }
                        }
                    }
                    Rectangle{
                        id:toolColumn;visible:!win.enlarged
                        Layout.preferredWidth:68;Layout.fillHeight:true;color:Theme.color("surface",backend.lightTheme)
                        ToolShelf{
                            id:editorShelf;objectName:"editorShelf";prefix:"tool";current:win.showInfo?win.editorTool:(win.showFiles?6:-1)
                            anchors.fill:parent;anchors.margins:5;standardHeight:51;divideAt:1
                            entries:[{k:6,t:"Файлы",i:"folder",h:"Файлы и выбранные моменты"},{k:0,t:"Клип",i:"film"},{k:1,t:"Кадр",i:"crop",h:"Масштаб и положение кадра"},
                                {k:2,t:"Звук",i:"audio",h:"Микшер и запись"},{k:3,t:"Маски",i:"mask"},{k:4,t:"Камера",i:"camera",h:"Веб-камера"},
                                {k:5,t:"Субтитры",i:"text",h:"Реплики, речь, стиль и приглушение"}]
                            onInvoked:key=>{
                                if(key===6){win.editorMediaVisible=!win.showFiles;if(win.editorMediaVisible&&win.width<1210)win.editorInspectorVisible=false}
                                else if(win.editorTool===key&&win.showInfo)win.editorInspectorVisible=false
                                else win.chooseTool(key)
                            }
                        }
                    }
                }
                RowLayout {
                    Layout.rightMargin:win.captionMargin
                    visible:!win.compositionMode&&!win.batchMode;Layout.fillWidth:true
                    HeaderIcon{visible:win.timelineExpanded;text:"Вернуть монитор";glyph:"layout";onClicked:win.timelineExpanded=false}
                    ActionButton{text:"К монтажу";glyph:"back";onClicked:{player.pause();win.compositionMode=true}}
                    ActionButton { text: player.playbackState === MediaPlayer.PlayingState ? "Пауза" : "Воспроизвести"; enabled: !!win.previewId; onClicked: player.playbackState === MediaPlayer.PlayingState ? player.pause() : player.play() }
                    ActionButton{text:"−1 кадр";help:"Предыдущий кадр (приблизительный seek)";enabled:player.seekable;onClicked:win.sourceStep(-1)}
                    StudioLabel { text: win.timecode(player.position) }
                    Slider { focusPolicy:Qt.TabFocus;Layout.fillWidth: true; from: 0; to: Math.max(1, player.duration); value: player.position; enabled: player.seekable; onMoved: player.position = value }
                    StudioLabel { text: win.timecode(player.duration) }
                    ActionButton{text:"+1 кадр";help:"Следующий кадр (приблизительный seek)";enabled:player.seekable;onClicked:win.sourceStep(1)}
                    StudioCombo{model:["0.5×","1×","1.5×","2×"];currentIndex:1;onActivated:player.playbackRate=[.5,1,1.5,2][currentIndex]}
                    ActionButton{text:audio.muted?"Без звука":"Звук";glyph:"audio";onClicked:audio.muted=!audio.muted}
                    Slider { Layout.preferredWidth: 80; from: 0; to: 1; value: audio.volume; onMoved: audio.volume = value }
                }
                RowLayout {
                    Layout.rightMargin:win.captionMargin+8;Layout.leftMargin:8;Layout.preferredHeight:39
                    visible:win.compositionMode&&!win.batchMode;Layout.fillWidth:true;spacing:5
                    ActionButton{visible:!!win.previewId&&!editorTimeline.gestureHint;text:"Исходник";glyph:"";quiet:true;onClicked:{player.pause();composition.stop();win.compositionMode=false}}
                    HeaderIcon{text:"Назад на кадр";glyph:"prev";help:"Предыдущий кадр · ← или J";enabled:editorTimeline.duration>0;onClicked:{editorTimeline.forceActiveFocus();win.stepMonitor(-1)}}
                    StudioButton{objectName:"playProject";iconOnly:true;primary:true;glyph:composition.playing?"pause":"play";text:composition.playing?"Пауза":"Воспроизвести";help:"Воспроизведение и пауза · Пробел или K";enabled:editorTimeline.duration>0;onClicked:{editorTimeline.forceActiveFocus();win.playMonitor()}}
                    HeaderIcon{text:"Вперёд на кадр";glyph:"next";help:"Следующий кадр · → или L";enabled:editorTimeline.duration>0;onClicked:{editorTimeline.forceActiveFocus();win.stepMonitor(1)}}
                    StudioField{
                        id:positionField;objectName:"goTime";Layout.preferredWidth:104;Layout.preferredHeight:27;selectByMouse:true;font.family:"Consolas"
                        Accessible.name:"Перейти ко времени, Ctrl+G"
                        Binding on text {when:!positionField.activeFocus;value:EditRange.stamp(editorTimeline.cursor)}
                        onAccepted:{
                            let target=EditRange.seconds(text)
                            if(!Number.isFinite(target)||target>editorTimeline.duration){editorTimeline.message="Укажите время внутри проекта. Например, 10 или 00:10.000.";selectAll();return}
                            editorTimeline.seek(target);editorTimeline.forceActiveFocus()
                        }
                        Keys.onEscapePressed:editorTimeline.forceActiveFocus()
                        Shortcut{sequence:"Ctrl+G";enabled:win.page===2&&win.compositionMode&&!win.batchMode&&positionField.visible;onActivated:{positionField.forceActiveFocus();positionField.selectAll()}}
                    }
                    StudioScrub { objectName:"scrubProject";focusPolicy:Qt.TabFocus;onPressedChanged:if(!pressed&&visible)editorTimeline.forceActiveFocus();Layout.fillWidth:true; from:0; to:Math.max(1,editorTimeline.duration); value:editorTimeline.cursor; onMoved:{composition.stop();editorTimeline.cursor=editorTimeline.frame(value)} }
                    StudioLabel{text:EditRange.stamp(editorTimeline.duration);font.family:"Consolas"}
                    Hint{visible:win.width-win.captionMargin>1030;text:editorTimeline.projectFps+" FPS";font.pixelSize:11}
                    HeaderIcon{text:"Масштаб";glyph:win.enlarged?"minimize":"maximize";help:"Развернуть или вернуть кадр · F";onClicked:win.toggleCinema()}
                    HeaderIcon{text:"Шкала";glyph:"layout";help:"Развернуть или вернуть шкалу";onClicked:{win.cinema=false;win.timelineExpanded=!win.timelineExpanded}}
                    HeaderIcon{text:"Действия";glyph:"more";help:"Маска, пакетная нарезка и горячие клавиши";onClicked:editMenu.popup()
                        Menu{id:editMenu
                            MenuItem{text:"Пакетная нарезка";onTriggered:{player.pause();composition.stop();win.batchMode=true}}
                            MenuItem{text:"Добавить общую маску";enabled:editorTimeline.duration>editorTimeline.cursor;onTriggered:{win.compositionMode=true;player.pause();editorTimeline.addGlobalMask();win.chooseTool(3)}}
                            MenuItem{text:"Горячие клавиши";onTriggered:keysDialog.open()}
                            MenuItem{text:win.timelineExpanded?"Свернуть шкалу":"Развернуть шкалу";onTriggered:win.timelineExpanded=!win.timelineExpanded}
                        }
                    }
                }
                Hint { Layout.fillWidth: true; Layout.rightMargin:win.captionMargin; color: (Theme.color("warning",backend.lightTheme)); visible: !win.batchMode && !win.compositionMode && player.error !== MediaPlayer.NoError; text: player.errorString }
                Rectangle{
                    Layout.rightMargin:win.captionMargin
                    visible:!win.batchMode&&!win.timelineExpanded&&!win.enlarged;Layout.fillWidth:true;Layout.preferredHeight:5;color:resizeTimeline.containsMouse?win.accent:win.borderColor
                    Rectangle{width:44;height:3;radius:2;color:win.muted;anchors.centerIn:parent}
                    MouseArea{id:resizeTimeline;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.SplitVCursor;property real origin:0;property real initial:0;onPressed:mouse=>{origin=mapToItem(win.contentItem,mouse.x,mouse.y).y;initial=win.timelineRatio}onPositionChanged:mouse=>{if(pressed)win.timelineRatio=Math.max(.22,Math.min(.62,initial+(origin-mapToItem(win.contentItem,mouse.x,mouse.y).y)/win.height))}}
                }
                Timeline {
                    Layout.rightMargin:win.captionMargin
                    keyboardAllowed:win.editorKeysAllowed()
                    id: editorTimeline
                    visualActive:win.page===2&&!win.batchMode
                    visible:!win.batchMode&&!win.enlarged
                    Layout.fillWidth:true;Layout.preferredHeight:win.timelineExpanded?win.height-134:Math.max(win.height<720?195:228,win.height*win.timelineRatio);Layout.minimumHeight:182;Layout.fillHeight:win.timelineExpanded
                    objectName:"editorTimeline"
                    onShowProject:{player.pause();win.compositionMode=true;composition.endInspection()}
                    onInspectClip:tool=>win.chooseTool(tool)
                    onPlayJoin:seconds=>{player.pause();composition.stop();win.compositionMode=true;editorTimeline.cursor=Math.max(0,seconds-1.5);composition.toggle();reviewStop.restart()}
                    Timer{id:reviewStop;interval:3000;onTriggered:composition.stop()}
                    onWatchSource:(id,name,t)=>{
                        player.pause()
                        win.compositionMode=true
                        composition.inspectEdge(editorTimeline.selection,t)
                    }
                    onPauseRequested:{reviewStop.stop();player.pause();composition.stop();backend.stopDsp()}
                    onCensorPreviewRequested:{player.pause();win.compositionMode=true}
                    onPreviewRequested: function(sourceId, name, seconds) {
                        if(win.compositionMode || !sourceId) { composition.stop(); return }
                        if (win.previewId !== sourceId || win.previewExport) {
                            win.showPreview(sourceId, name, false)
                            win.pendingSeek = seconds * 1000
                        } else {
                            player.pause()
                            if (player.seekable) player.position = seconds * 1000
                            else win.pendingSeek = seconds * 1000
                        }
                    }
                }
            }
            MediaPlayer {
                id: player
                source: win.previewId ? backend.mediaUrl(win.previewId, win.previewExport) : ""
                videoOutput: video
                onDurationChanged: if(win.sourceOut===0&&player.duration>0)win.sourceOut=Math.min(14400,player.duration/1000)
                onSeekableChanged: if (player.seekable && win.pendingSeek >= 0) { player.position = win.pendingSeek; win.pendingSeek = -1 }
                onPositionChanged: win.syncSourcePlayback(player.position)
                onMediaStatusChanged: if (player.seekable && win.pendingSeek >= 0) { player.position = win.pendingSeek; win.pendingSeek = -1 }
                audioOutput: AudioOutput { id: audio; volume: 0.8 }
            }
        }
        Rectangle {
            color:win.panel;radius:10;border.color:win.borderColor
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 20
                RowLayout {
                    Heading { text: "Очередь задач" }
                    Item { Layout.fillWidth: true }
                    CleanupButton{objectName:"clearQueue"}
                    ActionButton { text: "Обновить"; onClicked: backend.refresh() }
                }
                RowLayout{
                    Layout.fillWidth:true;Layout.bottomMargin:6
                    Repeater{model:["Все  "+backend.jobs.length,"В работе","Готово","Остановлены"];delegate:ChoiceButton{
                        required property int index;required property string modelData;Layout.maximumWidth:155
                        text:modelData;selected:win.queueFilter===index;onClicked:win.queueFilter=index
                    }}
                    Item{Layout.fillWidth:true}
                }
                Hint{visible:!win.queueEntries.length;Layout.fillWidth:true;text:backend.jobs.length?"Нет задач в этой группе":"Здесь появятся задания и прогресс обработки."}
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    id:queueList
                    clip:true;spacing:2;model:win.queueEntries
                    ScrollBar.vertical:ScrollBar{policy:ScrollBar.AlwaysOn}
                    function reveal(){if(!win.queueJobId)return;win.queueFilter=0;let i=backend.jobs.findIndex(j=>j.id===win.queueJobId);if(i>=0)positionViewAtIndex(i,ListView.Center)}
                    Connections{target:win;function onQueueJobIdChanged(){Qt.callLater(()=>queueList.reveal())}function onPageChanged(){if(win.page===3)Qt.callLater(()=>queueList.reveal())}}
                    delegate: JobRow { width: ListView.view.width-15 }
                }
            }
        }
        AiPage {
            id:aiPage
            active:win.page===4
            onUseWhisper:function(name){win.selectRange(0);whisper.currentIndex=Math.max(0,whisper.find(name));analysis.currentIndex=2;win.navigate(0)}
            onUseQwen:function(name){win.selectRange(0);win.preferredQwen=name;qwen.currentIndex=Math.max(0,qwen.find(name));analysis.currentIndex=3;win.navigate(0)}
        }
        LiveScout {id:liveScoutPage;active:win.page===5 }
        SettingsPage { active:win.page===6;onResetLayoutRequested:{win.mediaWidth=220;win.inspectorWidth=330;win.timelineRatio=.30;win.editorMediaVisible=true;win.editorInspectorVisible=true;win.storeUi()} }
        AnalysisPage{id:analysisPage;active:win.page===7;tool:win.analysisTool;onToolChanged:win.analysisTool=tool;onOpenMoment:function(id,name,a,b,add){win.batchMode=false;win.showPreview(id,name,false);win.pendingSeek=a*1000;win.sourceIn=a;win.sourceOut=b;if(add)editorTimeline.addSegment(editorTimeline.source(id),a,b)}}
        ExportSubtitlePage{id:subtitlePage;active:win.page===8;exportId:win.subtitleExportId;onSelectExport:function(id){win.subtitleExportId=id;win.navigate(8)}}
    }
    component ProductionJobCard: Rectangle {
        id:jobCard
        required property var modelData
        readonly property var results:win.jobFiles(modelData,backend.exports)
        readonly property var selected:win.eligibleShorts(results).filter(id=>win.selectedShorts.includes(id))
        readonly property bool collapsed:!!win.collapsedProduction[modelData.id]
        readonly property bool active:["running","queued"].includes(modelData.status)
        readonly property real percent: win.taskPercent(modelData.progress)
        property bool details: false
        height:jobBody.implicitHeight+24;radius:10;color:win.color;border.color:win.borderColor
        ColumnLayout{id:jobBody;anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:12;spacing:7
            RowLayout{Layout.fillWidth:true
                ActionButton{text:"Подробности";quiet:true;iconOnly:true;glyph:jobCard.collapsed?"right":"down";help:jobCard.collapsed?"Развернуть работу":"Свернуть работу";onClicked:win.toggleProduction(jobCard.modelData.id)}
                ColumnLayout{Layout.fillWidth:true;spacing:2;StudioLabel{text:win.jobTitle(jobCard.modelData);font.pixelSize:15;font.weight:Font.DemiBold;Layout.fillWidth:true;elide:Text.ElideRight}Hint{text:(backend.sources.find(s=>s.id===jobCard.modelData.source_id)||{}).name||"Исходник";Layout.fillWidth:true;elide:Text.ElideRight}}
                StudioLabel{text:win.jobStatus(jobCard.modelData.status);color:jobCard.modelData.status==="completed"?(Theme.color("success",backend.lightTheme)):jobCard.modelData.status==="failed"?(Theme.color("error",backend.lightTheme)):win.muted;font.bold:true}
            }
            ColumnLayout{Layout.fillWidth:true;visible:!jobCard.collapsed;spacing:6
                RowLayout {
                    Layout.fillWidth:true; visible:jobCard.active; spacing:12
                    ProgressBar {
                        id: jobProgress
                        Layout.fillWidth:true; implicitHeight:6
                        from:0; to:100; value:Math.max(0,jobCard.percent); indeterminate:jobCard.percent<0
                        background: Rectangle { radius:3; color:win.borderColor }
                        contentItem: Item {
                            clip:true
                            Rectangle {
                                id: progressFill; height:parent.height; radius:3; color:win.accent
                                width:parent.width*(jobProgress.indeterminate ? .23:jobProgress.visualPosition)
                                x:0
                                NumberAnimation on x {
                                    running:jobProgress.visible&&jobProgress.indeterminate
                                    from:-progressFill.width; to:jobProgress.width; duration:1400; loops:Animation.Infinite
                                    onStopped:progressFill.x=0
                                }
                            }
                        }
                    }
                    StudioLabel { visible:jobCard.percent>=0; text:Math.round(jobCard.percent)+"%"; color:win.accent; font.weight:Font.DemiBold }
                }
                Hint{Layout.fillWidth:true;visible:(jobCard.active||jobCard.modelData.status!=="completed"||jobCard.details)&&!!(jobCard.modelData.message||jobCard.modelData.error);text:jobCard.modelData.error||jobCard.modelData.message||""}
                Hint{Layout.fillWidth:true;visible:jobCard.details&&!!((jobCard.modelData.production_result||{}).encoders||[]).length;text:"Кодирование: "+((jobCard.modelData.production_result||{}).encoders||[]).map(x=>({h264_nvenc:"NVIDIA NVENC",h264_amf:"AMD AMF",h264_qsv:"Intel Quick Sync",libx264:"CPU / x264"})[x]||x).join(" + ")}
                Hint{Layout.fillWidth:true;visible:!!(jobCard.modelData.production_result||{}).encoder_fallback;text:(jobCard.modelData.production_result||{}).encoder_fallback||""}
                Hint{Layout.fillWidth:true;visible:jobCard.details&&Number.isFinite((jobCard.modelData.production_result||{}).phase_seconds?.total);text:"Время обработки: "+win.timecode(Number((jobCard.modelData.production_result||{}).phase_seconds?.total||0)*1000)}
                Hint{Layout.fillWidth:true;visible:text!=="";text:win.statsText(jobCard.modelData)}
                Hint{Layout.fillWidth:true;visible:jobCard.details&&Number((jobCard.modelData.production_result||{}).analysis_cache?.hits||0)>0;text:"Кеш анализа: "+Number((jobCard.modelData.production_result||{}).analysis_cache?.hits||0)+" повторно использованных результатов"}
                Hint{Layout.fillWidth:true;visible:Number((jobCard.modelData.production_result||{}).webcam_missing_parts||0)>0;text:"Вебка: не подтверждены границы в "+Number((jobCard.modelData.production_result||{}).webcam_missing_parts||0)+" частях"}
                Hint{Layout.fillWidth:true;visible:win.resultShortage(jobCard.modelData,jobCard.results);text:"Найдено меньше подходящих эпизодов, чем запрошено."}
                Hint{Layout.fillWidth:true;visible:jobCard.details&&!!jobCard.modelData.production_selection;text:jobCard.modelData.production_selection?String(jobCard.modelData.production_selection.candidate_count||0)+" эпизодов · "+String(jobCard.modelData.production_selection.short_count||0)+" Shorts":""}
                RowLayout{Layout.fillWidth:true;visible:jobCard.results.length>0;StudioLabel{Layout.fillWidth:true;text:"Файлы · "+jobCard.results.length;font.bold:true}ActionButton{text:"Выбрать Shorts";enabled:win.eligibleShorts(jobCard.results).length>0;onClicked:win.selectJobShorts(jobCard.results)}ActionButton{text:"Сохранить ("+jobCard.selected.length+")";enabled:backend.connected&&!backend.busy&&jobCard.selected.length>0;onClicked:win.saveJobShorts(jobCard.results)}}
                Repeater{model:jobCard.collapsed?[]:jobCard.results;delegate:ExportCard{Layout.fillWidth:true}}
                RowLayout {
                    Layout.fillWidth:true
                    ActionButton { text: jobCard.details?"Скрыть подробности":"Подробности и действия"; quiet:true; glyph:jobCard.details?"down":"right"; onClicked:jobCard.details=!jobCard.details }
                    Item{Layout.fillWidth:true}
                    ActionButton{text:"Файлы";glyph:"folder";quiet:true;visible:jobCard.modelData.status==="completed"&&!!jobCard.modelData.output_path;onClicked:backend.openFolder("job",jobCard.modelData.id)}
                }
                RowLayout{Layout.fillWidth:true;visible:jobCard.details&&!jobCard.active&&backend.sources.some(s=>s.id===jobCard.modelData.source_id);ActionButton{text:"Анализ моментов";glyph:"search";onClicked:win.sourceAnalysis(backend.sources.find(s=>s.id===jobCard.modelData.source_id))}ActionButton{text:"Новая версия";glyph:"reset";onClicked:win.selectProductionSource(backend.sources.find(s=>s.id===jobCard.modelData.source_id),win.jobOptions(jobCard.modelData))}Item{Layout.fillWidth:true}}
                RowLayout{Layout.fillWidth:true;visible:jobCard.details||jobCard.modelData.status!=="completed";ActionButton{text:"План";visible:jobCard.details&&!!jobCard.modelData.production_selection;enabled:backend.connected;onClicked:planDialog.showPlan(jobCard.modelData.id)}ActionButton{text:"Отменить";visible:jobCard.active;enabled:backend.connected&&!backend.busy;onClicked:backend.cancel(jobCard.modelData.id)}ActionButton{text:"Повторить";visible:["failed","cancelled","interrupted"].includes(jobCard.modelData.status);enabled:backend.connected&&!backend.busy;onClicked:backend.retry(jobCard.modelData.id)}ActionButton{text:"Удалить";visible:jobCard.details&&!jobCard.active&&["local_auto","remote_auto","segment_batch"].includes(jobCard.modelData.kind);enabled:backend.connected&&!backend.busy;onClicked:{win.deleteJobId=jobCard.modelData.id;deleteJobDialog.open()}}Item{Layout.fillWidth:true}}
            }
        }
    }
    component ExportCard: Rectangle {
        id:resultCard
        required property var modelData
        readonly property bool portrait: modelData.kind==="short"
        readonly property bool tight: width < (portrait ? 418 : 492)
        implicitHeight:136; height:implicitHeight; radius:7
        color: Theme.color(exportHover.hovered?"hover":"panel",backend.lightTheme)
        HoverHandler{id:exportHover}
        RowLayout {
            anchors.fill:parent; anchors.margins:8; spacing:resultCard.tight?8:14
            Button {
                id:thumbButton
                Layout.preferredHeight:resultCard.portrait?120:resultCard.tight?55:84
                Layout.preferredWidth:resultCard.portrait?68:resultCard.tight?98:150
                padding:0; clip:true
                text:"Посмотреть видео"; enabled:backend.connected && !!resultCard.modelData.path
                onClicked:win.showPreview(resultCard.modelData.id,resultCard.modelData.title||resultCard.modelData.name||"",true)
                background:Rectangle{color:"#0c1116"}
                contentItem:Item {
                    Image{id:exportThumb;anchors.fill:parent;source:backend.exportThumbnailUrl(resultCard.modelData.id);fillMode:Image.PreserveAspectCrop;asynchronous:true;cache:true;visible:status===Image.Ready}
                    Rectangle { anchors.fill:parent; color:thumbButton.hovered?"#50000000":"transparent";border.width:thumbButton.visualFocus?2:0;border.color:win.accent }
                    Image {anchors.centerIn:parent;width:23;height:23;source:win.iconUrl("play","#ffffff");visible:thumbButton.hovered||exportThumb.status!==Image.Ready}
                }
            }
            ColumnLayout {
                Layout.fillWidth:true; Layout.fillHeight:true; spacing:4
                RowLayout {
                    Layout.fillWidth:true
                    StudioLabel { Layout.fillWidth:true; text:resultCard.modelData.title||resultCard.modelData.name||resultCard.modelData.id; elide:Text.ElideRight; font.weight:Font.DemiBold; font.pixelSize:14 }
                    StudioCheckBox{visible:resultCard.modelData.kind==="short";enabled:backend.savedIds.indexOf(resultCard.modelData.id)<0;checked:backend.savedIds.indexOf(resultCard.modelData.id)>=0||win.selectedShorts.indexOf(resultCard.modelData.id)>=0;onClicked:win.selectedShorts=checked?win.selectedShorts.concat([resultCard.modelData.id]):win.selectedShorts.filter(x=>x!==resultCard.modelData.id)}
                }
                Hint {text:win.resultMeta(resultCard.modelData); Layout.fillWidth:true; elide:Text.ElideRight; maximumLineCount:1}
                StudioLabel {
                    visible:!!resultCard.modelData.selection_kind
                    Layout.fillWidth:true; elide:Text.ElideRight
                    color:win.muted; font.pixelSize:11
                    text:(resultCard.modelData.selection_kind==="reaction"?"Реакция":"История")+
                         (resultCard.modelData.selection_reason?"  ·  "+resultCard.modelData.selection_reason:"")
                    help:text
                }
                Item { Layout.fillHeight:true }
                RowLayout {
                    Layout.fillWidth:true; spacing:3
                    ActionButton { text:"В монтаж"; glyph:"film"; enabled:backend.connected&&!backend.busy;onClicked:win.openResultForEdit(resultCard.modelData.id) }
                    HeaderIcon { text:"Обрезать"; glyph:"split"; help:"Посмотреть и обрезать ролик"; enabled:backend.connected&&!!resultCard.modelData.path; onClicked:trimReview.inspect(resultCard.modelData) }
                    ActionButton { text:"SRT"; quiet:true; glyph:"text"; iconOnly:resultCard.tight; help:"Редактировать субтитры SRT"; enabled:backend.connected;onClicked:win.openSubtitleEditor(resultCard.modelData.id) }
                    Item { Layout.fillWidth:true }
                    ActionButton { text:"Экспорт"; glyph:"download"; iconOnly:resultCard.tight; help:"Экспортировать видео"; enabled:!!resultCard.modelData.path;onClicked:win.exportResult(resultCard.modelData) }
                    HeaderIcon { text:"Ещё";glyph:"more";help:"Дополнительные действия с результатом";onClicked:{win.libraryMenuExport=resultCard.modelData;exportActions.popup()} }
                }
            }
        }
    }
    component JobRow: Rectangle {
        required property var modelData
        id:jobRow
        readonly property bool processing:["queued","running"].includes(modelData.status)
        readonly property string sourceName:(backend.sources.find(s=>s.id===modelData.source_id)||{}).name||""
        height:processing||modelData.error?80:60;radius:5;color:Theme.color(rowHover.hovered?"hover":"raised",backend.lightTheme)
        border.width:win.page===3&&win.queueJobId===modelData.id?1:0;border.color:win.accent
        HoverHandler{id:rowHover}
        RowLayout{
            anchors.fill:parent;anchors.margins:9;spacing:10
            Rectangle{implicitWidth:4;Layout.fillHeight:true;radius:2;color:Theme.color(jobRow.processing?"accent":modelData.status==="completed"?"success":modelData.status==="failed"?"error":"muted",backend.lightTheme)}
            ColumnLayout{
                Layout.fillWidth:true;spacing:3
                StudioLabel{text:win.isProductionJob(modelData)?win.jobTitle(modelData):(win.jobLabels[modelData.kind]||modelData.kind);font.weight:Font.DemiBold;Layout.fillWidth:true;elide:Text.ElideRight}
                Hint{text:modelData.error||modelData.message||jobRow.sourceName||modelData.id;Layout.fillWidth:true;maximumLineCount:2;font.pixelSize:12;elide:Text.ElideRight}
                ProgressBar{Layout.fillWidth:true;from:0;to:100;indeterminate:win.taskPercent(modelData.progress)<0;value:Math.max(0,win.taskPercent(modelData.progress));visible:jobRow.processing}
            }
            Hint{visible:jobRow.width>910;text:modelData.created_at?String(modelData.created_at).slice(0,16).replace("T"," "):"";font.pixelSize:11}
            StudioLabel{
                text:win.jobStatus(modelData.status)+(jobRow.processing&&win.taskPercent(modelData.progress)>=0?"  "+win.taskPercent(modelData.progress)+"%":"")
                color:Theme.color(jobRow.processing?"accent":modelData.status==="completed"?"success":modelData.status==="failed"?"error":"muted",backend.lightTheme)
                Layout.preferredWidth:112;font.pixelSize:12
            }
            ActionButton {text:"План";visible:!!modelData.production_selection;enabled:backend.connected;onClicked:planDialog.showPlan(modelData.id)}
            ActionButton {text:"Папка";visible:modelData.status==="completed"&&!!modelData.output_path;onClicked:backend.openFolder("job",modelData.id)}
            ActionButton{text:"Удалить";visible:!["running","queued"].includes(modelData.status)&&["local_auto","remote_auto","segment_batch"].includes(modelData.kind);enabled:backend.connected&&!backend.busy;onClicked:{win.deleteJobId=modelData.id;deleteJobDialog.open()}}
            ActionButton {
                text: "Отменить"
                visible: ["queued", "running"].indexOf(modelData.status) >= 0
                enabled: backend.connected && !backend.busy
                onClicked: backend.cancel(modelData.id)
            }
            ActionButton {
                text: "Повторить"
                visible: ["failed", "cancelled", "interrupted"].indexOf(modelData.status) >= 0
                enabled: backend.connected && !backend.busy
                onClicked: backend.retry(modelData.id)
            }
        }
    }
    // Resize hit zones use the OS resize operation, and are inactive when maximized.
    component ResizeGrip: MouseArea {
        property int edges:0
        enabled:win.visibility!==Window.Maximized&&win.visibility!==Window.FullScreen
        visible:enabled
        onPressed:win.startSystemResize(edges)
    }
    Item{id:resizeOverlay;parent:win.contentItem;x:0;y:-win.header.height;width:win.width;height:win.height;z:1000
        ResizeGrip{anchors.left:parent.left;anchors.top:parent.top;anchors.bottom:parent.bottom;width:4;edges:Qt.LeftEdge;cursorShape:Qt.SizeHorCursor}
        ResizeGrip{anchors.right:parent.right;anchors.top:parent.top;anchors.bottom:parent.bottom;width:4;edges:Qt.RightEdge;cursorShape:Qt.SizeHorCursor}
        ResizeGrip{anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;height:4;edges:Qt.TopEdge;cursorShape:Qt.SizeVerCursor}
        ResizeGrip{anchors.left:parent.left;anchors.right:parent.right;anchors.bottom:parent.bottom;height:4;edges:Qt.BottomEdge;cursorShape:Qt.SizeVerCursor}
        ResizeGrip{anchors.left:parent.left;anchors.top:parent.top;width:7;height:7;edges:Qt.LeftEdge|Qt.TopEdge;cursorShape:Qt.SizeFDiagCursor}
        ResizeGrip{anchors.right:parent.right;anchors.top:parent.top;width:7;height:7;edges:Qt.RightEdge|Qt.TopEdge;cursorShape:Qt.SizeBDiagCursor}
        ResizeGrip{anchors.left:parent.left;anchors.bottom:parent.bottom;width:7;height:7;edges:Qt.LeftEdge|Qt.BottomEdge;cursorShape:Qt.SizeBDiagCursor}
        ResizeGrip{anchors.right:parent.right;anchors.bottom:parent.bottom;width:7;height:7;edges:Qt.RightEdge|Qt.BottomEdge;cursorShape:Qt.SizeFDiagCursor}
    }
    footer: Rectangle {
        height:win.enlarged?0:21;clip:true;color:Theme.color("surface",backend.lightTheme)
        Hint { anchors.verticalCenter: parent.verticalCenter; anchors.left: parent.left; anchors.leftMargin: 18; text:!editorTimeline.exportToken&&editorTimeline.finishedJob&&backend.notice==="Экспорт поставлен в очередь."?"Видео готово":backend.notice; width: parent.width - 160; elide: Text.ElideRight; wrapMode: Text.NoWrap }
        Hint{font.pixelSize:11;anchors.right:parent.right;anchors.rightMargin:16;anchors.verticalCenter:parent.verticalCenter;text:"1.0.11 · Studio R8"}
    }
}
