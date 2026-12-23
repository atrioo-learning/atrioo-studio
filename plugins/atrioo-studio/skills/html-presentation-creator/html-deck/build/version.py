#!/usr/bin/env python3
"""Which engine is this? A fingerprint of the files that Studio and the atrioo-studio skill share.

    python3 build/version.py                       the fingerprint of this copy
    python3 build/version.py --compare <folder>    is the copy in <folder> (the skill's repository) the same?

The engine is build/, converter/, engine/ and schema/. It is written here, in html-deck; the skill carries a
copy. Same fingerprint = same engine. Exit code 1 when they differ. Standard library only.
"""
import hashlib
import os
import sys

PARTS = ('build', 'converter', 'engine', 'schema')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def files(root):
    """{path: hash} of the engine in root; internal docs (README.md) and leftovers of a run are not part of it."""
    out = {}
    for part in PARTS:
        for d, dirs, names in os.walk(os.path.join(root, part)):
            dirs[:] = [x for x in dirs if x != '__pycache__' and not x.startswith('.')]
            for n in names:
                if n == 'README.md' or n.startswith('.') or n.endswith('.pyc'):
                    continue
                p = os.path.join(d, n)
                with open(p, 'rb') as f:
                    out[os.path.relpath(p, root).replace(os.sep, '/')] = hashlib.sha256(f.read()).hexdigest()
    return out


def fingerprint(root=ROOT):
    return hashlib.sha256('\n'.join(f'{k} {v}' for k, v in sorted(files(root).items())).encode()).hexdigest()[:10]


def find(folder):
    """The engine inside a folder: the folder itself or the html-deck/ that the skill carries."""
    for d, dirs, _ in os.walk(folder):
        dirs[:] = [x for x in dirs if x not in ('.git', 'node_modules')]
        if all(os.path.isdir(os.path.join(d, p)) for p in PARTS):
            return d
    return None


def main():
    if len(sys.argv) == 1:
        print(fingerprint())
        return
    if len(sys.argv) != 3 or sys.argv[1] != '--compare':
        sys.exit(__doc__)
    other = find(sys.argv[2])
    if not other:
        sys.exit(f'No engine found in {sys.argv[2]}')
    a, b = files(ROOT), files(other)
    diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    if not diff:
        print(f'Same engine: {fingerprint()}')
        return
    print(f'Different engines: {fingerprint()} here, {fingerprint(other)} in {other}')
    for k in diff:
        print('  ' + ('only here: ' if k not in b else 'only there: ' if k not in a else 'changed: ') + k)
    sys.exit(1)


if __name__ == '__main__':
    main()
