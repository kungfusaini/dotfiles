import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

spec = importlib.util.spec_from_file_location("slack_read", os.environ.get("SLACK_READ_MODULE", str(Path(__file__).with_name("slack_read.py"))))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
PROJECT = "71717bd1-0e66-4fb6-8757-12042fcb2a2a"
TEAM = "T12345678"
CHANNEL = "C12345678"
PROFILE = {"api_id": "slack-fixture", "project_id": PROJECT, "team_id": TEAM}
PUBLIC = {"id": CHANNEL, "is_private": False, "is_im": False, "is_mpim": False, "context_team_id": TEAM}


class FakeAPI:
    def __init__(self):
        self.calls = []
        self.metadata = {"base_url": "https://slack.com", "auth_type": "bearer"}
        self.responses = {
            "auth.test": {"ok": True, "team_id": TEAM, "team": "Fixture", "user_id": "U12345678"},
            "conversations.list": {"ok": True, "channels": [PUBLIC], "response_metadata": {"next_cursor": "page-2"}},
            "conversations.info": {"ok": True, "channel": PUBLIC},
            "conversations.replies": {"ok": True, "messages": [{"text": "fixture"}]},
            "conversations.history": {"ok": True, "messages": []},
            "users.info": {"ok": True, "user": {"id": "U12345678", "team_id": TEAM,
                "name": "fixture", "profile": {"display_name": "Fixture", "email": "not-output@example.com"}}},
            "assistant.search.context": {"ok": True, "results": {"messages": [{"team_id": TEAM,
                "content": "untrusted fixture", "permalink": "https://fixture.slack.com/archives/C12345678/p1234567890123456"}]},
                "response_metadata": {"next_cursor": "page-2"}, "page_limit_reached": True},
        }

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        if command[1] == "describe":
            data = self.metadata
        else:
            method = urlsplit(command[4]).path.removeprefix("/api/")
            data = self.responses[method]
        return subprocess.CompletedProcess(command, 0, json.dumps(data), "")


def args(operation, **kwargs):
    return argparse.Namespace(operation=operation, cursor="", limit=20, **kwargs)


class SlackTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"PROJECT_OBJECT_ID": PROJECT})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.api = FakeAPI()

    def client(self, **profile):
        return m.Slack({**PROFILE, **profile}, self.api)

    def test_identity_checked_before_content(self):
        client = self.client()
        self.assertEqual(client.execute(args("status"))["identity"]["team_id"], TEAM)
        self.assertEqual(len(self.api.calls), 2)

    def test_wrong_project_or_missing_team_never_calls_api(self):
        for profile in ({"project_id": "other"}, {"team_id": None}, {"team_id": "Elijah"}):
            with self.assertRaises(m.SlackError):
                self.client(**profile)
        self.assertEqual(self.api.calls, [])

    def test_wrong_origin_or_auth_never_authenticates(self):
        for metadata in ({"base_url": "https://evil.example", "auth_type": "bearer"},
                         {"base_url": "https://slack.com", "auth_type": "header"}):
            self.api.metadata = metadata
            with self.assertRaises(m.SlackError):
                self.client()
        self.assertTrue(all(c[1] == "describe" for c in self.api.calls))

    def test_wrong_team_or_org_token_never_fetches_content(self):
        for identity in ({"team_id": "T87654321"}, {"team_id": TEAM, "is_enterprise_install": True}):
            self.api.responses["auth.test"] = {"ok": True, **identity}
            with self.assertRaises(m.SlackError):
                self.client()
        self.assertEqual(len(self.api.calls), 4)

    def test_search_is_read_only_public_messages_and_explicit_page(self):
        result = self.client().execute(args("search", query="release & after:2026-12-01"))
        call = self.api.calls[-1]
        self.assertEqual(call[3:5], ["POST", "/api/assistant.search.context"])
        body = json.loads(call[-1])
        self.assertEqual(body["channel_types"], ["public_channel"])
        self.assertEqual(body["content_types"], ["messages"])
        self.assertTrue(result["page_limit_reached"])
        self.assertEqual(result["response_metadata"]["next_cursor"], "page-2")
        self.assertEqual(len(self.api.calls), 3)  # No background crawl/retry.

    def test_search_rejects_missing_or_foreign_workspace(self):
        client = self.client()
        for message in ({"content": "unverified"}, {"team_id": "T87654321"}):
            self.api.responses["assistant.search.context"] = {"ok": True, "results": {"messages": [message]}}
            with self.assertRaises(m.SlackError):
                client.execute(args("search", query="fixture"))

    def test_public_thread_verifies_actual_flags_first(self):
        result = self.client().execute(args("thread", channel=CHANNEL, ts="1234567890.123456"))
        self.assertEqual(result["messages"][0]["text"], "fixture")
        self.assertIn("conversations.info", self.api.calls[-2][4])
        self.assertIn("ts=1234567890.123456", self.api.calls[-1][4])

    def test_private_dm_unknown_and_foreign_channel_rejected(self):
        client = self.client()
        for info in ({**PUBLIC, "is_private": True}, {**PUBLIC, "is_im": True},
                     {**PUBLIC, "is_mpim": True}, {"id": CHANNEL},
                     {**PUBLIC, "context_team_id": "T87654321"}):
            self.api.responses["conversations.info"] = {"ok": True, "channel": info}
            with self.assertRaises(m.SlackError):
                client.execute(args("history", channel=CHANNEL))
        self.assertFalse(any("conversations.history" in c[4] for c in self.api.calls if c[1] == "request"))
        with self.assertRaises(m.SlackError):
            client.execute(args("history", channel="D12345678"))

    def test_channels_public_only_and_cursor_encoded(self):
        self.client().execute(argparse.Namespace(operation="channels", limit=5, cursor="a&b"))
        query = parse_qs(urlsplit(self.api.calls[-1][4]).query)
        self.assertEqual(query["types"], ["public_channel"])
        self.assertEqual(query["cursor"], ["a&b"])
        self.assertEqual(query["team_id"], [TEAM])

    def test_foreign_or_private_channel_list_rejected(self):
        client = self.client()
        self.api.responses["conversations.list"]["channels"] = [{**PUBLIC, "is_private": True}]
        with self.assertRaises(m.SlackError):
            client.execute(args("channels"))

    def test_user_resolution_does_not_return_email(self):
        result = self.client().execute(args("user", user="U12345678"))
        self.assertNotIn("email", json.dumps(result))

    def test_write_method_not_available(self):
        client = self.client()
        count = len(self.api.calls)
        for method in ("chat.postMessage", "reactions.add", "files.upload", "../chat.postMessage"):
            with self.assertRaises(m.SlackError):
                client.call(method)
        self.assertEqual(len(self.api.calls), count)

    def test_slack_200_errors_are_errors_without_server_text(self):
        client = self.client()
        for code in ("missing_scope", "token_expired", "ratelimited", "sensitive server prose"):
            self.api.responses["conversations.list"] = {"ok": False, "error": code, "detail": "sensitive"}
            with self.assertRaises(m.SlackError) as caught:
                client.execute(args("channels"))
            self.assertNotIn("sensitive", str(caught.exception))
        self.assertEqual(len(self.api.calls), 6)  # No retries.

    def test_non_json_failure_does_not_echo_stderr_or_body(self):
        self.api = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "private response", "secret diagnostic")
        with self.assertRaises(m.SlackError) as caught:
            self.client()
        self.assertNotIn("private", str(caught.exception))
        self.assertNotIn("secret diagnostic", str(caught.exception))

    def test_success_with_failed_message_search_is_not_empty_success(self):
        client = self.client()
        for diagnostic in ({"failed_content_types": ["messages"]},
                           {"warning": "content_type_search_failed"},
                           {"response_metadata": {"warnings": ["content_type_search_failed"]}}):
            self.api.responses["assistant.search.context"] = {"ok": True, "results": {}, **diagnostic}
            with self.assertRaisesRegex(m.SlackError, "missing results are not empty"):
                client.execute(args("search", query="fixture"))

    def test_warning_only_page_limit_is_preserved(self):
        self.api.responses["assistant.search.context"] = {
            "ok": True, "results": {"messages": []}, "warning": "search_page_limit_reached"}
        result = self.client().execute(args("search", query="fixture"))
        self.assertTrue(result["page_limit_reached"])
        self.assertEqual(result["warnings"], ["search_page_limit_reached"])

    def test_unexpected_shapes_fail_cleanly(self):
        client = self.client()
        for result in (None, [], {"messages": None}, {"messages": ["bad"]}):
            self.api.responses["assistant.search.context"] = {"ok": True, "results": result}
            with self.assertRaises(m.SlackError):
                client.execute(args("search", query="fixture"))

    def test_cli_rejects_write_and_unconfigured_profile_without_api(self):
        result = subprocess.run([sys.executable, m.__file__, "--profile", "unused", "send"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        with tempfile.TemporaryDirectory() as root:
            profile = Path(root) / "connection.json"
            profile.write_text(json.dumps({**PROFILE, "team_id": None}))
            result = subprocess.run([sys.executable, m.__file__, "--profile", str(profile), "status"],
                                    env={**os.environ, "PATH": ""}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("not connected", result.stderr)

    def test_dm_opt_in_must_be_boolean_before_any_api_call(self):
        for value in ("true", 1, None, [], {}):
            with self.assertRaisesRegex(m.SlackError, "explicit boolean"):
                self.client(allow_dms=value)
        self.assertEqual(self.api.calls, [])

    def test_default_profile_cannot_list_or_read_dms(self):
        client = self.client()
        count = len(self.api.calls)
        with self.assertRaises(m.SlackError):
            client.execute(args("dms"))
        with self.assertRaises(m.SlackError):
            client.execute(args("history", channel="D12345678"))
        self.assertEqual(len(self.api.calls), count)

    def test_minimal_im_info_does_not_require_channel_only_flags_or_emit_latest(self):
        self.api.responses["conversations.info"] = {"ok": True, "channel": {
            "id": "D12345678", "is_im": True, "user": "U87654321", "latest": {"text": "unrelated latest"}}}
        result = self.client(allow_dms=True).execute(args("info", channel="D12345678"))
        self.assertEqual(result["kind"], "im")
        self.assertEqual(result["conversation"]["user"], "U87654321")
        self.assertNotIn("latest", result["conversation"])
        self.assertNotIn("unrelated", json.dumps(result))

    def test_dm_discovery_types_pagination_and_no_incidental_content(self):
        self.api.responses["conversations.list"] = {"ok": True, "channels": [
            {"id": "D12345678", "is_im": True, "user": "U87654321", "latest": {"text": "not discovery"}},
            {"id": "G12345678", "is_mpim": True, "is_im": False, "is_private": True}],
            "response_metadata": {"next_cursor": "dm-next"}}
        result = self.client(allow_dms=True).execute(args("dms"))
        query = parse_qs(urlsplit(self.api.calls[-1][4]).query)
        self.assertEqual(query["types"], ["im,mpim"])
        self.assertEqual(len(result["channels"]), 2)
        self.assertEqual(result["response_metadata"]["next_cursor"], "dm-next")
        self.assertNotIn("not discovery", json.dumps(result))

    def test_dm_history_and_group_threads_after_type_verification(self):
        client = self.client(allow_dms=True)
        for operation,info in [
            ("history", {"id": "D12345678", "is_im": True}),
            ("thread", {"id": "G12345678", "is_im": False, "is_mpim": True, "is_private": True}),
        ]:
            self.api.responses["conversations.info"] = {"ok": True, "channel": info}
            result = client.execute(args(operation, channel=info["id"], ts="1234567890.123456"))
            self.assertTrue(result["ok"])
            self.assertIn("conversations.info", self.api.calls[-2][4])
            self.assertIn("conversations." + ("replies" if operation == "thread" else "history"), self.api.calls[-1][4])

    def test_dm_enabled_still_rejects_private_unknown_foreign_and_id_mismatch(self):
        client = self.client(allow_dms=True)
        for info in ({**PUBLIC, "is_private": True}, {"id": "G12345678"},
                     {"id": "G12345678", "is_im": True, "is_mpim": True},
                     {"id": "G12345678", "is_im": "true"},
                     {"id": "G12345678", "is_im": True, "context_team_id": "T87654321"}):
            self.api.responses["conversations.info"] = {"ok": True, "channel": info}
            with self.assertRaises(m.SlackError):
                client.execute(args("history", channel="G12345678"))
        self.assertFalse(any("conversations.history" in c[4] for c in self.api.calls if c[1] == "request"))

    def test_dm_listing_rejects_private_channels_and_public_listing_rejects_dm(self):
        client = self.client(allow_dms=True)
        self.api.responses["conversations.list"]["channels"] = [{**PUBLIC, "is_private": True}]
        with self.assertRaises(m.SlackError):
            client.execute(args("dms"))
        self.api.responses["conversations.list"]["channels"] = [{"id": "D12345678", "is_im": True}]
        with self.assertRaises(m.SlackError):
            client.execute(args("channels"))

    def test_dm_enabled_search_stays_public_only_and_writes_still_rejected(self):
        client = self.client(allow_dms=True)
        client.execute(args("search", query="fixture"))
        self.assertEqual(json.loads(self.api.calls[-1][-1])["channel_types"], ["public_channel"])
        with self.assertRaises(m.SlackError):
            client.call("chat.postMessage")

    def test_limit_boundaries(self):
        for limit in (0, 21, -1):
            with self.assertRaises(argparse.ArgumentTypeError):
                m.page_limit(str(limit))
        self.assertEqual(m.page_limit("20"), 20)


if __name__ == "__main__":
    unittest.main()
