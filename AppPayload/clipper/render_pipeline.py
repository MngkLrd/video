"""One speculative download, one renderer; bounded temporary source ownership."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event
from time import monotonic


class StopToken:
    def __init__(self, parent, child):
        self.parent, self.child = parent, child
    def is_set(self):
        return self.parent.is_set() or self.child.is_set()


class Lookahead:
    """A single future. No concurrent renderer/GPU or unbounded VOD downloads.

    The fetch function must honour the passed stop token. Caller owns all files
    in a surrounding temporary directory, cleaned only after close().
    """
    def __init__(self, event, fetch):
        self.stop=Event()
        self.token=StopToken(event,self.stop)
        self.fetch=fetch
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='hq-lookahead')
        self.pending=None
        self.started=0
        self.consumed=0
        self.wait_seconds=0.
        self.load_seconds=0.
    def _fetch(self,index):
        began=monotonic()
        try:return self.fetch(index,self.token)
        finally:self.load_seconds+=monotonic()-began
    def schedule(self,index):
        if self.pending is not None or self.token.is_set():return False
        self.pending=(index,self.executor.submit(self._fetch,index))
        self.started+=1
        return True
    def take(self,index):
        if not self.pending or self.pending[0]!=index:return None
        _,future=self.pending
        began=monotonic()
        try:
            while True:
                if self.token.is_set():raise InterruptedError('Предзагрузка отменена.')
                try:value=future.result(timeout=.2);break
                except TimeoutError:
                    if future.done():raise
            self.consumed+=1
            return value
        finally:
            self.wait_seconds+=monotonic()-began
            self.pending=None
    def close(self):
        self.stop.set()
        self.executor.shutdown(wait=True,cancel_futures=True)
    def metrics(self):
        return {'prefetched_regions':self.started,'prefetch_used':self.consumed,
                'prefetch_wait_s':round(self.wait_seconds,2),'prefetch_load_s':round(self.load_seconds,2)}
