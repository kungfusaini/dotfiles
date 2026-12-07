"""Newest unvisited completion per workspace; independent of picker row order."""


class AttentionStack:
    def __init__(self, state=None):
        self.seen = set()
        self.pending = {}
        if not isinstance(state, dict):
            return
        try:
            seen = {tuple(token) for token in state["seen"]}
            pending = {tuple(key): timestamp for key, timestamp in state["pending"]}
            if any(len(token) != 4 or not isinstance(token[3], str) for token in seen):
                return
            if any(len(key) != 2 or not isinstance(key[0], str)
                   or (key[1] is not None and not isinstance(key[1], str))
                   or not isinstance(timestamp, int) for key, timestamp in pending.items()):
                return
        except (KeyError, TypeError, ValueError):
            return
        self.seen, self.pending = seen, pending

    @staticmethod
    def completion_time(token):
        # completedRun is Date.now():counter. updatedAt is a heartbeat, not a
        # completion timestamp, and must never bump a chat to the top.
        try:
            return int(token[3].split(":", 1)[0])
        except (ValueError, TypeError, AttributeError):
            return 0

    def update(self, completions, ready, opened, current=None):
        live_tokens = set().union(*completions.values()) if completions else set()
        self.seen.intersection_update(live_tokens)
        self.pending = {key: stamp for key, stamp in self.pending.items()
                        if key in ready and completions.get(key)}
        for key, tokens in completions.items():
            if key in ready:
                fresh = tokens - self.seen
                if fresh:
                    self.pending[key] = max(self.pending.get(key, 0),
                                            max(self.completion_time(token) for token in fresh))
                self.seen.update(tokens)
            elif key not in opened:
                # Closing must not cause an old completion to reappear on reopen.
                self.seen.update(tokens)
            # While working, defer new completions until the whole scope settles.
        self.consume(current)

    def consume(self, key):
        self.pending.pop(key, None)

    def newest(self):
        return max(self.pending, key=lambda key: (self.pending[key], key[0], key[1] or ""), default=None)

    def state(self):
        return {"seen": [list(token) for token in sorted(self.seen, key=repr)],
                "pending": [[list(key), stamp] for key, stamp in sorted(self.pending.items(), key=repr)]}
