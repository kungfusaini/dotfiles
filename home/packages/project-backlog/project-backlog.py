#!/usr/bin/env python3
"""Small opt-in bridge: canonical scope records, Backlog CLI, and a viewer."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from project_object import (RegistryError, canonical_uuid, ensure_private_directory,
                            find_project, find_stream, project_home, read_registry,
                            read_stream_registry_view, stream_home, stream_workspace_name)


def data_root():
    return Path(os.environ.get("PROJECT_OBJECT_DATA_DIR", Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "project-object"))


def settings():
    return json.loads(Path(os.environ["PROJECT_BACKLOG_CONFIG"]).read_text())


def scope_key(scope):
    return scope.get("streamId") or scope["projectId"]


def select_scope(config, project_id=None, stream_id=None, key=None):
    if key:
        matches = [s for s in config["scopes"] if scope_key(s) == key]
    else:
        if project_id is None:
            project_id = os.environ.get("PROJECT_OBJECT_ID")
            stream_id = stream_id or os.environ.get("PROJECT_OBJECT_STREAM_ID") or None
        matches = [s for s in config["scopes"] if s["projectId"] == project_id and s.get("streamId") == stream_id]
    if len(matches) > 1:
        raise RuntimeError("Ambiguous Backlog scope configuration")
    return matches[0] if matches else None


def resolve(scope):
    root = data_root()
    project_id = canonical_uuid(scope["projectId"])
    stream_id = scope.get("streamId")
    if stream_id:
        canonical_uuid(stream_id, kind="Stream")
    registry, _ = read_registry(root / "projects.json", root)
    project = find_project(registry, project_id=project_id)
    if not project or project.get("archivedAt"):
        raise RuntimeError("Backlog project is missing or archived")
    home = project_home(root, project_id)
    name = project["name"]
    if stream_id:
        stream = find_stream(read_stream_registry_view(root, project), stream_id=stream_id)
        if not stream or stream.get("archivedAt"):
            raise RuntimeError("Backlog stream is missing or archived")
        home = stream_home(root, project_id, stream_id)
        name = stream_workspace_name(project["name"], stream["name"])
    # Reject links in the scope path before any initialization or CLI mutation.
    current = root
    if current.is_symlink():
        raise RuntimeError("Backlog data root must not be a symlink")
    for part in home.relative_to(root).parts:
        current /= part
        if current.is_symlink() or not current.is_dir():
            raise RuntimeError(f"Unsafe Backlog scope directory: {current}")
    return home, name


def environment(store):
    return {**os.environ, "BACKLOG_CWD": str(store)}


def ensure_store(config, scope):
    home, name = resolve(scope)
    store = home / "issues"
    ensure_private_directory(store)
    lock_fd = os.open(store / ".init.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config_path = store / "backlog" / "config.yml"
        if (store / "backlog").is_symlink() or config_path.is_symlink():
            raise RuntimeError("Backlog configuration must stay inside its private store")
        if not config_path.exists():
            subprocess.run([config["binary"], "init", name + " — Issues", "--defaults", "--no-git",
                            "--integration-mode", "none", "--auto-open-browser", "false"],
                           cwd=store, env=environment(store), stdout=sys.stderr, check=True, timeout=30)
    return store, name


def project_name(config, store):
    result = subprocess.run([config["binary"], "config", "get", "projectName"], cwd=store,
                            env=environment(store), capture_output=True, text=True, check=True, timeout=5)
    return result.stdout.removesuffix("\n")


def api_project_name(scope):
    url = f"http://127.0.0.1:{scope['port']}"
    try:
        # Do not let proxy environment variables route private records off-machine.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url + "/api/config", timeout=1) as response:
            config = json.load(response)
        name = config.get("projectName")
        return name if isinstance(name, str) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def clients():
    result = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, check=True, timeout=5)
    value = json.loads(result.stdout)
    if not isinstance(value, list):
        raise RuntimeError("Invalid compositor window list")
    return value


def viewer_exists(name, display_name):
    return any(c.get("mapped") and c.get("workspace", {}).get("name") == name
               and c.get("title") == display_name + " - Task Management"
               and str(c.get("class", "")).startswith("vivaldi-127.0.0.1__poagent")
               for c in clients() if isinstance(c, dict))


def show(config, scope):
    # Run by a oneshot user service, not under another workspace's terminal ancestry.
    store, name = ensure_store(config, scope)
    subprocess.run(["systemctl", "--user", "start", f"project-backlog-{scope_key(scope)}.service"], check=True, timeout=35)
    display_name = project_name(config, store)
    deadline = time.monotonic() + 10
    live_name = api_project_name(scope)
    while live_name is None:
        if time.monotonic() >= deadline:
            raise RuntimeError("The scoped Backlog server did not become ready")
        time.sleep(0.1)
        live_name = api_project_name(scope)
    if live_name != display_name:
        # Upstream caches projectName; reload only our server after a settings edit.
        subprocess.run(["systemctl", "--user", "restart", f"project-backlog-{scope_key(scope)}.service"], check=True, timeout=35)
        deadline = time.monotonic() + 10
        while api_project_name(scope) != display_name:
            if time.monotonic() >= deadline:
                raise RuntimeError("The scoped Backlog server has a different configuration")
            time.sleep(0.1)
    if viewer_exists(name, display_name) or (live_name != display_name and viewer_exists(name, live_name)):
        print("project-backlog: existing scope viewer retained", flush=True)
        return
    env = {**os.environ, "PROJECT_OBJECT_WORKSPACE_NAME": name}
    subprocess.run(["project-workspace-exec", "project-browser", "open", f"http://127.0.0.1:{scope['port']}/tasks"],
                   env=env, check=True, timeout=25)
    deadline = time.monotonic() + 5
    while not viewer_exists(name, display_name):
        if time.monotonic() >= deadline:
            raise RuntimeError("Viewer launch was placed but its scoped page did not become ready")
        time.sleep(0.1)


def main():
    os.umask(0o077)
    config = settings()
    args = sys.argv[1:]
    if args and args[0] in ("serve", "show"):
        parser = argparse.ArgumentParser()
        parser.add_argument("--scope", required=True)
        options = parser.parse_args(args[1:])
        scope = select_scope(config, key=options.scope)
        if not scope:
            raise RuntimeError("Backlog is not enabled for this scope")
        if args[0] == "show":
            show(config, scope)
            return
        store, _ = ensure_store(config, scope)
        os.chdir(store)
        os.execve(config["binary"], [config["binary"], "browser", "--host", "127.0.0.1", "--port", str(scope["port"]), "--no-open"], environment(store))
    if args and args[0] in ("open", "enabled"):
        parser = argparse.ArgumentParser()
        parser.add_argument("--project-id")
        parser.add_argument("--stream-id")
        parser.add_argument("--if-enabled", action="store_true")
        options = parser.parse_args(args[1:])
        scope = select_scope(config, options.project_id, options.stream_id)
        if args[0] == "enabled":
            # Exit 1 means opt-out; exit 2 means configured but unavailable.
            # This probe must not create a store or start any service.
            if not scope:
                raise SystemExit(1)
            home, _ = resolve(scope)
            store = home / "issues"
            config_path = store / "backlog" / "config.yml"
            if store.is_symlink() or (store / "backlog").is_symlink() or config_path.is_symlink():
                raise RuntimeError("Backlog configuration must stay inside its private store")
            if not config_path.is_file():
                raise RuntimeError("The scoped Backlog store has not been initialized; open its viewer separately")
            return
        if not scope and options.if_enabled:
            return
        if not scope:
            raise RuntimeError("Backlog is not enabled for this scope")
        resolve(scope)
        subprocess.run(["systemctl", "--user", "start", f"project-backlog-viewer-{scope_key(scope)}.service"], check=True, timeout=75)
        return
    scope = select_scope(config)
    if not scope:
        raise RuntimeError("Backlog is not enabled for the attached project/stream")
    store, _ = ensure_store(config, scope)
    if args == ["where"]:
        print(store)
        return
    os.chdir(store)
    os.execve(config["binary"], [config["binary"], *args], environment(store))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, RegistryError, subprocess.SubprocessError) as error:
        print(f"project-backlog: {error}", file=sys.stderr)
        raise SystemExit(2 if sys.argv[1:2] == ["enabled"] else 1) from error
