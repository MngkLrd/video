"""Extra evidence for the existing episode scan. No decoding, model or network calls."""
from __future__ import annotations

import base64
import math
import sqlite3
from bisect import bisect_left
from statistics import median


def motion_grid(delta, width):
    """Mean absolute luma deltas on 16x9 (local) or 8x8 (Twitch preview) tiles.

    Compute this once with the already available frame difference. Store only
    motion, not the pixels. A different manual camera crop can reuse these rows.
    """
    block = 6 if width == 96 else 2
    height = len(delta) // width
    if hasattr(delta, "reshape"):
        means = delta.reshape(height // block, block, width // block, block).mean(axis=(1, 3))
        grid = means.astype("uint8").tobytes()
    else:
        def tile(offset):
            return sum(sum(delta[k:k+block]) for k in range(offset, offset+width*block, width)) // (block*block)
        grid = bytes(tile(y*width+x) for y in range(0, height, block) for x in range(0, width, block))
    return base64.b64encode(grid).decode('ascii')


def context_for(scout, source, opts):
    """Serializable inputs to the episode cache, independent of raw frame/ASR caches."""
    result = {}
    crop = opts.get('webcam_crop')
    if isinstance(crop, dict) and opts.get('webcam_mode','off') != 'off':
        try:
            x, y, w, h = (float(crop[k]) for k in ('x', 'y', 'w', 'h'))
        except (KeyError, TypeError, ValueError, OverflowError):
            pass  # Older projects may have an incomplete draft crop.
        else:
            if x >= 0 and y >= 0 and w > 0 and h > 0 and x+w <= 1.001 and y+h <= 1.001:
                result['camera'] = [x, y, w, h]
    read_chat = getattr(scout, 'aligned_chat_peaks', None)
    if source.get('kind') == 'vod' and source.get('id') and callable(read_chat):
        try:
            peaks = read_chat(source['id'])
        except sqlite3.Error:
            return result  # Optional historical evidence must not block a job.
        if isinstance(peaks, list) and peaks:
            result['chat'] = peaks
    return result


def _camera_cells(crop, width, height):
    x, y, w, h = crop
    return [j*width+i for i in range(width) if x <= (i+.5)/width < x+w
            for j in range(height) if y <= (j+.5)/height < y+h]


def _camera_peaks(frames, crop):
    cells = {144: _camera_cells(crop, 16, 9), 64: _camera_cells(crop, 8, 8)}
    changes = []
    for frame in frames:
        grid = frame.get('motion_grid')
        if not grid:
            continue
        try:
            values = base64.b64decode(grid, validate=True)
        except (ValueError, TypeError):
            continue
        region = cells.get(len(values))
        # One cell on a tiny thumbnail is too uncertain. A full-screen flash
        # and a cut affecting the whole stream are not camera-specific motion.
        if not region or len(region) < 2 or frame.get('cut') or frame.get('changed', 0.) > .4:
            continue
        local = sum(values[i] for i in region) / (255*len(region))
        excess = max(0., local - 1.3*frame['motion'])
        changes.append((frame['time'], excess))
    for i, (t, excess) in enumerate(changes):
        if excess < .052:
            continue
        neighbours = changes[max(0, i-7):i] + changes[i+1:i+8]
        if len(neighbours) < 2:
            continue
        baseline = median(s for _,s in neighbours)
        if excess >= baseline*1.65 + .035:
            yield t, round(min(1., (excess-baseline)/.16), 3)


class ReactionEvidence:
    def __init__(self, frames, context, origin):
        context = context or {}
        self.camera = list(_camera_peaks(frames, context['camera'])) if context.get('camera') else []
        self.chat = [(t-origin, score) for t, score in context.get('chat', ())]
        self.cuts = {int(f['time']) for f in frames if f.get('cut') or f.get('changed', 0) > .6}

    def near(self, a, b, anchor):
        """Keep supporting signals inside the same story and close to its focal point."""
        result = {}
        for label, rows in (('camera_motion', self.camera), ('chat_burst', self.chat)):
            if not rows:
                continue
            left, right = max(a, anchor-3), min(b, anchor+3)
            start = bisect_left(rows, (left,))
            end = bisect_left(rows, (right,))
            peak = max((value for _, value in rows[start:end]), default=0.)
            if peak:
                result[label] = peak
        return result

    def nonverbal(self, events, region):
        """Sparse onset with independent corroboration, never chat alone."""
        recent = -math.inf
        for i, (t, audio, visual) in enumerate(events):
            loud = audio >= .45
            moving = visual >= .52 and int(t) not in self.cuts
            if t-recent < 6 or not (loud or (moving and self.chat)):
                continue
            lo, hi = region(t)
            support = self.near(lo, hi, t)
            if loud and support.get('camera_motion', 0) >= .45:
                label = 'звук и движение в области веб-камеры'
            elif support.get('chat_burst', 0) >= .5:
                label = 'звук и всплеск чата' if loud else 'движение и всплеск чата'
            elif not loud:
                continue
            else:
                # A cut coinciding with sound is common at ad boundaries.
                # Require a nearby motion peak, not a cut or sustained noise.
                neighbours = events[max(0, i-3):i+4]
                if not any(lo <= s < hi and abs(t-s) <= 1.5 and v >= .52 and int(s) not in self.cuts
                           for s, _, v in neighbours):
                    continue
                label = 'совпадение пиков звука и движения'
            recent = t
            yield t, label
