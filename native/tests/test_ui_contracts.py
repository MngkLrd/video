"""Guard the native Create page, webcam picker, modal placement and hover help."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "native" / "ui"
MAIN = (UI / "Main.qml").read_text(encoding="utf-8")
CAMERA = (UI / "CameraDialog.qml").read_text(encoding="utf-8")


class MainScreenContracts(unittest.TestCase):
    def test_create_page_has_a_real_right_hand_production_column(self):
        heading = MAIN.index('Heading{text:"Результаты"')
        panel = MAIN.rfind("Rectangle {", 0, heading)
        panel_source = MAIN[panel:heading]
        self.assertIn("Layout.preferredWidth: Math.max(420, creation.workspaceWidth * .45)", panel_source)
        self.assertIn("Layout.minimumWidth: 420", panel_source)
        self.assertIn('model:["Все","В работе","Готово"]', MAIN)
        self.assertIn('text:"Папка видео"', MAIN)

    def test_left_create_form_keeps_its_compact_column(self):
        scroll = MAIN.index("id:productionScroll")
        panel = MAIN.index("id: creation")
        panel_source = MAIN[panel:scroll]
        self.assertIn("Layout.preferredWidth: Math.max(420, creation.workspaceWidth * .55)", panel_source)
        self.assertIn("Layout.minimumWidth:420", panel_source)

    def test_modal_dialogs_are_centered_and_do_not_close_on_outside_click(self):
        shared = (UI / "StudioDialog.qml").read_text(encoding="utf-8")
        compact = "".join(shared.split())
        self.assertIn("parent:Overlay.overlay", compact)
        self.assertIn("modal:true", compact)
        self.assertIn("Popup.CloseOnEscape", shared)
        self.assertIn("parent.width-width", compact)
        self.assertIn("parent.height-height", compact)
        for path in UI.glob("*.qml"):
            if path.name == "StudioDialog.qml":
                continue
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"(?<![A-Za-z])Dialog\s*\{")
        self.assertIn("StudioDialog", CAMERA)
        self.assertNotIn("anchors.centerIn:parent", "".join(CAMERA.split()))

    def test_manual_webcam_request_is_serialized_across_dialog_reopen(self):
        compact = "".join(CAMERA.split())
        self.assertIn("propertyboolrequestPending:false", compact)
        self.assertIn("propertyboolrequestSent:false", compact)
        self.assertIn("propertyboolrequestInFlight:false", compact)
        self.assertIn("propertybooldialogOpened:false", compact)
        self.assertIn("if(!dialogOpened||!token||!requestPending||requestSent||requestInFlight)return", compact)
        self.assertIn('requestPending=falserequestSent=truerequestInFlight=truepostRequestToken=token', compact)
        queued = compact.split("functiononCameraQueued(t,id){", 1)[1].split("functiononCameraStatusReady", 1)[0]
        self.assertIn('if(!root.postRequestToken||t!==root.postRequestToken)returnroot.requestInFlight=falseroot.postRequestToken=""', queued)
        self.assertLess(queued.index("t!==root.postRequestToken"), queued.index("backend.cancelCamera(id)"))
        self.assertIn('requestOwner:"production"', "".join(MAIN.split()))
        self.assertIn('requestOwner:"batch"', "".join((UI / "BatchPage.qml").read_text(encoding="utf-8").split()))
        self.assertIn("if(t!==root.token||!root.dialogOpened){backend.cancelCamera(id)", compact)
        self.assertIn("if(root.dialogOpened&&root.requestPending)Qt.callLater(function(){root.requestFrame()})", compact)
        closed = compact.split("onClosed:{", 1)[1].split("onAccepted:", 1)[0]
        self.assertNotIn("requestInFlight=false", closed)
        self.assertIn("if(jobId&&loading&&!reading)backend.cancelCamera(jobId)", compact)
        start = compact.split("functionstart(", 1)[1].split("functionpollJob", 1)[0]
        self.assertNotIn("backend.cancelCamera", start)
        self.assertIn("Qt.callLater(function(){root.requestFrame()})", compact)

    def test_camera_queue_broadcast_does_not_cancel_another_dialog(self):
        import subprocess
        handler = CAMERA.split("function onCameraQueued(t, id) {", 1)[1].split("function onCameraStatusReady", 1)[0].rsplit("}", 1)[0]
        script = r"""
const assert = require("node:assert/strict");
const cancelled = [];
const backend = {cancelCamera: id => cancelled.push(id)};
const Qt = {callLater: () => {}};
const pollTimer = {start: () => {}};
const owner = {postRequestToken:"production:1", token:"production:1", dialogOpened:true, requestInFlight:true};
const other = {postRequestToken:"", token:"", dialogOpened:false, requestInFlight:false};
const handler = new Function("root", "backend", "Qt", "pollTimer", "t", "id", process.argv[1]);
const emit = (root,t,id) => handler(root,backend,Qt,pollTimer,t,id);
emit(other,"production:1","job1");
emit(owner,"production:1","job1");
assert.deepEqual(cancelled, []);
assert.equal(owner.jobId,"job1");
assert.equal(owner.requestInFlight,false);
const closed = {postRequestToken:"batch:2", token:"", dialogOpened:false, requestInFlight:true};
emit(owner,"batch:2","job2");
emit(closed,"batch:2","job2");
assert.deepEqual(cancelled, ["job2"]);
const active = {postRequestToken:"batch:3",token:"batch:3",dialogOpened:true,requestInFlight:true};
emit(active,"production:1","job1");
assert.equal(active.requestInFlight,true);
assert.equal(active.postRequestToken,"batch:3");
assert.deepEqual(cancelled, ["job2"]);
"""
        subprocess.run(["node", "-e", script, handler], check=True)

    def test_webcam_preview_uses_main_style_status_polling(self):
        compact = "".join(CAMERA.split())
        qt = (ROOT / "native/src/qt_main.cpp").read_text(encoding="utf-8")
        qt_compact = "".join(qt.split())
        self.assertIn("interval:1100", compact)
        self.assertIn("backend.cameraStatus(jobId,token)", compact)
        self.assertIn("functiononCameraStatusReady(t,id,job)", compact)
        self.assertIn("functiononCameraStatusFailed(t,id,error)", compact)
        self.assertNotIn("backend.jobs.find", compact)
        self.assertIn('request("/api/jobs/status",{},false', qt_compact)
        self.assertIn("emitcameraStatusReady(token,id,job.toVariantMap())", qt_compact)
        self.assertIn('pending.insert(QStringLiteral("status"),QStringLiteral("queued"))', qt_compact)
        self.assertIn("emitcameraStatusFailed(token,id", qt_compact)
        self.assertIn('Сервер не вернул ID задачи предпросмотра.', qt)
        self.assertIn("backend.cameraResult(id,t)", compact)

    def test_manual_webcam_crop_editor_restores_main_controls(self):
        compact = "".join(CAMERA.split())
        main_compact = "".join(MAIN.split())
        for control in ("id:cropX", "id:cropY", "id:cropW", "id:cropH"):
            self.assertIn(control, compact)
        self.assertIn("sourceClipRect:", CAMERA)
        self.assertIn("functionapplyCropFields()", compact)
        self.assertIn("functionupdateCropFromFields()", compact)
        self.assertIn("functionfieldsCrop()", compact)
        self.assertIn("root.previewCrop=Object.assign({},root.crop)", compact)
        self.assertIn(r'twitch\.tv\/videos\/(\d+)', MAIN)
        self.assertIn('returnmatch?"vod:"+match[1]:""', main_compact)

    def test_empty_webcam_crop_has_safe_geometry(self):
        for property_name in ("x", "y", "width", "height"):
            self.assertRegex(CAMERA, rf"(?m)^\s*{property_name}: root\.valid\(root\.crop\) \?.* : 0$")

    def test_camera_validator_object_binding_is_valid_qml(self):
        compact = "".join(CAMERA.split())
        self.assertNotIn('locale:"C"};help:', compact)
        self.assertIn('validator:DoubleValidator{bottom:0;top:604788;decimals:3;locale:"C"}help:', compact)

    def test_shared_dark_theme_is_used_by_core_controls(self):
        theme = (UI / "StudioTheme.js").read_text(encoding="utf-8")
        button = (UI / "StudioButton.qml").read_text(encoding="utf-8")
        combo = (UI / "StudioCombo.qml").read_text(encoding="utf-8")
        field = (UI / "StudioField.qml").read_text(encoding="utf-8")
        checkbox = (UI / "StudioCheckBox.qml").read_text(encoding="utf-8")
        spinbox = (UI / "StudioSpinBox.qml").read_text(encoding="utf-8")
        dialog = (UI / "StudioDialog.qml").read_text(encoding="utf-8")
        cmake = (ROOT / "native" / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn('window: "#101215"', theme)
        self.assertIn('window: "#f5f7f8"', theme)
        self.assertIn('Theme.color("window",backend.lightTheme)', "".join(MAIN.split()))
        self.assertIn("Theme.color", button)
        self.assertIn("popup:Popup", "".join(combo.split()))
        self.assertIn("Theme.color", field)
        self.assertIn("indicator:Rectangle", "".join(checkbox.split()))
        self.assertIn("up.indicator:Rectangle", "".join(spinbox.split()))
        self.assertIn("background:Rectangle", "".join(dialog.split()))
        self.assertIn("ui/StudioTheme.js", cmake)

    def test_studio_theme_separates_controls_video_and_audio(self):
        theme = (UI / "StudioTheme.js").read_text(encoding="utf-8")
        timeline = (UI / "Timeline.qml").read_text(encoding="utf-8")
        visual = (UI / "ClipVisual.qml").read_text(encoding="utf-8")
        self.assertIn('accent: "#70ecc1"', theme)
        for token in ['audioTrack: "#47cbb6"', 'audioAlt: "#55d9c2"',
                      'effectsTrack: "#ff9d42"', 'subtitleTrack: "#ffe04b"',
                      'censorTrack: "#ff4e5e"']:
            self.assertIn(token, theme)
        self.assertIn('Theme.trackColor(row.modelData.type,row.index,backend.lightTheme)', "".join(timeline.split()))
        self.assertIn('Theme.trackColor(root.video?"video":"audio",0,backend.lightTheme)', "".join(visual.split()))

    def test_workspace_has_restrained_motion_and_page_fade(self):
        button = (UI / "StudioButton.qml").read_text(encoding="utf-8")
        dialog = (UI / "StudioDialog.qml").read_text(encoding="utf-8")
        main = MAIN
        self.assertIn("Behavior on scale", button)
        self.assertIn("ColorAnimation", button)
        self.assertIn("NumberAnimation", dialog)
        self.assertIn("pageFadeTimer", main)
        self.assertIn("Behavior on opacity", main)

    def test_media_actions_insert_sources_and_moments_into_timeline(self):
        compact = "".join(MAIN.split())
        self.assertIn('ActionButton{text:"Вмонтаж";glyph:"play";enabled:backend.connected&&!backend.busy&&!!sourceCard.modelData.local_path&&(sourceCard.modelData.duration>0||sourceCard.modelData.kind==="editor_image");onClicked:win.openLibrarySource(sourceCard.modelData)}', compact)
        self.assertIn('HeaderIcon{text:"Добавитьвмонтаж";glyph:"plus";help:text;enabled:!!mediaTile.modelData.local_path&&mediaTile.modelData.duration>0;onClicked:editorTimeline.addSource(mediaTile.modelData,false)}', compact)
        self.assertIn('onClicked:win.showPreview(mediaTile.modelData.id,text,false)', compact)
        self.assertIn('ActionButton{text:"Добавитьвмонтаж";glyph:"play";enabled:!!editorTimeline.source(win.momentSource)&&!!editorTimeline.source(win.momentSource).local_path;onClicked:editorTimeline.addSegment(editorTimeline.source(win.momentSource),modelData.start,modelData.end)}', compact)
        self.assertNotIn('ActionButton{text:"Play";enabled:mediaTile.modelData.kind!=="editor_image";onClicked:win.showPreview(mediaTile.modelData.id,mediaTile.modelData.name,false)}', compact)
        self.assertNotIn('text:"+нашкалу"', compact)
        self.assertNotIn('text:"Открыть";glyph:"play";enabled:!!sourceCard.modelData.local_path', compact)

    def test_export_cards_show_generated_video_thumbnails(self):
        compact = "".join(MAIN.split())
        server = (ROOT / "AppPayload" / "clipper" / "server.py").read_text(encoding="utf-8")
        qt_main = (ROOT / "native" / "src" / "qt_main.cpp").read_text(encoding="utf-8")
        self.assertIn('source:backend.exportThumbnailUrl(resultCard.modelData.id)', compact)
        self.assertIn('readonlypropertyboolportrait:modelData.kind==="short"', compact)
        self.assertIn('Layout.preferredWidth:resultCard.portrait?68:resultCard.tight?98:150', compact)
        self.assertIn('Layout.preferredHeight:resultCard.portrait?120:resultCard.tight?55:84', compact)
        self.assertIn("def _serve_export_thumbnail(self, ident: str):", server)
        self.assertIn("'/api/exports/([a-f0-9]{12})/thumbnail'", server)
        self.assertIn('Q_INVOKABLE QUrl exportThumbnailUrl(const QString&id)const', qt_main)
        self.assertIn("frame_jpeg(video,0.5,lambda:False)", "".join(server.split()))

    def test_result_editor_replaces_project_and_keeps_media_browser(self):
        compact = "".join(MAIN.split())
        timeline = (UI / "Timeline.qml").read_text(encoding="utf-8")
        timeline_compact = "".join(timeline.split())
        self.assertIn("functionprepareEditor(){batchMode=false;timelineExpanded=false;editorMediaVisible=true;navigate(2)}", compact)
        self.assertIn("functionopenResultForEdit(id){prepareEditor();player.pause();composition.stop();compositionMode=true;editorTimeline.importResult(id,true)}", compact)
        self.assertIn("functionimportResult(id,replaceProject)", timeline_compact)
        self.assertIn("replaceProject:!!replaceProject", timeline_compact)
        self.assertIn("root.addSource(s,false,replaceProject)", timeline_compact)
        self.assertIn('text:"Добавитьвмонтаж"', compact)

    def test_video_audio_and_effects_use_separate_lanes(self):
        timeline = (UI / "Timeline.qml").read_text(encoding="utf-8")
        composition = (UI / "CompositionPreview.qml").read_text(encoding="utf-8")
        compact = "".join(timeline.split())
        self.assertIn("functionaddSource(s,preferAudio,replaceExisting)", compact)
        self.assertIn("functionnormalizeAudioTracks(input)", compact)
        self.assertIn('audio_enabled:kind==="audio"', compact)
        self.assertIn("c.audio_enabled=false", compact)
        self.assertIn("link_id", compact)
        self.assertIn("tracks=normalizeAudioTracks(p.tracks)", compact)
        self.assertIn('tr.type!=="audio"', "".join(composition.split()))
        self.assertIn('audio:row.modelData.type==="audio"', compact)
        self.assertIn('type:"effects"', compact)

    def test_censor_lane_remains_visible_without_intervals(self):
        timeline = (UI / "Timeline.qml").read_text(encoding="utf-8")
        compact = "".join(timeline.split())
        self.assertIn("readonlypropertyboolcensorLaneVisible:true", compact)
        self.assertIn('text:"Приглушение·"+root.censorRanges.length', compact)
        self.assertIn('help:"Приглушитьисходныйзвукна0,4с·Ctrl+B"', compact)

    def test_composition_preview_stop_resets_playback_and_dsp(self):
        composition = (UI / "CompositionPreview.qml").read_text(encoding="utf-8")
        compact = "".join(composition.split())
        self.assertIn("functionstop(){playing=false;backend.stopDsp()}", compact)
        self.assertIn("root.stop()", compact)

    def test_source_preview_advances_timeline_playhead(self):
        compact = "".join(MAIN.split())
        self.assertIn("functionsyncSourcePlayback(positionMs)", compact)
        self.assertIn("onPositionChanged:win.syncSourcePlayback(player.position)", compact)
        self.assertIn("editorTimeline.cursor=next", compact)

    def test_export_button_saves_a_copy_of_the_rendered_mp4(self):
        compact = "".join(MAIN.split())
        qt = (ROOT / "native/src/qt_main.cpp").read_text(encoding="utf-8")
        qt_compact = "".join(qt.split())
        # The thumbnail now previews the video. Only the export action may start a copy.
        button = compact.split('ActionButton{text:"Экспорт";glyph:"download"', 1)[1].split('}', 1)[0]
        self.assertNotIn("win.showPreview", button)
        self.assertIn("onClicked:win.exportResult(resultCard.modelData)", button)
        self.assertIn("onClicked:win.showPreview(resultCard.modelData.id", compact)
        self.assertIn("leturl=backend.exportFileUrl(e.id)", compact)
        self.assertIn("backend.copyExport(win.exportTargetId,selectedFile)", compact)
        self.assertIn("Q_INVOKABLEQUrlexportFileUrl", qt_compact)
        self.assertIn("Q_INVOKABLEboolcopyExport", qt_compact)

    def test_shorts_count_limit_and_default_framing(self):
        compact = "".join(MAIN.split())
        production = (ROOT / "AppPayload/clipper/production.py").read_text(encoding="utf-8")
        jobs = (ROOT / "AppPayload/clipper/jobs.py").read_text(encoding="utf-8")
        episodes = (ROOT / "AppPayload/clipper/episode_engine.py").read_text(encoding="utf-8")
        self.assertIn("StudioSpinBox{id:count;from:1;to:200;value:5;editable:true", compact)
        framing = (UI / "ShortsFraming.qml").read_text(encoding="utf-8")
        self.assertIn("ShortsFraming{id:shortFraming", compact)
        self.assertIn("property int currentIndex: 1", framing)
        self.assertIn('k:1,title:"Весь кадр"', framing)
        self.assertIn('k:0,title:"Обрезать края"', framing)
        self.assertIn("picker.currentIndex=modelData.k", framing)
        self.assertIn('short_framing:shortFraming.currentIndex?"contain":"crop"', compact)
        self.assertIn("framing=obj.get('short_framing','contain')", "".join(production.split()))
        self.assertIn("_int(obj,'short_count',5,1,MAX_SHORTS)", "".join(production.split()))
        self.assertIn("0<=short_count<=MAX_SHORTS", "".join(jobs.split()))
        self.assertIn("0<=count<=MAX_SHORTS", "".join(episodes.split()))
        self.assertIn("min(MAX_SHORTS,max(count*2,count))", "".join(episodes.split()))

    def test_composition_preview_can_play_project(self):
        composition = (UI / "CompositionPreview.qml").read_text(encoding="utf-8")
        compact = "".join(composition.split())
        self.assertIn('functiontoggle(){if(playing){stop();return}', compact)
        self.assertIn("backend.restartPreviewClock()", compact)
        self.assertIn('readonlypropertyrealratio:timeline.aspect==="9:16"?9/16:timeline.aspect==="1:1"?1:16/9', compact)

    def test_export_result_card_keeps_action_buttons_inside(self):
        compact = "".join(MAIN.split())
        self.assertIn("implicitHeight:136;height:implicitHeight", compact)

    def test_project_renderer_outputs_the_exact_project_frame_count(self):
        render = (ROOT / "AppPayload/clipper/project_render.py").read_text(encoding="utf-8")
        compact = "".join(render.split())
        self.assertIn("tpad=stop_mode=clone:stop_duration={2*frame_duration:.8f},trim=end_frame={clip_frames}", compact)
        self.assertIn("trim=end_frame={total_frames}", compact)
        self.assertIn("'-frames:v',str(total_frames)", compact)

    def test_timeline_drag_and_transition_regressions(self):
        timeline = (UI / "Timeline.qml").read_text(encoding="utf-8")
        compact = "".join(timeline.split())
        project = (ROOT / "AppPayload/clipper/project.py").read_text(encoding="utf-8")
        project_compact = "".join(project.split())
        self.assertGreaterEqual(compact.count("preventStealing:true"), 2)
        self.assertIn("(!linked||c.link_id!==linked)", compact)
        self.assertIn("if(!cursorInside&&Math.abs(cursor-v)<delta)best=cursor", compact)
        self.assertIn("if(!cursorInside&&Math.abs(cursor-proposed)<threshold)best=cursor", compact)
        self.assertIn('propertyvarautoTransitions:({enabled:true,preset:"dissolve",seconds:.25})', compact)
        self.assertIn("enabled:v.enabled!==false", compact)
        self.assertIn("letrestored=normalizeAudioTracks(p.tracks)", compact)
        self.assertIn("c.transition_auto=autoTransitions.enabled", compact)
        self.assertIn('transition_auto:kind==="video"&&!!autoTransitions.enabled', compact)
        self.assertIn("right.transition_auto=auto", compact)
        self.assertIn("timeline_start:clip.timeline_start+cut-clip.source_in", compact)
        self.assertNotIn("timeline_start:frame(clip.timeline_start+cut-clip.source_in)", compact)
        self.assertIn("'transition_auto':kind=='video'and(clip.get('transition_auto')isTrueor('transition_auto'notinclipandclip.get('transition','cut')=='cut'))", project_compact)

    def test_native_product_version_is_semver_1_0_10(self):
        cargo = (ROOT / "native/Cargo.toml").read_text(encoding="utf-8")
        cmake = (ROOT / "native/CMakeLists.txt").read_text(encoding="utf-8")
        package = (ROOT / "native/package_windows.py").read_text(encoding="utf-8")
        self.assertIn('version = "1.0.11"', cargo)
        self.assertIn("project(ClipperStudio VERSION 1.0.11", cmake)
        self.assertIn("'version':'1.0.11'", package)
        self.assertIn("Clipper Native 1.0.11", package)

    def test_contextual_help_is_available_on_shared_controls_and_production_rows(self):
        style = (UI / "StudioStyle.js").read_text(encoding="utf-8")
        button = (UI / "StudioButton.qml").read_text(encoding="utf-8")
        combo = (UI / "StudioCombo.qml").read_text(encoding="utf-8")
        field = (UI / "StudioField.qml").read_text(encoding="utf-8")
        label = (UI / "StudioLabel.qml").read_text(encoding="utf-8")
        checkbox = (UI / "StudioCheckBox.qml").read_text(encoding="utf-8")
        spinbox = (UI / "StudioSpinBox.qml").read_text(encoding="utf-8")
        cmake = (ROOT / "native" / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn("function explain(value)", style)
        self.assertIn("propertystringhelp:StudioStyle.explain(text)", button.replace(" ", ""))
        self.assertIn("ToolTip.visible:hovered&&help.length>0", combo.replace(" ", ""))
        self.assertIn("ToolTip.visible:hovered&&help.length>0", field.replace(" ", ""))
        self.assertIn("ToolTip.visible:hovered&&help.length>0", checkbox.replace(" ", ""))
        self.assertIn("ToolTip.visible:hovered&&help.length>0", spinbox.replace(" ", ""))
        self.assertIn("HoverHandler", label)
        self.assertIn("Включает поиск веб-камеры", style)
        self.assertIn("help:", MAIN)
        self.assertIn('title: "Clipper · 1.0.11"', MAIN)
        self.assertIn('text:"Анализмоментов"', "".join(MAIN.split()))
        for component in ("StudioDialog.qml", "StudioLabel.qml", "StudioCheckBox.qml", "StudioSpinBox.qml"):
            self.assertIn("ui/" + component, cmake)


if __name__ == "__main__":
    unittest.main()
