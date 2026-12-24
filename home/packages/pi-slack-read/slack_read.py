"""Read-only Slack research with explicit per-project DM opt-in and scoped credentials."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlencode


class SlackError(ValueError):
    pass


def identifier(value, prefix):
    if not isinstance(value, str) or not re.fullmatch(prefix + r"[A-Z0-9]{6,}", value):
        raise SlackError("Invalid Slack identifier; use a verified ID, not a display name")
    return value


def mapping(value):
    if not isinstance(value, dict):
        raise SlackError("Unexpected Slack response structure")
    return value


def objects(value):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise SlackError("Unexpected Slack result list")
    return value


def page_limit(value):
    value = int(value)
    if not 1 <= value <= 20:
        raise argparse.ArgumentTypeError("limit must be between 1 and 20")
    return value


class Slack:
    def __init__(self, profile, runner=subprocess.run):
        self.runner = runner
        self.profile = profile
        if profile.get("project_id") != os.environ.get("PROJECT_OBJECT_ID") or not profile.get("project_id"):
            raise SlackError("Slack profile does not belong to the attached project")
        self.api = profile.get("api_id", "")
        if not isinstance(self.api, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", self.api):
            raise SlackError("Invalid API connection ID")
        if not profile.get("team_id"):
            raise SlackError("Slack is not connected: authorize the read-only app and record its verified workspace ID")
        self.team = identifier(profile["team_id"], "T")
        self.allow_dms = profile.get("allow_dms", False)
        if not isinstance(self.allow_dms, bool):
            raise SlackError("allow_dms must be an explicit boolean")
        metadata = self.command(["describe", self.api])
        if metadata.get("base_url") != "https://slack.com" or metadata.get("auth_type") != "bearer":
            raise SlackError("Slack connection must use bearer authentication at https://slack.com")
        identity = self.call("auth.test")
        if identity.get("team_id") != self.team or identity.get("is_enterprise_install") is True:
            raise SlackError("Workspace mismatch or organization-wide token; no Slack content was fetched")
        self.identity = {key: identity.get(key) for key in ("team_id", "team", "user_id", "url")}

    def command(self, args):
        # No credentials enter this process. Do not echo server bodies/stderr on failure.
        try:
            result = self.runner(["project-api", *args], capture_output=True, text=True, timeout=45)
        except (OSError, subprocess.SubprocessError):
            raise SlackError("Project API command unavailable or timed out; no automatic retry") from None
        try:
            data = json.loads(result.stdout)
        except (ValueError, TypeError):
            raise SlackError("Project API unavailable or invalid response; check the project grant, keyring and connection") from None
        if not isinstance(data, dict):
            raise SlackError("Invalid API response")
        if data.get("ok") is False:
            error = data.get("error", "unknown_error")
            error = error if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,80}", error) else "unknown_error"
            raise SlackError(f"Slack error: {error}; check permissions/authentication or wait if rate limited (no automatic retry)")
        if result.returncode:
            raise SlackError("Project API request failed; check access/network or wait if rate limited (no automatic retry)")
        return data

    def call(self, method, **params):
        # POST search is a read operation. Never offer arbitrary methods/paths/bodies.
        allowed = {"auth.test", "conversations.list", "conversations.info", "conversations.history",
                   "conversations.replies", "users.info", "assistant.search.context"}
        if method not in allowed:
            raise SlackError("Only supported read operations are available")
        args = ["request", self.api]
        if method == "assistant.search.context":
            args += ["POST", "/api/" + method, "--json", json.dumps(params)]
        else:
            args += ["GET", "/api/" + method + ("?" + urlencode(params) if params else "")]
        data = self.command(args)
        if data.get("ok") is not True:
            raise SlackError("Slack response did not confirm success")
        return data

    def conversation_kind(self, info):
        identifier(info.get("id"), "[CDG]")
        if info.get("context_team_id", self.team) != self.team:
            raise SlackError("Conversation is not in the configured workspace")
        if any(key in info and not isinstance(info[key], bool)
               for key in ("is_im", "is_mpim", "is_private", "is_channel")):
            raise SlackError("Invalid conversation flags")
        im, mpim = info.get("is_im", False), info.get("is_mpim", False)
        # IM objects can omit is_private and is_mpim. ID prefixes alone do not classify them.
        if im and not mpim and info.get("is_channel") is not True:
            return "im"
        if mpim and not im and info.get("is_channel") is not True:
            return "mpim"
        if (info.get("is_private") is False and info.get("is_im") is False
                and info.get("is_mpim") is False):
            return "public_channel"
        raise SlackError("Private channels and unverified conversation types are not supported")

    def conversation_info(self, channel):
        identifier(channel, "[CDG]" if self.allow_dms else "C")
        info = mapping(self.call("conversations.info", channel=channel).get("channel"))
        if info.get("id") != channel:
            raise SlackError("Conversation ID mismatch")
        kind = self.conversation_kind(info)
        if kind != "public_channel" and not self.allow_dms:
            raise SlackError("DM access is not enabled in this project profile")
        return info

    @staticmethod
    def conversation_metadata(info):
        # Discovery/info must not leak the latest message returned in some IM objects.
        return {key: info[key] for key in ("id", "name", "user", "is_im", "is_mpim") if key in info}

    def execute(self, args):
        paging = {"limit": args.limit}
        if args.cursor:
            paging["cursor"] = args.cursor
        if args.operation == "status":
            return {"ok": True, "identity": self.identity,
                    "mode": "public-channel-and-dm-read-only" if self.allow_dms else "public-channel-read-only",
                    "note": "Mode reflects profile policy, not proof of granted token scopes"}
        if args.operation in ("channels", "dms"):
            dm = args.operation == "dms"
            if dm and not self.allow_dms:
                raise SlackError("DM access is not enabled in this project profile")
            data = self.call("conversations.list", types="im,mpim" if dm else "public_channel",
                             exclude_archived="true", team_id=self.team, **paging)
            channels = objects(data.get("channels"))
            kinds = {"im", "mpim"} if dm else {"public_channel"}
            if any(self.conversation_kind(c) not in kinds for c in channels):
                raise SlackError("Unexpected conversation type in listing; results withheld")
            return {"ok": True, "channels": [self.conversation_metadata(c) for c in channels] if dm else channels,
                    "response_metadata": data.get("response_metadata", {})}
        if args.operation == "user":
            data = self.call("users.info", user=identifier(args.user, "U"))
            user = mapping(data.get("user"))
            if user.get("team_id") != self.team:
                raise SlackError("User is not in the configured workspace")
            profile = mapping(user.get("profile", {}))
            return {"ok": True, "user": {"id": user.get("id"), "name": user.get("name"),
                    "display_name": profile.get("display_name"), "real_name": profile.get("real_name")}}
        if args.operation == "search":
            data = self.call("assistant.search.context", query=args.query, channel_types=["public_channel"],
                             content_types=["messages"], include_context_messages=True, **paging)
            metadata = mapping(data.get("response_metadata", {}))
            warnings = []
            for codes in (data.get("warnings", []), metadata.get("warnings", []),
                          [data["warning"]] if "warning" in data else []):
                if not isinstance(codes, list):
                    raise SlackError("Unexpected Slack warning structure")
                warnings.extend(code for code in codes if isinstance(code, str)
                                and re.fullmatch(r"[a-z_]{1,80}", code))
            # Slack can return ok:true with message results missing, not empty.
            if data.get("failed_content_types") or "content_type_search_failed" in warnings:
                raise SlackError("Slack message search was incomplete (content_type_search_failed); missing results are not empty results")
            messages = objects(mapping(data.get("results")).get("messages", []))
            if any(m.get("team_id") != self.team for m in messages):
                raise SlackError("Search returned unverified or foreign workspace content; results withheld")
            return {"ok": True, "results": {"messages": messages},
                    "response_metadata": metadata, "warnings": warnings,
                    "page_limit_reached": data.get("page_limit_reached", False)
                        or "search_page_limit_reached" in warnings}
        info = self.conversation_info(args.channel)
        if args.operation == "info":
            return {"ok": True, "conversation": self.conversation_metadata(info),
                    "kind": self.conversation_kind(info)}
        params = {"channel": args.channel, **paging}
        if args.operation == "thread":
            if not re.fullmatch(r"[0-9]+\.[0-9]{6}", args.ts):
                raise SlackError("Use a Slack message timestamp with six decimal places")
            params["ts"] = args.ts
        return self.call("conversations.replies" if args.operation == "thread" else "conversations.history", **params)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, type=Path, help="Project-owned non-secret connection.json")
    parser.add_argument("--limit", type=page_limit, default=20)
    parser.add_argument("--cursor", default="", help="Next cursor from the previous response; one page per invocation")
    sub = parser.add_subparsers(dest="operation", required=True)
    for name in ("status", "channels", "dms"):
        sub.add_parser(name)
    search = sub.add_parser("search")
    search.add_argument("query")
    user = sub.add_parser("user")
    user.add_argument("user")
    info = sub.add_parser("info", help="Verify conversation type and return minimal metadata, never its latest message")
    info.add_argument("channel")
    history = sub.add_parser("history")
    history.add_argument("channel")
    thread = sub.add_parser("thread")
    thread.add_argument("channel")
    thread.add_argument("ts")
    args = parser.parse_args(argv)
    try:
        profile = json.loads(args.profile.read_text())
        if not isinstance(profile, dict):
            raise SlackError("Invalid Slack profile")
        output = Slack(profile).execute(args)
        print(json.dumps(output, ensure_ascii=False))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        # Exception messages here are locally authored, except filesystem errors (no secrets).
        print(f"pi-slack-read: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
