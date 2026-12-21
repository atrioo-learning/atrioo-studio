#!/usr/bin/env python3
"""Ready-made looks (colours and font) for a course, and a page of samples to choose one.

For a course whose original brings no look of its own (a Word file, a text, a plain PDF), or when the user
wants another one. Every theme keeps titles and links readable on white (contrast checked by --list).

  python3 converter/themes.py --list
  python3 converter/themes.py courses/<id> --samples <dir>     # <dir>/themes.html: the course's own cover and
                                                                # three of its slides in its current look and in each theme
  python3 converter/themes.py courses/<id> --apply <name>      # writes theme.colors and theme.font in course.json

--apply keeps the logo and the org; the font of a theme other than Lato is used where the computer has it
(Georgia and Verdana are on Windows and Mac), with Lato (embedded) as the fallback. Nothing is downloaded.
"""
import argparse
import json
import os
import shutil
import sys
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'build'))

# primary: titles · accent: links, buttons, highlights in text · highlight: dots, bars, badges · surface: soft panels
# palette: the parts of a model, in order (indigo has none: the engine's own)
THEMES = {
    'indigo':   {'label': 'Indigo', 'about': 'Calm indigo with an amber touch. The look of a course whose original has none.', 'font': 'Lato',
                 'colors': {'primary': '#3730A3', 'accent': '#4F46E5', 'highlight': '#F59E0B', 'surface': '#EEF2FF'}},
    'ocean':    {'label': 'Ocean', 'about': 'Deep blue and teal. Clear and trustworthy, fits most companies.', 'font': 'Lato',
                 'colors': {'primary': '#0B3C5D', 'accent': '#0E7490', 'highlight': '#F59E0B', 'surface': '#E6F4F8'},
                 'palette': ['#0B3C5D', '#0E7490', '#1D6FA3', '#B45309', '#0F766E', '#475569']},
    'forest':   {'label': 'Forest', 'about': 'Greens with a warm yellow. Growth, wellbeing, sustainability.', 'font': 'Lato',
                 'colors': {'primary': '#1F4D3A', 'accent': '#2F7D5B', 'highlight': '#E0A100', 'surface': '#EAF4EE'},
                 'palette': ['#1F4D3A', '#2F7D5B', '#4D7C0F', '#A16207', '#0F766E', '#57534E']},
    'sunset':   {'label': 'Sunset', 'about': 'Warm terracotta and orange. Energetic, good for soft skills.', 'font': 'Lato',
                 'colors': {'primary': '#7C2D12', 'accent': '#C2410C', 'highlight': '#FBBF24', 'surface': '#FFF1E8'},
                 'palette': ['#7C2D12', '#C2410C', '#B45309', '#9F1239', '#A16207', '#57534E']},
    'berry':    {'label': 'Berry', 'about': 'Plum and raspberry. Bold and friendly.', 'font': 'Lato',
                 'colors': {'primary': '#5B1A4A', 'accent': '#9D174D', 'highlight': '#F59E0B', 'surface': '#FCE7F3'},
                 'palette': ['#5B1A4A', '#9D174D', '#BE185D', '#7E22CE', '#B45309', '#475569']},
    'violet':   {'label': 'Violet', 'about': 'Purple with pink. Creative, innovation, design.', 'font': 'Lato',
                 'colors': {'primary': '#3B0764', 'accent': '#7C3AED', 'highlight': '#F472B6', 'surface': '#F3E8FF'},
                 'palette': ['#3B0764', '#7C3AED', '#A21CAF', '#BE185D', '#4338CA', '#475569']},
    'slate':    {'label': 'Slate', 'about': 'Dark slate and bright blue. Corporate, technical, finance.', 'font': 'Lato',
                 'colors': {'primary': '#1E293B', 'accent': '#2563EB', 'highlight': '#F59E0B', 'surface': '#EEF2F7'},
                 'palette': ['#1E293B', '#2563EB', '#0E7490', '#B45309', '#475569', '#4338CA']},
    'bold':     {'label': 'Bold', 'about': 'Near black and red with yellow. Strong contrast for big rooms.', 'font': 'Lato',
                 'colors': {'primary': '#111827', 'accent': '#DC2626', 'highlight': '#FACC15', 'surface': '#F3F4F6'},
                 'palette': ['#111827', '#DC2626', '#B45309', '#374151', '#991B1B', '#4B5563']},
    'classic':  {'label': 'Classic', 'about': 'Navy, burgundy and gold with a serif font. Formal, leadership, law.', 'font': 'Georgia',
                 'colors': {'primary': '#1B2A4A', 'accent': '#8B1E3F', 'highlight': '#C9A227', 'surface': '#F4F1EA'},
                 'palette': ['#1B2A4A', '#8B1E3F', '#8A6D1B', '#2F4F4F', '#5B3A29', '#4A5568']},
    'friendly': {'label': 'Friendly', 'about': 'Teal and coral with a wide, very legible font. Light and approachable, onboarding.', 'font': 'Verdana',
                 'colors': {'primary': '#134E4A', 'accent': '#0F766E', 'highlight': '#FB7185', 'surface': '#E8F6F4'},
                 'palette': ['#134E4A', '#0F766E', '#E11D48', '#B45309', '#0369A1', '#6D28D9']},
}

# the slide types that show a look best, after the cover
SHOWCASE = ['model', 'flip-cards', 'explore', 'compare', 'quiz', 'poll', 'scale', 'stats', 'estimate',
            'timeline', 'chain', 'bullets', 'columns', 'section', 'image-text']


def _lum(hex_):
    c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b='#FFFFFF'):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def theme_of(name, current=None):
    """The "theme" of course.json for a ready-made look, keeping what the current one has besides look."""
    t = THEMES[name]
    out = {k: v for k, v in (current or {}).items() if k not in ('colors', 'font', 'source', 'palette')}
    out['font'] = t['font']
    out['colors'] = dict(t['colors'])
    if t.get('palette'):
        out['palette'] = list(t['palette'])
    out['source'] = 'custom'
    return out


def pick_slides(slides, n=4):
    """The cover and up to n-1 slides of different types that show colours best."""
    chosen = [0]
    for t in SHOWCASE:
        if len(chosen) >= n:
            break
        for i, s in enumerate(slides):
            if i not in chosen and s.get('type') == t:
                chosen.append(i)
                break
    return sorted(chosen)


def samples(course_dir, out):
    from build import build
    course_dir = os.path.abspath(course_dir)
    with open(os.path.join(course_dir, 'course.json'), encoding='utf-8') as f:
        course = json.load(f)
    idx = pick_slides(course['slides'])
    own = course.get('theme') or {}
    looks = []
    if own.get('colors') or own.get('css'):   # without colours of its own the course looks like indigo, shown below
        looks.append(('current', 'Current look', 'What the course has now, from its original.', own))
    looks += [(k, t['label'], t['about'], theme_of(k, course.get('theme'))) for k, t in THEMES.items()]
    os.makedirs(out, exist_ok=True)
    cards = []
    for key, label, about, theme in looks:
        c = dict(course, theme=theme, slides=[course['slides'][i] for i in idx], id=f'theme-{key}')
        d = os.path.join(out, key)
        build(course_dir, d, course=c)
        os.remove(os.path.join(d, 'deck-learner.html'))
        frames = ''.join(f'<iframe src="{key}/deck.html?embed&amp;i={j}&amp;s=99" loading="lazy" tabindex="-1" title="{escape(label)}, slide {j + 1}"></iframe>'
                         for j in range(len(idx)))
        sw = ''.join(f'<i style="background:{v}"></i>' for v in (theme.get('colors') or {}).values())
        font = theme.get('font', 'Lato')
        cards.append(f'<section><h2>{escape(label)} <code>{key}</code></h2><p>{escape(about)} <span class="sw">{sw}</span> '
                     f'<span class="f">{escape(font)}</span></p><div class="row">{frames}</div></section>')
    page = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Choose a look</title><style>'
            'body{font-family:Lato,"Segoe UI",Arial,sans-serif;margin:32px;background:#F4F5F7;color:#1E2328}'
            'h1{margin:0 0 4px}section{background:#fff;border-radius:10px;padding:18px 22px;margin:18px 0;box-shadow:0 1px 3px #0001}'
            'h2{margin:0 0 4px;font-size:20px}code{font-size:14px;background:#EEF;padding:2px 6px;border-radius:4px}p{margin:0 0 12px;color:#4A5560}'
            '.row{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}'
            'iframe{width:100%;aspect-ratio:16/9;border:1px solid #D6DCE1;border-radius:6px;pointer-events:none;background:#fff}'
            '.sw i{display:inline-block;width:16px;height:16px;border-radius:50%;margin-left:4px;vertical-align:-3px}.f{margin-left:10px;font-size:13px}'
            '</style></head><body><h1>Choose a look</h1><p>Your own slides in each look. Tell Claude the name in grey, for example '
            '<code>ocean</code>. The logo stays as it is.</p>' + ''.join(cards) + '</body></html>')
    p = os.path.join(out, 'themes.html')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(page)
    print(f'{len(looks)} looks with slides {[i + 1 for i in idx]} -> {p}')
    return p


def apply(course_dir, name):
    p = os.path.join(course_dir, 'course.json')
    with open(p, encoding='utf-8') as f:
        course = json.load(f)
    course['theme'] = theme_of(name, course.get('theme'))
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(course, f, ensure_ascii=False, indent=2)
    print(f'theme "{name}" applied to {p}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('course_dir', nargs='?')
    ap.add_argument('--list', action='store_true', help='list the themes with the contrast of their colours on white')
    ap.add_argument('--samples', metavar='DIR', help='write DIR/themes.html with the course in each look')
    ap.add_argument('--apply', metavar='NAME', choices=sorted(THEMES), help='use this theme in course.json')
    a = ap.parse_args()
    if a.list or not a.course_dir:
        for k, t in THEMES.items():
            c = t['colors']
            low = min([contrast(x) for x in t.get('palette', [])] or [9])
            print(f'{k:9} {t["font"]:8} titles {contrast(c["primary"]):4.1f}:1  accent {contrast(c["accent"]):4.1f}:1  '
                  f'model parts {low:4.1f}:1  {t["about"]}')
        sys.exit(0)
    if a.samples:
        samples(a.course_dir, a.samples)
    if a.apply:
        apply(a.course_dir, a.apply)
    if not (a.samples or a.apply):
        ap.error('give --samples DIR or --apply NAME')
