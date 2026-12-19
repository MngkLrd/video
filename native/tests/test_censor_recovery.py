"""Reconcile discovery speech with a second ASR pass on the rendered audio."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))

from clipper.profanity import detect_mute_ranges


def cue(a,b,text):
    return {'start':a,'end':b,'text':text}


class CensorRecovery(unittest.TestCase):
    def setUp(self):
        self.source=cue(42,44,'ну бля стой и бля уходи')
        self.words=[cue(0,.15,'ну'),cue(.2,.48,'бля'),cue(.55,.87,'стой'),
                    cue(.92,1.04,'и'),cue(1.48,2,'уходи')]

    def recover(self,words):
        return detect_mute_ranges([{'words':words}],2,reference=[self.source],
                                  parts=[{'start':42,'length':2}])

    def test_existing_mute_does_not_hide_second_missing_word(self):
        first,second=self.recover(self.words)
        self.assertEqual([first],detect_mute_ranges([{'words':self.words}],2))
        self.assertLessEqual(second['start'],1.04)
        self.assertGreaterEqual(second['end'],1.48)
        self.assertGreaterEqual(second['start'],1.02)
        self.assertLessEqual(second['end'],1.50)

    def test_partial_source_alignment_still_recovers_second_word(self):
        self.source['words']=[cue(42.2,42.48,'бля')]
        first,second=self.recover(self.words)
        self.assertLess(first['end'],second['start'])
        self.assertLessEqual(second['start'],1.1)
        self.assertGreaterEqual(second['end'],1.4)

    def test_recognized_replacement_is_not_a_gap(self):
        for token in ('сразу','для','42'):
            with self.subTest(token=token):
                words=self.words+[cue(1.08,1.46,token)]
                self.assertEqual(self.recover(words),detect_mute_ranges([{'words':words}],2))

    def test_ambiguous_or_touching_neighbours_do_not_swallow_speech(self):
        for words in (self.words+[cue(.88,.9,'и')],
                      self.words[:-1]+[cue(1.04,2,'уходи')]):
            self.assertEqual(self.recover(words),detect_mute_ranges([{'words':words}],2))

    def test_coarse_sentence_cannot_recover_across_a_cut(self):
        result=detect_mute_ranges([{'words':self.words}],2,reference=[self.source],
                                  parts=[{'start':42,'length':1.2},{'start':60,'length':.8}])
        self.assertEqual(result,detect_mute_ranges([{'words':self.words}],2))

    def test_longer_gap_requires_both_neighbour_pairs_and_keeps_edges(self):
        source=cue(0,3,'У меня бля один патрон.')
        words=[cue(0,.35,'У'),cue(.35,.8,'меня'),cue(1.92,2.2,'один'),cue(2.2,3,'патрон')]
        def find(rows):
            return detect_mute_ranges([{'words':rows}],3,reference=[source],
                                      parts=[{'start':0,'length':3}])
        mute,=find(words)
        self.assertGreater(mute['start'],.93)
        self.assertLess(mute['end'],1.79)
        self.assertLess(mute['start'],1.12)
        self.assertGreater(mute['end'],1.55)
        self.assertFalse(find(words[1:]))
        self.assertFalse(find(words[:-1]+[cue(2.2,3,'выстрел')]))
        self.assertFalse(find(words+[cue(1.2,1.3,'для')]))
        self.assertFalse(find([*words[:2],cue(2.1,2.2,'один'),words[3]]))
