"""Non-ripple transition presets for the multitrack timeline.

Use actual overlap where available. For an adjacent hard cut, the outgoing
composited last frame is held during a dissolve/reveal instead of extending
the source beyond the user's trim or shifting captions and audio.
"""
from __future__ import annotations

TRANSITIONS={'cut','fade','dissolve','dip_black','dip_white','slideleft','slideright','wipeleft','wiperight'}
REVEALS={'dissolve','slideleft','slideright','wipeleft','wiperight'}
DIPS={'dip_black','dip_white'}


def transition_plan(entries, fps):
    """Return effective durations, outgoing holds and outgoing color fades.

    entries: (track index, track, clip), already filtered by mute/solo.
    Durations are limited by both clips and quantized to the project frame.
    """
    frame=float(fps[1])/float(fps[0]); tolerance=frame*.51
    incoming={};hold={};outgoing={};groups={}
    for _,track,clip in entries:groups.setdefault(track['id'],[]).append(clip)
    for rows in groups.values():
        rows.sort(key=lambda c:(float(c['timeline_start']),str(c['id'])))
        for index,clip in enumerate(rows):
            kind=clip.get('transition','cut')
            if kind=='cut':continue
            start=float(clip['timeline_start']);duration=float(clip['duration'])
            prev=rows[index-1] if index else None
            prev_end=float(prev['timeline_start'])+float(prev['duration']) if prev else -1
            linked=bool(prev and float(prev['timeline_start'])<start-tolerance and prev_end>=start-tolerance)
            limit=min(float(clip.get('transition_seconds',.35)),duration*.45)
            if linked:limit=min(limit,float(prev['duration'])*.45)
            # For very short clips there may be zero safe transition frames.
            frames=int((limit+1e-8)/frame)
            if frames<1:continue
            seconds=frames*frame
            item={'kind':kind,'seconds':seconds}
            if kind in DIPS:
                if linked and abs(prev_end-start)<=tolerance:
                    half=max(frame,(frames//2)*frame)
                    item['seconds']=half
                    outgoing[prev['id']]={'kind':kind,'seconds':half}
                # Overlapped and isolated clips fade in from the chosen color.
            elif kind in REVEALS and linked:
                extension=start+seconds-prev_end
                if extension>tolerance:hold[prev['id']]=max(hold.get(prev['id'],0),extension)
            incoming[clip['id']]=item
    return incoming,hold,outgoing


def fade_color(kind):
    return 'white' if kind=='dip_white' else 'black'


def auto_transition_options(raw):
    """Normalised project-wide default; legacy explicit transitions stay manual."""
    raw=raw if isinstance(raw,dict) else {}
    preset=raw.get('preset','dissolve')
    if preset not in TRANSITIONS-{'cut'}:preset='dissolve'
    try:seconds=float(raw.get('seconds',.25))
    except (TypeError,ValueError):seconds=.25
    import math
    if not math.isfinite(seconds):seconds=.25
    return {'enabled':raw.get('enabled',True) is not False,'preset':preset,'seconds':min(1.5,max(.1,seconds))}


def automatic_transitions(tracks, fps, config):
    """Derive identical non-ripple transitions from real neighboring cuts."""
    tolerance=float(fps[1])/float(fps[0])*.51
    for track in tracks:
        if track['type']!='video':continue
        rows=sorted((c for c in track['clips'] if not c.get('muted')),key=lambda c:(c['timeline_start'],str(c['id'])))
        eligible=set()
        for prev,c in zip(rows,rows[1:]):
            at=c['timeline_start'];end=prev['timeline_start']+prev['duration']
            if at<=prev['timeline_start']+tolerance or end<at-tolerance:continue
            source_frame=float(c.get('source_fps_den',1))/max(1,float(c.get('source_fps_num',30)))
            same=prev['source_id']==c['source_id'] and abs(prev['source_out']-c['source_in'])<=max(source_frame,tolerance)+.001 and abs(end-at)<=tolerance
            if not same:eligible.add(c['id'])
        for c in track['clips']:
            if c.get('transition_auto') is True:
                c['transition']=config['preset'] if config['enabled'] and c['id'] in eligible else 'cut'
                c['transition_seconds']=config['seconds']
