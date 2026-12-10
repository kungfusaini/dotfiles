"""Rank waiting workspaces by completion time, without a separate visited state."""


class AttentionStack:
    def __init__(self):
        self.pending = {}

    @staticmethod
    def completion_time(token):
        # completedRun is Date.now():counter. updatedAt is a heartbeat, not a
        # completion timestamp, and must never bump a chat to the top.
        try:
            return int(token[3].split(":", 1)[0])
        except (ValueError, TypeError, AttributeError, IndexError):
            return 0

    def update(self, completions, ready):
        # Rebuild entirely from working/waiting activity. Visits have no effect;
        # older idle sessions lacking completion history remain valid targets.
        self.pending = {
            key: max((self.completion_time(token) for token in completions.get(key, ())), default=0)
            for key in ready
        }

    def newest(self, exclude=None):
        return max((key for key in self.pending if key != exclude),
                   key=lambda key: (self.pending[key], key[0], key[1] or "", key[2] if len(key) > 2 else ""), default=None)
