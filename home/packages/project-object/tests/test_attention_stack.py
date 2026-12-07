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
    def test_newest_first_consumes_once_and_replies_requeue(self):
        stack = AttentionStack()
        a, b, c = ("p", "a"), ("p", "b"), ("p", "c")
        completions = {a: {token(200)}, b: {token(100)}, c: {token(300)}}
        stack.update(completions, set(completions), set(completions))
        for expected in (c, a, b):
            self.assertEqual(stack.newest(), expected)
            stack.consume(expected)
            stack.update(completions, set(completions), set(completions))
        self.assertIsNone(stack.newest())
        completions[b] = {token(400)}
        stack.update(completions, set(completions), set(completions))
        self.assertEqual(stack.newest(), b)

    def test_current_and_manual_visits_consume_and_restart_preserves(self):
        a, b = ("p", None), ("p", "b")
        completions = {a: {token(100)}, b: {token(200)}}
        stack = AttentionStack()
        stack.update(completions, {a, b}, {a, b}, b)
        stack = AttentionStack(stack.state())
        stack.update(completions, {a, b}, {a, b})
        self.assertEqual(stack.newest(), a)
        stack.update(completions, {a, b}, {a, b}, a)
        self.assertIsNone(stack.newest())

    def test_working_closed_and_dead_entries_removed(self):
        a = ("p", None)
        completions = {a: {token(100)}}
        stack = AttentionStack()
        stack.update(completions, {a}, {a})
        stack.update(completions, set(), {a})
        self.assertIsNone(stack.newest())
        stack.update(completions, {a}, {a})
        self.assertIsNone(stack.newest())  # No new reply.
        stack.update({a: {token(200)}}, set(), {a})
        stack.update({a: {token(200)}}, {a}, {a})
        self.assertEqual(stack.newest(), a)  # Completion while another agent worked.
        stack.update({a: {token(200)}}, set(), set())
        stack.update({a: {token(200)}}, {a}, {a})
        self.assertIsNone(stack.newest())
        stack.update({a: {token(300)}}, {a}, {a})
        stack.update({}, set(), set())
        self.assertIsNone(stack.newest())
        self.assertEqual(stack.seen, set())

    def test_multi_agent_fast_completions_and_heartbeat_do_not_reorder(self):
        a, b = ("p", None), ("p", "b")
        completions = {a: {token(100), token(300, 2)}, b: {token(200)}}
        stack = AttentionStack()
        stack.update(completions, {a, b}, {a, b})
        self.assertEqual(stack.newest(), a)
        stack.consume(a)
        completions[a] = {token(100), token(400, 2)}
        stack.update(completions, {a, b}, {a, b})
        self.assertEqual(stack.newest(), a)
        state = stack.state()
        stack.update(completions, {a, b}, {a, b})
        self.assertEqual(stack.state(), state)

    def test_bad_state_and_ties_are_safe(self):
        for state in (None, [], {"seen": [[]], "pending": []},
                      {"seen": [], "pending": [[[], 1]]},
                      {"seen": [[{}, 1, 1, "x"]], "pending": []}):
            self.assertIsNone(AttentionStack(state).newest())
        stack = AttentionStack()
        completions = {("p", None): {token(100)}, ("p", "a"): {token(100, 2)}}
        stack.update(completions, set(completions), set(completions))
        self.assertEqual(stack.newest(), ("p", "a"))
        self.assertEqual(AttentionStack(stack.state()).state(), stack.state())


if __name__ == "__main__":
    unittest.main()
