#!/usr/bin/env python3
"""Word, PDF or text document -> course folder -> HTML, in one command (rule-based, no AI).

    python3 converter/doc2course.py guion.docx|guion.md|guion.txt|archivo.pdf --id my-course [--org "Acme"] [--lang es] [--no-build]

Same output as pptx2course.py: courses/<id>/ with course.json, media/, extracted.json and
conversion-report.md, then dist/<id>/deck.html + deck-learner.html. How the document is cut
into slides: see doc_extract.py. An existing course.json is never overwritten: use --force.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'build'))
from doc_extract import extract_doc  # noqa: E402
from to_course import Mapper  # noqa: E402
from validate import validate  # noqa: E402
from pptx2course import slugify  # noqa: E402
import brand  # noqa: E402

DOC_TYPES = ('.docx', '.md', '.markdown', '.txt', '.text', '.pdf')


def doc_course(path, out, cid, title=None, org='', lang='en'):
    """Extract and map a document. Returns (course, mapper); writes course.json and the report."""
    x = extract_doc(path, out)
    if path.lower().endswith(('.docx', '.pdf')):
        x['brand'] = brand.read(path, os.path.join(out, 'media'))   # Word theme, colours and fonts applied by hand; PDF colours and fonts
    m = Mapper(x)
    course = m.course(cid, title, org, lang)
    # warnings of the cutting step (split parts, missing images) join the mapper's
    extra = {s['index']: s.get('warn', []) for s in x['slides']}
    m.report = [(n, typ, warn + extra.get(n, [])) for n, typ, warn in m.report]
    course['source']['converter'] = 'pdf-rules-0.1' if x.get('kind') == 'pdf-slides' or path.lower().endswith('.pdf') else 'doc-rules-0.1'
    with open(os.path.join(out, 'course.json'), 'w', encoding='utf-8') as f:
        json.dump(course, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, 'conversion-report.md'), 'w', encoding='utf-8') as f:
        f.write(m.report_md(course))
    return course, m


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('doc')
    ap.add_argument('--id', help='course id (folder name); default: from the file name')
    ap.add_argument('--title')
    ap.add_argument('--org', default='')
    ap.add_argument('--lang', default='en', help='language of the document (source language)')
    ap.add_argument('--out', help='course folder; default: courses/<id>')
    ap.add_argument('--force', action='store_true', help='overwrite an existing course.json')
    ap.add_argument('--no-build', action='store_true')
    a = ap.parse_args()
    if os.path.splitext(a.doc)[1].lower() not in DOC_TYPES:
        sys.exit('supported documents: ' + ', '.join(DOC_TYPES) + ' (for .pptx use pptx2course.py)')

    cid = a.id or slugify(os.path.splitext(os.path.basename(a.doc))[0])
    out = os.path.abspath(a.out or os.path.join(ROOT, 'courses', cid))
    cj = os.path.join(out, 'course.json')
    if os.path.exists(cj) and not a.force:
        sys.exit(f'{cj} already exists (it may have manual or AI edits). Use --force to overwrite it.')
    os.makedirs(out, exist_ok=True)
    course, m = doc_course(a.doc, out, cid, a.title, a.org, a.lang)
    types = {}
    for s in course['slides']:
        types[s['type']] = types.get(s['type'], 0) + 1
    print(f'{len(course["slides"])} slides -> {cj}')
    print('types: ' + ', '.join(f'{k} {v}' for k, v in types.items()))
    print(f'{sum(1 for _, _, w in m.report if w)} slides with points to review: see {os.path.join(out, "conversion-report.md")}')
    errors = validate(course)
    if errors:
        sys.exit('course.json is not valid:\n  - ' + '\n  - '.join(errors))
    if not a.no_build:
        from build import build
        build(out)


if __name__ == '__main__':
    main()
