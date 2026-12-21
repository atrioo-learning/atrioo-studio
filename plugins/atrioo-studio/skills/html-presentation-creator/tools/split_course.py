#!/usr/bin/env python3
"""Make a course from a range of slides of a converted course: one presentation per session.

usage: python3 split_course.py <course> <first> <last> <newCourse> [--title "..."] [--id id] [--no-cover]

Copies course.json with slides <first>..<last> (numbers as in the conversion report, from 1),
the media those slides and the theme use, and the matching rows of conversion-report.md.
When the range does not start with a cover, it adds one in front, made from the course's own
cover (same look) with the new title (--title), so every session opens like the first. When the
range starts with the session's own cover converted as a picture slide (a large photo, a few words),
that slide becomes the cover, with its own photo.
Standard library only.
"""
import argparse
import json
import os
import re
import shutil


def media_paths(obj, out):
    if isinstance(obj, dict):
        for v in obj.values():
            media_paths(v, out)
    elif isinstance(obj, list):
        for v in obj:
            media_paths(v, out)
    elif isinstance(obj, str) and obj.startswith('media/'):
        out.add(obj)
    return out


def title_lines(title, max_lines=4):
    """A title split into 2 to 4 short lines for the cover."""
    words = re.sub(r'<[^>]+>', '', title).split()
    if len(words) <= 1:
        return words or [title]
    n = max(2, min(max_lines, (len(' '.join(words)) + 15) // 16))
    per = -(-len(words) // n)
    return [' '.join(words[i:i + per]) for i in range(0, len(words), per)][:max_lines]


def words(obj):
    if isinstance(obj, str):
        return len(re.sub(r'<[^>]+>', ' ', obj).split())
    if isinstance(obj, list):
        return sum(words(v) for v in obj)
    if isinstance(obj, dict):
        return sum(words(v) for k, v in obj.items() if k not in ('notes', 'type', 'label', 'image', 'alt'))
    return 0


def session_cover(slide):
    """True for a slide that is the session's own cover as a picture slide: a large photo and a few words."""
    return slide.get('type') in ('image-text', 'section', 'image') and bool(slide.get('image')) and words(slide) <= 25


def make_cover(original, title, session, own=None):
    """A cover for a session: the original cover's look, the session's own photo when it has one, the session's title."""
    base = original[0] if original and original[0].get('type') == 'cover' else {}
    cov = {'type': 'cover', 'label': session or title, 'titleWords': title_lines(title)}
    if session and session != title:
        cov['subtitle'] = session
    for k in ('image', 'art', 'badge', 'url'):
        if base.get(k):
            cov[k] = base[k]
    if own and own.get('image'):
        cov['image'] = own['image']
    if own and own.get('notes'):
        cov['notes'] = own['notes']
    return cov


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('course'); ap.add_argument('first', type=int); ap.add_argument('last', type=int); ap.add_argument('out')
    ap.add_argument('--title'); ap.add_argument('--id')
    ap.add_argument('--no-cover', action='store_true', help='do not add a cover in front')
    a = ap.parse_args()
    with open(os.path.join(a.course, 'course.json'), encoding='utf-8') as f:
        c = json.load(f)
    n = len(c['slides'])
    if not 1 <= a.first <= a.last <= n:
        raise SystemExit(f'slides must be between 1 and {n}')
    original = c['slides']
    course_title = c.get('title', '')
    c['slides'] = original[a.first - 1:a.last]
    if a.title:
        c['title'] = a.title
    added = 0
    if not a.no_cover and c['slides'] and c['slides'][0].get('type') != 'cover':
        first = c['slides'][0]
        session = re.sub(r'<[^>]+>', '', a.title or first.get('title') or '').strip()
        # the course's name on the cover, the session's name under it
        if a.title and ':' in a.title:
            name, session = [x.strip() for x in a.title.split(':', 1)]
        else:
            name = course_title or session
        if session_cover(first):     # the session's own cover, converted as a picture slide: it becomes the cover
            c['slides'][0] = make_cover(original, name, session, first)
        else:
            c['slides'].insert(0, make_cover(original, name, session))
            added = 1
    if a.id:
        c['id'] = a.id
    os.makedirs(os.path.join(a.out, 'media'), exist_ok=True)
    for p in sorted(media_paths(c, set())):
        src = os.path.join(a.course, p)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(a.out, p))
    with open(os.path.join(a.out, 'course.json'), 'w', encoding='utf-8') as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    rep = os.path.join(a.course, 'conversion-report.md')
    if os.path.exists(rep):
        rows, keep = [], []
        for line in open(rep, encoding='utf-8'):
            m = re.match(r'\| (\d+) \|', line)
            if m:
                k = int(m.group(1))
                if a.first <= k <= a.last:
                    keep.append(re.sub(r'^\| \d+ \|', f'| {k - a.first + 1 + added} |', line))
            elif not keep:
                rows.append(line)
        with open(os.path.join(a.out, 'conversion-report.md'), 'w', encoding='utf-8') as f:
            f.write(''.join(rows + keep))
    how = ', with a cover added as slide 1)' if added else (', slide 1 made the cover)' if c['slides'][0].get('type') == 'cover' and original[a.first - 1].get('type') != 'cover' else ')')
    print(f'{a.out}: slides {a.first} to {a.last} of {n} ({len(c["slides"])} slides' + how)


if __name__ == '__main__':
    main()
