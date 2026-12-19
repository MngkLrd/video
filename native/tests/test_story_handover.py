"""Russian conversation boundaries with and without precise ASR timings."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'AppPayload'))
from clipper.episode_engine import episode_candidates, group_story_shorts


def cue(a,b,text):
    return {'start':a,'end':b,'text':text}


def turn(text):
    words=[cue(i,i+1,t) for i,t in enumerate(text.split())]
    return {**cue(0,len(words),text),'words':words}


class StoryHandover(unittest.TestCase):
    def test_change_in_one_segment_with_or_without_punctuation(self):
        for separator in [', ', ' ', '. ']:
            row=turn('Мы выиграли этот матч и спасли свою команду'+separator+
                     'а теперь про отпуск я купил билеты на самолёт и завтра вылетаю.')
            n=row['end']
            pool=episode_candidates(n,[-23]*n,[row])
            self.assertTrue(any(c['end']<=8 for c in pool))
            self.assertTrue(any(c['start']>=8 for c in pool))
            self.assertTrue(all(c['end']<=8 or c['start']>=8 for c in pool))
            for combine in (True,False):
                self.assertFalse(group_story_shorts(pool,1,15,24,0,n,[row],combine=combine))

    def test_coarse_utterance_cannot_supply_a_mixed_clip(self):
        row=cue(0,22,'Мы выиграли этот матч и спасли свою команду. А теперь про отпуск и билеты на самолёт.')
        levels=[-23]*22
        levels[10]=-4
        self.assertFalse(episode_candidates(22,levels,[row]))

    def test_both_eligible_stories_survive_a_switch(self):
        setup='До конца матча осталось десять секунд я обошёл противника и в итоге выиграл раунд последним выстрелом из укрытия,'
        row=turn(setup+' а теперь про отпуск я купил билет на самолёт и неожиданно узнал что рейс отменили из-за урагана.')
        n=row['end']
        boundary=len(setup.split())
        pool=episode_candidates(n,[-23]*n,[row])
        chosen=group_story_shorts(pool,2,15,24,0,n,[row],combine=True)
        self.assertEqual(len(chosen),2)
        first,second=sorted(chosen,key=lambda c:c['start'])
        self.assertLessEqual(first['end'],boundary)
        self.assertGreaterEqual(second['start'],boundary)
        self.assertIn('матча',first['transcript'])
        self.assertIn('отпуск',second['transcript'])
        self.assertFalse(any(c.get('parts') for c in chosen))

    def test_related_steps_and_prefixes_are_kept(self):
        for text in ['Мы закрыли базу и приняли бой, а теперь проходим через ворота и забираем флаг.',
                     'Сначала смешиваем муку с сахаром, переходим к следующему шагу и кладём тесто в духовку.']:
            row=turn(text)
            n=row['end']
            pool=episode_candidates(n,[-25]*n,[row])
            self.assertTrue(group_story_shorts(pool,1,n,n,0,n,[row],combine=False))

    def test_untranscribed_closing_sound_before_pause_survives_review(self):
        rows=[cue(.57,3.97,'Сейчас объясню, почему эта тактика работает.'),
              cue(4.91,10.51,'Сперва я делаю вид, что отступаю, чтобы противник вышел из укрытия.'),
              cue(11.45,18.83,'Потом напарник обходит его справа. В результате мы забираем точку без единого выстрела.')]
        pool=episode_candidates(25,[-25.]*21+[-70.]*4,rows)
        item,=group_story_shorts(pool,1,15,24,0,25,rows,combine=False)
        self.assertEqual(item['end'],21.)
        fixed,=group_story_shorts(pool,1,16,16,0,25,rows,combine=False)
        self.assertEqual(fixed['seconds'],16)
        self.assertLessEqual(fixed['end'],21.)
