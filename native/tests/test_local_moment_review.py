"""Regression scenarios for the local editorial pass. No downloads or model required."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))

from clipper.episode_engine import episode_candidates, group_story_shorts, select_shorts
from clipper.remote import clip_rows, ranged_shorts
from clipper.short_review import Neighbourhood, diverse, frame_layout
from clipper.voice_activity import measure_voice, reaction_points


def phrase(a,b,text):
    return {'start':a,'end':b,'text':text}


def scene(a,b,text='',score=55):
    return {'start':a,'end':b,'score':score,'transcript':text,'mode':'episode_signals',
            'signals':{'anchor_offset':(b-a)*.6,'beats':[],'reactions':[]}}


class StoryReview(unittest.TestCase):
    def test_promised_shot_and_reaction_remain_continuous(self):
        rows=[phrase(2,5,'Смотрите, я сейчас попаду с одной пули!'),
              phrase(16,19,'Получилось, попал прямо в цель!'),
              phrase(19.2,21,'Ахахаха, не ожидал!')]
        levels=[-30.]*35
        levels[15]=-5.
        candidates=episode_candidates(35,levels,rows,'gaming')
        selected=group_story_shorts(candidates,1,14,24,0,35,rows)
        self.assertTrue(selected)
        item=selected[0]
        self.assertNotIn('parts',item)
        self.assertLessEqual(item['start'],2)
        self.assertGreaterEqual(item['end'],19)
        self.assertTrue(item['auto_review']['setup'])
        self.assertTrue(item['auto_review']['payoff'])

    def test_distinct_topics_with_music_and_no_silence(self):
        rows=[phrase(0,12,'В итоге мы выиграли матч и спасли команду!'),
              phrase(12,26,'Мой кот вчера уронил стакан со стола.')]
        candidates=episode_candidates(26,[-27.]*26,rows)
        self.assertTrue(candidates)
        self.assertTrue(all(c['end']<=12 or c['start']>=12 for c in candidates))
        self.assertFalse(group_story_shorts(candidates,1,20,24,0,26,rows,combine=True))

    def test_explicit_combination_cannot_skip_another_conversation(self):
        subject='Стратегия команды изменилась после первой ошибки защиты.'
        rows=[phrase(1,7,subject),phrase(7.5,8.5,'А теперь о музыке.'),phrase(9,15,subject)]
        candidates=[scene(1,7,subject),scene(9,15,subject)]
        self.assertFalse(group_story_shorts(candidates,1,12,12,0,16,rows,combine=True))

    def test_no_join_across_a_long_gap_even_with_identical_words(self):
        text='Команда обсудила тактику следующего матча и оборону крепости.'
        candidates=[scene(2,8,text),scene(24,30,text)]
        chosen=group_story_shorts(candidates,1,12,12,0,32,combine=True)
        self.assertTrue(all(not row.get('parts') for row in chosen))

    def test_question_beats_fillers_only_with_response(self):
        rows=[phrase(0,4,'Ну, короче, вот, это самое.'),
              phrase(5,9,'Почему команда отступила?'),
              phrase(9.2,14,'Потому что соперник перекрыл дорогу.')]
        review=Neighbourhood(scene(0,15),7,0,15,rows)
        direct=review.assess(4.85,14.2)
        self.assertTrue(direct['answer'])
        self.assertGreater(direct['opening'],review.assess(0,14.2)['opening'])
        self.assertGreater(direct['delta'],review.assess(4.85,9)['delta'])

    def test_late_hook_does_not_get_opening_credit(self):
        row=phrase(0,8,'Пока идёт загрузка, смотрите, что будет!')
        row['words']=[phrase(0,.7,'Пока'),phrase(.8,1.3,'идёт'),phrase(1.4,2.4,'загрузка,'),
                      phrase(5,6,'смотрите,'),phrase(6,7,'что'),phrase(7,8,'будет!')]
        review=Neighbourhood(scene(0,8),6,0,8,[row],[row])
        self.assertLess(review.assess(0,8)['opening'],.7)

    def test_only_bounded_shortlist_compares_alternatives(self):
        pool=[scene(i*16,i*16+12) for i in range(60)]
        metrics={}
        chosen=select_shorts(pool,3,10,15,0,960,metrics=metrics)
        self.assertEqual(len(chosen),3)
        self.assertEqual(metrics['reviewed'],12)
        self.assertLessEqual(metrics['cuts_compared'],48)
        with self.assertRaises(InterruptedError):
            select_shorts(pool,3,10,15,0,960,cancelled=lambda:True)

    def test_remote_range_keeps_relative_evidence_and_exact_duration(self):
        c=scene(98,119)
        c['signals'].update(beats=[[8,.9,.6]],reactions=[[9,.72,['pitch']]],layouts=[[10,'00ff']])
        clipped,=clip_rows([c],100,120,offset=100)
        self.assertEqual([clipped['signals'][k][0][0] for k in ('beats','reactions','layouts')],[6,7,8])
        selected,=ranged_shorts([c],1,15,15,0,100,120,[],combine=False)
        self.assertAlmostEqual(selected['seconds'],15)
        self.assertAlmostEqual(selected['start']+selected['signals']['beats'][0][0],106)
        self.assertEqual(c['signals']['beats'][0][0],8)


class VoiceAndDiversity(unittest.TestCase):
    def test_local_baseline_not_a_single_loud_noise(self):
        rows=[{**phrase(i*3,i*3+2,'Сейчас обсуждаем наш план.'),'prosody':[-23,126,0,.4,-25]}
              for i in range(8)]
        rows[3]['prosody']=[-8,126,0,.4,-45]
        rows[5]['prosody']=[-8,210,3,.4,-12]
        points=reaction_points(rows,[-24.]*24)
        self.assertEqual(len(points),1)
        self.assertAlmostEqual(points[0][0],15.4)
        self.assertIn('shout',points[0][2])

    def test_cache_without_pitch_still_has_text_reactions(self):
        point,=reaction_points([phrase(0,2,'Ха-ха-ха!')],[])
        self.assertIn('laugh',point[2])

    @unittest.skipUnless(importlib.util.find_spec('numpy'),'NumPy unavailable')
    def test_measured_pitch_and_pause_are_local_to_pcm(self):
        import numpy as np
        samples=(.38*np.sin(2*np.pi*200*np.arange(64000)/16000)).astype(np.float32)
        samples[28800:35200]=0
        rows=measure_voice([phrase(0,4,'Первое предложение. Второе предложение.')],samples,16000)
        self.assertEqual(len(rows),2)
        self.assertLess(rows[0]['end'],rows[1]['start'])
        for r in rows:self.assertAlmostEqual(r['prosody'][1],200,delta=8)

    def test_distinct_story_can_outrank_repetitive_reaction(self):
        first=scene(0,12,'Как же этот игрок выжил после обстрела?',82)
        similar=scene(25,37,'Как же этот игрок выжил после гранаты?',81)
        different=scene(50,62,'Куда исчезли ключи от моей квартиры?',78)
        first['auto_review']=similar['auto_review']={'voice':.8}
        different['auto_review']={'answer':True}
        self.assertEqual([r['start'] for r in diverse([first,similar,different],2)],[0,50])

    def test_same_camera_background_cannot_exclude_distinct_scenes(self):
        layout=frame_layout(bytes(range(256)),16,16)
        self.assertTrue(layout)
        self.assertFalse(frame_layout(bytes(256),16,16))
        rows=[scene(0,12,'Одна история про поездку на море.'),
              scene(15,27,'Вчера разработчики выпустили обновление.')]
        for c in rows:c['signals']['layouts']=[[t,layout] for t in (1,5,9)]
        self.assertEqual(len(diverse(rows,2)),2)
