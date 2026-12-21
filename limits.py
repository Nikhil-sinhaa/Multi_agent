from collections import deque
from threading import Lock
from time import monotonic


class Window:
    def __init__(self, maximum, seconds=60):
        self.maximum = maximum
        self.seconds = seconds
        self.events = deque()
        self.lock = Lock()

    def allow(self):
        with self.lock:
            now = monotonic()
            while self.events and self.events[0] <= now - self.seconds:
                self.events.popleft()
            if len(self.events) >= self.maximum:
                return False
            self.events.append(now)
            return True


plans = Window(30)
logins = Window(12)
