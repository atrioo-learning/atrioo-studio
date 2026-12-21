#!/usr/bin/env python3
"""Compile a course folder (course.json + translations + assets) into two self-contained HTML files.

    python3 build/build.py courses/demo-remote-teams            -> dist/demo-remote-teams/{deck,deck-learner}.html
    python3 build/build.py courses/demo-remote-teams --scorm    -> also dist/demo-remote-teams/<id>-scorm.zip (SCORM 1.2)
    python3 build/build.py courses/demo-remote-teams --out X    -> custom output folder

No third-party dependencies: Python 3.9+ standard library only.
"""
import argparse
import base64
from html import escape
import json
import mimetypes
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'build'))
from renderers import render_slide  # noqa: E402
from validate import validate  # noqa: E402
import images  # noqa: E402

ENGINE = os.path.join(ROOT, 'engine')
VERSION = '0.1.0'
# Cascade order matters: same order as the original prototype.
CSS_FILES = ['tokens.css', 'slides.css', 'generic.css', 'polls.css', 'modes.css', 'a11y.css', 'reader.css', 'chrome.css']
# Fonts. By default they are embedded in the deck (WOFF2 as data: URIs, engine/fonts/), so the
# deck makes no request outside itself: attendees' IPs never reach Google (GDPR) and the deck runs
# under a CSP without font hosts. --fonts=cdn keeps the old Google Fonts <link> instead.
FONTS_CDN = {
    'Lato': '<link href="https://fonts.googleapis.com/css2?family=Lato:ital,wght@0,400;0,700;0,900;1,400&display=swap" rel="stylesheet">',
}
# family -> (folder in engine/fonts, [(weight, style)]); latin + latin-ext subsets, as Google serves them.
FONTS_EMBED = {
    'Lato': ('lato', [(400, 'normal'), (400, 'italic'), (700, 'normal'), (900, 'normal')]),
}
UNICODE_RANGES = {
    'latin': 'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,'
             'U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD',
    'latin-ext': 'U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,'
                 'U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF',
}


def fonts_html(family, mode='embed'):
    if mode == 'cdn':
        return FONTS_CDN.get(family, '')
    if family not in FONTS_EMBED:
        return ''
    folder, faces = FONTS_EMBED[family]
    rules = []
    for weight, style in faces:
        for subset in ('latin-ext', 'latin'):
            path = os.path.join(ENGINE, 'fonts', folder, f'{folder}-{subset}-{weight}-{style}.woff2')
            with open(path, 'rb') as f:
                b64 = base64.b64encode(f.read()).decode('ascii')
            rules.append(f"@font-face{{font-family:'{family}';font-style:{style};font-weight:{weight};font-display:swap;"
                         f"src:url(data:font/woff2;base64,{b64}) format('woff2');unicode-range:{UNICODE_RANGES[subset]}}}")
    return '<style>\n' + '\n'.join(rules) + '\n</style>'
# theme.colors key -> CSS custom property used by the engine
COLOR_VARS = {'primary': '--blue', 'accent': '--cyan', 'highlight': '--yellow', 'surface': '--sky',
              'ink': '--ink', 'ink2': '--ink-2', 'good': '--good', 'bad': '--bad', 'warn': '--warn'}


def rd(*p):
    with open(os.path.join(*p), encoding='utf-8') as f:
        return f.read()


def data_uri(path):
    mime = mimetypes.guess_type(path)[0] or 'application/octet-stream'
    with open(path, 'rb') as f:
        return f'data:{mime};base64,' + base64.b64encode(f.read()).decode()


class Ctx:
    def __init__(self, course, course_dir, compress=True):
        self.course, self.dir, self._assets, self.compress = course, course_dir, {}, compress
        logo = course.get('theme', {}).get('logo', {})
        if logo.get('image'):
            alt = escape(logo.get('alt', ''), quote=True)
            self.logo_inner = f'<img src="{data_uri(os.path.join(course_dir, logo["image"]))}" alt="{alt}" style="height:34px">'
        else:
            self.logo_inner = logo.get('html', course.get('org', ''))

    def asset(self, rel):
        """Embed a course file (image) as a data URI so the deck stays a single file."""
        p = os.path.join(self.dir, rel)
        if not os.path.isfile(p):
            raise SystemExit(f'missing asset: {rel} (looked in {self.dir})')
        if p not in self._assets:   # big photos go in as a smaller copy (build/images.py); the original stays as it is
            self._assets[p] = data_uri(images.smaller(p, self.dir) if self.compress else p)
        return self._assets[p]

    def logo(self, extra=''):
        return f'<div class="logo{(" " + extra) if extra else ""}">{self.logo_inner}</div>'


def theme_css(course, course_dir):
    th = course.get('theme', {})
    vars_ = ''.join(f'{COLOR_VARS[k]}:{v};' for k, v in th.get('colors', {}).items() if k in COLOR_VARS)
    font = th.get('font', 'Lato')
    if font != 'Lato' and re.fullmatch(r'[A-Za-z0-9 \-]{2,40}', font):
        # the original's font if this computer has it; Lato (embedded) otherwise. Nothing is downloaded.
        vars_ += f'--font:"{font}",Lato,"Segoe UI",Arial,sans-serif;'
    css = f':root{{{vars_}}}\n' if vars_ else ''
    for f in th.get('css', []):  # extra brand CSS (illustrations, overrides), relative to the course or engine
        p = os.path.join(course_dir, f)
        css += rd(p if os.path.exists(p) else os.path.join(ENGINE, 'css', f)) + '\n'
    return css


def load_i18n(course, course_dir):
    out = {}
    for lang in course.get('languages', [])[1:]:
        d = {}
        ep = os.path.join(ENGINE, 'i18n', f'{lang}.json')
        if os.path.exists(ep):
            d.update(json.loads(rd(ep)))
        cp = os.path.join(course_dir, 'i18n', f'{lang}.json')
        if os.path.exists(cp):
            d.update(json.loads(rd(cp)))
        out[lang] = d
    return out


def build(course_dir, out_dir=None, fonts='embed', compress=True, course=None):
    """course: an already loaded course.json to build in place of the file (images still come from course_dir)."""
    course_dir = os.path.abspath(course_dir)
    course = course or json.loads(rd(course_dir, 'course.json'))
    errors = validate(course)
    if errors:
        raise SystemExit('course.json is not valid:\n  - ' + '\n  - '.join(errors))
    slug = course.get('id') or os.path.basename(course_dir)
    out_dir = out_dir or os.path.join(ROOT, 'dist', slug)
    os.makedirs(out_dir, exist_ok=True)

    ctx = Ctx(course, course_dir, compress)
    langs = course.get('languages', ['en'])
    slides = '\n'.join(render_slide(s, i + 1, ctx) for i, s in enumerate(course['slides']))
    css = '\n'.join(rd(ENGINE, 'css', f) for f in CSS_FILES[:5])   # tokens, slides, generic, polls, modes
    css += '\n' + theme_css(course, course_dir)                    # brand sits on top of slide styles
    css += '\n'.join(rd(ENGINE, 'css', f) for f in CSS_FILES[5:])  # a11y, reader, chrome win over brand
    meta = {'id': slug, 'title': course['title'], 'org': course.get('org', ''), 'lang': langs[0]}
    links = {}   # what converter/link_check.py found: pages that cannot be shown inside the deck, with their snapshot
    for url, li in (course.get('links') or {}).items():
        if li.get('embed') is False:
            links[url] = {'embed': False}
            if li.get('image') and os.path.isfile(os.path.join(course_dir, li['image'])):
                links[url]['image'] = ctx.asset(li['image'])
            if li.get('title'):
                links[url]['title'] = li['title']
            if li.get('checked'):
                links[url]['checked'] = li['checked']
    if links:
        meta['links'] = links
    ui = os.path.join(ENGINE, 'i18n', f'{langs[0]}.json')   # the engine's own buttons in the source language
    if os.path.exists(ui):
        meta['ui'] = json.loads(rd(ui))
    js = (rd(ENGINE, 'js', 'deck.js')
          .replace('/*META*/{}', json.dumps(meta, ensure_ascii=False), 1)
          .replace('/*I18N*/{}', json.dumps(load_i18n(course, course_dir), ensure_ascii=False), 1))
    chrome = rd(ENGINE, 'chrome.html').replace('{{LANG_LABEL}}', ' / '.join(l.upper() for l in langs))
    font_html = fonts_html('Lato', fonts)   # always embedded: the fallback of any other font of the theme

    def page(title, attrs, body_slides):
        h = rd(ENGINE, 'template.html')
        # Single pass over our own placeholders: content can never be re-substituted.
        vals = {'LANG': langs[0], 'HTML_ATTRS': attrs, 'GENERATOR': f'html-deck {VERSION}', 'TITLE': title,
                'FONTS': font_html, 'CSS': css, 'SLIDES': body_slides, 'CHROME': chrome,
                'QRLIB': rd(ENGINE, 'vendor', 'qrcode.js'), 'JS': js}
        return re.sub(r'\{\{([A-Z_]+)\}\}', lambda m: vals[m.group(1)], h)

    trainer = page(course['title'], '', slides)
    learner_slides = re.sub(r'\s*<aside class="notes">.*?</aside>', '', slides, flags=re.S)
    learner = page(course['title'] + ' · ' + course.get('learnerSuffix', 'Learner version'), ' data-learner="1"', learner_slides)

    paths = {}
    for name, html in (('deck.html', trainer), ('deck-learner.html', learner)):
        p = os.path.join(out_dir, name)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(html)
        paths[name] = p
    print(f'{slug}: {len(course["slides"])} slides · trainer {len(trainer) // 1024} KB · learner {len(learner) // 1024} KB -> {out_dir}')
    return paths


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('course_dir')
    ap.add_argument('--out')
    ap.add_argument('--fonts', choices=['embed', 'cdn'], default='embed',
                    help='embed (default): fonts inside the deck, no external requests; cdn: load them from Google Fonts')
    ap.add_argument('--scorm', action='store_true', help='also write <id>-scorm.zip (SCORM 1.2) for an LMS')
    ap.add_argument('--no-compress', action='store_true', help='embed photos at full size (by default big photos go in smaller, see build/images.py)')
    a = ap.parse_args()
    paths = build(a.course_dir, a.out, a.fonts, not a.no_compress)
    if a.scorm:
        from scorm import make
        make(a.course_dir, os.path.dirname(paths['deck-learner.html']))
