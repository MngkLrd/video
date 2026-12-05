"""Package current Git source using a pinned existing Windows vendor bundle."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT=Path(__file__).resolve().parent.parent

def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def source_files():
    root_names={'LICENSE','VERSION.txt','BUILD_INFO.txt','README.md','README_RU.md','TEST_REPORT_RU.md','BASELINE_V0.38.3_SHA256.txt','AGENTS.md','build_desktop.ps1','.gitignore'}
    for p in ROOT.iterdir():
        if p.is_file() and (p.name in root_names or p.suffix=='.bat'):yield p
    for name in ('AppPayload','desktop','third-party','docs','tools'):
        for p in (ROOT/name).rglob('*'):
            if not p.is_file() or p.is_symlink():continue
            rel=p.relative_to(ROOT);key=rel.as_posix()
            if '__pycache__' in rel.parts or p.suffix in {'.pyc','.syso','.zip','.tar.gz','.log'}:continue
            if key.startswith(('AppPayload/user_data/','AppPayload/models/whisper/tiny/')):continue
            if key.startswith('AppPayload/models/whisper/') and p.name!='LICENSE-Whisper.txt':continue
            yield p

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor-bundle',type=Path,required=True)
    parser.add_argument('--exe',type=Path,default=ROOT/'Twitch_AI_Clipper.exe')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    vendor=args.vendor_bundle.resolve();exe=args.exe.resolve()
    manifest=json.loads((ROOT/'docs/vendor-bundle.json').read_text(encoding='utf-8'))
    if not vendor.is_file() or vendor.stat().st_size!=manifest['size_bytes'] or sha256(vendor)!=manifest['sha256']:
        raise SystemExit('Wrong vendor bundle: expected the exact size and SHA-256 in docs/vendor-bundle.json')
    if not exe.is_file():raise SystemExit('Build the Windows executable first.')
    with exe.open('rb') as f:
        if f.read(2)!=b'MZ':raise SystemExit('Executable is not a Windows PE file.')
    version=(ROOT/'VERSION.txt').read_text(encoding='utf-8').splitlines()[0].split()[-1]
    dest=(args.output or ROOT/'dist'/f'Twitch_AI_Clipper_v{version}_Windows_x64.zip').resolve()
    if dest==vendor or dest==exe:raise SystemExit('Output must not overwrite inputs.')
    dest.parent.mkdir(parents=True,exist_ok=True)
    temp=dest.with_suffix('.partial')
    try:
        with zipfile.ZipFile(vendor,'r') as base,zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as output:
            selected=[i for i in base.infolist() if not i.is_dir() and (i.filename.startswith(tuple(manifest['vendor_prefixes'])) or i.filename in manifest['vendor_files'])]
            names=set()
            for item in selected:
                name=item.filename
                if name.startswith('/') or '\\' in name or '..' in name.split('/'):raise ValueError('Unsafe vendor path')
                if name in names:raise ValueError('Duplicate vendor file')
                names.add(name)
                with base.open(item) as r,output.open(name,'w',force_zip64=True) as w:shutil.copyfileobj(r,w,1024*1024)
            for p in source_files():
                name=p.relative_to(ROOT).as_posix()
                if name not in names:output.write(p,name);names.add(name)
            output.write(exe,'Twitch_AI_Clipper.exe')
            output.writestr('Export/','')
        with zipfile.ZipFile(temp,'r') as z:
            bad=z.testzip()
            if bad:raise ValueError('Bad ZIP entry: '+bad)
        temp.replace(dest)
    finally:temp.unlink(missing_ok=True)
    print(f'{dest} ({dest.stat().st_size} bytes), SHA-256 {sha256(dest)}')

if __name__=='__main__':main()
