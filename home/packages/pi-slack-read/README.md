# Pi Slack research

`pi-slack-read` is a small Python-standard-library adapter over the installed
`project-api`. It never loads tokens: `project-api` resolves a project grant and
retrieves its bearer token from Secret Service. It requires an attached project,
a project-owned non-secret profile, the exact Slack origin and a matching
`auth.test` workspace identity before retrieving content. No message cache,
listener, bot process, automatic login, pagination loop or retry is installed.

## Why this transport

Evaluated 23 December 2026: Slack officially documents remote MCP and
`pi-mcp-adapter`. The adapter is MIT, supports Pi 0.87 and offers keyring-backed
OAuth, but its project configuration/trust is directory-based, not our Project
Object UUID model across separate repository worktrees. Host-managed integration
is possible, but adds an MCP runtime and scope integration solely for this small
initial read-only workflow. Reuse the existing scoped API/keyring rather than
introducing a second credential store or new scope framework. This is a fit/size
decision, not a claim the adapter is insecure or incompatible.

Use Slack's current Real-time Search API (`assistant.search.context`), not the
legacy `search.messages` or broad `search:read` scope. Public-only user scopes
work outside Slack without a bot action token. Workspace eligibility/admin
approval and semantic-search availability must be verified during onboarding;
never silently fall back to legacy search or expand permissions.

## Authorise one workspace

1. Create a dedicated **internal Slack app** in the intended workspace using the
   adjacent `app-manifest.json`. This is an external change requiring the user's
   approved setup scope. Obtain administrator approval if Slack requires it.
2. Verify the app's **User Token Scopes** are exactly `search:read.public`,
   `channels:read`, `channels:history`, `users:read`. No Bot Token Scopes,
   private-channel/DM/file/email scopes, write scopes, events or incoming webhooks
   for the default public-only setup. Explicitly approved DM access uses the
   separate extension below.
3. Have the human install/authorise the app and enter its **user OAuth token**
   directly into the hidden local keyring prompt. Do not capture the token in
   browser snapshots/DOM, shell arguments, environment, logs, notes or Git. A bot
   token cannot perform out-of-Slack RTS search without an action token.
4. For Elijah, register the connection and grant it to that project only:

   ```sh
   project-api add slack-elijah --base-url https://slack.com --docs-url https://docs.slack.dev/apis/web-api/real-time-search-api/
   project-api enable slack-elijah --project-id 71717bd1-0e66-4fb6-8757-12042fcb2a2a
   ```

   Run `project-api credential slack-elijah` through `open_command_terminal` for
   the human's hidden input. Do not set a global grant. Registration/grant alone
   is **not a connection**. If the ID already exists, inspect its non-secret
   metadata and grants rather than replacing or overwriting a credential.
5. Get the intended workspace's `T...` ID from its verified Slack client URL or
   app/workspace settings (not a guessed display name). Record it in Elijah's
   private `skills/elijah-slack/connection.json`. Its `project_id` is the owning
   project's UUID, not a stream UUID; streams share that project connection.
6. After human handback, run `status` in an attached Elijah scope. It checks
   `auth.test` against the expected ID before any search/history requests. Verify
   actual granted scopes from the app authorisation settings; API catalog
   metadata and the wrapper alone cannot prove a token is minimally scoped.
7. Run one relevant public-channel search, retrieve a returned thread, compare
   its linked source and test another project's denial. Then record verified
   channel IDs and purposes in the companion's `references/channels.md`. Do not
   invent this map or bulk-index unrelated Slack content.

The first version stores the authorised user token in the existing OS keyring
through a hidden interactive prompt. It does not implement a second Slack OAuth
callback flow or automatic token refresh. If Slack enables rotating tokens,
stop and add a reviewed compatible OAuth refresh path or reconnect explicitly;
never put refresh tokens in skill files.

Human sign-in must reuse the shared persistent agent browser, launched through
`project-workspace-exec pi-browser open --headed --manual --persistent URL`.
Suspend all browser inspection while the human signs in/authorises or views
credentials, wait for explicit handback, and never inspect filled token fields.
Do not attach to another session's browser or bypass profile contention.

## Explicit DM extension

DM access is off unless a project profile contains `"allow_dms": true` (a boolean,
not a string). It enables **all** accessible 1:1 and group DMs, not a per-contact
allowlist. Obtain explicit approval before changing the profile/app. Add only
`im:read`, `im:history`, `mpim:read`, `mpim:history` user scopes to the existing
app; `app-manifest-dms.json` documents the full eight-scope variant. Keep the
public-only manifest as the default for other projects.

Slack grants these scopes broadly across the signed-in user's DMs. Reinstall and
have the human approve the new permissions, then use the same hidden credential
prompt to store the reauthorised user token. Do not create a second app, inspect
tokens in the page, or reuse an old token and claim it has new scopes. The
profile's mode indicates local policy, **not proof of token capabilities**.
Verify real `info`/history calls after reauthorisation and respect missing_scope.

`dms` lists one page of IM/MPIM metadata with no latest-message previews. `info ID`
verifies type and returns minimal metadata (including a 1:1 DM's peer `user`).
`history ID` and `thread ID TS` accept public channels or opted-in DMs. Use actual
flags, not ID prefixes: IM objects may omit is_private/is_mpim, and MPIM IDs can
look like private-channel IDs. Ordinary private channels are always rejected.
Search remains public-only: no `search:read.im`/`search:read.mpim`, no DM indexing,
message cache, downloads, marking-read calls, or writes. Listing all DMs is not
permission to read all of their messages unprompted. Use a known relevant ID
before broad discovery; resolve the peer before attributing a conversation.

```sh
pi-slack-read --profile "$PROFILE" dms
pi-slack-read --profile "$PROFILE" info D12345678
pi-slack-read --profile "$PROFILE" history D12345678
pi-slack-read --profile "$PROFILE" thread G12345678 1234567890.123456
```

## Profile and commands

```json
{
  "api_id": "slack-elijah",
  "project_id": "71717bd1-0e66-4fb6-8757-12042fcb2a2a",
  "team_id": null
}
```

Null deliberately blocks all network calls until the intended workspace ID is
verified. Profiles contain no secrets and no inline auth settings. Omitted
`allow_dms` means false; a separately approved DM profile adds `"allow_dms": true`.

```sh
pi-slack-read --profile "$PROJECT_OBJECT_HOME/skills/elijah-slack/connection.json" status
pi-slack-read --profile "$PROJECT_OBJECT_HOME/skills/elijah-slack/connection.json" channels
pi-slack-read --profile "$PROJECT_OBJECT_HOME/skills/elijah-slack/connection.json" search 'release after:2026-12-01'
pi-slack-read --profile "$PROJECT_OBJECT_HOME/skills/elijah-slack/connection.json" thread C12345678 1234567890.123456
```

`--limit` (1–20) and `--cursor` go before the operation. Each call fetches exactly
one page. Preserve cursors/page limits; don't report a partial page as exhaustive.
RTS is intended for interactive queries, normally fewer than 10 searches per
inquiry; supplementary history/replies have their own lower limits. No automatic
retry occurs after a Slack failure. `ok:false` fails even at HTTP 200. An
`ok:true` search with `content_type_search_failed`/`failed_content_types` is also
incomplete, not an empty result; the command fails explicitly and preserves
safe warning codes/page-limit indications for other successful responses.

## Boundaries and verification

The command offers status, public channels, public-message search, history,
threads and minimal user resolution (no email), with explicitly opted-in DM
listing/info/history/threads. It allowlists read endpoints; POST search is
read-only. It checks actual conversation flags and project DM policy before
fetching history/threads and withholds foreign-workspace search results. It
rejects org-wide installs. Each invocation rechecks identity.

These are accidental-misrouting guards, **not an OS security sandbox**. Processes
running as the same user can spoof project environment or access that user's
keyring. `project-api` is a general transport; least-privilege Slack scopes are
the server-enforced limit. Do not claim hard isolation from the same Unix user.
Never use a broader existing personal/bot token to make a test pass.

Build-time tests exercise installed module behavior with fake API responses:
identity/origin/project checks; public-only search; public-channel verification;
private/foreign rejection and default DM denial; explicit boolean DM opt-in,
minimal IM/MPIM objects, content-free discovery, public-only search even in DM
mode; exact pagination; error redaction; no write methods
or automatic retries. They do not prove a real Slack connection. Separate Pi
loader/Project Object tests cover global skill discovery and project→stream
inheritance without exposing the companion to an unrelated project.

Sources:
- https://docs.slack.dev/ai/slack-mcp-server/connect-to-harnesses/
- https://github.com/nicobailon/pi-mcp-adapter/blob/main/docs/configuration.md
- https://github.com/nicobailon/pi-mcp-adapter/blob/main/package.json
- https://docs.slack.dev/apis/web-api/real-time-search-api/
- https://docs.slack.dev/reference/methods/assistant.search.context/
- https://docs.slack.dev/reference/methods/conversations.replies/
