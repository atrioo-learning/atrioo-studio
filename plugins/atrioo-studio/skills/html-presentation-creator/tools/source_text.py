#!/usr/bin/env python3
"""All the text of the original, in reading order, as one Markdown file to read whole before designing.

usage: python3 source_text.py <course> [--out <file>]     (default: <course>/source.md)

The converters cut a document into rough slides and the slides keep only part of each text. This file
keeps all of it, from <course>/extracted.json: every heading, paragraph, list (with its level), table,
picture (path and alt text) and speaker note, numbered by the original slide or section.
It also prints the word count, to size the session. Standard library only.
"""
import json
import os
import re
import sys


def plain(s):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', s or '')).strip()


def shape_lines(sh):
    k = sh.get('kind')
    if k == 'text':
        out = []
        for p in sh.get('paragraphs') or []:
            t = plain(p.get('text'))
            if not t:
                continue
            if p.get('bullet') or p.get('numbered'):
                out.append('  ' * int(p.get('level') or 0) + ('1. ' if p.get('numbered') else '- ') + t)
            else:
                out.append(t)
        return out
    if k == 'table':
        rows = [[plain(c) for c in r] for r in sh.get('rows') or []]
        if not rows:
            return []
        w = max(len(r) for r in rows)
        rows = [r + [''] * (w - len(r)) for r in rows]
        return ['| ' + ' | '.join(rows[0]) + ' |', '|' + '---|' * w] + ['| ' + ' | '.join(r) + ' |' for r in rows[1:]]
    if k == 'image':
        return [f'[picture: {sh.get("file")}' + (f', "{plain(sh.get("alt"))}"' if sh.get('alt') else '') + ']']
    if k == 'chart':
        return [f'[chart: {plain(sh.get("title"))}: ' + ', '.join(f'{l} {v}' for l, v in zip(sh.get('labels') or [], (sh.get('series') or [{}])[0].get('values') or [])) + ']']
    if k == 'video':
        return [f'[video: {sh.get("url")}]']
    return []


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith('-'):
        sys.exit(__doc__)
    course = args[0]
    out = args[args.index('--out') + 1] if '--out' in args else os.path.join(course, 'source.md')
    with open(os.path.join(course, 'extracted.json'), encoding='utf-8') as f:
        x = json.load(f)
    doc = x.get('kind') == 'document'
    lines = [f'# {plain(x.get("title")) or x.get("source", "")}', '', f'Source: {x.get("source", "")}', '']
    words = 0
    for n, sl in enumerate(x.get('slides') or [], 1):
        if sl.get('hidden'):
            continue
        body = [l for sh in sl.get('shapes') or [] for l in shape_lines(sh)]
        head = next((l for l in body if not l.startswith(('-', '[', '|', ' '))), '') if body else ''
        lines.append(f'## {"Part" if doc else "Slide"} {n}' + (f': {head[:90]}' if head and len(head) <= 90 else ''))
        lines += body
        words += sum(len(l.split()) for l in body)
        notes = plain(sl['notes']) if isinstance(sl.get('notes'), str) else ''
        if notes:
            lines += ['', f'> Notes: {notes}']
            words += len(notes.split())
        lines.append('')
    with open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print(f'{words} words of text and notes -> {out}')


if __name__ == '__main__':
    main()
