"""Optional source-only browser integration; synthetic microphone, not native Windows. """
import sys,tempfile,threading,subprocess,os
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'AppPayload'))
from clipper.server import create_app_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);app,server,address=create_app_server(data_dir=root/'data')
 app.repo.save_settings({'output_dir_mode':'custom','output_dir':str(root/'exports')})
 t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
 try:
  wav=root/'voice.wav';png=root/'photo.png'
  subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=400:duration=2','-c:a','pcm_s16le',str(wav)],check=True)
  subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=red:s=320x240','-frames:v','1','-threads','1',str(png)],check=True)
  with sync_playwright() as pw:
   b=pw.chromium.launch(executable_path=os.environ.get('CLIPPER_TEST_CHROMIUM'),args=['--no-sandbox','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream'])
   page=b.new_page(viewport={'width':1400,'height':900},permissions=['microphone']);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(address);page.wait_for_timeout(600)
   page.evaluate("switchPage('review')")
   page.locator('#wbMediaFileInput').set_input_files([str(wav),str(png)])
   expect(page.locator('#wbMediaImportStatus')).to_contain_text('Добавлено 2/2',timeout=25000)
   page.evaluate("""async () => {
     const img=appState.sources.find(x=>x.kind==='editor_image'),a=appState.sources.find(x=>x.kind==='editor_audio');
     await wbInsertImported(img,null,0);await wbInsertImported(a,null,0);
   }""")
   page.wait_for_timeout(300)
   print('tracks',page.evaluate("timelineTracks.map(t=>[t.type,t.clips.length])"),flush=True)
   assert page.evaluate("timelineTracks.some(t=>t.type==='video'&&t.clips.length)&&timelineTracks.some(t=>t.type==='audio'&&t.clips.length)")
   page.evaluate("switchInspectorTab($('#editorTabAudio'))")
   page.evaluate("timelineSeekOutput(.4)")
   page.locator('#wbFadeIn').fill('.2');page.locator('#wbFadeIn').press('Tab')
   expect(page.locator('#wbFadeIn')).to_have_value('0.2')
   page.locator('#wbEnvelopeDb').fill('-8');page.locator('#wbEnvelopeAdd').click()
   expect(page.locator('#wbEnvelopeRows [data-envelope-db]')).to_have_count(1)
   page.evaluate("timelineSeekOutput(1.4)")
   page.locator('#wbEnvelopeDb').fill('0');page.locator('#wbEnvelopeAdd').click()
   expect(page.locator('#wbEnvelopeRows [data-envelope-db]')).to_have_count(2)
   page.evaluate("timelineSeekOutput(.35)")
   page.locator('#wbMixerOpen').click()
   expect(page.locator('#wbMixerTracks [data-mix-track]')).to_have_count(2)
   page.locator('[data-mix-track="audio-1"] [data-mix-gain]').evaluate("(el)=>{el.value=-6;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));}")
   expect(page.locator('[data-mix-track="audio-1"] [data-mix-gain-label]')).to_have_text('-6.0 дБ')
   page.locator('#wbMixerPlay').click()
   # Meter graph must be connected; Chromium codecs may differ from WebView2.
   page.wait_for_timeout(400)
   assert page.evaluate("!!stateUI.timelineAudioContext")
   page.locator('#wbMixerDone').click()
   page.evaluate("stopTimelinePlayback(false)")
   page.evaluate("timelineSeekOutput(.4)")
   page.locator('#wbAudioAuto').click()
   expect(page.locator('#wbAudioDenoise')).to_have_value('medium')
   page.locator('#wbAudioDb').fill('-6');page.locator('#wbAudioDb').press('Tab')
   page.locator('#wbAudioPreview').click()
   expect(page.locator('#wbAudioPreviewStatus')).to_contain_text('Обработанный звук',timeout=25000)
   page.locator('#wbRecordVoice').click()
   expect(page.locator('#wbRecordVoice')).to_have_text('Остановить и добавить',timeout=10000)
   page.wait_for_timeout(1300);page.locator('#wbRecordVoice').click()
   expect(page.locator('#wbRecordStatus')).to_contain_text('Запись завершена',timeout=25000)
   print('recorded audio clips',page.evaluate("timelineTracks.filter(t=>t.type==='audio').flatMap(t=>t.clips).length"),flush=True)
   assert page.evaluate("timelineTracks.filter(t=>t.type==='audio').flatMap(t=>t.clips).length")>=2
   # Actual export workflow, then check the clear is tied to success.
   page.evaluate("wbOpenExport()");expect(page.locator('#wbExportClearTimeline')).to_be_checked()
   page.locator('#wbExportName').fill('Тест')
   page.locator('#timelineRender').click()
   expect(page.locator('#wbExportPhase')).to_have_text('Экспорт завершён',timeout=60000)
   assert page.evaluate("timelineTracks.every(t=>!t.clips.length)")
   assert not errors,errors
   print('UI: import, fades, automation keyframes, mixer, audio effects, fake mic, real export clear; no page errors',flush=True)
   page.context.close();b.close()
 finally:
  server.shutdown();server.server_close();app.close()
