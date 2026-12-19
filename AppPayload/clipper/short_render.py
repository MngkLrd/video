"""Share decoded frames between the clean edit master and the captioned Short."""
from __future__ import annotations

from .core import output_dimensions
from .creator_tools import compact_caption_cues, subtitle_filter, write_caption_ass
from .caption_design import normalize_design, font_directory
from .profanity import mask_cues, detect_mute_ranges, write_mute_commands, mute_filter
from .short_captions import editable_master


def progress_for(options, length, start=0., end=1.):
    """Translate FFmpeg's output clock to this part of the production job."""
    low,high=options.get('_progress_from'),options.get('_progress_to')
    def parse(line):
        if low is None or high is None or not line.startswith('out_time_us='):return None
        try:portion=min(1.,max(0.,int(line.split('=',1)[1])/1e6/max(.001,length)))
        except ValueError:return None
        return low+(high-low)*(start+(end-start)*portion)
    return parse


def limit_frame_work(cmd,info):
    """Production Shorts are CFR 30. Drop surplus frames before blurring and scaling."""
    if info.get('fps_num',0)<=30*info.get('fps_den',1) or '-filter_complex' not in cmd:
        return cmd
    result=cmd[:]
    idx=result.index('-filter_complex')+1
    for label in ('[0:v:0]','[0:v]'):
        if result[idx].startswith(label):
            result[idx]=label+'fps=30,'+result[idx][len(label):]
            break
    return result


def dual_short_command(cmd,master,caption_filter,audio_filter=None):
    """Consume only the known single-output production graph, keeping output options separate."""
    args=cmd[:-1]
    if args.count('-i')!=1 or args.count('-filter_complex')!=1 or args.count('-t')!=1:
        raise ValueError('Ожидался один исходник и один интервал.')
    def take(flag):
        i=args.index(flag)
        value=args[i+1]
        del args[i:i+2]
        return value
    graph=take('-filter_complex')
    duration=take('-t')
    if not graph.endswith('[v]') or take('-map')!='[v]' or take('-map')!='0:a:0?':
        raise ValueError('Неизвестная схема дорожек Shorts.')
    if '-progress' in args:take('-progress')
    if '-nostats' in args:args.remove('-nostats')
    threads=take('-filter_complex_threads') if '-filter_complex_threads' in args else '2'
    norm=take('-af') if '-af' in args else ''
    head=args.index('-i')+2
    output=args[head:]
    graph+=';[v]split=2[edit_v][subtitle_in];[subtitle_in]'+caption_filter+',setsar=1[public_v]'
    audio='-an' not in output
    if audio:
        graph+=';[0:a:0]'+(norm+',' if norm else '')+'asplit=2[edit_a][mix_a]'
        graph+=';[mix_a]'+(audio_filter or 'anull')+'[public_a]'
    def branch(name,options,path):
        maps=['-map',f'[{name}_v]']
        if audio:maps+=['-map',f'[{name}_a]']
        return ['-t',duration,*maps,*options,str(path)]
    # Keep the requested preset and CRF on the delivery file. Use a faster,
    # lower-CRF intermediate for subsequent editing, without a second decode.
    edit=output[:]
    edit[edit.index('-preset')+1]='veryfast'
    q=edit.index('-crf')+1
    edit[q]=str(min(18,int(edit[q])-2))
    return [*args[:head],'-filter_complex_threads',threads,'-filter_complex',graph,
            '-progress','pipe:1','-nostats',*branch('edit',edit,master),
            *branch('public',output,cmd[-1])]


def prepare_dual_render(cmd,root,dest,rows,opts,duration,aspect,resolution,font_root,parts):
    if not rows or not opts.get('short_subtitles') or opts.get('captions_existing_only'):return None
    cues=compact_caption_cues(rows,max_line=24 if aspect=='9:16' else 40,duration=duration)
    if not cues:return None
    ranges=detect_mute_ranges(rows,duration,reference=opts.get('_censor_reference'),parts=parts) if opts.get('censor_profanity') else []
    audio_filter=None
    if ranges:
        audio_filter=mute_filter(write_mute_commands(root/'public_mute.txt',ranges,duration))
    width,height=output_dimensions(aspect,resolution)
    design=normalize_design(opts.get('caption_design'))
    published=mask_cues(cues) if opts.get('caption_censor') else cues
    ass=write_caption_ass(published,root/'caption.ass',width,height,design=design,font_root=font_root)
    burn=subtitle_filter(ass,width,height,font_directory=font_directory(design,font_root))
    master=editable_master(dest)
    master.parent.mkdir(parents=True,exist_ok=True)
    return {'cmd':dual_short_command(cmd,master,burn,audio_filter),'master':master,
            'cues':cues,'ranges':ranges,'published':published,'design':design}
