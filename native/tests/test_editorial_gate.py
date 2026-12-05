"""Small critical gate; no media downloads, model inference or full VOD tests."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper.editorial_signals import attach,score_for
from clipper.episode_engine import episode_candidates, select_shorts, build_episode_plan
from clipper.stream_digest import select_digest

def candidate(a,b,text,audio=0.,visual=0.,speech=0.,score=15.):
    return attach({'start':a,'end':b,'score':score,'text':text,'transcript':text,'reason':'','title':'fixture','mode':'episode_signals',
        'signals':{'audio':audio,'visual':visual,'speech':speech,'visual_persistence':1. if visual else 0.}})

class EditorialGate(unittest.TestCase):
    def test_short_flags_and_quiet_monologue(self):
        rage=candidate(10,25,'Какого хрена! Ты не прав, не перебивай меня. Ты серьезно?',audio=.8,speech=.6)
        mono=candidate(40,85,'Сначала мы обсуждали причины решения. Потому что команда изменила стратегию, пришлось пересмотреть распределение ресурсов. Например, при нехватке времени мы сохранили главное преимущество. Поэтому результат оказался лучше первоначального плана.',speech=.85)
        noise=candidate(100,115,'',audio=.9,score=15)
        self.assertGreater(score_for(rage,'short'),score_for(noise,'short'))
        self.assertGreater(score_for(mono,'short'),score_for(noise,'short'))
        self.assertGreater(rage['signals']['selection']['flags']['conflict'],.5)
        self.assertGreater(mono['signals']['selection']['flags']['monologue'],.5)
        self.assertEqual(len(select_shorts([noise,rage,mono],2,10,60,15,140)),2)
    def test_short_emotional_phrase_discovery(self):
        words=[{'start':12.,'end':14.,'text':'Какого хрена!'}]
        self.assertTrue(any(c['signals']['selection']['flags']['rage']>.5 for c in episode_candidates(45,[-35.]*45,words)))
    def test_long_uses_action_and_speech(self):
        action=candidate(5,25,'',audio=.6,visual=.95)
        speech=candidate(40,82,'Сначала мы обсуждали стратегию команды. Потому что задача изменилась, пришлось изменить подход к управлению ресурсами. Например, раньше мы тратили время на ненужные действия. Поэтому сейчас сохраняем больше ресурсов.',speech=.9)
        plan=build_episode_plan([speech,action],[],100,80,15)
        self.assertEqual([x['start'] for x in plan['scenes']],[5,40])
        self.assertLessEqual(plan['metrics']['duration_seconds'],80)
    def test_digest_action_not_capped_at_thirty_percent(self):
        # Distinct relative motion changes supported by an audio peak.
        levels=[-50.]*100
        for t in (20,60):
            for i in range(t-1,t+3):levels[i]=-15.
        frames=[{'time':float(t),'motion':.18 if t in (19,21,59,61) else .005,'changed':.6} for t in range(100)]
        plan=select_digest([],[],levels,frames,0,100,40)
        self.assertGreater(plan['metrics']['action_selected_seconds'],12)
    def test_audio_only_not_preferred_if_frames_available(self):
        c={'start':0,'end':20,'score':70,'title':'noise','reason':'','transcript':'','signals':{'audio':.95,'visual':.02,'visual_available':True}}
        row=attach(c)
        self.assertLess(score_for(row,'long'),score_for(row,'short'))
    def test_ad_not_boosted_and_repeat_ranking(self):
        ad=candidate(1,21,'Рекламная интеграция! Промокод, офигеть!',audio=.9,visual=.8,speech=.8,score=95)
        self.assertLessEqual(score_for(ad,'short'),8)
        self.assertEqual(attach(ad),ad)
if __name__=='__main__':unittest.main()
