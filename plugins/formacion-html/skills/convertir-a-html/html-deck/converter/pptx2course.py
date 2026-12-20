#!/usr/bin/env python3
"""PPTX -> course folder -> HTML, in one command (rule-based, no AI).

    python3 converter/pptx2course.py deck.pptx --id my-course [--org "Acme Training"] [--lang en] [--no-build]

Creates courses/<id>/ with course.json, media/, extracted.json and conversion-report.md,
validates it and builds dist/<id>/deck.html + deck-learner.html.
An existing course.json is never overwritten: use --force to replace it.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'build'))
from extract import extract  # noqa: E402
from to_course import Mapper  # noqa: E402
from validate import validate  # noqa: E402


def slugify(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'course'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pptx')
    ap.add_argument('--id', help='course id (folder name); default: from the file name')
    ap.add_argument('--title')
    ap.add_argument('--org', default='')
    ap.add_argument('--lang', default='en', help='language of the presentation (source language)')
    ap.add_argument('--out', help='course folder; default: courses/<id>')
    ap.add_argument('--force', action='store_true', help='overwrite an existing course.json')
    ap.add_argument('--no-build', action='store_true')
    a = ap.parse_args()

    cid = a.id or slugify(os.path.splitext(os.path.basename(a.pptx))[0])
    out = os.path.abspath(a.out or os.path.join(ROOT, 'courses', cid))
    cj = os.path.join(out, 'course.json')
    if os.path.exists(cj) and not a.force:
        sys.exit(f'{cj} already exists (it may have manual or AI edits). Use --force to overwrite it.')

    data = extract(a.pptx, out)
    m = Mapper(data)
    course = m.course(cid, a.title, a.org, a.lang)
    with open(cj, 'w', encoding='utf-8') as f:
        json.dump(course, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, 'conversion-report.md'), 'w', encoding='utf-8') as f:
        f.write(m.report_md(course))

    types = {}
    for s in course['slides']:
        types[s['type']] = types.get(s['type'], 0) + 1
    to_review = sum(1 for _, _, w in m.report if w)
    print(f'{len(course["slides"])} slides -> {cj}')
    print('types: ' + ', '.join(f'{k} {v}' for k, v in types.items()))
    print(f'{to_review} slides with points to review: see {os.path.join(out, "conversion-report.md")}')

    errors = validate(course)
    if errors:
        sys.exit('course.json is not valid:\n  - ' + '\n  - '.join(errors))
    if not a.no_build:
        from build import build
        build(out)


if __name__ == '__main__':
    main()
