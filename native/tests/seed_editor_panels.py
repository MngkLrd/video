"""Create a new, disposable directory for the optional CLIPPER_PANEL_CASE Qt test."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper.storage import Repository
from clipper.core import timestamp


def seed(data, fixture, ffmpeg):
    fixture = fixture.resolve(strict=True)
    data = data.resolve()
    data.mkdir(exist_ok=False)
    example = data/'example.mp4'
    subprocess.run([ffmpeg, '-loglevel', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=s=144x256:r=24:duration=1', '-c:v', 'libx264', str(example)], check=True)
    repo = Repository(data)
    try:
        now = timestamp()
        source = 'b10a12345678'
        repo.add_source(dict(id=source, kind='file', name='Проверка прокрутки', original=str(fixture),
                             local_path=str(fixture), genre='auto', status='ready', duration=30, width=960,
                             height=540, size=fixture.stat().st_size, fps_num=30, fps_den=1, audio=1,
                             added_at=now, updated_at=now))
        for i in range(32):
            jid = f'{i+123:012x}'
            p = data/'Export'/f'batch_{jid}'/'short_01.mp4'
            p.parent.mkdir(parents=True, exist_ok=True)
            if i:
                shutil.copy2(example, p)
            repo.add_job(dict(id=jid, source_id=source, kind='local_auto', status='completed',
                              options='{"production":true,"short_count":1,"production_output":"shorts"}',
                              progress=100, output_path=str(p), created_at=now, updated_at=now))
            repo.save_export(source, jid, 'short', 'Момент № '+str(i+1), p)
        (data/'logs').mkdir(exist_ok=True)
        (data/'logs'/'ollama_00000000007c.log').write_text('isolated test')
        (data/'Export'/'keep.txt').write_text('unrelated')
    finally:
        repo.close()
    (data/'panel-fixture-only.flag').write_text('synthetic Qt test only')


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('data', type=Path)
    args.add_argument('fixture', type=Path)
    args.add_argument('--ffmpeg', default='ffmpeg')
    seed(**vars(args.parse_args()))
