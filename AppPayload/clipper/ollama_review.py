"""Bounded recoverable structured review. Missing IDs remain explicitly unreviewed."""
from __future__ import annotations
import json


def request_records(model,prompt,details,is_cancelled,*,status=None,recover=None,validator=None,limit=1000):
    from .local_worker import ollama_json
    report=status or (lambda _:None)
    def call(rows):
        if is_cancelled():raise InterruptedError('Анализ отменён')
        response=ollama_json({'model':model,'prompt':prompt+json.dumps(rows,ensure_ascii=False),
            'format':'json','stream':False,'think':False,'keep_alive':'5m',
            'options':{'temperature':0.0,'num_ctx':4096,'num_predict':limit}},is_cancelled,180,status=status)
        obj=json.loads(response.get('response','{}'))
        records=obj.get('clips',[])
        if not isinstance(records,list):raise ValueError('Ответ не содержит clips')
        wanted={r['id'] for r in rows}
        return {x['id']:x for x in records if isinstance(x,dict) and type(x.get('id')) is int and x['id'] in wanted and (validator is None or validator(x))}
    mapping={};failure=None
    try:mapping.update(call(details))
    except InterruptedError:raise
    except (ValueError,TypeError,KeyError,AttributeError) as exc:
        # Invalid JSON is a model formatting issue, not a server crash.
        failure=str(exc)[:180];report('Ollama: неполный JSON · повтор отдельных оценок')
    except Exception as exc:
        failure=str(exc)[:180];report('Ollama: '+failure+' · восстановление')
        if recover:
            try:recover()
            except InterruptedError:raise
            except Exception as ex:return {},str(ex)[:180],True
    missing=[r for r in details if r['id'] not in mapping]
    # Split an incomplete answer into single-item attempts. If transport failed,
    # retry one item first; if it fails, stop rather than repeating dozens of timeouts.
    for row in missing:
        try:mapping.update(call([row]))
        except InterruptedError:raise
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            failure=str(exc)[:180];continue
        except Exception as exc:
            return mapping,str(exc)[:180],True
    if not mapping:return {},failure or 'Модель не вернула ни одной пригодной оценки',False
    return mapping, failure or ('Неполный ответ модели' if len(mapping)<len(details) else ''),False
