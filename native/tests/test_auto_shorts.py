"""Regression cases for automatic Shorts. No network, model or GPU required."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))

from clipper.episode_engine import episode_candidates,fit_episode,group_story_shorts
from clipper.hardware import rewrite_encoder
from clipper.profanity import detect_mute_ranges,is_profanity,mask_cues,mask_profanity
from clipper.quality import render_command
from clipper.remote import clip_rows,absolute_rows
from clipper.short_captions import editable_master
from clipper.short_pacing import selected_alignment
from clipper.short_render import dual_short_command,limit_frame_work,progress_for


def cue(a,b,text):
    return {'start':a,'end':b,'text':text}


def scene(a,b,text,score=70):
    return {'start':a,'end':b,'score':score,'transcript':text,'signals':{'anchor_offset':(b-a)/2}}


class StoryBoundaries(unittest.TestCase):
    def test_exact_duration_can_be_implied_by_next_speech_start(self):
        source=scene(0,25,'Завязка Задача Развязка')
        source['signals']['anchor_offset']=12
        words=[cue(2,4,'Завязка'),cue(6,12,'Задача'),cue(14,16,'Развязка'),cue(17,19,'Новая тема')]
        fitted=fit_episode(source,40,15,15,words)
        self.assertEqual((fitted['start'],fitted['end']),(2,17))
        self.assertNotIn('Новая',fitted['transcript'])

    def test_padding_cannot_pull_in_advert_or_next_topic(self):
        words=[cue(7,8.5,'Вставьте промокод.'),cue(10,16,'Мы забрали матч!'),cue(17,18.3,'Вторая тема.')]
        self.assertIsNone(fit_episode(scene(10,16,'Мы забрали матч!'),40,10,14,words))

    def test_nearby_unrelated_conversations_do_not_outrank_real_event(self):
        rows=[scene(1,6,'Команда захватила флаг под огнём снайпера.',36),
              scene(11,16,'Кошка спрятала ключи возле кровати.',39),
              scene(23,36,'В итоге мы выиграли матч, отбив атаку противника!',89)]
        selected=group_story_shorts(rows,1,10,20,15,40)
        self.assertEqual(selected[0]['start'],23)
        self.assertNotIn('parts',selected[0])

    def test_silence_stops_even_strongly_related_speech(self):
        rows=[cue(1,13,'Команда защищает базу и пытается выиграть финальную битву.'),
              cue(16,28,'Команда защищает базу, но тут появляется совсем другой противник.')]
        candidates=episode_candidates(30,[-25]*14+[-60]*2+[-27]*14,rows)
        self.assertTrue(candidates)
        self.assertTrue(all(c['end']<=14 or c['start']>=16 for c in candidates))
        self.assertEqual(group_story_shorts(candidates,1,20,30,0,30,rows),[])

    def test_advert_and_story_inside_one_aligned_segment(self):
        tokens='Мой промокод. В итоге команда выиграла матч последним выстрелом из укрытия!'.split()
        timed=[cue(i,i+1,t) for i,t in enumerate(tokens)]
        row={**cue(0,len(tokens),' '.join(tokens)),'words':timed}
        candidates=episode_candidates(15,[-26]*15,[row])
        self.assertTrue(any('выиграла' in c['transcript'] for c in candidates))
        self.assertTrue(all(c['start']>=2 and 'промокод' not in c['transcript'] for c in candidates))

    def test_offer_and_new_hook_separated_by_comma_with_word_timings(self):
        tokens='По ссылке вы получите с кидку, представляете, я попал последним патроном в цель!'.split()
        timed=[cue(i,i+1,t) for i,t in enumerate(tokens)]
        row={**cue(0,len(tokens),' '.join(tokens)),'words':timed}
        candidates=episode_candidates(14,[-25]*14,[row])
        self.assertTrue(any('представляете' in c['transcript'] for c in candidates))
        self.assertTrue(all(c['start']>=6 and 'кидку' not in c['transcript'] for c in candidates))

    def test_greeting_before_soundcheck_cannot_leak_into_previous_win(self):
        rows=[cue(0,12,'В итоге мы выиграли этот раунд последним выстрелом из укрытия.'),
              cue(13.4,18,'Всем привет. Проверка микрофона. Меня слышно?')]
        pool=episode_candidates(18,[-25]*18,rows)
        self.assertTrue(pool)
        self.assertTrue(all(c['end']<=13.21 for c in pool))
        self.assertTrue(any(c['end']>=12 for c in pool))

    def test_causal_explanation_after_a_pause_finishes_the_same_story(self):
        rows=[cue(0,8,'Кот спрятал мои ключи в своей миске.'),
              cue(8.9,14,'Вот почему он отказывался завтракать!')]
        pool=episode_candidates(14,[-25]*14,rows)
        self.assertTrue(any(c['start']==0 and c['end']>=14 for c in pool))

    def test_continuous_music_does_not_join_two_persistent_subjects(self):
        rows=[cue(0,7,'Капитан ведёт команду в тяжёлый бой за крепость.'),
              cue(7,14,'Капитан приказывает отступить, крепость спасти невозможно.'),
              cue(14,21,'Кошка уронила горшок с цветами прямо на ковёр.'),
              cue(21,28,'В итоге кошка убежала, горшок разбился вдребезги.')]
        choices=episode_candidates(28,[-24]*28,rows)
        self.assertTrue(choices)
        self.assertTrue(all(c['end']<=14 or c['start']>=14 for c in choices))


class Censorship(unittest.TestCase):
    def test_vowels_boundaries_and_neutral_words(self):
        for token in ('Бля!','бляяяя','бл-я','б л я','БЛЯТЬ','blya','бля-я-я'):
            self.assertTrue(is_profanity(token),token)
            self.assertIn('*',mask_profanity(token))
        clean='Ничего себе, вебинар про себестоимость обеда за два рубля и бляшка.'
        self.assertEqual(mask_profanity(clean),clean)

    def test_pads_only_into_available_gap_and_covers_long_word(self):
        words=[cue(.1,.98,'вот'),cue(1,1.8,'бляяя'),cue(1.84,2,'опять')]
        mute,=detect_mute_ranges([{'words':words}],2)
        self.assertLessEqual(mute['start'],1)
        self.assertGreaterEqual(mute['start'],.98)
        self.assertGreaterEqual(mute['end'],1.8)
        self.assertLessEqual(mute['end'],1.84)

    def test_delayed_consonants_in_blya_use_the_gap_and_survive_recut(self):
        words=[cue(3.76,4.62,'секунд.'),cue(5.48,5.80,'Бля.'),cue(6.6,6.82,'Я')]
        rows=[{**cue(3.76,6.82,'секунд. Бля. Я'),'words':words}]
        mute,=detect_mute_ranges(rows,7)
        self.assertLessEqual(mute['start'],5.31)
        self.assertGreaterEqual(mute['start'],4.62)
        self.assertLessEqual(mute['end'],6.6)
        recovered,=detect_mute_ranges([],2,reference=rows,parts=[{'start':5.,'length':2.}])
        self.assertAlmostEqual(recovered['start'],mute['start']-5.)
        self.assertAlmostEqual(recovered['end'],mute['end']-5.)

    def test_split_across_cue_boundary(self):
        cues=[{**cue(0,.15,'бл'),'words':[cue(0,.15,'бл')]},
              {**cue(.16,.36,'я!'),'words':[cue(.16,.36,'я!')]}]
        self.assertEqual([r['text'] for r in mask_cues(cues)],['**','*!'])
        self.assertEqual(cues[0]['words'][0]['text'],'бл')
        mute,=detect_mute_ranges(cues,1)
        self.assertEqual(mute['start'],0)
        self.assertGreaterEqual(mute['end'],.36)
        self.assertFalse(detect_mute_ranges([cues[0],{'words':[cue(.9,1,'я')]}],1))

    def test_missing_word_or_alignment_and_repeated_recognition(self):
        neighbors=[cue(0,.4,'ну'),cue(.76,1,'всё')]
        rows=[{**cue(0,1,'ну бля всё'),'words':neighbors}]
        self.assertTrue(detect_mute_ranges(rows,1))
        self.assertTrue(detect_mute_ranges([cue(0,.3,'Бля!')],.3))
        mute,=detect_mute_ranges([{'words':neighbors}],1,reference=[cue(42,43,'ну бля всё')],
                                 parts=[{'start':42,'length':1}])
        self.assertLess(mute['start'],.4)
        self.assertGreater(mute['end'],.76)


class FirstShort(unittest.TestCase):
    def test_range_offsets_and_selected_alignment(self):
        rows=[{**cue(101,103,'ну да'),'words':[cue(101,102,'ну'),cue(102,103,'да')]}]
        local=clip_rows(rows,100,110,offset=100)
        self.assertEqual(absolute_rows(local,100),rows)
        cut=selected_alignment(rows,[{'start':102,'end':104}])
        self.assertEqual(cut[0]['text'],'да')
        self.assertEqual(cut[0]['words'][0]['start'],0)
        self.assertIsNone(selected_alignment(rows,[{'start':101.5,'end':104}]))

    def test_separate_clean_and_muted_branches_and_both_encoders(self):
        cmd=render_command('input.mp4','short.mp4',{'start':23,'end':38},'9:16','contain','balanced',
                           picture={},source_size=(1920,1080))
        cmd=limit_frame_work(cmd,{'fps_num':60,'fps_den':1})
        dual=dual_short_command(cmd,'master.mp4','ass=filename=scene.ass','volume=0')
        graph=dual[dual.index('-filter_complex')+1]
        self.assertEqual(dual.count('-t'),2)
        self.assertEqual(dual.count('-i'),1)
        self.assertEqual(dual.count('libx264'),2)
        self.assertIn('[0:v:0]fps=30,',graph)
        self.assertIn('[edit_v][subtitle_in]',graph)
        self.assertIn('[mix_a]volume=0[public_a]',graph)
        self.assertEqual(dual[-1],'short.mp4')
        cpu=rewrite_encoder(dual,'libx264')
        self.assertEqual([cpu[i+1] for i,v in enumerate(cpu) if v=='-crf'],['18','19'])
        self.assertEqual([dual[i+1] for i,v in enumerate(dual) if v=='-crf'],['18','21'])
        self.assertEqual(rewrite_encoder(cmd,'libx264'),cmd)
        self.assertEqual(rewrite_encoder(dual,'h264_nvenc').count('h264_nvenc'),2)
        clock=progress_for({'_progress_from':70,'_progress_to':80},10)
        self.assertEqual(clock('out_time_us=5000000'),75)
        self.assertIsNone(clock('out_time_us=N/A'))

    def test_publish_keeps_both_caption_sidecars(self):
        from clipper.jobs import JobManager
        def stage(job,event,scene,path,opts,provider):
            for name in (path,editable_master(path)):
                name.parent.mkdir(exist_ok=True)
                name.write_bytes(b'fixture')
                name.with_suffix('.srt').write_text('test')
                name.with_suffix('.captions.json').write_text(name.parent.name)
            return {}
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'short.mp4'
            manager=SimpleNamespace(stop=threading.Event(),_render_production_short_staged=stage)
            JobManager._render_production_short(manager,{},threading.Event(),{},dest,{},None)
            self.assertTrue(dest.with_suffix('.captions.json').is_file())
            self.assertEqual(editable_master(dest).with_suffix('.captions.json').read_text(),'.editor')
