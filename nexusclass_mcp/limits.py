"""A rolling request window. Store timestamps only, never requests."""

from collections import deque
from math import ceil
from time import monotonic


class RequestWindow:
    def __init__(self, limit):
        self.limit = limit
        self.starts = deque()

    def retry_after(self):
        """Admit a request or return the number of seconds until a slot opens."""
        now = monotonic()
        while self.starts and self.starts[0] <= now - 60:
            self.starts.popleft()
        if len(self.starts) >= self.limit:
            return max(1, ceil(60 - (now - self.starts[0])))
        self.starts.append(now)
        return 0
