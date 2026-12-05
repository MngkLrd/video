import json,sys,subprocess,tempfile,time,shutil,os
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as work,sync_playwright() as pw:
 work=Path(work);fixture=work/'Матч — тест монтажного стола.mp4'
 subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i','testsrc2=size=640x360:rate=30:duration=10','-f','lavfi','-i','sine=frequency=440:duration=10','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(fixture)],check=True)
 data=work/'data';data.mkdir();(data/'settings.json').write_text(json.dumps({'output_dir':str(work/'exports')}))
 backend=subprocess.Popen([sys.executable,str(root/'AppPayload/desktop_backend.py'),str(data)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=root/'AppPayload')
 try:
  origin=backend.stdout.readline().strip().split(' ',1)[1]
  browser=pw.chromium.launch(headless=True,executable_path=os.getenv('CLIPPER_CHROMIUM') or shutil.which('chromium'),args=['--no-sandbox','--autoplay-policy=no-user-gesture-required'])
  context=browser.new_context(viewport={'width':1920,'height':960});page=context.new_page();errors=[]
  page.on('pageerror',lambda e:(errors.append(str(e)),print('ERROR:',e.stack,flush=True)))
  page.goto(origin+'/?desktop=1');page.locator('#serverStatus').get_by_text('Приложение работает').wait_for(timeout=20000)
  page.screenshot(path='wb33_library_empty.png');print('startup',page.evaluate('stateUI.page'),flush=True)
  page.evaluate('(path)=>window.clipperDesktop.importFile(path)',str(fixture));page.wait_for_timeout(800)
  page.screenshot(path='wb33_library.png')
  page.locator('.workspace-nav [data-page=review]').click();page.wait_for_function("()=>document.querySelectorAll('.wb-media-card').length>0")
  page.locator('.wb-media-card').first.click();page.wait_for_function("()=>document.querySelector('#reviewVideo')?.readyState>=2")
  page.screenshot(path='wb33_source.png')
  page.locator('.wb-media-card .wb-media-add').first.click()
  page.wait_for_function("()=>timelineTracks.find(t=>t.type==='video').clips.length===1 && stateUI.timelinePreviewFrameData?.data?.layers?.length")
  print('clip added',page.evaluate('timelineDurationSeconds()'),flush=True);page.screenshot(path='wb35_editor.png')
  # Media drag is a real pointer gesture; no scripted clip creation.
  row=page.locator('[data-track-row="audio-1"]');src=page.locator('.wb-media-card').first
  src.drag_to(row,target_position={'x':140,'y':30})
  page.wait_for_function("()=>timelineTracks.find(t=>t.type==='audio').clips.length===1")
  print('Media bin drag to audio PASS',flush=True)
  page.evaluate("timelineUndo()")
  page.locator('.timeline-clip.video').first.click()
  page.locator('#editorTabFrame').click();page.screenshot(path='wb33_frame.png')
  page.locator('#reviewFraming').select_option('crop')
  page.locator('#wbMonitorSource').click();page.wait_for_timeout(100);assert page.locator('.wb-source-monitor').count()==1
  page.locator('#wbMonitorOutput').click();page.wait_for_timeout(100)
  page.locator('.timeline-clip.video').first.click(button='right');page.locator('.wb-context-menu').wait_for();page.screenshot(path='wb33_context.png');page.keyboard.press('Escape')
  page.locator('#wbExportOpen').click();assert page.locator('#wbExportDialog').is_visible();page.screenshot(path='wb33_export.png');page.locator('#wbExportDialog [data-dialog-close]').first.click()
  page.locator('#wbExportOpen').click()
  with page.expect_response(lambda r:'/api/jobs/timeline' in r.url) as export_response:
   page.locator('#timelineRender').click()
  assert export_response.value.json().get('ok'),export_response.value.json()
  page.wait_for_function("()=>appState.jobs.some(j=>j.kind==='timeline'&&['completed','failed'].includes(j.status))",timeout=90000)
  assert page.evaluate("appState.jobs.find(j=>j.kind==='timeline').status==='completed'"),page.evaluate("appState.jobs.find(j=>j.kind==='timeline')")
  assert page.evaluate("stateUI.page==='review'")
  print('Real MP4 export dialog PASS',flush=True)
  old=page.locator('.editor-media-panel').bounding_box()['width'];b=page.locator('#wbMediaDivider').bounding_box();page.mouse.move(b['x']+2,b['y']+60);page.mouse.down();page.mouse.move(b['x']+62,b['y']+60,steps=8);page.mouse.up();new=page.locator('.editor-media-panel').bounding_box()['width'];assert new>old+20,(old,new)
  old=page.locator('.creator-editor-grid').bounding_box()['height'];b=page.locator('#editorTimelineDivider').bounding_box();page.mouse.move(b['x']+300,b['y']+3);page.mouse.down();page.mouse.move(b['x']+300,b['y']+93,steps=8);page.mouse.up();new=page.locator('.creator-editor-grid').bounding_box()['height'];assert new>old+40,(old,new)
  page.locator('#wbResetLayout').click()
  page.locator('#wbLayoutMedia').click();assert page.locator('#page-review').evaluate("e=>e.classList.contains('wb-hide-media')");page.locator('#wbLayoutMedia').click()
  for width,height in [(1920,960),(1440,900),(1280,720),(1024,640),(760,600)]:
   page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(250);page.screenshot(path=f'wb33_{width}.png')
   bounds=page.evaluate("""()=>({doc:document.documentElement.scrollWidth,win:innerWidth,grid:document.querySelector('.creator-editor-grid').getBoundingClientRect().height,timeline:document.querySelector('#timelineStudio').getBoundingClientRect().height,viewport:innerHeight})""")
   print('layout',width,height,bounds,flush=True);assert bounds['doc']<=width+2,bounds
  page.set_viewport_size({'width':1440,'height':900});page.evaluate("paintTheme('light')");page.wait_for_timeout(100);page.screenshot(path='wb33_light.png');page.evaluate("paintTheme('dark')")
  for p in ['sources','create','studio','quick-scan','highlights','live-scout','jobs','components','settings','batch-studio','subtitles']:
   page.evaluate('(p)=>switchPage(p)',p);page.wait_for_timeout(100);page.screenshot(path=f'wb33_page_{p}.png')
  page.evaluate("switchPage('sources')")
  assert page.locator('#wbResumeDraft').is_visible()
  page2=page.context.new_page();page2.goto(origin+'/?desktop=1');page2.locator('#serverStatus').get_by_text('Приложение работает').wait_for(timeout=20000)
  page2.locator('#wbResumeDraft').click()
  page2.wait_for_function("()=>timelineDurationSeconds()>=9.9")
  print('Restore draft PASS',flush=True);page2.close()
  page.evaluate("switchPage('create')")
  page.locator('[data-production-source=library]').click()
  page.locator('#productionLibrary').select_option(index=1)
  page.locator('[data-production-output=shorts]').click()
  page.locator('#productionShortMin').fill('3');page.locator('#productionShortMax').fill('6')
  page.locator('#productionCount').fill('2')
  page.screenshot(path='wb35_production.png')
  assert page.locator('#productionSummary').inner_text().startswith('2 Shorts')
  # Real API accepts a single local production request. Job status stays in the same screen.
  with page.expect_response(lambda r:'/api/production/start' in r.url) as response:
   page.locator('#productionStart').click()
  result=response.value.json();assert result.get('ok'),result
  print('Production job accepted',result.get('id'),flush=True)
  assert page.evaluate("stateUI.page==='create'")
  assert not errors,errors
  print('PASS',flush=True)
  browser.close()
 finally:
  backend.stdin.close()
  try:backend.wait(timeout=10)
  except subprocess.TimeoutExpired:backend.terminate()
