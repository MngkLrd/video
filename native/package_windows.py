"""Build the migration-only Windows package. Run on a Windows x64 CI host."""
from __future__ import annotations
import hashlib, json, os, shutil, subprocess, sys, tempfile, threading, urllib.request, zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'native'/'build'/'package'
HOST=ROOT/'native'/'build'/'app'
PYTHON_VERSION='3.13.9'
FFMPEG_VERSION='8.0.1'
FFMPEG_HASH='e2aaeaa0fdbc397d4794828086424d4aaa2102cef1fb6874f6ffd29c0b88b673'
FFMPEG_SOURCE='894da5ca7d'

def run(*args,env=None,cwd=None):
    subprocess.run([str(x) for x in args],check=True,env=env,cwd=cwd)

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def download(url,path,expected=None):
    print('Download',url,flush=True)
    req=urllib.request.Request(url,headers={'User-Agent':'Clipper-Native-CI'})
    with urllib.request.urlopen(req,timeout=90) as r,path.open('wb') as f:shutil.copyfileobj(r,f)
    value=digest(path)
    if expected and value!=expected:raise RuntimeError('SHA256 mismatch: '+path.name)
    return value

def copy_payload():
    ignore=shutil.ignore_patterns('__pycache__','*.pyc','user_data','tests','*.log')
    shutil.copytree(HOST,OUT,ignore=ignore)
    shutil.copytree(ROOT/'AppPayload',OUT/'AppPayload',ignore=ignore)
    for name in ('LICENSE','LICENSE.txt'):
        if (ROOT/name).is_file():shutil.copy2(ROOT/name,OUT/name)
    (OUT/'Export').mkdir()

def main():
    if os.name!='nt' or sys.version_info<(3,10):raise SystemExit('Windows host with Python 3.10+ required')
    if OUT.exists():shutil.rmtree(OUT)
    copy_payload()
    runtime=OUT/'runtime';runtime.mkdir()
    third=OUT/'third-party';third.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        pyzip=tmp/'python.zip'
        python_hash=download(f'https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip',pyzip)
        with zipfile.ZipFile(pyzip) as z:z.extractall(runtime)
        (runtime/'python313._pth').write_text('python313.zip\n.\nsite-packages\n../AppPayload\nimport site\n',encoding='ascii')
        packages=runtime/'site-packages'
        run(sys.executable,'-m','pip','install','--disable-pip-version-check','--only-binary=:all:','--platform','win_amd64','--python-version','3.13','--implementation','cp','--abi','cp313','--target',packages,
            'pip','yt-dlp==2026.11.23','faster-whisper==1.2.1','-r',ROOT/'AppPayload/requirements-ai.txt',
            '-r',ROOT/'AppPayload/requirements-vision.txt','-r',ROOT/'AppPayload/requirements-browser.txt')
        ffzip=tmp/'ffmpeg.zip'
        download(f'https://github.com/GyanD/codexffmpeg/releases/download/{FFMPEG_VERSION}/ffmpeg-{FFMPEG_VERSION}-essentials_build.zip',ffzip,FFMPEG_HASH)
        ffroot=runtime/'ffmpeg';ffroot.mkdir()
        with zipfile.ZipFile(ffzip) as z:
            for item in z.infolist():
                parts=item.filename.split('/')
                if item.is_dir() or len(parts)<2:continue
                if parts[-1] in ('ffmpeg.exe','ffprobe.exe','ffplay.exe','LICENSE','LICENSE.txt','README.txt'):
                    with z.open(item) as src,(ffroot/parts[-1]).open('wb') as dest:shutil.copyfileobj(src,dest)
        download('https://codeload.github.com/FFmpeg/FFmpeg/tar.gz/'+FFMPEG_SOURCE,third/f'ffmpeg-source-{FFMPEG_SOURCE}.tar.gz')
        # Include the upstream model using the existing hash-verifying downloader.
        sys.path.insert(0,str(ROOT/'AppPayload'))
        from clipper.whisper_delivery import model_catalog,transfer
        entry=model_catalog()['tiny'];model=OUT/'AppPayload/models/whisper/tiny';model.mkdir(parents=True,exist_ok=True)
        for file,meta in entry['files'].items():
            transfer(f"https://huggingface.co/Systran/faster-whisper-tiny/resolve/{entry['revision']}/{file}?download=true",model/file,meta,lambda n:None,threading.Event())
    # The embedded runtime, rather than the runner Python, validates every import.
    env={**os.environ,'PATH':str(runtime/'ffmpeg')+os.pathsep+str(runtime)+os.pathsep+os.environ.get('PATH',''),
         'PLAYWRIGHT_BROWSERS_PATH':str(runtime/'ms-playwright')}
    run(runtime/'python.exe','-X','utf8','-c','import faster_whisper,cv2,yt_dlp,playwright,pip; print("Portable imports OK")',env=env)
    run(runtime/'python.exe','-m','playwright','install','chromium',env=env)
    run(runtime/'ffmpeg/ffmpeg.exe','-version',env=env)
    deps=subprocess.check_output([str(runtime/'python.exe'),'-m','pip','list','--format=json','--disable-pip-version-check'],env=env,text=True)
    (OUT/'BUILD_NATIVE.json').write_text(json.dumps({'version':'0.50.0-alpha.8.0','commit':os.environ.get('GITHUB_SHA',''),
        'python':PYTHON_VERSION,'python_archive_sha256':python_hash,'ffmpeg':FFMPEG_VERSION,'ffmpeg_archive_sha256':FFMPEG_HASH,
        'ffmpeg_source':FFMPEG_SOURCE,'packages':json.loads(deps),'whisper_tiny_revision':entry['revision'],'qt':'6.8.3'},indent=2),encoding='utf-8')
    qtroot=Path(os.environ['QT_ROOT_DIR'])
    if (qtroot/'LICENSES').is_dir():shutil.copytree(qtroot/'LICENSES',third/'Qt-LICENSES')
    (third/'Qt-NOTICE.txt').write_text('Qt 6.8.3 open-source LGPLv3/GPL components, dynamically linked. Source: https://download.qt.io/archive/qt/6.8/6.8.3/single/qt-everywhere-src-6.8.3.tar.xz\nLicense texts: https://www.qt.io/licensing/open-source-lgpl-obligations\nQt DLLs may be replaced by compatible independently built Qt libraries. No restriction on reverse engineering for debugging such modifications.\n',encoding='utf-8')
    (OUT/'README_NATIVE_RU.txt').write_text('Clipper Native 0.50.0 Alpha 8.0\nРаспакуйте весь ZIP в отдельную папку, запустите ClipperNative.exe. Не запускайте ClipperStudio.exe напрямую.\nВ комплекте Python, FFmpeg, Qt, Tiny Whisper, OpenCV, Chromium для Live Scout. Qwen/Ollama подключаются отдельно из AI. Рабочие данные находятся в AppPayload/user_data/native-migration. Не заменяйте папку старого приложения.\nGPU: автоматический выбор с приоритетом AMD; AMF/NVENC проверяются только для выбранного производителя. При недоступности AMF используется CPU без проверки NVIDIA. Физические GPU-тесты и полный функциональный паритет не подтверждены.\n',encoding='utf-8')
    print('Package prepared:',OUT,flush=True)
if __name__=='__main__':main()
