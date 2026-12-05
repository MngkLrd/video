"""Bounded recoverable structured review. Missing IDs remain explicitly unreviewed."""
from __future__ import annotations
import json


def request_records(model,prompt,details,is_cancelled,*,status=None,recover=None,validator=None,limit=1000,cache=None,identity=None,prepare=None,cache_validator=None):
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
    if is_cancelled():raise InterruptedError('Анализ отменён')
    mapping={};failure=None
    # Individual records are independent editorial judgements. The exact prompt,
    # context, model manifest and generation options determine cache identity.
    keys={}
    valid_cache=cache_validator or validator or (lambda _:True)
    if cache is not None and identity is not None:
        from .analysis_cache import digest
        prompt_hash=digest([prompt,limit,4096,0.0,False,'json'])
        for row in details:
            ident=row['id'];key=cache.key('qwen_judgement',identity,{'prompt':prompt_hash,'input':{k:v for k,v in row.items() if k!='id'}})
            keys[ident]=key
            saved=cache.get(key)
            if isinstance(saved,dict) and valid_cache(saved) and (validator is None or validator(saved)):
                mapping[ident]={**saved,'id':ident}
        if mapping:report(f'Qwen · {len(mapping)}/{len(details)} оценок из кеша')
    pending=[r for r in details if r['id'] not in mapping]
    if not pending:return mapping,'',False
    if prepare is not None and not prepare():return mapping,'Ollama недоступна',True
    def commit(items):
        for ident,item in items.items():
            mapping[ident]=item
            if ident in keys and valid_cache(item):
                cache.put(keys[ident],{k:v for k,v in item.items() if k!='id'})
    try:commit(call(pending))
    except InterruptedError:raise
    except (ValueError,TypeError,KeyError,AttributeError) as exc:
        # Invalid JSON is a model formatting issue, not a server crash.
        failure=str(exc)[:180];report('Ollama: неполный JSON · повтор отдельных оценок')
    except Exception as exc:
        failure=str(exc)[:180];report('Ollama: '+failure+' · восстановление')
        if recover:
            try:recover()
            except InterruptedError:raise
            except Exception as ex:return mapping,str(ex)[:180],True
    missing=[r for r in details if r['id'] not in mapping]
    # Split an incomplete answer into single-item attempts. If transport failed,
    # retry one item first; if it fails, stop rather than repeating dozens of timeouts.
    for row in missing:
        try:commit(call([row]))
        except InterruptedError:raise
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            failure=str(exc)[:180];continue
        except Exception as exc:
            return mapping,str(exc)[:180],True
    if not mapping:return {},failure or 'Модель не вернула ни одной пригодной оценки',False
    return mapping, failure or ('Неполный ответ модели' if len(mapping)<len(details) else ''),False
