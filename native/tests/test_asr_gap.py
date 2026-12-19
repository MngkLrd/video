"""Regression tests for bounded post-overlap recovery, no model needed."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))

from clipper import fast_scan as scan


def phrase(a,b,text):
    return {'start':a,'end':b,'text':text,
            'words':[{'word':text,'start':a,'end':b}]}


class GapRepair(unittest.TestCase):
    def setUp(self):
        self.previous='Сейчас расскажу как мы с друзьями ходили в кино.'
        self.rows=[phrase(12.1,15.2,'Сейчас расскажу как мы с друзьями ходили в кафе.'),
                   phrase(15.3,17.,'Следующий вопрос.')]
        self.new=[phrase(.5,4.,'Кто сегодня привёз домой целый ящик картошки?'),
                  phrase(4.2,9.,'Оказывается сосед решил открыть ресторан.'),
                  phrase(10.,15.1,'Я только сейчас об этом узнал.')]
        self.audio=range(22*scan.SAMPLE_RATE)
        self.retry=Mock(return_value=self.new)

    def recover(self,rows=None):
        return scan._repair_context_echo(self.rows if rows is None else rows,self.previous,
                                         self.audio,self.retry,lambda:False)

    @patch.object(scan,'_speech_in_gap',return_value=True)
    def test_exactly_one_prefix_preserves_alignment_and_following_turn(self,vad):
        fixed=self.recover()
        vad.assert_called_once_with(self.audio[:round(12.1*scan.SAMPLE_RATE)])
        self.retry.assert_called_once_with(self.audio[:round(15.2*scan.SAMPLE_RATE)])
        self.assertEqual(fixed,self.new+self.rows[1:])
        self.assertIs(fixed[-1],self.rows[-1])

    @patch.object(scan,'_speech_in_gap')
    def test_no_extra_work_on_normal_pause_no_overlap_or_oversized_prefix(self,vad):
        for rows in ([],[phrase(1,2,self.previous)],[phrase(18,19,'Новая тема без повтора.')],
                     [phrase(14,32,self.previous)], [phrase(10,15,self.previous),phrase(14,19,'Другие слова.')]):
            self.assertIs(self.recover(rows),rows)
        vad.assert_not_called()
        self.retry.assert_not_called()

    @patch.object(scan,'_speech_in_gap',return_value=False)
    def test_music_or_silence_never_triggers_second_decode(self,vad):
        self.assertIs(self.recover(),self.rows)
        self.retry.assert_not_called()

    @patch.object(scan,'_speech_in_gap',return_value=True)
    def test_bad_output_does_not_replace_original(self,vad):
        for result in ([],self.rows,self.new[:1],self.new[:2],
                       self.new[:2]+[phrase(9.2,15,self.previous)],
                       self.new[:2]+[phrase(9.2,15.4,'Выход за конец.')]):
            self.retry.return_value=result
            self.assertIs(self.recover(),self.rows)
        self.retry.side_effect=RuntimeError('Model unavailable')
        self.assertIs(self.recover(),self.rows)
        self.retry.side_effect=InterruptedError('Cancelled')
        with self.assertRaises(InterruptedError):self.recover()
