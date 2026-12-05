import sys
import unittest
from unittest.mock import patch

from clipper.fast_scan import StreamSource, scan_pcm_source


class TwitchAudioRegression(unittest.TestCase):
    @staticmethod
    def _pcm_writer(seconds, sample_rate=16000):
        size = int(seconds * sample_rate * 2)
        code = (
            "import sys; n=" + str(size) + "; block=b'\\0'*32768; "
            "\nwhile n:\n m=min(n,len(block)); sys.stdout.buffer.write(block[:m]); "
            "sys.stdout.buffer.flush(); n-=m\n"
        )
        return [sys.executable, '-u', '-c', code]

    def test_audio_only_failure_falls_back_to_video_audio_with_short_bootstrap(self):
        audio_url = 'https://cdn.invalid/audio.m3u8'
        video_url = 'https://cdn.invalid/video_160p.m3u8'
        duration = 75
        media = {'formats': [
            {'url': audio_url, 'protocol': 'm3u8_native', 'acodec': 'mp4a',
             'vcodec': 'none', 'format_id': 'Audio_Only'},
            {'url': video_url, 'protocol': 'm3u8_native', 'acodec': 'mp4a',
             'vcodec': 'avc1', 'format_id': '160p', 'height': 160, 'tbr': 230},
        ]}
        source = StreamSource(audio_url, duration, 'fixture', {}, None, 'Audio_Only', media)
        refreshed = StreamSource(audio_url, duration, 'fixture', {}, None, 'Audio_Only', media)
        commands, statuses, checkpoints = [], [], []

        def make_command(current, offset, executable, sample_rate=16000):
            self.assertEqual(sample_rate,8000)
            commands.append(current.url)
            if current.url == audio_url:
                return [sys.executable, '-c', 'pass']
            return self._pcm_writer(current.duration - offset,sample_rate)

        with patch('clipper.fast_scan.pcm_command', side_effect=make_command):
            stats = scan_pcm_source(
                source, seconds_per_chunk=60, startup_chunk_seconds=15,
                speech=False, cancelled=lambda: False,
                on_chunk=lambda index, end, *args: checkpoints.append(end),
                refresh_source=lambda: refreshed, stall_timeout=1,
                startup_timeout=1, max_retries=1, on_status=statuses.append,
            )

        self.assertEqual(commands, [audio_url, video_url])
        self.assertEqual(checkpoints, [15.0, 75.0])
        self.assertEqual(stats['stream_variant'], '160p')
        self.assertEqual(stats['stream_restarts'], 1)
        self.assertTrue(any('переключаю источник' in status for status in statuses))


if __name__ == '__main__':
    unittest.main()
