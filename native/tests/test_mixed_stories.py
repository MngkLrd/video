"""One locally scored candidate set for reactions, stories and 16:9 edits."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))

from clipper import episode_engine as engine
from clipper.remote import ranged_mixed_shorts, ranged_plan, ranged_shorts


def turn(a,b,text):
    return {'start':a,'end':b,'text':text}


def candidate(a,b,text,score=60,reaction=False):
    sig={'anchor_offset':(b-a)/2,'story_in':0,'story_out':b-a}
    if reaction:
        sig.update(micro_moment='реплика и смех',event_in=.25,event_out=b-a-.25)
    return {'mode':'episode_signals','start':a,'end':b,'transcript':text,'score':score,'signals':sig}


class MixedStories(unittest.TestCase):
    def test_both_lengths_and_long_edit_reuse_a_single_scan(self):
        rows=[turn(102,105,'Кто сегодня за рулём?'), turn(105,107,'Мой кот с правами!'),
              turn(107,108,'Хе-хе!'),
              turn(116,124,'Как команда смогла удержать оборону последнего рубежа?'),
              turn(124.2,130,'Сначала мы пропустили противника в башню,'),
              turn(130.1,136,'а затем взорвали дверь и выиграли весь матч!')]
        pool=engine.episode_candidates(146,[-25]*146,rows)
        origin=copy.deepcopy((pool,rows))
        stats={}
        with patch.object(engine,'episode_candidates',side_effect=AssertionError('reanalysis')):
            reaction,story=ranged_mixed_shorts(pool,4,15,24,15,100,141,rows,combine=True,metrics=stats)
            plan=ranged_plan(engine.build_episode_plan,pool,rows,100,141,target_seconds=30)
        self.assertEqual((stats['reactions'],stats['stories']),(1,1))
        self.assertEqual(reaction['selection_kind'],'reaction')
        self.assertEqual(story['selection_kind'],'story')
        self.assertTrue(5<=reaction['seconds']<=15)
        self.assertTrue(15<=story['seconds']<=24)
        self.assertLessEqual(reaction['start'],102)
        self.assertGreaterEqual(reaction['end'],108)
        self.assertLess(reaction['end'],story['start'])
        self.assertGreaterEqual(story['end'],136)
        self.assertNotIn('parts',reaction)
        self.assertNotIn('parts',story)
        self.assertTrue(any('башню' in c['transcript'] for c in plan['scenes']))
        self.assertFalse(any(c['signals'].get('micro_moment') for c in plan['scenes']))
        self.assertEqual(origin,(pool,rows))
        self.assertTrue(all(c['seconds']>=15 for c in ranged_shorts(pool,4,15,24,15,100,141,rows,combine=False)))

    def test_lower_ranked_disjoint_pair_beats_two_edits_of_one_event(self):
        broad=candidate(0,22,'Штурм крепости завершился победой.',95)
        short=candidate(4,10,'Вот так я и промазал!',93,True)
        other=candidate(29,35,'Мой питомец опрокинул кружку, хаха.',47,True)
        chosen=ranged_mixed_shorts([broad,short,other],2,18,25,15,0,40,[])
        self.assertEqual([x['start'] for x in chosen],[29,0])
        self.assertEqual(len(ranged_mixed_shorts([broad,short],2,18,25,15,0,40,[])),1)
        self.assertEqual(len(ranged_mixed_shorts([broad,short,other],1,18,25,15,0,40,[])),1)

    def test_no_replayed_joke_or_subthreshold_filler(self):
        pool=[candidate(3,10,'Мой кот с правами, хаха!',70,True),
              candidate(20,27,'Мой кот с правами. Хаха.',62,True),
              candidate(30,53,'Пустая сцена.',8)]
        selected=ranged_mixed_shorts(pool,12,15,24,15,0,60,[])
        self.assertEqual([x['start'] for x in selected],[3])

    def test_no_clipped_reaction_no_hanging_reply_and_no_quota_padding(self):
        pool=[candidate(100,111,'Кто это сделал? Не я! Ахах!',63,True),
              candidate(112,128,'В итоге кто всё-таки выиграл матч?'),
              candidate(129,146,'А затем команда вошла в здание и'),
              candidate(147,157,'Отдельное короткое сообщение.')]
        self.assertFalse(ranged_mixed_shorts(pool,4,15,22,10,102,165,[]))
        self.assertFalse(ranged_mixed_shorts(pool,4,15,22,10,99,109,[]))
        with self.assertRaises(InterruptedError):
            ranged_mixed_shorts(pool,4,15,24,10,100,157,[],cancelled=lambda:True)

    def test_positive_timing_for_comma_after_clear_payoff(self):
        rows=[turn(1,10,'Долго спорили о стратегии команды.'),
              turn(10,18,'И всё равно выиграли этот раунд,')]
        row=candidate(1,19,' '.join(x['text'] for x in rows))
        self.assertTrue(ranged_mixed_shorts([row],1,15,25,15,0,24,rows))

    def test_two_questions_over_background_music_do_not_form_a_dialogue(self):
        rows=[turn(1,10,'Какие настройки используют игроки перед финальным матчем?'),
              turn(10,20,'Где продаются билеты на ночной поезд в Петербург?')]
        pool=engine.episode_candidates(21,[-24]*21,rows)
        self.assertTrue(pool)
        self.assertTrue(all(x['start']>=10 or x['end']<=10 for x in pool))
        for combine in (True,False):
            self.assertFalse(ranged_shorts(pool,1,16,24,0,0,21,rows,combine=combine))
            self.assertFalse(ranged_mixed_shorts(pool,1,16,24,0,0,21,rows,combine=combine))

    def test_new_chat_question_in_single_untimed_block(self):
        row=turn(1,22,'Мы закончили домашний ремонт. Ещё вопрос из чата, когда запустим турнир?')
        self.assertFalse(engine.episode_candidates(23,[-24]*23,[row]))

    def test_real_answer_not_broken_by_category_change(self):
        rows=[turn(1,9,'Почему команда проиграла финальный матч на этой неделе?'),
              turn(9.6,18,'Потому что мой кот выдернул кабель прямо из розетки.')]
        pool=engine.episode_candidates(20,[-25]*20,rows)
        item,=ranged_mixed_shorts(pool,1,15,24,15,0,20,rows)
        self.assertIn('кабель',item['transcript'])
        self.assertIn('команда',item['transcript'])

    def test_cap_preserves_both_lengths_and_bounded_review(self):
        rows=[turn(0,18,'Тактика последнего матча позволила спасти наших товарищей и захватить крепость.')]
        for i in range(20):
            a=25+15*i
            rows.extend([turn(a,a+4,'Уронил мышку в кружку!'),turn(a+4,a+6,'Да ладно!')])
        for limit in (2,4):
            pool=engine.episode_candidates(330,[-24]*330,rows,limit=limit)
            stats={}
            self.assertEqual(len(pool),limit)
            selected=ranged_mixed_shorts(pool,2,15,25,0,0,330,rows,metrics=stats)
            self.assertEqual([c['selection_kind'] for c in selected],['reaction','story'])
            self.assertLessEqual(stats['reviewed'],stats['review_limit'])

    def test_close_scores_favour_both_lengths_but_weak_reaction_loses(self):
        first=candidate(0,7,'Случайно запустил стиральную машину!',90,True)
        stories=[candidate(10,30,'Дверь в крепость распахнулась.',89),
                 candidate(35,55,'Моя собака любит плавать.',80),
                 candidate(60,80,'Последний билет на концерт.',68)]
        for score,expected in ((65,2),(22,1)):
            other=candidate(85,92,'Ещё секунда и был бы рекорд!',score,True)
            selected=ranged_mixed_shorts([first,other,*stories],4,15,25,15,0,95,[])
            self.assertEqual(len(selected),4)
            self.assertEqual(sum(c['selection_kind']=='reaction' for c in selected),expected)

    def test_broken_ad_tail_in_same_whisper_row_with_word_pause(self):
        words=[(0,1,'По'),(1,2,'ссылке'),(2,3,'заберите'),(3,4,'награду'),
               (4.38,5.4,'Прикиньте,'),(5.4,6.6,'что'),(6.6,8,'случилось!')]
        row=turn(0,8,' '.join(w for _,_,w in words))
        row['words']=[{'start':a,'end':b,'word':w} for a,b,w in words]
        rows=[row,turn(8.2,21,'Мы обошли соперника и в итоге выиграли решающий матч.')]
        pool=engine.episode_candidates(22,[-22]*22,rows)
        clip,=ranged_mixed_shorts(pool,1,15,20,15,0,22,rows)
        edit=engine.build_episode_plan(pool,rows,22,target_seconds=22)
        self.assertTrue(edit['scenes'])
        for c in [clip,*edit['scenes']]:
            self.assertGreaterEqual(c['start'],4.)
            self.assertNotIn('ссылке',c['transcript'])
        self.assertIn('Прикиньте',clip['transcript'])
        self.assertFalse(engine._offer_tail('Открыл ссылку на вчерашний выпуск.'))

    def test_new_question_without_timed_gap_and_new_bet_split_long_scene(self):
        rows=[turn(1,8,'Встречаем родителей возле большого аэропорта.'),
              turn(8,12,'Почему компьютер перестал включаться?'),
              turn(12.1,14.4,'Потому что я выключил электричество, ахаха!'),
              turn(20,25,'Булочки нужно выпекать примерно двадцать минут.'),
              turn(25.8,30,'Спорим, соберу редкую комбинацию карт?'),
              turn(30.2,31.1,'Не вышло.')]
        pool=engine.episode_candidates(34,[-26]*34,rows)
        plan=engine.build_episode_plan(pool,rows,34,target_seconds=32)
        self.assertTrue(plan['scenes'])
        for c in [*pool,*plan['scenes']]:
            self.assertFalse(c['start']<8<c['end'])
            self.assertFalse(c['start']<25 and c['end']>25.8)

    def test_long_edit_does_not_trim_a_sentence_to_fill_remaining_seconds(self):
        words='Когда садилось солнце на берегу внезапно показалась группа очень редких перелётных птиц с севера.'.split()
        row=turn(25,25+len(words),' '.join(words))
        row['words']=[{'start':25+i,'end':26+i,'word':w} for i,w in enumerate(words)]
        rows=[turn(0,20,'У нас получилось провести удачный матч.'),row]
        pool=[candidate(0,20,rows[0]['text'],92),candidate(25,row['end'],row['text'],63)]
        edit=engine.build_episode_plan(pool,rows,45,target_seconds=32)
        self.assertEqual([(c['start'],c['end']) for c in edit['scenes']],[(0,20)])

    def test_long_edit_only_removes_handles_touching_adjacent_speech(self):
        rows=[turn(0,5,'Завтра утром проверим документы.'),
              turn(5,13,'В результате наша команда выиграла финальный раунд.'),
              turn(13,17,'В аэропорту задержали вечерний рейс.')]
        c=candidate(4.8,13.35,' '.join(r['text'] for r in rows))
        edit=engine.build_episode_plan([c],rows,18,target_seconds=10)
        scene,=edit['scenes']
        self.assertEqual((scene['start'],scene['end']),(5,13))
        self.assertEqual(scene['transcript'],rows[1]['text'])
