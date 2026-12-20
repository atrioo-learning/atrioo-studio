#!/usr/bin/env python3
"""Texts of a course that a translation needs, slide by slide.

The deck translates text nodes, and the placeholder / aria-label / title attributes, one fragment at a time
(a <b>…</b> inside a sentence is its own fragment), and the texts activities draw from their config with t().
This lists exactly those fragments from the compiled deck, so i18n/<lang>.json can be filled by hand or checked.

usage: python3 build/strings.py courses/<id> [--lang es]     (with --lang: only the missing ones)
"""
import argparse
import json
import os
import re
import sys
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

# config keys whose values are ids, colours, paths or switches, never text for people
NOT_TEXT = {'type', 'id', 'pollId', 'image', 'icon', 'artIcon', 'color', 'colors', 'accent', 'ink', 'ink2', 'url', 'fit',
            'imageSide', 'results', 'next', 'end', 'side', 'zone', 'emoji', 'mark', 'font', 'css', 'file', 'fileName',
            'control', 'stage', 'hub', 'answer', 'correct', 'x', 'y', 'value', 'unit', 'letter', 'variant', 'id2', 'key'}
WORDY = re.compile(r'[A-Za-zÀ-ÿ]')
TAG = re.compile(r'<[^>]+>')
DURATION = re.compile(r'~?\s*\d+(\s*[–-]\s*\d+)?\s*(s|seg|min|h)\.?')


def fragments(s):
    """Text pieces of a string that may contain inline HTML, as the deck sees them."""
    out = []
    for part in TAG.split(s):
        part = re.sub(r'\s+', ' ', part.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')).strip()
        # a word of 3+ letters, or a short one ("y", "No", "Sí"); not option letters (A), initials (RT) or durations
        if part and (re.search(r'[A-Za-zÀ-ÿ]{3}', part) or re.fullmatch(r'[A-ZÁÉÍÓÚÑ]?[a-záéíóúñ]{1,2}', part)) and not DURATION.fullmatch(part):
            out.append(part)
    return out


class Slides(HTMLParser):
    """Collects, per <section class="slide">, its text fragments (and whether they are trainer notes)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.slides, self.depth, self.cur, self.skip, self.notes, self.cfg, self.logo = [], 0, None, 0, 0, None, 0

    def add(self, text, where):
        for f in fragments(text):
            if f not in self.cur['seen']:
                self.cur['seen'].add(f)
                self.cur['strings'].append({'text': f, 'where': where})

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.cur is None:
            if tag == 'section' and 'slide' in (a.get('class') or '').split():
                self.cur = {'strings': [], 'seen': set()}
                self.depth = 1
            return
        if tag not in ('br', 'img', 'input', 'meta', 'hr', 'col', 'source', 'wbr'):
            self.depth += 1
        if tag in ('script', 'style'):
            self.skip += 1
            if 'cfg' in (a.get('class') or '').split():
                self.cfg = ''
        if tag == 'aside' and 'notes' in (a.get('class') or '').split():
            self.notes = self.depth
        if not self.logo and 'logo' in (a.get('class') or '').split():   # the brand logo is not translated
            self.logo = self.depth
        for k in ('placeholder', 'aria-label', 'title'):
            if a.get(k):
                self.add(a[k], 'notes' if self.notes else 'slide')

    def handle_endtag(self, tag):
        if self.cur is None:
            return
        if tag in ('script', 'style'):
            self.skip -= 1
            if self.cfg is not None:
                try:
                    self.config(json.loads(self.cfg))
                except ValueError:
                    pass
                self.cfg = None
        if self.notes and self.depth == self.notes and tag == 'aside':
            self.notes = 0
        if self.logo and self.depth == self.logo:
            self.logo = 0
        self.depth -= 1
        if self.depth == 0:
            self.slides.append(self.cur['strings'])
            self.cur = None

    def handle_data(self, data):
        if self.cur is None:
            return
        if self.skip:
            if self.cfg is not None:
                self.cfg += data
            return
        if not self.logo:
            self.add(data, 'notes' if self.notes else 'slide')

    def config(self, v, key=None):
        if isinstance(v, str):
            if key not in NOT_TEXT and not re.fullmatch(r'[a-z0-9_-]+|#[0-9a-fA-F]{3,8}|\S+\.(png|jpe?g|svg|gif|webp)', v):
                self.add(v, 'slide')
        elif isinstance(v, list):
            for x in v:
                self.config(x, key)
        elif isinstance(v, dict):
            for k, x in v.items():
                self.config(x, k)


def engine_texts(lang):
    p = os.path.join(ROOT, 'engine', 'i18n', f'{lang}.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def course_strings(deck_html, ui_lang=None):
    """[[{'text', 'where'}...] per slide] from a compiled trainer deck. Texts the engine already translates are left out."""
    p = Slides()
    p.feed(deck_html)
    ui = set(engine_texts(ui_lang or 'es')) | set(engine_texts(ui_lang or 'es').values())
    return [[s for s in sl if s['text'] not in ui] for sl in p.slides]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('course_dir')
    ap.add_argument('--lang', help='list only the texts still missing in i18n/<lang>.json')
    a = ap.parse_args()
    from build import build
    import tempfile
    course = json.load(open(os.path.join(a.course_dir, 'course.json'), encoding='utf-8'))
    with tempfile.TemporaryDirectory() as tmp:
        deck = open(build(a.course_dir, tmp)['deck.html'], encoding='utf-8').read()
    have = {}
    if a.lang:
        p = os.path.join(a.course_dir, 'i18n', f'{a.lang}.json')
        have = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    total = missing = 0
    for i, sl in enumerate(course_strings(deck)):
        rows = [s for s in sl if s['text'] not in have]
        total += len(sl)
        missing += len(rows)
        if rows:
            print(f'\n## {i + 1}. {course["slides"][i].get("label", "")}')
            for s in rows:
                print(('  [notas] ' if s['where'] == 'notes' else '  ') + s['text'])
    print(f'\n{total} texts' + (f', {missing} missing in {a.lang}' if a.lang else ''), file=sys.stderr)


if __name__ == '__main__':
    main()
