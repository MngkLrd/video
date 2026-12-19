"""Short reaction selection on the real local path, with synthetic Whisper rows."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))

from clipper.episode_engine import build_episode_plan,episode_candidates
from clipper.remote import ranged_shorts


def line(a,b,text):
    return {'start':a,'end':b,'text':text}


def scan(rows,levels=None):
    return episode_candidates(45,levels or [-26]*45,rows)


def micro(c):
    return c['signals'].get('micro_moment')


class MicroMoments(unittest.TestCase):
    def test_whisper_laughter_variants_need_context(self):
        from clipper.voice_activity import _LAUGH
        setup = line(2, 6, 'На рыбалке я поймал свой ботинок.')
        for sound in ('Хехех!', 'Хе-хе', 'Хи хи!', 'Ахах', 'Ха-ха', '[смех]'):
            with self.subTest(sound=sound):
                reply = line(6.1, 7.3, sound)
                self.assertTrue(any(map(micro, scan([setup, reply]))))
                self.assertFalse(any(map(micro, scan([reply]))))
        for text in ('в цехе химии', 'уехали', 'на мехах', 'ха', 'ехали', 'эх'):
            self.assertIsNone(_LAUGH.search(text))

    def test_short_punchline_survives_review_on_vod_offset(self):
        rows=[line(1,8,'С утра мы обсуждали стратегию и производство важных материалов.'),
              line(8,10,'Кто сегодня за рулём?'),line(10,12,'Мой кот с правами!'),
              line(12,13,'Ахахаха!'),line(13,20,'Учитель вчера принимал экзамен по математике.')]
        candidates=scan(rows)
        for combine in (False,True):
            clip,=ranged_shorts(candidates,1,5,15,20,1,34,rows,combine=combine)
            self.assertTrue(micro(clip))
            self.assertEqual((clip['start'],clip['end']),(8,13))
            self.assertNotIn('parts',clip)
            self.assertTrue(clip['auto_review']['answer'])
            self.assertNotIn('Учитель',clip['transcript'])
        # The regular, wider candidates are still available for the long edit.
        plan=build_episode_plan(candidates,rows,45,target_seconds=30)
        self.assertTrue(plan['scenes'])
        self.assertFalse(any(map(micro,plan['scenes'])))

    def test_fast_delivery_and_no_padding_into_next_story(self):
        rows=[line(8,9,'Кто сегодня за рулём?'),line(9,9.6,'Мой кот!'),
              line(9.6,10,'Ахахаха!'),line(10.9,14,'А теперь о школе.')]
        candidates=scan(rows)
        chosen,=ranged_shorts(candidates,1,3,3,20,0,45,rows,combine=False)
        self.assertTrue(micro(chosen))
        self.assertEqual(chosen['seconds'],3)
        self.assertLessEqual(chosen['start'],8)
        self.assertGreaterEqual(chosen['end'],10)
        self.assertLess(chosen['end'],10.9)
        self.assertFalse(ranged_shorts(list(filter(micro,candidates)),1,6,12,0,0,45,rows,combine=True))

    def test_varied_reactions_without_loudness(self):
        for rows in ([line(8,10,'Смотрите, я сейчас попаду!'),line(10,11,'Промазал!')],
                     [line(8,10,'Уронил мышку в кружку!'),line(10,11,'Да ладно!')],
                     [line(8,11,'Вместо танка вызвал такси! Ахахаха!')]):
            with self.subTest(rows=rows):
                clip,=ranged_shorts(scan(rows),1,3,15,20,0,45,rows,combine=False)
                self.assertTrue(micro(clip))
                self.assertLessEqual(clip['start'],8)
                self.assertGreaterEqual(clip['end'],11)

    def test_fragmented_setup_restored_but_not_across_boundaries(self):
        rows=[line(1,4,'Сейчас я попаду по тарелке с первой'),
              line(4,5.1,'попытки.'),line(5.5,6.6,'Промазал.')]
        candidates=scan(rows)
        micro_clips=list(filter(micro,candidates))
        self.assertEqual(len(micro_clips),1)
        clip,=ranged_shorts(micro_clips,1,5,15,20,0,45,rows,combine=False)
        self.assertLessEqual(clip['start'],1)
        self.assertGreaterEqual(clip['end'],6.6)
        for left in (line(1,4,'Сейчас я попаду по тарелке!'),
                     line(1,3,'Сейчас я попаду по тарелке с первой')):
            self.assertFalse(any(map(micro,scan([left]+rows[1:]))))

    def test_final_comparison_rejects_mixed_winner_only_when_micro_fits(self):
        rows=[line(2,6,'Вместо танка я вызвал такси.'),
              line(6.1,7.2,'Да ладно!'),
              line(8,13,'В магазине продаются ягоды и свежие фрукты.')]
        narrow,=filter(micro,scan(rows))
        broad={'mode':'episode_signals','start':1.9,'end':13.1,'score':89,
               'transcript':' '.join(r['text'] for r in rows),'signals':{}}
        def choose(minimum=5,review=True,extra=broad):
            return ranged_shorts([extra,narrow],1,minimum,15,15,0,45,rows,
                                 combine=False,review=review)[0]
        self.assertTrue(micro(choose()))
        self.assertFalse(micro(choose(10)))
        self.assertFalse(micro(choose(review=False)))
        self.assertFalse(micro(choose(extra={**broad,'mode':'ollama_reviewed'})))
        self.assertFalse(micro(choose(extra={**broad,'mode':'manual'})))
        rows[-1]=line(8,13,'Такси приехало быстрее, чем старая машина.')
        self.assertFalse(micro(choose()))
        rows[-1]=line(8,13,'Потому что я нажал соседнюю кнопку.')
        self.assertFalse(micro(choose()))

    def test_internal_explanation_does_not_link_previous_story(self):
        rows=[line(1,6,'Вечером идём встречать друзей на вокзал.'),
              line(6.7,9,'Почему отключили свет, потому что я'),
              line(9,12,'заплатил за телефон, хахаха.')]
        narrow,=filter(micro,scan(rows))
        broad={'mode':'episode_signals','start':.9,'end':12.1,'score':89,
               'transcript':' '.join(r['text'] for r in rows),'signals':{}}
        clip,=ranged_shorts([broad,narrow],1,5,15,20,0,45,rows,combine=False)
        self.assertTrue(micro(clip))
        self.assertGreaterEqual(clip['start'],6.)
        self.assertLessEqual(clip['start'],6.7)

    def test_noise_ads_topic_changes_and_loops_are_not_micro_moments(self):
        laugh=line(8,9,'Ахахаха!')
        levels=[-28]*45
        levels[8]=-3
        for rows in ([],[laugh],[line(7,8,'Бля!'),laugh],
                     [line(5,8,'Берите скидку по моей ссылке!'),laugh],
                     [line(5,8,'У меня сломалась мышка!'),laugh,line(9,10,'Ахахаха!')],
                     [line(5,8,'Учитель принимает экзамен.'),line(8,10,'А теперь про кота!'),line(10,11,'[смех]')],
                     [line(5,8,'Учитель принимает экзамен.'),line(8,10,'Да ладно, кот убежал!')]):
            with self.subTest(rows=rows):
                self.assertFalse(any(map(micro,scan(rows,levels))))
