"""Request limits for a public host, counted in this process.

Each limit is a number of requests in a fixed window of 60 seconds. A window starts with the
first request counted in it, so a caller can send up to twice the limit across the boundary
between two windows; the limits are set with that in mind.

The counts live in the memory of one process. That fits the hosted API, which is a single
uvicorn process: with more than one process or machine, each would count on its own.
"""

from time import monotonic

WINDOW_SECONDS = 60
# The most callers remembered at once. Past this, finished windows are dropped, and if every
# window is still running, all of them are: memory stays bounded when a flood of made-up
# addresses arrives, and the limits for everyone together still hold.
MAX_CLIENTS = 10_000
EVERYONE = "*"


class WindowCounter:
    """Counts requests per key and says when a key has used its window."""

    def __init__(self, clock=monotonic, max_keys=MAX_CLIENTS):
        self.clock = clock
        self.max_keys = max_keys
        self.windows = {}

    def seconds_until_allowed(self, key, limit):
        """0 if one more request from `key` fits in its window, else the seconds left in it.

        Looks without counting, so that a request refused by one limit is not charged to
        another.
        """
        start, count = self.windows.get(key, (None, 0))
        if start is None:
            return 0
        remaining = start + WINDOW_SECONDS - self.clock()
        if remaining <= 0 or count < limit:
            return 0
        return remaining

    def count(self, key):
        now = self.clock()
        start, count = self.windows.get(key, (now, 0))
        if now - start >= WINDOW_SECONDS:
            start, count = now, 0
        if key not in self.windows and len(self.windows) >= self.max_keys:
            self.forget_finished(now)
        self.windows[key] = (start, count + 1)

    def forget_finished(self, now):
        self.windows = {
            key: window for key, window in self.windows.items() if now - window[0] < WINDOW_SECONDS
        }
        if len(self.windows) >= self.max_keys:
            self.windows = {key: w for key, w in self.windows.items() if key[1] == EVERYONE}


def client_address(request):
    """The address a request is counted under.

    Behind the hosts' proxies the socket's peer is a proxy, and the caller's address is the
    first entry of X-Forwarded-For. A caller that reaches the API directly can write that
    header itself and so count as many different callers; the limits for everyone together
    are what bound such a caller. A host that sets ORIGIN_SECRET refuses direct callers before
    they are counted, and the site's proxy writes the header from the visitor's connection.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    if first:
        return first[:64]
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """Applies a per-caller limit and a limit for everyone together to a kind of request."""

    def __init__(self, clock=monotonic, max_keys=MAX_CLIENTS):
        self.counter = WindowCounter(clock, max_keys)

    def retry_after(self, kind, client, client_limit, total_limit):
        """Count the request and return 0, or return the seconds to wait and count nothing.

        A limit of 0 is off.
        """
        checks = [((kind, client), client_limit), ((kind, EVERYONE), total_limit)]
        checks = [(key, limit) for key, limit in checks if limit > 0]
        wait = max(
            (self.counter.seconds_until_allowed(key, limit) for key, limit in checks), default=0
        )
        if wait > 0:
            return wait
        for key, _ in checks:
            self.counter.count(key)
        return 0
