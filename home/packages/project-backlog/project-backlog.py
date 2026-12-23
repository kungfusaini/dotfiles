#!/usr/bin/env python3
"""Small opt-in bridge: canonical scope records, Backlog CLI, and a viewer."""
import argparse
import fcntl
import json
import os
import re
import stat
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from project_object import (RegistryError, canonical_uuid, ensure_private_directory,
                            find_project, find_stream, project_home, read_registry,
                            read_stream_registry, read_stream_registry_view, stream_home, stream_workspace_name,
                            validate_project_name, write_json_atomic)


def data_root():
    return Path(os.environ.get("PROJECT_OBJECT_DATA_DIR", Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "project-object"))


def settings():
    config = json.loads(Path(os.environ["PROJECT_BACKLOG_CONFIG"]).read_text())
    if (not isinstance(config, dict) or not isinstance(config.get("binary"), str)
            or not isinstance(config.get("scopes"), list) or not isinstance(config.get("projects", []), list)
            or type(config.get("newProjects", False)) is not bool):
        raise ValueError("Malformed Backlog policy configuration")
    ports = config.setdefault("defaultPorts", [16600, 19999])
    if (not isinstance(ports, list) or len(ports) != 2 or any(type(p) is not int for p in ports)
            or not 1 <= ports[0] <= ports[1] <= 65535):
        raise ValueError("Malformed default Backlog port pool")
    return config


def scope_key(scope):
    return scope.get("streamId") or scope["projectId"]


def select_scope(config, project_id=None, stream_id=None, key=None):
    if key:
        canonical_uuid(key)
        matches = [s for s in config["scopes"] if scope_key(s) == key]
        candidates = {(s["projectId"], s.get("streamId")) for s in matches}
        # Registry-marked new projects inherit PM without a per-UUID deployment.
        registry, _ = read_registry(data_root() / "projects.json", data_root())
        for project in registry["projects"]:
            if project.get("archivedAt"):
                continue
            if project["id"] == key and select_scope(config, project["id"]):
                candidates.add((project["id"], None))
            stream = find_stream(read_stream_registry_view(data_root(), project), stream_id=key)
            if stream and not stream.get("archivedAt") and select_scope(config, project["id"], key):
                candidates.add((project["id"], key))
        if len(candidates) > 1:
            raise RuntimeError("Ambiguous Backlog instance")
        if candidates:
            return select_scope(config, *next(iter(candidates)))
    else:
        if project_id is None:
            project_id = os.environ.get("PROJECT_OBJECT_ID")
            stream_id = stream_id or os.environ.get("PROJECT_OBJECT_STREAM_ID") or None
        matches = [s for s in config["scopes"] if s["projectId"] == project_id and s.get("streamId") == stream_id]
        policies = [p for p in config.get("projects", []) if p["projectId"] == project_id]
        if len(policies) > 1:
            raise RuntimeError("Ambiguous Backlog project configuration")
        if not matches and policies:
            canonical_uuid(project_id)
            if stream_id:
                canonical_uuid(stream_id, kind="Stream")
            return {"projectId": project_id, "streamId": stream_id, "ports": policies[0]["ports"]}
        if not matches and project_id:
            registry, _ = read_registry(data_root() / "projects.json", data_root())
            project = find_project(registry, project_id=project_id)
            if project:
                stream = None
                if stream_id:
                    canonical_uuid(stream_id, kind="Stream")
                    stream = find_stream(read_stream_registry(data_root(), project), stream_id=stream_id)
                policy = (stream or {}).get("workingRecords", project.get("workingRecords"))
                if policy == "backlog":
                    canonical_uuid(project_id)
                    return {"projectId": project_id, "streamId": stream_id,
                            "ports": config["defaultPorts"], "portPool": "default"}
    if len(matches) > 1:
        raise RuntimeError("Ambiguous Backlog scope configuration")
    return matches[0] if matches else None


def unit(scope, viewer=False):
    prefix = "project-backlog-viewer" if viewer else "project-backlog"
    separator = "@" if "ports" in scope else "-"
    return f"{prefix}{separator}{scope_key(scope)}.service"


def port_map_paths(scope):
    if scope.get("portPool") == "default":
        home = data_root()
        return home, home / ".backlog-default-ports.json", home / ".backlog-default-ports.lock"
    home = project_home(data_root(), scope["projectId"])
    return home, home / ".backlog-ports.json", home / ".backlog-ports.lock"


def with_port(config, scope):
    """Reserve a stable instance port only on explicit viewer/server use, never a probe."""
    if "port" in scope:
        return scope
    resolve(scope)
    home, path, lock_path = port_map_paths(scope)
    low, high = scope["ports"]
    if scope.get("portPool") == "default" and (
            any(low <= s["port"] <= high for s in config["scopes"]) or
            any(not (high < p["ports"][0] or low > p["ports"][1]) for p in config.get("projects", []))):
        raise RuntimeError("Default Backlog port pool overlaps configured scopes/projects")
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as lock:
        metadata = os.fstat(lock.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_nlink != 1:
            raise RuntimeError("Unsafe Backlog port lock")
        fcntl.flock(lock, fcntl.LOCK_EX)
        ports = {}
        if path.exists() or path.is_symlink():
            metadata = path.lstat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_nlink != 1:
                raise RuntimeError("Unsafe Backlog port map")
            value = json.loads(path.read_text())
            if not isinstance(value, dict) or value.get("version") != 1 or not isinstance(value.get("ports"), dict):
                raise RuntimeError("Invalid Backlog port map")
            ports = value["ports"]
        low, high = scope["ports"]
        for key, port in ports.items():
            canonical_uuid(key)
            # Imported reservations retain their URLs outside the allocation pool.
            # Only new allocations are constrained to the configured pool.
            valid = 1 <= port <= 65535 if type(port) is int else False
            if not valid or (scope.get("portPool") != "default" and not low <= port <= high):
                raise RuntimeError("Backlog port map is outside its configured range")
        if len(set(ports.values())) != len(ports):
            raise RuntimeError("Duplicate Backlog ports")
        key = scope_key(scope)
        if key not in ports:
            reserved = set(ports.values()) | {s["port"] for s in config["scopes"]}
            port = next((p for p in range(low, high + 1) if p not in reserved), None)
            if port is None:
                raise RuntimeError("Backlog project port range is exhausted")
            ports[key] = port
            write_json_atomic(path, {"version": 1, "ports": ports})
        return {**scope, "port": ports[key]}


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
    return initialize_store(config, home, name)


def initialize_store(config, home, name):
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


def prepare_project(config, args):
    """Creation-only initialization of a still-unpublished new project."""
    parser = argparse.ArgumentParser()
    for option in ("project-id", "name", "staging"):
        parser.add_argument("--" + option, required=True)
    options = parser.parse_args(args)
    if not config.get("newProjects", False):
        raise RuntimeError("Automatic PM setup for new projects is disabled")
    project_id = canonical_uuid(options.project_id)
    registry, _ = read_registry(data_root() / "projects.json", data_root())
    if any(project["id"] == project_id for project in registry["projects"]):
        raise RuntimeError("Initializer cannot target a registered project")
    staging = Path(options.staging)
    if staging.parent != data_root() / "projects" or not re.fullmatch(rf"\.{project_id}\.creating-[0-9]+-[0-9]+", staging.name):
        raise RuntimeError("Initializer requires the canonical unpublished project staging path")
    for directory in (data_root(), staging.parent, staging):
        if directory.is_symlink() or not directory.is_dir() or directory.stat().st_uid != os.getuid():
            raise RuntimeError("Unsafe project staging directory")
    initialize_store(config, staging, validate_project_name(options.name))


def prepare_stream(config, args):
    """Initializer-only access to an unpublished canonical staging directory."""
    parser = argparse.ArgumentParser()
    for option in ("project-id", "stream-id", "name", "staging", "tasks-json"):
        parser.add_argument("--" + option, required=True)
    options = parser.parse_args(args)
    project_id = canonical_uuid(options.project_id)
    stream_id = canonical_uuid(options.stream_id, kind="Stream")
    if not select_scope(config, project_id, stream_id):
        raise RuntimeError("Backlog is not configured for this future stream")
    home, project_name = resolve({"projectId": project_id})
    registry, _ = read_registry(data_root() / "projects.json", data_root())
    project = find_project(registry, project_id=project_id)
    if any(s["id"] == stream_id for s in read_stream_registry(data_root(), project)["streams"]):
        raise RuntimeError("Initializer cannot target a registered stream")
    staging = Path(options.staging)
    if staging.parent != home / "streams" or not re.fullmatch(rf"\.{stream_id}\.creating-[0-9]+-[0-9]+", staging.name):
        raise RuntimeError("Initializer requires the canonical unpublished staging path")
    for directory in (staging.parent, staging):
        if directory.is_symlink() or not directory.is_dir() or directory.stat().st_uid != os.getuid():
            raise RuntimeError("Unsafe stream staging directory")
    name = validate_project_name(options.name)
    tasks = json.loads(options.tasks_json)
    if not isinstance(tasks, list) or len(tasks) > 10 or any(not isinstance(t, str) or not t.strip() or len(t) > 1000 or "\n" in t or "\r" in t for t in tasks):
        raise RuntimeError("Invalid initial stream tasks")
    store, _ = initialize_store(config, staging, stream_workspace_name(project_name, name))
    for task in tasks:
        subprocess.run([config["binary"], "task", "create", "--plain", "-a", "", "--", task],
                       cwd=store, env=environment(store), check=True, capture_output=True, text=True, timeout=30)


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
    scope = with_port(config, scope)
    store, name = ensure_store(config, scope)
    subprocess.run(["systemctl", "--user", "start", unit(scope)], check=True, timeout=35)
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
        subprocess.run(["systemctl", "--user", "restart", unit(scope)], check=True, timeout=35)
        deadline = time.monotonic() + 10
        while api_project_name(scope) != display_name:
            if time.monotonic() >= deadline:
                raise RuntimeError("The scoped Backlog server has a different configuration")
            time.sleep(0.1)
    if viewer_exists(name, display_name) or (live_name != display_name and viewer_exists(name, live_name)):
        print("project-backlog: existing scope viewer retained", flush=True)
        return
    env = {**os.environ, "PROJECT_OBJECT_WORKSPACE_NAME": name}
    subprocess.run(["project-workspace-exec", "project-browser", "open", f"http://127.0.0.1:{scope['port']}/connected"],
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
    if args and args[0] in ("connected-snapshot", "connected-open", "connected-validate"):
        parser = argparse.ArgumentParser()
        parser.add_argument("--scope", required=True)
        parser.add_argument("--target")
        parser.add_argument("--all-projects", action="store_true")
        options = parser.parse_args(args[1:])
        if options.all_projects and args[0] == "connected-validate":
            raise RuntimeError("Mutation validation is always owner-local")
        scope = select_scope(config, key=options.scope)
        if not scope:
            raise RuntimeError("Backlog is not enabled for this scope")
        from connected_records import manifest, open_owner, validate_owner
        bridge = sys.modules[__name__]
        if args[0] == "connected-snapshot":
            value = manifest(bridge, config, scope, all_projects=options.all_projects)
        elif args[0] == "connected-validate":
            value = validate_owner(bridge, config, scope)
        else:
            value = open_owner(bridge, config, scope, options.target, all_projects=options.all_projects)
        print(json.dumps(value))
        return
    if args[:1] == ["policy"]:
        from registry_migration import policy
        policy(sys.modules[__name__], args[1:])
        return
    if args[:1] == ["migrate-registry"]:
        from registry_migration import migrate
        migrate(sys.modules[__name__], args[1:])
        return
    if args == ["new-projects"]:
        # Policy-only creation probe: no UUID/store/port allocation.
        raise SystemExit(0 if config.get("newProjects", False) else 1)
    if args[:1] == ["prepare-project"]:
        prepare_project(config, args[1:])
        return
    if args[:1] == ["prepare-stream"]:
        prepare_stream(config, args[1:])
        return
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
        scope = with_port(config, scope)
        store, _ = ensure_store(config, scope)
        os.chdir(store)
        env = {**environment(store), "PROJECT_BACKLOG_BRIDGE": str(Path(sys.argv[0]).resolve()),
               "PROJECT_BACKLOG_SCOPE": scope_key(scope)}
        os.execve(config["binary"], [config["binary"], "browser", "--host", "127.0.0.1", "--port", str(scope["port"]), "--no-open"], env)
    if args and args[0] in ("open", "enabled", "configured"):
        parser = argparse.ArgumentParser()
        parser.add_argument("--project-id")
        parser.add_argument("--stream-id")
        parser.add_argument("--if-enabled", action="store_true")
        options = parser.parse_args(args[1:])
        scope = select_scope(config, options.project_id, options.stream_id)
        if args[0] == "configured":
            # Policy only: stream creation checks this before publishing its new UUID.
            raise SystemExit(0 if scope else 1)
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
        subprocess.run(["systemctl", "--user", "start", unit(scope, viewer=True)], check=True, timeout=75)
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
        raise SystemExit(2 if sys.argv[1:2] in (["enabled"], ["configured"], ["new-projects"]) else 1) from error
