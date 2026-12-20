#!/usr/bin/env python3
"""Make a course from a range of slides of a converted course: one presentation per session.

usage: python3 split_course.py <course> <first> <last> <newCourse> [--title "..."] [--id id]

Copies course.json with slides <first>..<last> (numbers as in the conversion report, from 1),
the media those slides and the theme use, and the matching rows of conversion-report.md.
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('course'); ap.add_argument('first', type=int); ap.add_argument('last', type=int); ap.add_argument('out')
    ap.add_argument('--title'); ap.add_argument('--id')
    a = ap.parse_args()
    with open(os.path.join(a.course, 'course.json'), encoding='utf-8') as f:
        c = json.load(f)
    n = len(c['slides'])
    if not 1 <= a.first <= a.last <= n:
        raise SystemExit(f'slides must be between 1 and {n}')
    c['slides'] = c['slides'][a.first - 1:a.last]
    if a.title:
        c['title'] = a.title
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
                    keep.append(re.sub(r'^\| \d+ \|', f'| {k - a.first + 1} |', line))
            elif not keep:
                rows.append(line)
        with open(os.path.join(a.out, 'conversion-report.md'), 'w', encoding='utf-8') as f:
            f.write(''.join(rows + keep))
    print(f'{a.out}: slides {a.first} to {a.last} of {n} ({len(c["slides"])} slides)')


if __name__ == '__main__':
    main()
