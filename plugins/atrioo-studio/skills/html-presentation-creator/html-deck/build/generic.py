"""Generic content slides: the converter's targets for content that is not an activity.

section · bullets · image-text · columns · quote · table · video
Long text is handled at runtime: elements with class .fit shrink their font until they fit.
"""
import re
from html import escape
from urllib.parse import urlparse

from renderers import ARROW_SVG, a, d, heading


def _li(item, step):
    cls = ' class="step"' if step else ''
    if isinstance(item, str):
        return f'<li{cls}>{item}</li>'
    sub = ''.join(f'<li>{x}</li>' for x in item.get('sub', []))
    return f'<li{cls}>{item["text"]}' + (f'<ul>{sub}</ul>' if sub else '') + '</li>'


def _body(block):
    out = ''.join(f'<p>{p}</p>' for p in block.get('paragraphs', []))
    if block.get('bullets'):
        out += '<ul>' + ''.join(_li(b, False) for b in block['bullets']) + '</ul>'
    return out


def section(s, c):
    num = f'<div class="sec-num rise"{d(100)}>{s["number"]}</div>' if s.get('number') else ''
    sub = f'<p class="sec-sub rise"{d(450)}>{s["subtitle"]}</p>' if s.get('subtitle') else ''
    return (f'<div class="sec-ring" aria-hidden="true"></div>\n  {c.logo()}\n  {num}\n'
            f'  <h2 class="rise"{d(250)}>{s["title"]}</h2>\n  {sub}')


def bullets(s, c):
    lis = ''.join(_li(b, s.get('reveal', False)) for b in s['bullets'])
    key = f'<div class="g-key rise"{d(500)}>{ARROW_SVG}{s["key"]}</div>' if s.get('key') else ''
    num = ' num' if s.get('numbered') else ''
    wk = ' with-key' if key else ''
    return (f'{c.logo()}\n  {heading(s)}\n'
            f'  <div class="g-body fit rise{wk}"{d(150)}><ul class="bl{num}">{lis}</ul></div>\n  {key}')


def image_text(s, c):
    has_text = bool(s.get('paragraphs') or s.get('bullets'))
    layout = s.get('imageSide', 'right') if has_text else 'full'
    fit = ' contain' if s.get('fit') == 'contain' else ''
    img = f'<img src="{c.asset(s["image"])}" alt="{a(s.get("alt", ""))}">'
    copy = f'<div class="copy fit rise"{d(150)}>{_body(s)}</div>' if has_text else ''
    cap = f'<p class="caption">{s["caption"]}</p>' if s.get('caption') else ''
    title = heading(s) if s.get('title') else ''
    return (f'{c.logo()}\n  {title}\n  <div class="media pop{fit}"{d(250)}>{img}</div>\n  {copy}\n  {cap}', layout)


def columns(s, c):
    cols = []
    for i, col in enumerate(s['columns']):
        h = f'<h3>{col["heading"]}</h3>' if col.get('heading') else ''
        cols.append(f'<div class="col fit rise"{d(150 + 120 * i)}>{h}{_body(col)}</div>')
    note = f'<p class="cnote rise"{d(600)}>{s["note"]}</p>' if s.get('note') else ''
    wn = ' with-note' if note else ''
    four = ' four' if len(cols) > 3 else ''
    return (f'{c.logo()}\n  {heading(s)}\n'
            f'  <div class="g-body{wn}"><div class="cols{four}" style="grid-template-columns:repeat({len(cols)},1fr)">{"".join(cols)}</div></div>\n  {note}')


def quote(s, c):
    who = ''
    if s.get('author'):
        role = f', {s["role"]}' if s.get('role') else ''
        who = f'<p class="who rise"{d(500)}>— <b>{s["author"]}</b>{role}</p>'
    return (f'{c.logo()}\n  <div class="qmark" aria-hidden="true">“</div>\n'
            f'  <div class="qbox fit"><blockquote class="rise"{d(200)}>{s["text"]}</blockquote>{who}</div>')


def table(s, c):
    head = ''.join(f'<th scope="col">{h}</th>' for h in s['header'])
    rows = ''.join('<tr>' + ''.join(f'<td>{x}</td>' for x in r) + '</tr>' for r in s['rows'])
    note = f'<p class="tnote cite">{s["note"]}</p>' if s.get('note') else ''
    return (f'{c.logo()}\n  {heading(s)}\n'
            f'  <div class="g-body fit rise"{d(150)}><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>{note}</div>')


def video(s, c):
    """A YouTube / Vimeo video (or any web page): a play card; the viewer opens on click. No request before that."""
    url = s['url']
    host = re.sub(r'^(www\.|m\.)', '', urlparse(url).hostname or '')
    src = 'YouTube' if 'youtu' in host else 'Vimeo' if 'vimeo' in host else host
    if s.get('start'):
        sep = '&' if '?' in url else '?'
        url = url if re.search(r'[?&#]t=', url) else f'{url}{sep}t={int(s["start"])}'
    label = s.get('playLabel') or s.get('title') or src
    title = heading(s) if s.get('title') else ''
    cap = f'<p class="vcap">{s["caption"]}</p>' if s.get('caption') else ''
    return (f'{c.logo()}\n  {title}\n'
            f'  <button type="button" class="vplay pop"{d(200)} data-media="{a(url)}" data-media-title="{a(re.sub(r"<[^>]+>", "", label))}">'
            f'<span class="vicon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M6 4l15 8-15 8z"/></svg></span>'
            f'<span class="vlabel">{label}</span><span class="vsrc">{escape(src)}</span></button>\n  {cap}')


# type -> (renderer, section CSS class, engine hook)
GENERIC_TYPES = {
    'section':    (section,    's-sec',   None),
    'bullets':    (bullets,    's-bul',   None),
    'image-text': (image_text, 's-img',   None),
    'columns':    (columns,    's-cols',  None),
    'quote':      (quote,      's-quote', None),
    'table':      (table,      's-tab',   None),
    'video':      (video,      's-video', 'video'),
}
