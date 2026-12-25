"""Generic content slides: the converter's targets for content that is not an activity.

section · bullets · image-text · columns · quote · table · video · model · compare · role-play · conversation
Long text is handled at runtime: elements with class .fit shrink their font until they fit.
"""
import itertools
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
    photo = (f'<div class="sec-photo" aria-hidden="true"><img src="{c.asset(s["image"])}" alt=""></div>\n  '
             if s.get('image') else '')      # a photo of the original across the whole slide, under a tint
    return (f'{photo}<div class="sec-ring" aria-hidden="true"></div>\n  {c.logo()}\n  {num}\n'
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
PALETTE = ['#2F6FB0', '#2E8366', '#5E7F22', '#A0700A', '#B95A1F', '#7448A3']   # one colour per part of a model (white text reads on all)


def _ink_on(hexcol):
    """White or dark text for a coloured tile, whichever reads better (WCAG contrast)."""
    c = [int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    l = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return '#ffffff' if 1.05 / (l + 0.05) >= (l + 0.05) / 0.0644 else '#1E2328'


def model(s, c):
    """A model, acronym or process: one tile per part, built one by one (each arrow press shows the next)."""
    parts = s['parts']
    grow = {2: 38, 3: 34, 4: 30}.get(len(parts), 25)     # largest type when there is little text
    # very short texts and names that fit: a larger head too
    roomy = len(parts) <= 4 and all(len(pt.get('text') or '') + sum(len(x) + 20 for x in pt.get('points') or []) <= 80
                                    and max(map(len, pt['name'].split() or [''])) <= 11 for pt in parts)
    pal = (c.course.get('theme') or {}).get('palette') or PALETTE   # a ready-made theme brings its own
    tiles = []
    for i, pt in enumerate(parts):
        col = pt.get('color') or pal[i % len(pal)]
        letter = f'<div class="m-letter">{pt["letter"]}</div>' if pt.get('letter') else f'<div class="m-letter num">{i + 1}</div>'
        body = f'<p>{pt["text"]}</p>' if pt.get('text') else ''
        if pt.get('points'):
            body += '<ul>' + ''.join(f'<li>{x}</li>' for x in pt['points']) + '</ul>'
        arrow = '<span class="m-arrow" aria-hidden="true"></span>' if s.get('flow') and i < len(parts) - 1 else ''
        tiles.append(f'<div class="m-part step" style="--mc:{a(col)};--mt:{_ink_on(col)}"><div class="m-head">{letter}<div class="m-name">{pt["name"]}</div></div>'
                     f'<div class="m-body fit" data-grow="{grow}">{body}</div>{arrow}</div>')
    note = f'<p class="cnote step">{s["note"]}</p>' if s.get('note') else ''
    wn = ' with-note' if note else ''
    return (f'{c.logo()}\n  {heading(s)}\n'
            f'  <div class="g-body{wn}"><div class="m-row{" flow" if s.get("flow") else ""}{" roomy" if roomy else ""}" style="grid-template-columns:repeat({len(parts)},1fr)">{"".join(tiles)}</div></div>\n  {note}')


def compare(s, c):
    """Two sides compared row by row (weak and strong, before and after, myth and fact)."""
    L, R = s['left'], s['right']
    tone = lambda side, dflt: side.get('tone') or dflt
    rows = []
    has_labels = any(r.get('label') for r in s['rows'])
    for r in s['rows']:
        lab = f'<div class="c-label">{r.get("label", "")}</div>' if has_labels else ''   # labels: a column of their own
        rows.append(f'<div class="c-row step">{lab}<div class="c-cell l"><span>{r["left"]}</span></div><span class="c-arrow" aria-hidden="true">{ARROW_SVG}</span>'
                    f'<div class="c-cell r"><span>{r["right"]}</span></div></div>')
    labels = ' labels' if has_labels else ''
    if has_labels and all(len(r.get('label', '')) <= 2 for r in s['rows']):
        labels += ' letters'     # the letters of an acronym: large, in the model's colour
    few = len(s['rows']) <= 3          # taller rows and larger type
    note = f'<p class="cnote step">{s["note"]}</p>' if s.get('note') else ''
    wn = ' with-note' if note else ''
    return (f'{c.logo()}\n  {heading(s)}\n'
            f'  <div class="g-body{wn}"><div class="c-grid{labels}">' + ('<div></div>' if has_labels else '') +
            f'<div class="c-head l t-{tone(L, "bad")} rise"{d(150)}>{L["heading"]}</div><div></div>'
            f'<div class="c-head r t-{tone(R, "good")} rise"{d(250)}>{R["heading"]}</div>'
            f'<div class="c-rows{" few" if few else ""} fit" data-grow="{26 if has_labels else 32 if few else 28}">{"".join(rows)}</div></div></div>\n  {note}')


def role_play(s, c):
    """A role play: who does what, the rounds, and the scenarios to choose from."""
    roles = ''.join(f'<div class="r-role rise"{d(150 + 120 * i)}><span class="r-badge">{r.get("badge") or "ABC"[i]}</span>'
                    f'<div><h3>{r["name"]}</h3><p>{r["task"]}</p></div></div>' for i, r in enumerate(s['roles']))
    rounds = ''
    if s.get('rounds'):
        rounds = '<ol class="r-rounds rise"' + d(450) + '>' + ''.join(f'<li><b>{k + 1}</b><span>{x}</span></li>' for k, x in enumerate(s['rounds'])) + '</ol>'
    time = f'<span class="chip r-time rise"{d(500)}>⏱ {s["time"]}</span>' if s.get('time') else ''
    scen = ''
    if s.get('scenarios'):
        cards = ''.join(f'<div class="r-scen step"><span class="r-n">{k + 1}</span><div class="r-sbody fit"><h4>{x["title"]}</h4><p>{x.get("text", "")}</p></div></div>'
                        for k, x in enumerate(s['scenarios']))
        lab = f'<h3 class="r-slabel rise"{d(550)}>{s.get("scenariosLabel", "Scenarios")}</h3>'
        scen = f'{lab}<div class="r-scens" style="grid-template-columns:repeat({len(s["scenarios"])},1fr)">{cards}</div>'
    many = ' with-scen' if scen else ''
    return (f'{c.logo()}\n  {heading(s)}\n'
            f'  <div class="g-body r-wrap{many}"><div class="r-roles" style="grid-template-columns:repeat({len(s["roles"])},1fr)">{roles}</div>'
            f'<div class="r-mid">{rounds}{time}</div>{scen}</div>')


def _initials(name):
    words = [w for w in re.sub(r'<[^>]+>', '', name).replace('·', ' ').split() if w[:1].isalpha()]
    return ''.join(w[0] for w in words[:2]).upper() or '?'


def conversation(s, c):
    """A dialogue on a phone screen: one message per arrow press, the other side "typing…" before it
    answers. Older messages scroll up as in a real chat. Optional context on the right, and questions
    to discuss as the last step."""
    msgs = s['messages']
    others = {m['who'] for m in msgs if m.get('from', 'them') == 'them' and m.get('who')}
    group = len(others) > 1
    feed = []
    for m in msgs:
        side = 'me' if m.get('from') == 'me' else 'them'
        typing = m.get('typing', side == 'them')
        who = f'<span class="cv-who">{m["who"]}</span>' if m.get('who') and (group or s.get('showNames')) else ''
        ticks = '<span class="cv-ticks" aria-hidden="true">✓✓</span>' if side == 'me' else ''
        meta = f'<span class="cv-meta">{m.get("time", "")}{ticks}</span>' if m.get('time') or ticks else ''
        dots = '<span class="cv-dots" aria-hidden="true"><i></i><i></i><i></i></span>' if typing else ''
        label = '' if who else f'<span class="sr">{m.get("who", "")}: </span>' if m.get('who') else ''
        feed.append(f'<div class="cv-msg step {side}{" typing" if typing else ""}">{dots}<div class="cv-b">{who}{label}{m["text"]}{meta}</div></div>')
    head = s.get('with') or (sorted(others)[0] if len(others) == 1 else '')
    status = s.get('status', 'online')
    top = (f'<div class="cv-top"><span class="cv-av" aria-hidden="true">{_initials(head) if head else "💬"}</span>'
           f'<div><b>{head}</b><small>{status}</small></div></div>')
    side_html = ''
    if s.get('scenario') or s.get('ask'):
        sc = f'<p class="cv-scen rise"{d(250)}>{s["scenario"]}</p>' if s.get('scenario') else ''
        ask = ''
        if s.get('ask'):
            qs = ''.join(f'<li>{q}</li>' for q in s['ask'])
            ask = f'<div class="cv-ask step"><h3>{s.get("askLabel", "Discuss")}</h3><ul>{qs}</ul></div>'
        side_html = f'<div class="cv-side">{sc}{ask}</div>'
    solo = '' if side_html else ' solo'
    return (f'{c.logo()}\n  {heading(s)}\n'
            f'  <div class="cv-phone{solo} rise"{d(150)}>{top}<div class="cv-feed" aria-live="polite">{"".join(feed)}</div></div>\n  {side_html}')


_XID = itertools.count(1)


def explore(s, c):
    """Tiles to click (stages, areas, options, tabs of a case): each one shows its own detail in the panel below."""
    items = s['items']
    uid = f'x{next(_XID)}'      # ids for tab and panel, unique in the deck
    # little to say in every tile: larger type, in the middle of the panel, so that the slide does not look empty
    roomy = all(len(it.get('text') or '') + sum(len(x) + 30 for x in it.get('points') or []) <= 170 for it in items)
    # larger tiles too, only when every text is a few lines: they take height from the panel
    lines = max((len(it.get('text') or '') + 59) // 60 + sum((len(x) + 59) // 60 for x in it.get('points') or []) for it in items)
    tall = roomy and lines <= 3 and len(items) < 5
    tabs, panels = [], []
    for i, it in enumerate(items):
        on = i == 0
        ic = it.get('icon') or str(i + 1)
        tabs.append(f'<button class="x-tab" role="tab" id="{uid}-xt{i}" aria-controls="{uid}-xp{i}" aria-selected="{"true" if on else "false"}">'
                    f'<span class="x-ic" aria-hidden="true">{ic}</span><span class="x-lb">{it["label"]}</span></button>')
        body = f'<h3>{it.get("heading") or it["label"]}</h3>'
        if it.get('text'):
            body += f'<p>{it["text"]}</p>'
        if it.get('points'):
            body += '<ul>' + ''.join(f'<li>{x}</li>' for x in it['points']) + '</ul>'
        panels.append(f'<div class="x-panel fit{" on" if on else ""}" data-grow="{36 if roomy else 30}" role="tabpanel" id="{uid}-xp{i}" aria-labelledby="{uid}-xt{i}">{body}</div>')
    hint = f'<p class="x-hint rise"{d(150)}><span class="chip">{s["hint"]}</span></p>' if s.get('hint') else ''
    wh = (' with-hint' if hint else '') + (' many' if len(items) >= 5 else '') + (' roomy' if roomy else '') + (' tall' if tall else '')
    return (f'{c.logo()}\n  {heading(s)}\n  {hint}\n'
            f'  <div class="x-tabs rise{wh}" role="tablist" style="--d:200;--n:{len(items)}">{"".join(tabs)}</div>\n'
            f'  <div class="x-panels rise{wh}"{d(350)}>{"".join(panels)}</div>')


GENERIC_TYPES = {
    'section':    (section,    's-sec',   None),
    'bullets':    (bullets,    's-bul',   None),
    'image-text': (image_text, 's-img',   None),
    'columns':    (columns,    's-cols',  None),
    'quote':      (quote,      's-quote', None),
    'table':      (table,      's-tab',   None),
    'video':      (video,      's-video', 'video'),
    'model':      (model,      's-model', None),
    'compare':    (compare,    's-cmp',   None),
    'role-play':  (role_play,  's-role',  None),
    'conversation': (conversation, 's-conv', None),
    'explore':    (explore,    's-explore', 'explore'),
}
