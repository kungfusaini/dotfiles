import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("attention_stack", Path(__file__).resolve().parents[1] / "lib/attention_stack.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
AttentionStack = module.AttentionStack


def token(stamp, pid=1):
    return (pid, "start", "session", f"{stamp}:1")


class AttentionStackTests(unittest.TestCase):
    def test_newest_waiting_elsewhere_visits_do_not_consume(self):
        stack = AttentionStack()
        a, b, c = ("p", "a"), ("p", "b"), ("p", "c")
        completions = {a: {token(200)}, b: {token(100)}, c: {token(300)}}
        stack.update(completions, set(completions))
        self.assertEqual(stack.newest(), c)
        self.assertEqual(stack.newest(exclude=c), a)
        self.assertEqual(stack.newest(exclude=a), c)  # C remains waiting after visit.
        stack.update(completions, set(completions))
        self.assertEqual(stack.newest(exclude=c), a)
        self.assertEqual(set(stack.pending), {a, b, c})

    def test_sending_message_removes_working_scope_and_reply_returns_it(self):
        stack = AttentionStack()
        a, b = ("p", None), ("p", "b")
        completions = {a: {token(100)}, b: {token(200)}}
        stack.update(completions, {a, b})
        stack.update(completions, {a})  # User sends a message to B: working.
        self.assertEqual(stack.newest(), a)
        self.assertNotIn(b, stack.pending)
        completions[b] = {token(300)}
        stack.update(completions, {a, b})
        self.assertEqual(stack.newest(), b)

    def test_closed_dead_and_single_current_scope(self):
        a = ("p", None)
        stack = AttentionStack()
        stack.update({a: {token(100)}}, {a})
        self.assertIsNone(stack.newest(exclude=a))
        self.assertEqual(stack.newest(), a)
        stack.update({}, set())
        self.assertIsNone(stack.newest())

    def test_replacement_rebuilds_without_visited_state(self):
        a, b = ("p", None), ("p", "b")
        completions = {a: {token(100)}, b: {token(200)}}
        stack = AttentionStack()
        stack.update(completions, {a, b})
        stack.newest(exclude=b)
        replacement = AttentionStack()
        replacement.update(completions, {a, b})
        self.assertEqual(stack.pending, replacement.pending)
        self.assertEqual(replacement.newest(), b)

    def test_legacy_waiting_agents_and_heartbeat_order(self):
        a, b, c = ("p", None), ("p", "b"), ("p", "c")
        completions = {a: {token(100), token(300, 2)}, b: {token(200)}}
        stack = AttentionStack()
        stack.update(completions, {a, b, c})
        self.assertEqual(stack.newest(), a)
        self.assertEqual(stack.newest(exclude=a), b)
        self.assertIn(c, stack.pending)  # Waiting without a completion token.
        previous = dict(stack.pending)
        stack.update(completions, {a, b, c})
        self.assertEqual(stack.pending, previous)
        stack.update({}, {c})
        self.assertEqual(stack.newest(), c)

    def test_malformed_tokens_and_ties_are_safe(self):
        for value in ((), (1, 2, 3, None), (1, 2, 3, "bad")):
            self.assertEqual(AttentionStack.completion_time(value), 0)
        stack = AttentionStack()
        completions = {("p", None): {token(100)}, ("p", "a"): {token(100, 2)}}
        stack.update(completions, set(completions))
        self.assertEqual(stack.newest(), ("p", "a"))


    def test_workspace_candidates_in_one_stream_are_independent_and_ties_are_stable(self):
        stack = AttentionStack()
        main = ('p', 's', 'Project · Stream')
        editor = ('p', 's', 'Project · Stream · Editor')
        token = (1, 'start', 'session', '100:1')
        stack.update({main: {token}, editor: {token}}, {main, editor})
        self.assertEqual(stack.newest(), editor)
        self.assertEqual(stack.newest(exclude=editor), main)
        self.assertEqual(stack.newest(exclude=main), editor)
        stack.update({editor: {token}}, {editor})
        self.assertIsNone(stack.newest(exclude=editor))


if __name__ == "__main__":
    unittest.main()
