"""Small critical gate; no media downloads, model inference or full VOD tests."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper.editorial_signals import attach,score_for
from clipper.conversation_semantics import classify_heuristic
from clipper.editorial import normalize_semantic_budget,semantic_shortlist
from clipper.episode_engine import episode_candidates, select_shorts, group_story_shorts, build_episode_plan, MAX_SHORTS
from clipper.project_transitions import auto_transition_options, automatic_transitions, transition_plan
from clipper.production import production_options
from clipper.stream_digest import select_digest

def candidate(a,b,text,audio=0.,visual=0.,speech=0.,score=15.):
    return attach({'start':a,'end':b,'score':score,'text':text,'transcript':text,'reason':'','title':'fixture','mode':'episode_signals',
        'signals':{'audio':audio,'visual':visual,'speech':speech,'visual_persistence':1. if visual else 0.}})

class EditorialGate(unittest.TestCase):
    def test_conversation_classifier_and_quiet_speech_candidates(self):
        dialogue=[
            {"start":1.0,"end":3.0,"text":"Почему ты решил изменить стратегию?"},
            {"start":3.2,"end":6.0,"text":"Потому что команда потеряла контроль на карте."},
            {"start":6.2,"end":8.0,"text":"Но разве нельзя было сохранить преимущество?"},
            {"start":8.2,"end":11.0,"text":"Да, если бы мы не отдали центральную позицию."},
            {"start":11.2,"end":14.0,"text":"Тогда результат был бы совершенно другим."},
        ]
        monologue=[
            {"start":1.0,"end":4.0,"text":"Сначала мы обсуждали причины решения."},
            {"start":4.2,"end":7.5,"text":"Потому что команда изменила стратегию после первой ошибки."},
            {"start":7.7,"end":11.0,"text":"Например, раньше мы тратили слишком много времени на лишние действия."},
            {"start":11.2,"end":14.5,"text":"В результате пришлось пересмотреть распределение ресурсов."},
            {"start":14.7,"end":18.0,"text":"Поэтому сейчас мы сохраняем главное преимущество и действуем спокойнее."},
        ]
        self.assertEqual(classify_heuristic(dialogue)["kind"],"dialogue")
        self.assertEqual(classify_heuristic(monologue)["kind"],"monologue")
        for rows,expected in ((dialogue,"dialogue"),(monologue,"monologue")):
            found=episode_candidates(30,[-60.]*30,rows,"talk",3,90,20)
            self.assertTrue(found)
            selected=next((c for c in found if (c.get("signals") or {}).get("conversation",{}).get("kind")==expected),None)
            self.assertIsNotNone(selected)
            self.assertIn("Диалог" if expected=="dialogue" else "Монолог",selected["title"])
        filler=[{"start":i*1.6,"end":i*1.6+1.0,"text":"Ну да, ну да."} for i in range(8)]
        self.assertEqual(classify_heuristic(filler)["kind"],"filler")

    def test_qwen_budget_is_bounded_and_shortlist_covers_source(self):
        self.assertEqual(normalize_semantic_budget(None),12)
        self.assertEqual(normalize_semantic_budget(200),24)
        self.assertEqual(normalize_semantic_budget(3),8)
        self.assertEqual(normalize_semantic_budget("bad"),12)
        scenes=[{"start":i*30.,"end":i*30.+12.,"score":float(20+i),"transcript":f"scene {i}","signals":{"speech":.5}} for i in range(30)]
        self.assertLessEqual(len(semantic_shortlist(scenes,900.)),12)

    def test_short_flags_and_quiet_monologue(self):
        rage=candidate(10,25,'Какого хрена! Ты не прав, не перебивай меня. Ты серьезно?',audio=.8,speech=.6)
        mono=candidate(40,85,'Сначала мы обсуждали причины решения. Потому что команда изменила стратегию, пришлось пересмотреть распределение ресурсов. Например, при нехватке времени мы сохранили главное преимущество. Поэтому результат оказался лучше первоначального плана.',speech=.85)
        noise=candidate(100,115,'',audio=.9,score=15)
        self.assertGreater(score_for(rage,'short'),score_for(noise,'short'))
        self.assertGreater(score_for(mono,'short'),score_for(noise,'short'))
        self.assertGreater(rage['signals']['selection']['flags']['conflict'],.5)
        self.assertGreater(mono['signals']['selection']['flags']['monologue'],.5)
        self.assertEqual(len(select_shorts([noise,rage,mono],2,10,60,15,140)),2)
    def test_grouped_shorts_do_not_shadow_rank_function(self):
        rage=candidate(10,25,'Какого хрена! Ты не прав, не перебивай меня. Ты серьезно?',audio=.8,speech=.6)
        mono=candidate(40,85,'Сначала мы обсуждали причины решения. Потому что команда изменила стратегию, пришлось пересмотреть распределение ресурсов. Например, при нехватке времени мы сохранили главное преимущество. Поэтому результат оказался лучше первоначального плана.',speech=.85)
        selected=group_story_shorts([rage,mono],2,10,60,15,140)
        self.assertEqual(len(selected),2)

    def test_more_than_twenty_shorts_and_fit_default(self):
        rows = [
            candidate(i*100, i*100+15,
                       f"Какого хрена! Ты не прав, не перебивай меня. Ты серьезно? Уникальныйсюжет{i} История{i}.",
                       audio=.8, speech=.6)
            for i in range(25)
        ]
        self.assertEqual(MAX_SHORTS, 200)
        selected = group_story_shorts(rows, 25, 10, 60, 15, 2600, combine=True)
        self.assertEqual(len(selected), 25)
        with patch("clipper.components.cached_whisper_models", return_value=[]), \
             patch("clipper.components.installed_ollama_models", return_value=[]):
            opts = production_options({"output":"shorts", "short_count":25}, deps={"faster_whisper":False})
        self.assertEqual(opts["short_count"], 25)
        self.assertEqual(opts["short_framing"], "contain")
        self.assertEqual(opts["llm_candidate_budget"], 150)

    def test_three_short_fragments_are_joined_to_reach_minimum(self):
        shared = "Команда изменила стратегию после ошибки на карте чтобы сохранить преимущество"
        rows = [
            candidate(0, 15, shared + " сегодня", audio=.8, visual=.8, speech=.7, score=70),
            candidate(17, 32, shared + " снова", audio=.8, visual=.8, speech=.7, score=70),
            candidate(34, 49, shared + " вчера", audio=.8, visual=.8, speech=.7, score=70),
        ]
        selected = group_story_shorts(rows, 1, 30, 60, 15, 70, combine=True)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["mode"], "grouped_episodes")
        self.assertEqual(len(selected[0]["parts"]), 3)
        self.assertAlmostEqual(selected[0]["seconds"], 45, places=1)

    def test_automatic_dissolve_is_enabled_for_adjacent_different_sources(self):
        first = {"id":"first","source_id":"source-a","timeline_start":0.0,"duration":5.0,
                 "source_in":0.0,"source_out":5.0,"source_fps_num":30,"source_fps_den":1,
                 "transition":"cut","transition_auto":True,"transition_seconds":.25}
        second = {"id":"second","source_id":"source-b","timeline_start":5.0,"duration":5.0,
                  "source_in":0.0,"source_out":5.0,"source_fps_num":30,"source_fps_den":1,
                  "transition":"cut","transition_auto":True,"transition_seconds":.25}
        track = {"id":"video-1","type":"video","clips":[first,second]}
        config = auto_transition_options({})
        self.assertTrue(config["enabled"])
        self.assertEqual(config["preset"], "dissolve")
        automatic_transitions([track], (30,1), config)
        self.assertEqual(second["transition"], "dissolve")
        incoming, _, _ = transition_plan([(0,track,first),(0,track,second)], (30,1))
        self.assertIn("second", incoming)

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
class LiveRecoveryGate(unittest.TestCase):
    def test_explicit_selection_and_foreign_events(self):
        from clipper.live_scout import LiveScoutManager
        from types import SimpleNamespace
        events=[{'id':'one','start_sec':10,'end_sec':30,'score':10,'status':'candidate','kind':'audio_visual'},
                {'id':'two','start_sec':80,'end_sec':100,'score':90,'status':'candidate','kind':'audio_visual'},
                {'id':'manual','start_sec':150,'end_sec':170,'score':5,'status':'candidate','kind':'manual_marker'}]
        fake=SimpleNamespace(get_session=lambda _: {'status':'stopped','alignment':{'vod_duration_seconds':500,'offset_seconds':10},'last_elapsed':200},events=lambda _: events,_map_live_to_vod=LiveScoutManager._map_live_to_vod)
        fn=LiveScoutManager.recovery_ranges
        auto=fn(fake,'session',min_score=50,extra_handle_seconds=0)
        self.assertEqual([x['event_ids'] for x in auto],[['two'],['manual']])
        selected=fn(fake,'session',min_score=50,extra_handle_seconds=0,event_ids=['one'])
        self.assertEqual([x['event_ids'] for x in selected],[['one']])
        self.assertEqual(selected[0]['start'],20)
        with self.assertRaises(ValueError):fn(fake,'session',event_ids=['other'])
        with self.assertRaises(ValueError):fn(fake,'session',event_ids=[])
if __name__=='__main__':unittest.main()
