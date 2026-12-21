#!/usr/bin/env python3
"""Validate a course.json without third-party libraries.

Checks the things that break a build or a live session: unknown slide types, missing
required fields, broken branching links, and HTML outside the allowed inline subset.
The full field reference lives in schema/course.schema.json (for humans and AI prompts).

    python3 build/validate.py courses/demo-remote-teams/course.json
"""
import json
import os
import re
import sys

# type -> required fields (dotted paths are not needed: nested shapes are checked below)
REQUIRED = {
    'cover': ['titleWords'],
    'objectives': ['title', 'items'],
    'stats': ['title', 'stats'],
    'closing': ['big'],
    'estimate': ['title', 'question', 'truthLabel', 'answer'],
    'quadrants': ['title', 'axes', 'quadrants'],
    'emotion-wheel': ['title', 'lead', 'groups'],
    'chat-scenario': ['title', 'scenario', 'messages', 'question', 'reactions'],
    'flip-cards': ['title', 'ask', 'cards'],
    'chain': ['title', 'stages', 'strategies'],
    'body-map': ['title', 'lead', 'points'],
    'reframe': ['title', 'situation', 'thoughts'],
    'iceberg': ['title', 'aboveLabel', 'above', 'below', 'belowLabel'],
    'rewrite': ['title', 'segments'],
    'branching': ['title', 'nodes'],
    'breathing': ['title'],
    'poll-qr': ['title', 'url', 'question'],
    'style-switch': ['title', 'styles', 'people', 'variants'],
    'sort-circles': ['title', 'zones', 'cards'],
    'traffic-light': ['title', 'levels'],
    'action-plan': ['title', 'fields'],
    # generic content
    'section': ['title'],
    'bullets': ['title', 'bullets'],
    'image-text': ['image'],
    'columns': ['title', 'columns'],
    'model': ['title', 'parts'],
    'compare': ['title', 'left', 'right', 'rows'],
    'role-play': ['title', 'roles'],
    'conversation': ['title', 'messages'],
    'explore': ['title', 'items'],
    'quote': ['text'],
    'table': ['title', 'header', 'rows'],
    'video': ['url'],
    # live questions
    'poll': ['title', 'pollId', 'question', 'options'],
    'quiz': ['title', 'pollId', 'question', 'options', 'correct'],
    'scale': ['title', 'pollId', 'question'],
    'word-cloud': ['title', 'pollId', 'question'],
    'open-question': ['title', 'pollId', 'question'],
}
POLL_KINDS = {'poll', 'quiz', 'scale', 'word-cloud', 'open-question'}
ALLOWED_TAGS = {'b', 'strong', 'i', 'em', 'br', 'span', 'u', 'small', 'sup', 'sub', 'a'}
TAG = re.compile(r'<\s*([a-zA-Z0-9]+)([^>]*)>')  # opening tags only: one message per bad tag


def _strings(x, path):
    if isinstance(x, str):
        yield path, x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from _strings(v, f'{path}.{k}')
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _strings(v, f'{path}[{i}]')


# ---- schema check (subset of JSON Schema used by schema/course.schema.json) ----
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'schema', 'course.schema.json')
_TYPES = {'string': str, 'object': dict, 'array': list, 'boolean': bool, 'number': (int, float), 'integer': int}
_schema = None


def _check(x, sc, root, path, out):
    if '$ref' in sc:
        node = root
        for part in sc['$ref'].lstrip('#/').split('/'):
            node = node[part]
        _check(x, node, root, path, out)
    for sub in sc.get('allOf', []):
        _check(x, sub, root, path, out)
    if 'oneOf' in sc:
        branches = sc['oneOf']
        if isinstance(x, dict) and all('const' in b.get('properties', {}).get('type', {}) for b in branches):
            for b in branches:  # slide types: pick the branch by "type"
                if b['properties']['type']['const'] == x.get('type'):
                    _check(x, b, root, path, out)
        else:
            errs = []
            for b in branches:
                e = []
                _check(x, b, root, path, e)
                if not e:
                    break
                errs.append(e)
            else:
                out.append(min(errs, key=len)[0])
    t = sc.get('type')
    if t:
        ok = isinstance(x, _TYPES[t]) and not (t in ('number', 'integer') and isinstance(x, bool))
        if not ok:
            out.append(f'{path}: must be {t}')
            return
    if 'const' in sc and x != sc['const']:
        out.append(f'{path}: must be {sc["const"]!r}')
    if 'pattern' in sc and isinstance(x, str) and not re.search(sc['pattern'], x):
        out.append(f'{path}: does not match {sc["pattern"]}')
    if 'enum' in sc and x not in sc['enum']:
        out.append(f'{path}: must be one of {", ".join(map(str, sc["enum"]))}')
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        if 'minimum' in sc and x < sc['minimum']:
            out.append(f'{path}: must be >= {sc["minimum"]}')
        if 'maximum' in sc and x > sc['maximum']:
            out.append(f'{path}: must be <= {sc["maximum"]}')
    if isinstance(x, dict):
        for k in sc.get('required', []):
            if k not in x:
                out.append(f'{path}: missing "{k}"')
        props = sc.get('properties', {})
        for k, v in x.items():
            if k in props:
                _check(v, props[k], root, f'{path}.{k}', out)
            elif isinstance(sc.get('additionalProperties'), dict):
                _check(v, sc['additionalProperties'], root, f'{path}.{k}', out)
    if isinstance(x, list):
        if 'minItems' in sc and len(x) < sc['minItems']:
            out.append(f'{path}: at least {sc["minItems"]} items')
        if 'maxItems' in sc and len(x) > sc['maxItems']:
            out.append(f'{path}: at most {sc["maxItems"]} items')
        if 'items' in sc:
            for i, v in enumerate(x):
                _check(v, sc['items'], root, f'{path}[{i}]', out)


def schema_errors(course):
    """Nested fields, enums and list sizes, as declared in the JSON Schema."""
    global _schema
    if _schema is None:
        with open(SCHEMA_PATH, encoding='utf-8') as f:
            _schema = json.load(f)
    out = []
    _check(course, _schema, _schema, 'course', out)
    return list(dict.fromkeys(out))


def validate(course):
    e = []
    for k in ('title', 'slides'):
        if k not in course:
            e.append(f'missing top-level "{k}"')
    if e:
        return e
    for path, s in _strings(course, 'course'):
        for m in TAG.finditer(s):
            tag, attrs = m.group(1).lower(), m.group(2)
            if tag not in ALLOWED_TAGS:
                e.append(f'{path}: tag <{tag}> is not allowed (inline only: {", ".join(sorted(ALLOWED_TAGS))})')
            elif re.search(r'\bon\w+\s*=|javascript:', attrs, re.I):
                e.append(f'{path}: event handlers and javascript: URLs are not allowed')
            elif tag == 'a' and not re.fullmatch(r'\s*href="(https?://|mailto:)[^"<>\s]+"\s*', attrs or ''):
                e.append(f'{path}: a link needs only href="https://…" or href="mailto:…"')
    links = course.get('links')
    if links is not None:
        if not isinstance(links, dict):
            e.append('links: an object {"https://…": {"embed": true|false, …}}')
        else:
            for url, li in links.items():
                if not re.fullmatch(r'https?://[^"<>\s]+', url):
                    e.append(f'links: "{url[:80]}" is not an http(s) address')
                elif not isinstance(li, dict) or not isinstance(li.get('embed'), bool):
                    e.append(f'links["{url[:80]}"]: needs "embed": true or false')
                else:
                    bad = set(li) - {'embed', 'image', 'title', 'checked'}
                    if bad:
                        e.append(f'links["{url[:80]}"]: unknown field(s) {", ".join(sorted(bad))}')
                    if 'image' in li and not (isinstance(li['image'], str) and re.fullmatch(r'[\w./-]+\.(jpe?g|png|webp)', li['image']) and '..' not in li['image']):
                        e.append(f'links["{url[:80]}"].image: a relative path to a jpg, png or webp')
                    if 'title' in li and not (isinstance(li['title'], str) and len(li['title']) <= 200):
                        e.append(f'links["{url[:80]}"].title: text of up to 200 characters')
    th = course.get('theme') or {}
    if 'font' in th and not (isinstance(th['font'], str) and re.fullmatch(r'[A-Za-z0-9 \-]{2,40}', th['font'])):
        e.append('theme.font: a font family name (letters, digits, spaces, hyphens)')
    for k, v in (th.get('colors') or {}).items():
        if not (isinstance(v, str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', v)):
            e.append(f'theme.colors.{k}: a colour as #RRGGBB')
    pal = th.get('palette')
    if pal is not None and not (isinstance(pal, list) and pal and all(isinstance(v, str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', v) for v in pal)):
        e.append('theme.palette: a list of colours as #RRGGBB')
    poll_ids = {}
    for i, s in enumerate(course['slides']):
        where = f'slide {i + 1}'
        t = s.get('type')
        if t not in REQUIRED:
            e.append(f'{where}: unknown type "{t}" (known: {", ".join(REQUIRED)})')
            continue
        where += f' ({t})'
        if not s.get('label'):
            e.append(f'{where}: missing "label" (short name shown in navigation)')
        for k in REQUIRED[t]:
            if k not in s or s[k] in ('', [], {}):
                e.append(f'{where}: missing "{k}"')
        if t == 'branching' and 'nodes' in s:
            nodes = s['nodes']
            if 'start' not in nodes:
                e.append(f'{where}: nodes must include "start"')
            for nid, n in nodes.items():
                if 'end' in n:
                    if n['end'] not in ('good', 'mixed', 'bad'):
                        e.append(f'{where}: node "{nid}" end must be good, mixed or bad')
                    continue
                if not 2 <= len(n.get('options', [])) <= 3:
                    e.append(f'{where}: node "{nid}" needs 2 or 3 options')
                for o in n.get('options', []):
                    if o.get('next') not in nodes:
                        e.append(f'{where}: node "{nid}" points to missing node "{o.get("next")}"')
        if t == 'quadrants' and len(s.get('quadrants', [])) != 4:
            e.append(f'{where}: exactly 4 quadrants are needed')
        if t == 'sort-circles':
            for c in s.get('cards', []):
                if c.get('zone') not in ('control', 'influence', 'outside'):
                    e.append(f'{where}: card zone must be control, influence or outside')
            if len(s.get('cards', [])) > 9:
                e.append(f'{where}: at most 9 cards fit in the tray')
        if t == 'style-switch':
            n = len(s.get('people', []))
            if n != 2:
                e.append(f'{where}: exactly 2 people are needed')
            if len(s.get('variants', [])) != len(s.get('styles', [])):
                e.append(f'{where}: one variant per style is needed')
            for v in s.get('variants', []):
                if len(v.get('reactions', [])) != n:
                    e.append(f'{where}: each variant needs one reaction per person')
        if t == 'video':
            if not re.fullmatch(r'https?://[^\s"<>]+', str(s.get('url', ''))):
                e.append(f'{where}: url must be a web address (https://…)')
            st = s.get('start', 0)
            if not isinstance(st, int) or isinstance(st, bool) or not 0 <= st <= 86400:
                e.append(f'{where}: start is a whole number of seconds (0 to 86400)')
        if t == 'columns' and not 2 <= len(s.get('columns', [])) <= 4:
            e.append(f'{where}: 2 to 4 columns are needed')
        if t == 'model':
            if not 2 <= len(s.get('parts', [])) <= 6:
                e.append(f'{where}: 2 to 6 parts are needed')
            for k, pt in enumerate(s.get('parts', [])):
                if not pt.get('name'):
                    e.append(f'{where}: part {k + 1} needs a name')
                if pt.get('color') and not re.fullmatch(r'#[0-9A-Fa-f]{6}', str(pt['color'])):
                    e.append(f'{where}: part {k + 1} color must be like #2F80C3')
        if t == 'compare':
            for side in ('left', 'right'):
                if not (s.get(side) or {}).get('heading'):
                    e.append(f'{where}: {side} needs a heading')
            if not 1 <= len(s.get('rows', [])) <= 6:
                e.append(f'{where}: 1 to 6 rows are needed')
            for k, r in enumerate(s.get('rows', [])):
                if not r.get('left') or not r.get('right'):
                    e.append(f'{where}: row {k + 1} needs left and right')
        if t == 'conversation':
            if not 2 <= len(s.get('messages', [])) <= 12:
                e.append(f'{where}: 2 to 12 messages are needed')
            for k, m in enumerate(s.get('messages', [])):
                if not m.get('text'):
                    e.append(f'{where}: message {k + 1} needs text')
                if m.get('from', 'them') not in ('me', 'them'):
                    e.append(f'{where}: message {k + 1} from must be "me" or "them"')
            if len(s.get('ask', [])) > 4:
                e.append(f'{where}: at most 4 questions in ask')
        if t == 'role-play':
            if not 2 <= len(s.get('roles', [])) <= 3:
                e.append(f'{where}: 2 or 3 roles are needed')
            if len(s.get('scenarios', [])) > 4:
                e.append(f'{where}: at most 4 scenarios')
            if len(s.get('rounds', [])) > 4:
                e.append(f'{where}: at most 4 rounds')
        if t == 'table':
            w = len(s.get('header', []))
            for r, row in enumerate(s.get('rows', [])):
                if len(row) != w:
                    e.append(f'{where}: row {r + 1} has {len(row)} cells, header has {w}')
            if len(s.get('rows', [])) > 8:
                e.append(f'{where}: at most 8 rows fit on a slide: split the table')
        if t == 'image-text' and s.get('imageSide', 'right') not in ('left', 'right'):
            e.append(f'{where}: imageSide must be left or right')
        if t in POLL_KINDS and s.get('pollId'):
            if s['pollId'] in poll_ids:
                e.append(f'{where}: pollId "{s["pollId"]}" already used on slide {poll_ids[s["pollId"]]}')
            poll_ids.setdefault(s['pollId'], i + 1)
        if s.get('test') and t not in ('quiz', 'section'):
            e.append(f'{where}: "test" only goes on quiz and section slides')
        if t == 'quiz' and isinstance(s.get('correct'), int) and not 0 <= s['correct'] < len(s.get('options', [])):
            e.append(f'{where}: "correct" must point to one of the {len(s.get("options", []))} options (0 = A)')
        if t == 'poll' and s.get('maxChoices') and (not s.get('multiple') or s['maxChoices'] > len(s.get('options', []))):
            e.append(f'{where}: maxChoices needs "multiple": true and at most one per option')
        if t == 'scale':
            lo, hi = s.get('min', 1), s.get('max', 5)
            if not (isinstance(lo, int) and isinstance(hi, int) and lo < hi and hi - lo <= 10):
                e.append(f'{where}: scale needs min < max with at most 11 values (e.g. 1–5 or 0–10)')
        if t == 'traffic-light':
            for k in ('red', 'amber', 'green'):
                if k not in s.get('levels', {}):
                    e.append(f'{where}: missing level "{k}"')
    # nested shapes (card fields, enums, list sizes) from the schema; a slide-level
    # "missing" already reported above in friendlier words is not repeated
    for m in schema_errors(course):
        g = re.match(r'course\.slides\[(\d+)\]: (missing .*)', m)
        if g and any(x.startswith(f'slide {int(g.group(1)) + 1} (') and x.endswith(g.group(2)) for x in e):
            continue
        e.append(m)
    return e


if __name__ == '__main__':
    errs = validate(json.load(open(sys.argv[1], encoding='utf-8')))
    print('\n'.join(errs) if errs else 'OK')
    sys.exit(1 if errs else 0)
