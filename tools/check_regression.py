#!/usr/bin/env python3
"""Deterministic source-only regression gate. Does not create an EXE or fetch AI models."""
from __future__ import annotations
import argparse,os,re,shutil,subprocess,sys,tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

def run(cmd,*,cwd=ROOT,env=None,timeout=180):
    print('+',' '.join(map(str,cmd)),flush=True)
    subprocess.run(cmd,cwd=cwd,env=env,check=True,timeout=timeout)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--quick',action='store_true',help='Only latest editor and caption regressions')
    p.add_argument('--go-vet',action='store_true',help='Check Windows Go types without building an EXE')
    p.add_argument('--ui',action='store_true',help='Optional Chromium integration smoke (playwright installed)')
    args=p.parse_args()
    version=(ROOT/'VERSION.txt').read_text(encoding='utf-8').splitlines()[0].split()[-1]
    for rel in ['BUILD_INFO.txt','README.md','AppPayload/clipper/__init__.py','AppPayload/clipper/server.py',
                'AppPayload/web/index.html','desktop/main_windows.go','desktop/winres/winres.json']:
        if version not in (ROOT/rel).read_text(encoding='utf-8'):raise SystemExit('Version mismatch: '+rel)
    for p in (ROOT/'AppPayload').rglob('*.py'):
        if 'user_data' not in p.parts and 'models' not in p.parts:compile(p.read_bytes(),str(p),'exec')
    for exe in ('node','ffmpeg','ffprobe'):
        if not shutil.which(exe):raise SystemExit('Required executable missing: '+exe)
    for p in (ROOT/'AppPayload/web').glob('*.js'):
        run(['node','--check',str(p)],timeout=20)
    filters=subprocess.check_output(['ffmpeg','-hide_banner','-filters'],text=True,timeout=15)
    for name in ['ass','subtitles','afftdn','acompressor','dynaudnorm','alimiter']:
        if not re.search(r'\b'+name+r'\b',filters):raise SystemExit('Missing FFmpeg filter: '+name)
    with tempfile.TemporaryDirectory(prefix='clipper-regression-') as td:
        env={**os.environ,'CLIPPER_SHARED_LIBRARY':str(Path(td)/'media'),'CLIPPER_COMPONENTS_DIR':str(Path(td)/'components'),
             'PYTHONDONTWRITEBYTECODE':'1'}
        command=[sys.executable,'-m','unittest']
        if args.quick:command+=['tests.test_v0413_audio_mixer','tests.test_v0412_editor_media','tests.test_v0411_caption_design','-v']
        else:command+=['discover','-s','tests','-t','.','-p','test_*.py','-v']
        run(command,cwd=ROOT/'AppPayload',env=env,timeout=240)
        if args.ui:run([sys.executable,str(ROOT/'tools/browser_smoke.py')],env=env,timeout=120)
    if args.go_vet:
        if not shutil.which('go'):raise SystemExit('Go unavailable.')
        run(['go','vet','./...'],cwd=ROOT/'desktop',env={**os.environ,'GOOS':'windows','GOARCH':'amd64','CGO_ENABLED':'0'},timeout=120)
    print('Regression gate passed (source/synthetic fixtures only).')
if __name__=='__main__':main()
