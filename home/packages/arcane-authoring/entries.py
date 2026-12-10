"""Private, idempotent stream-to-Codex page registration; no publication writes."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import unicodedata
import uuid
import yaml


def uuid_string(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError('Expected a canonical UUID')
    return value


def safe_directory(path):
    path = Path(path).absolute()
    if path.resolve() != path or not path.is_dir():
        raise ValueError('Directory must exist without symlinks: ' + str(path))
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('Expected an owner-only directory: ' + str(path))
    return path


def read_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError('Expected a singly linked owned regular file')
        if info.st_size > 16 * 1024 * 1024:
            raise ValueError('File exceeds authoring limit')
        return file.read()


def atomic_write(path, value):
    data = value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def locked(path, nonblocking=False):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError('Unsafe authoring lock')
        fcntl.flock(fd, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        yield
    finally:
        os.close(fd)


def metadata(root, entry):
    uuid_string(entry['id'])
    directory = entry['directory']
    if not isinstance(directory, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+', directory) or directory in ('.', '..'):
        raise ValueError('Unsafe page directory')
    folder = root / 'pages' / directory
    if folder.resolve() != folder:
        raise ValueError('Symlinked page directory')
    file = folder / 'index.mdx'
    text = read_regular(file).decode('utf-8')
    if not text.startswith('---\n') or '\n---\n' not in text[4:]:
        raise ValueError('Missing page frontmatter')
    data = yaml.safe_load(text[4:].split('\n---\n', 1)[0])
    if not isinstance(data, dict) or data.get('format') != 'arcane-private-page/v1' or data.get('id') != entry['id']:
        raise ValueError('Invalid page identity')
    if not isinstance(data.get('title'), str) or not isinstance(data.get('slug'), str):
        raise ValueError('Missing page title/slug')
    return data, file


def slugify(title):
    title = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', title).strip('-')[:80] or 'untitled'


def entry_choices(root, project_id, stream_id):
    """Read-only chooser input. Never create directories, locks or associations."""
    root = safe_directory(root)
    safe_directory(root / 'pages')
    key = uuid_string(project_id) + '/' + uuid_string(stream_id)
    catalog = json.loads(read_regular(root / 'catalog.json'))
    if catalog.get('format') != 'arcane-private-mdx/v1' or catalog.get('private') is not True:
        raise ValueError('Unsupported private catalog')
    pages = catalog['pages']
    ids = [entry['id'] for entry in pages]
    links = catalog.get('streamEntries', {})
    if len(ids) != len(set(ids)) or not isinstance(links, dict) or any(
            not isinstance(k, str) or v not in ids for k, v in links.items()):
        raise ValueError('Invalid stream associations or duplicate identities; refusing automatic repair')
    choices = []
    for entry in pages:
        data, file = metadata(root, entry)
        if not data.get('deletedAt'):
            choices.append({'id': entry['id'], 'title': data['title'], 'file': str(file)})
    linked = links.get(key)
    if linked and linked not in {entry['id'] for entry in choices}:
        raise ValueError('Linked entry is deleted; choose a repair deliberately')
    return {'entries': sorted(choices, key=lambda entry: (entry['title'].casefold(), entry['id'])), 'linked': linked}


def ensure_entry(root, project_id, stream_id, title, bind_page=None, *, adopt_title=True):
    root = safe_directory(root)
    project_id, stream_id = uuid_string(project_id), uuid_string(stream_id)
    if not isinstance(title, str) or not title.strip() or len(title) > 200 or any(ord(c) < 32 for c in title):
        raise ValueError('Invalid stream title')
    safe_directory(root / 'pages')
    key = project_id + '/' + stream_id
    with locked(root / '.stream-entry.lock'):
        original = read_regular(root / 'catalog.json')
        catalog = json.loads(original)
        if catalog.get('format') != 'arcane-private-mdx/v1' or catalog.get('private') is not True:
            raise ValueError('Unsupported private catalog')
        pages = catalog['pages']
        ids = [entry['id'] for entry in pages]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate catalog identities')
        links = catalog.get('streamEntries', {})
        if not isinstance(links, dict) or any(not isinstance(k, str) or v not in ids for k, v in links.items()):
            raise ValueError('Invalid stream associations; refusing automatic repair')
        existing = links.get(key)
        if existing:
            if bind_page and bind_page != existing:
                raise ValueError('Stream already linked; refusing replacement')
            entry = next(e for e in pages if e['id'] == existing)
            data, file = metadata(root, entry)
            if data.get('deletedAt'):
                raise ValueError('Linked entry is deleted; refusing to open it')
            return {'id': existing, 'file': str(file), 'created': False, 'title': data['title']}
        if bind_page:
            uuid_string(bind_page)
            choices = [e for e in pages if e['id'] == bind_page]
        else:
            # Adopt a unique exact title, not a fuzzy match or a rewritten identity.
            choices = [e for e in pages if adopt_title and metadata(root, e)[0]['title'].casefold() == title.casefold()]
        if len(choices) > 1:
            raise ValueError('Ambiguous existing title; bind the intended stable page ID explicitly')
        if bind_page and not choices:
            raise ValueError('Requested existing page is not registered')
        created = False
        if choices:
            entry = choices[0]
            data, file = metadata(root, entry)
            if data.get('deletedAt'):
                raise ValueError('Selected entry is deleted; reload the chooser')
        else:
            page_id = str(uuid.uuid5(uuid.UUID(project_id), 'codex-stream:' + stream_id))
            entry = {'id': page_id, 'directory': 'stream--' + page_id}
            if page_id in ids:
                raise ValueError('Reserved stream identity already registered without its association')
            folder = root / 'pages' / entry['directory']
            file = folder / 'index.mdx'
            if folder.exists() or folder.is_symlink():
                safe_directory(folder)
                data, file = metadata(root, entry)
                if data.get('sourceStream') != key or data.get('draft') is not True:
                    raise ValueError('Unrecognized interrupted registration; refusing to adopt')
            else:
                # Publish a complete folder in one rename. A catalog is updated only
                # after its document is durable. Deterministic identity permits recovery.
                temporary = Path(tempfile.mkdtemp(prefix='.stream-', dir=root / 'pages'))
                clock = int(time.time() * 1000)
                slugs = {metadata(root, e)[0]['slug'] for e in pages}
                slug = slugify(title)
                if slug in slugs:
                    slug += '-' + page_id[:8]
                data = {'format': 'arcane-private-page/v1', 'id': page_id,
                        'parentId': None, 'sortKey': 0, 'title': title, 'slug': slug,
                        'icon': None, 'iconAssetId': None, 'coverAssetId': None,
                        'coverFocalX': 50, 'coverFocalY': 50, 'coverScale': 100,
                        'kind': 'project', 'summary': '', 'tags': [], 'revision': 0,
                        'createdAt': clock, 'updatedAt': clock, 'deletedAt': None,
                        'classification': {'pageClass': 'note', 'workFormat': None, 'subjectType': None},
                        'primarySpace': None, 'projectId': None, 'projectPresentationId': None,
                        'memberships': [], 'draft': True, 'sourceStream': key}
                # An intentionally sparse draft, not fabricated authored prose.
                body = '---\n' + yaml.safe_dump(data, sort_keys=False, allow_unicode=True) + '---\n\n'
                atomic_write(temporary / 'index.mdx', body.encode())
                os.rename(temporary, folder)
                parent = os.open(folder.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(parent)
                finally:
                    os.close(parent)
                created = True
            pages.append(entry)
        catalog['streamEntries'] = {**links, key: entry['id']}
        # Preserve an exact preimage; external writers must not edit the catalog
        # concurrently. Detect observed drift, never silently refresh launch policy.
        backup = root / '.stream-entry-backups'
        backup.mkdir(mode=0o700, exist_ok=True)
        safe_directory(backup)
        target = backup / (hashlib.sha256(original).hexdigest() + '.json')
        if not target.exists():
            with open(target, 'xb') as file_backup:
                os.chmod(target, 0o600)
                file_backup.write(original)
                file_backup.flush()
                os.fsync(file_backup.fileno())
        if read_regular(root / 'catalog.json') != original:
            raise ValueError('Catalog changed externally; retry after coordinating its writer')
        atomic_write(root / 'catalog.json', catalog)
        return {'id': entry['id'], 'file': str(file), 'created': created, 'title': data['title']}
