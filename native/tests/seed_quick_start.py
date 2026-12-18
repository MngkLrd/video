"""Isolated test for Twitch URL routing. The fixture is a cached VOD, no network required."""
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper.storage import Repository
from clipper.core import timestamp


def seed(data, fixture):
    fixture=fixture.resolve(strict=True)
    data.mkdir(parents=True,exist_ok=False)
    repo=Repository(data)
    try:
        now=timestamp()
        repo.add_source(dict(id='b10a12345678',kind='vod',name='Тестовая запись · 90 секунд',
                            original='https://www.twitch.tv/videos/9876543210',local_path=str(fixture),
                            genre='gaming',status='ready',duration=90,width=960,height=540,
                            size=fixture.stat().st_size,fps_num=30,fps_den=1,audio=1,added_at=now,updated_at=now))
    finally:
        repo.close()
    prefs=dict(output='shorts',short_count=1,short_min_seconds=8,short_max_seconds=16,
               quality='fast',genre='gaming',resolution=720,analysis='auto',encoder='cpu',
               short_framing='contain',short_subtitles=False,short_pacing=False,
               webcam_mode='off',webcam_size=67,webcam_trim_borders=True,
               long_mode='digest',min_score=0,combine_shorts=False,mirror=False,
               caption_design={'position':'top','size':1.1})
    (data/'production_preferences.json').write_text(json.dumps(prefs),encoding='utf-8')
    (data/'quick-test-only.flag').write_text('isolated cached fixture')


if __name__=='__main__':
    seed(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
