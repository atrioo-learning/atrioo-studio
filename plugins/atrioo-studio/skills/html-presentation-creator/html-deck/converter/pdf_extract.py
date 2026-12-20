#!/usr/bin/env python3
"""PDF -> slides in the format of extract.py, standard library only (pdf_read.py reads the file).

Two kinds of PDF:
  - a presentation exported to PDF (landscape pages): one page = one slide. Text boxes are rebuilt from the
    position and size of the lines, so the mapper finds the title, bullets, columns, quotes and images as in a PPTX.
  - a document (portrait pages): the text flows across pages; headings come from font size and bold, then the
    document is cut into slides like a Word file (doc_extract.to_slides).
Repeated headers, footers, logos and page numbers are left out. A PDF has no speaker notes; "Notas:" paragraphs
in a document still become trainer notes. Scanned PDFs (pictures of text) cannot be read: no OCR.

    python3 converter/pdf_extract.py file.pdf out_dir     -> out_dir/extracted.json + out_dir/media/
"""
import json
import os
import re
import sys
from collections import Counter
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pdf_read import Pdf, PdfError, image_file  # noqa: E402
from doc_extract import para, to_slides, nwords  # noqa: E402

MARKER = re.compile(r'^\s*([•·▪◦‣○●■□➢➤►▶✓✔\-–*]||||)\s*')
NUMBER = re.compile(r'^\s*(\d{1,2}|[a-z])[.)]\s+')
OPTION = re.compile(r'^\s*[A-D][).]\s')


# ------------------------------------------------------------------ lines

def lines_of(page):
    """Runs -> lines: [{'x', 'x2', 'y', 'size', 'bold', 'italic', 'text', 'html', 'cells': [line…]}]"""
    rows = []
    for r in sorted(page.runs, key=lambda r: (r['y'], r['x'])):
        if not r['text'].strip():
            continue
        for row in rows[-4:]:
            if abs(row[0]['y'] - r['y']) < max(row[0]['size'], r['size']) * 0.35:
                row.append(r)
                break
        else:
            rows.append([r])
    out = []
    for row in rows:
        row.sort(key=lambda r: r['x'])
        cells, cur = [], [row[0]]
        for r in row[1:]:
            gap = r['x'] - cur[-1]['x2']
            if gap > max(cur[-1]['size'], r['size']) * 1.0:   # a wide gap: another column / table cell
                cells.append(cur)
                cur = [r]
            else:
                cur.append(r)
        cells.append(cur)
        segs = [segment(c) for c in cells]
        segs = [s for s in segs if s['text']]
        if not segs:
            continue
        ln = dict(segs[0])
        if len(segs) > 1:
            ln = {'x': segs[0]['x'], 'x2': segs[-1]['x2'], 'y': min(s['y'] for s in segs),
                  'size': max(s['size'] for s in segs), 'bold': all(s['bold'] for s in segs), 'italic': False,
                  'text': '  '.join(s['text'] for s in segs), 'html': '  '.join(s['html'] for s in segs),
                  'starts': [x for s in segs for x in s['starts']]}
        ln['cells'] = segs
        out.append(ln)
    out.sort(key=lambda l: (l['y'], l['x']))
    return out


def segment(runs):
    text, html, prev = '', '', None
    weight = Counter()
    for r in runs:
        t = r['text']
        if prev is not None and r['x'] - prev['x2'] > r['size'] * 0.18 and not text.endswith(' ') and not t.startswith(' '):
            text += ' '
            html += ' '
        h = escape(t, quote=False)
        if r['bold'] and not all(x['bold'] for x in runs):
            h = f'<b>{h}</b>'
        elif r['italic'] and not all(x['italic'] for x in runs):
            h = f'<i>{h}</i>'
        text += t
        html += h
        weight[(r['size'], r['bold'], r['italic'])] += len(t.strip())
        prev = r
    size, bold, italic = weight.most_common(1)[0][0] if weight else (0, False, False)
    text = re.sub(r'\s+', ' ', text.replace('\u00a0', ' ')).strip()
    html = re.sub(r'\s+', ' ', html.replace('\u00a0', ' ')).strip()
    html = re.sub(r'</b>(\s*)<b>', r'\1', re.sub(r'</i>(\s*)<i>', r'\1', html))
    return {'x': runs[0]['x'], 'x2': max(r['x2'] for r in runs), 'y': min(r['y'] for r in runs),
            'size': max(r['size'] for r in runs), 'bold': bold, 'italic': italic, 'text': text, 'html': html,
            'starts': [r['x'] for r in runs]}


def furniture(pages):
    """Texts and images repeated at the same place on most pages (headers, footers, logos, page numbers)."""
    n = len(pages)
    keyed = Counter()
    for pg, lines, _ in pages:
        seen = set()
        for l in lines:
            if pg.height * 0.12 < l['y'] < pg.height * 0.88:    # headers and footers live in the margins
                continue
            k = (re.sub(r'\d+', '#', l['text']), round(l['y'] / pg.height * 40))
            if k not in seen:
                seen.add(k)
                keyed[k] += 1
    texts = {k for k, c in keyed.items() if n >= 2 and c >= max(2, n * 0.5)}
    imgs = Counter()
    for pg, _, ims in pages:
        imgs.update({(round(i['x'] / 4), round(i['y'] / 4), round(i['w'] / 4), round(i['h'] / 4)) for i in ims})
    images = {k for k, c in imgs.items() if n >= 2 and c >= max(2, n * 0.5)}
    return texts, images


def clean(pages):
    texts, images = furniture(pages)
    out = []
    for pg, lines, ims in pages:
        keep = []
        for l in lines:
            if (re.sub(r'\d+', '#', l['text']), round(l['y'] / pg.height * 40)) in texts:
                continue
            if re.fullmatch(r'(page|página|pág\.?|p\.)?\s*\d{1,4}(\s*(/|of|de)\s*\d{1,4})?', l['text'], re.I) \
                    and (l['y'] < pg.height * 0.1 or l['y'] > pg.height * 0.9):
                continue
            keep.append(l)
        area = pg.width * pg.height
        kept_imgs = [i for i in ims if (round(i['x'] / 4), round(i['y'] / 4), round(i['w'] / 4), round(i['h'] / 4)) not in images
                     and i['w'] * i['h'] > area * 0.012 and i['w'] * i['h'] < area * 0.85 and i['w'] > 24 and i['h'] > 24]
        out.append((pg, keep, kept_imgs))
    return out


def cluster(vals, tol=3):
    out = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def grid_tables(pg):
    """Tables drawn with borders or cell fills: cells from the drawn edges, text from the runs inside.
    Takes those runs out of pg.runs. Returns [{'x', 'y', 'w', 'h', 'rows'}]."""
    W, H = pg.width, pg.height
    edges = [e for e in pg.edges if not (
        (e[0] == 'h' and (e[1] < 1.5 or e[1] > H - 1.5 or e[3] - e[2] > W * 0.98)) or
        (e[0] == 'v' and (e[1] < 1.5 or e[1] > W - 1.5 or e[3] - e[2] > H * 0.98)))]
    if len(edges) < 6 or len(edges) > 6000:
        return []
    # groups of edges that touch each other
    boxes = []
    for e in edges:
        b = [e[2], e[1], e[3], e[1]] if e[0] == 'h' else [e[1], e[2], e[1], e[3]]
        boxes.append([b, [e]])
    merged = True
    while merged and len(boxes) > 1:
        merged = False
        out = []
        for b, es in boxes:
            for o in out:
                ob = o[0]
                if b[0] <= ob[2] + 2 and ob[0] <= b[2] + 2 and b[1] <= ob[3] + 2 and ob[1] <= b[3] + 2:
                    ob[:] = [min(ob[0], b[0]), min(ob[1], b[1]), max(ob[2], b[2]), max(ob[3], b[3])]
                    o[1].extend(es)
                    merged = True
                    break
            else:
                out.append([list(b), list(es)])
        boxes = out
    tables, used = [], set()
    for (x0, y0, x1, y1), es in boxes:
        xs = cluster([e[1] for e in es if e[0] == 'v'] + [x0, x1])
        ys = cluster([e[1] for e in es if e[0] == 'h'] + [y0, y1])
        xs = [x for k, x in enumerate(xs) if k == 0 or x - xs[k - 1] > 6]
        ys = [y for k, y in enumerate(ys) if k == 0 or y - ys[k - 1] > 6]
        if len(xs) < 3 or len(ys) < 2:
            continue
        vs = [e for e in es if e[0] == 'v']

        def boundary(x, ym):
            return any(abs(e[1] - x) < 2.5 and e[2] - 2 <= ym <= e[3] + 2 for e in vs)
        nr, nc = len(ys) - 1, len(xs) - 1
        cells = [[[] for _ in range(nc)] for _ in range(nr)]
        owner = [[c for c in range(nc)] for _ in range(nr)]   # merged cells point to their first column
        for r in range(nr):
            ym = (ys[r] + ys[r + 1]) / 2
            for c in range(1, nc):
                if not boundary(xs[c], ym):
                    owner[r][c] = owner[r][c - 1]
        inside = []
        for i, run in enumerate(pg.runs):
            cx, cy = (run['x'] + run['x2']) / 2, run['y'] - run['size'] * 0.3
            if x0 - 1 <= cx <= x1 + 1 and y0 - 1 <= cy <= y1 + 1 and run['text'].strip():
                r = max(k for k in range(nr) if ys[k] <= cy + 0.01) if cy >= ys[0] else 0
                c = max(k for k in range(nc) if xs[k] <= cx + 0.01) if cx >= xs[0] else 0
                cells[min(r, nr - 1)][owner[min(r, nr - 1)][min(c, nc - 1)]].append(run)
                inside.append(i)
        rows = [[cell_text(cells[r][c]) for c in range(nc)] for r in range(nr)]
        filled = sum(1 for row in rows for t in row if t)
        if filled < 2:
            continue
        # drop empty rows and columns
        rows = [row for row in rows if any(row)]
        keep = [c for c in range(nc) if any(row[c] for row in rows)]
        spans0 = any(owner[0][c] != c for c in range(nc))
        rows = [[row[c] for c in keep] for row in rows]
        # one row only: kept when the table runs on to the next page (its header row at the bottom of this one)
        if len(keep) < 2 or len(rows) < (1 if y1 > H * 0.75 else 2):
            continue
        # a group header over several columns (merged cells): fold its plain cells into the row below
        if spans0 and len(rows) > 2:
            first, second = rows[0], rows[1]
            for c, t in enumerate(first):
                if t and not second[c]:
                    second[c] = t
            rows = rows[1:]
        used.update(inside)
        tables.append({'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0, 'rows': rows})
    if used:
        pg.runs = [r for i, r in enumerate(pg.runs) if i not in used]
    return tables


def cell_text(runs):
    """Runs of one cell -> plain text; lines that start with a list marker go on their own line ("\n")."""
    if not runs:
        return ''
    lines = []
    for r in sorted(runs, key=lambda r: (r['y'], r['x'])):
        if lines and abs(lines[-1][0]['y'] - r['y']) < r['size'] * 0.4:
            lines[-1].append(r)
        else:
            lines.append([r])
    out = ''
    for ln in lines:
        t = segment(sorted(ln, key=lambda r: r['x']))['text']
        m = MARKER.match(t)
        if m and len(t) > m.end():
            out += ('\n' if out else '') + '• ' + t[m.end():]
        else:
            out += (' ' if out else '') + t
    return out.strip()


def add_table(blocks, rows):
    """A drawn table; one with the same columns right after another is its continuation on the next page."""
    if blocks and blocks[-1]['kind'] == 'table' and len(blocks[-1]['rows'][0]) == len(rows[0]):
        prev = blocks[-1]['rows']
        blocks[-1]['rows'] = prev + (rows[1:] if rows[0] == prev[0] else rows)   # a repeated header row is dropped
    else:
        blocks.append({'kind': 'table', 'rows': rows})


def save_image(pdf, im, media_dir, n):
    try:
        res = image_file(pdf, im['xobj'])
    except (PdfError, ValueError, TypeError):
        res = None
    if not res:
        return None
    data, ext = res
    os.makedirs(media_dir, exist_ok=True)
    name = f'pdf{n:03d}.{ext}'
    with open(os.path.join(media_dir, name), 'wb') as f:
        f.write(data)
    return {'kind': 'image', 'file': 'media/' + name, 'alt': '', 'format': ext}


def list_item(text, html):
    """(text, html, bullet, numbered) without a typed list marker."""
    m = MARKER.match(text)
    if m and len(text) > m.end():
        return text[m.end():], strip_prefix(html, len(m.group())), True, False
    m = NUMBER.match(text)
    if m and not OPTION.match(text):
        return text[m.end():], strip_prefix(html, len(m.group())), True, True
    return text, html, False, False


def strip_prefix(html, n):
    """Remove the first n text characters of html (tags kept)."""
    out, i, left = '', 0, n
    while i < len(html) and left > 0:
        if html[i] == '<':
            j = html.find('>', i)
            out += html[i:j + 1]
            i = j + 1
            continue
        if html[i] == '&':
            j = html.find(';', i)
            i = j + 1 if j > 0 else i + 1
        else:
            i += 1
        left -= 1
    return (out + html[i:]).replace('<b></b>', '').replace('<i></i>', '').strip()


def lower_start(t):
    t = t.lstrip('“‘"\'«¿¡( ')
    return t[:1].islower()


def join_lines(lines, width):
    """Wrapped lines -> paragraphs. A line continues the previous one when that one filled its width, or when
    it starts in lower case after a line without a full stop; centred lines and lines aligned with the text after
    a bullet or a tab count too."""
    paras = []
    for l in lines:
        p = paras[-1] if paras else None
        starts_item = bool(MARKER.match(l['text']) or NUMBER.match(l['text']) or OPTION.match(l['text']))
        if p is None or starts_item or abs(l['size'] - p['size']) >= 0.6 or l['y'] - p['last_y'] >= l['size'] * 1.9:
            aligned = False
        else:
            centre = abs((l['x'] + l['x2']) / 2 - p['centre']) < l['size'] * 0.8 and abs(l['x'] - p['cont_x']) > l['size'] * 0.5
            tab = any(abs(l['x'] - x) < l['size'] * 0.6 for x in p['starts'][1:]) and l['x'] > p['x']
            aligned = abs(l['x'] - p['cont_x']) < l['size'] * 1.2 or centre or tab
            ends = p['text'].rstrip()[-1:] in '.:!?;'
            full = p['last_w'] >= width * 0.8 and l['bold'] == p['bold'] and not p['text'].rstrip().endswith(':')
            aligned = aligned and (full or (lower_start(l['text']) and not ends))
        if aligned:
            hyph = p['text'].endswith('-') and l['text'][:1].islower()
            p['text'] = p['text'][:-1] + l['text'] if hyph else p['text'] + ' ' + l['text']
            p['html'] = p['html'][:-1] + l['html'] if hyph else p['html'] + ' ' + l['html']
            p['last_y'], p['last_w'], p['cont_x'], p['centre'] = l['y'], l['x2'] - l['x'], l['x'], (l['x'] + l['x2']) / 2
            p['starts'] = l.get('starts', [l['x']])
            continue
        paras.append({'x': l['x'], 'y': l['y'], 'size': l['size'], 'bold': l['bold'], 'italic': l.get('italic'),
                      'text': l['text'], 'html': l['html'], 'last_y': l['y'], 'last_w': l['x2'] - l['x'], 'cont_x': l['x'],
                      'x2': l['x2'], 'centre': (l['x'] + l['x2']) / 2, 'starts': l.get('starts', [l['x']])})
    return paras


def tables(lines):
    """Runs of ≥ 2 consecutive lines with the same number (≥ 2) of aligned cells -> ('table', rows); others pass."""
    out, k = [], 0
    while k < len(lines):
        l = lines[k]
        if len(l['cells']) >= 2:
            j = k + 1
            xs = [c['x'] for c in l['cells']]
            tol = max(l['size'], 6) * 1.5
            while j < len(lines) and len(lines[j]['cells']) == len(xs) \
                    and all(abs(c['x'] - x) < tol for c, x in zip(lines[j]['cells'], xs)):
                j += 1
            if j - k >= 2:
                out.append(('table', [[c['text'] for c in r['cells']] for r in lines[k:j]], l))
                k = j
                continue
        out.append(('line', l, l))
        k += 1
    return out


# ------------------------------------------------------------------ presentation PDFs

def page_slide(pg, lines, ims, pdf, media, counter, scale):
    W, H = pg.width, pg.height
    shapes = []
    items = tables(lines)
    segs = []
    for t in pg.grid:
        shapes.append({'kind': 'table', 'rows': t['rows'], 'pos': {'x': round(t['x'] / W, 3), 'y': round(t['y'] / H, 3),
                                                                    'w': round(t['w'] / W, 3), 'h': round(t['h'] / H, 3)}})
    for kind, v, first in items:
        if kind == 'table':
            shapes.append({'kind': 'table', 'rows': v, 'pos': {'x': first['x'] / W, 'y': first['y'] / H, 'w': 0.9, 'h': 0.5}})
        else:
            # cells of a line far apart are separate boxes (side-by-side columns), except in a list item,
            # where the gap is a tab ("- SESSION 1 – date<tab>topic")
            if len(v['cells']) > 1 and (MARKER.match(v['text']) or NUMBER.match(v['text'])):
                segs.append(dict(v, text=re.sub(r'\s{2,}', ' ', v['text']), html=re.sub(r'\s{2,}', ' ', v['html']),
                                 cells=[v]))
            else:
                segs.extend(dict(c, cells=[c]) for c in v['cells'])
    segs.sort(key=lambda s: (s['y'], s['x']))
    blocks = []
    for s in segs:
        best = None
        for b in reversed(blocks):
            last = b[-1]
            ratio = s['size'] / max(last['size'], 0.1)
            # same box: starts at its left edge or indented under one of its lines (nested levels), and not far below
            left, right = min(l['x'] for l in b), max(l['x2'] for l in b)
            inside = abs(s['size'] - last['size']) < 0.6 and s['x'] >= left - s['size'] * 0.6 and s['x2'] <= right + s['size']   # centred or after a tab
            if (left - s['size'] * 0.6 <= s['x'] <= max(l['x'] for l in b) + s['size'] * 2.5 or inside) \
                    and 0 <= s['y'] - last['y'] <= max(s['size'], last['size']) * 3.2 \
                    and 0.7 <= ratio <= 1.35 and not (last['bold'] != s['bold'] and (ratio > 1.15 or ratio < 0.87)):
                best = b
                break
        if best is not None:
            best.append(s)
        else:
            blocks.append([s])
    for b in blocks:
        width = max(l['x2'] for l in b) - min(l['x'] for l in b)
        paras = join_lines(b, width)
        x0 = min(p['x'] for p in paras)
        many = len(paras) >= 2
        out = []
        for p in paras:
            text, html, bullet, numbered = list_item(p['text'], p['html'])
            level = 1 if p['x'] - x0 > p['size'] * 0.8 else 0
            out.append({'text': text, 'html': html, 'level': level, 'bullet': bullet or (many and not OPTION.match(text)),
                        'numbered': numbered, 'bold': p['bold'], 'size': round(p['size'] * scale, 1)})
        top = min(l['y'] - l['size'] for l in b)
        bottom = max(l['y'] for l in b) + b[-1]['size'] * 0.3
        shapes.append({'kind': 'text', 'role': 'other', 'name': 'PDF text', 'paragraphs': out,
                       'pos': {'x': round(x0 / W, 3), 'y': round(max(0, top) / H, 3),
                               'w': round(min(1, (max(l['x2'] for l in b) - x0) / W), 3), 'h': round((bottom - top) / H, 3)}})
    for im in ims:
        counter[0] += 1
        img = save_image(pdf, im, media, counter[0])
        if img:
            img.update(pos={'x': round(im['x'] / W, 3), 'y': round(im['y'] / H, 3), 'w': round(im['w'] / W, 3), 'h': round(im['h'] / H, 3)},
                       decorative=False)
            shapes.append(img)
    # captions: a short text right next to an image (above, below or beside) becomes the alt text of the nearest one
    images = [sh for sh in shapes if sh['kind'] == 'image']
    top = max((p['size'] or 0 for sh in shapes if sh['kind'] == 'text' for p in sh['paragraphs']), default=0)
    for sh in [sh for sh in shapes if sh['kind'] == 'text' and sh.get('role') != 'title']:
        t = sh['pos']
        if not images or len(sh['paragraphs']) != 1 or nwords(sh['paragraphs'][0]['text']) > 6 \
                or (sh['paragraphs'][0]['size'] or 0) >= top * 0.8:   # not the title
            continue

        def gap(im):
            b = im['pos']
            dx = max(b['x'] - (t['x'] + t['w']), t['x'] - (b['x'] + b['w']), 0)
            dy = max(b['y'] - (t['y'] + t['h']), t['y'] - (b['y'] + b['h']), 0)
            return dx + dy
        im = min(images, key=gap)
        if gap(im) <= 0.05 and not im['alt']:
            im['alt'] = sh['paragraphs'][0]['text']
            shapes.remove(sh)
    # the title: the biggest short text in the upper part, clearly bigger than the rest of the page
    texts = [sh for sh in shapes if sh['kind'] == 'text']
    if len(texts) >= 2:
        size = lambda sh: max(p['size'] or 0 for p in sh['paragraphs'])
        big = max(texts, key=size)
        rest = max(size(sh) for sh in texts if sh is not big)
        if size(big) >= rest * 1.25 and len(big['paragraphs']) == 1 and nwords(big['paragraphs'][0]['text']) <= 20 \
                and big['pos']['y'] < 0.6 and not re.match(r'^[“"«„‘]', big['paragraphs'][0]['text']):   # not a quote
            big['role'] = 'title'
            big['paragraphs'][0]['bullet'] = False
    # reading order: top to bottom, then left to right
    shapes.sort(key=lambda s: ((s.get('pos') or {}).get('y', 0), (s.get('pos') or {}).get('x', 0)))
    return shapes


# ------------------------------------------------------------------ documents

def doc_blocks(pages, pdf, media, counter):
    seq = []
    for n, (pg, lines, ims) in enumerate(pages):
        for l in lines:
            l['page'] = n
            seq.append(('line', l))
        for im in ims:
            seq.append(('image', dict(im, page=n)))
        for t in pg.grid:
            seq.append(('image', dict(t, page=n, table=True)))
    seq.sort(key=lambda e: (e[1]['page'], e[1]['y'] + (e[1].get('h', 0) if e[0] == 'image' else 0) * 0.5))
    lines = [e[1] for e in seq if e[0] == 'line']
    if not lines:
        return [], ''
    chars = Counter()
    for l in lines:
        chars[round(l['size'] * 2) / 2] += len(l['text'])
    body = chars.most_common(1)[0][0]
    left = Counter(round(l['x']) for l in lines if abs(l['size'] - body) < 0.6).most_common(1)[0][0]
    width = max((l['x2'] - l['x'] for l in lines if abs(l['size'] - body) < 0.6), default=400)

    def heading_size(l):
        short = nwords(l['text']) <= 14 and not l['text'].rstrip().endswith(('.', ',', ';'))
        if not short or len(l['cells']) > 1:
            return None
        if l['size'] >= body + 1.5 and (l['bold'] or l['size'] >= body * 1.35):
            return l['size']
        if l['bold'] and l['size'] >= body - 0.2 and l['x'] - left < body:
            return body + 0.1     # bold body-size line on its own: lowest heading level
        return None
    hsizes = sorted({round(heading_size(l), 1) for l in lines if heading_size(l)}, reverse=True)
    blocks, title = [], ''
    first_page_top = [l for l in lines if l['page'] == 0][:3]
    # merge consecutive heading lines of the same size (wrapped headings), then text paragraphs
    pending = []

    def flush():
        if not pending:
            return
        for p in join_lines(pending, width):
            text, html, bullet, numbered = list_item(p['text'], p['html'])
            indent = p['x'] - left
            if not bullet and indent > body * 1.2 and nwords(text) <= 40:
                bullet = True     # an indented line without a typed marker: a list item drawn with a shape bullet
                numbered = bool(NUMBER.match(p['text']))
            level = 1 if indent > body * 3 else 0
            blocks.append(para(text, html, level=level, bullet=bullet, numbered=numbered, bold=p['bold'], size=p['size']))
        pending.clear()

    k = 0
    events = tables(lines)
    img_by_pos = [e[1] for e in seq if e[0] == 'image']
    for kind, v, first in events:
        # images that come before this line
        while img_by_pos and (img_by_pos[0]['page'], img_by_pos[0]['y']) < (first['page'], first['y']):
            flush()
            im = img_by_pos.pop(0)
            if im.get('table'):
                add_table(blocks, im['rows'])
                continue
            counter[0] += 1
            img = save_image(pdf, im, media, counter[0])
            if img:
                blocks.append(img)
        if kind == 'table':
            flush()
            blocks.append({'kind': 'table', 'rows': v})
            continue
        l = v
        hs = heading_size(l)
        if hs:
            flush()
            lvl = hsizes.index(round(hs, 1)) + 1
            prev = blocks[-1] if blocks else None
            if prev and prev['kind'] == 'heading' and prev['level'] == lvl and prev.get('_y') is not None \
                    and l['page'] == prev['_page'] and l['y'] - prev['_y'] < l['size'] * 1.6:
                prev['text'] += ' ' + l['text']
                prev['_y'] = l['y']
                continue
            blocks.append({'kind': 'heading', 'level': lvl, 'text': l['text'], '_y': l['y'], '_page': l['page']})
            continue
        if pending and (l['page'] != pending[-1]['page'] and not (pending[-1]['x2'] - pending[-1]['x'] >= width * 0.8 and l['text'][:1].islower())):
            flush()
        pending.append(l)
    flush()
    for im in img_by_pos:
        if im.get('table'):
            add_table(blocks, im['rows'])
            continue
        counter[0] += 1
        img = save_image(pdf, im, media, counter[0])
        if img:
            blocks.append(img)
    for b in blocks:
        b.pop('_y', None)
        b.pop('_page', None)
    # the biggest heading, once, on the first page = title; a short line right after it = subtitle
    tops = [b for b in blocks if b['kind'] == 'heading' and b['level'] == 1]
    if len(tops) == 1 and len(hsizes) > 1 and blocks.index(tops[0]) <= 1 and any(tops[0]['text'] == l['text'] for l in first_page_top):
        i = blocks.index(tops[0])
        blocks[i] = {'kind': 'title', 'text': tops[0]['text']}
        title = tops[0]['text']
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if nxt and nxt['kind'] == 'para' and not nxt['bullet'] and nwords(nxt['text']) <= 15:
            blocks[i + 1] = {'kind': 'subtitle', 'text': nxt['text'], 'html': nxt['html']}
        for b in blocks:   # the remaining levels move up one
            if b['kind'] == 'heading':
                b['level'] = max(1, b['level'] - 1)
    return blocks, title


# ------------------------------------------------------------------ entry point

def extract_pdf(path, out_dir):
    pdf = Pdf(path)
    raw = []
    for pg in pdf.pages():
        pg.grid = grid_tables(pg)          # takes the table text out of the runs
        raw.append((pg, lines_of(pg), pg.images))
    if not raw:
        raise ValueError('the PDF has no pages')
    if not any(l or pg.grid for pg, l, _ in raw):
        raise ValueError('no text found in the PDF: is it scanned (pictures of text)? OCR is not supported')
    unknown = sum(pg.unknown_glyphs for pg, _, _ in raw)
    pages = clean(raw)
    media = os.path.join(out_dir, 'media')
    counter = [0]
    ratios = sorted(pg.width / pg.height for pg, _, _ in pages)
    landscape = ratios[len(ratios) // 2] > 1.2
    name = os.path.splitext(os.path.basename(path))[0].replace('_', ' ').replace('-', ' ').strip()
    meta_title = pdf.title()
    if re.fullmatch(r'(powerpoint )?(presentation|presentación|présentation|präsentation)|untitled|sin título|'
                    r'diapositiva \d+|slide \d+|microsoft (word|powerpoint) - .*|.*\.(pptx?|docx?|key|pages)', meta_title.strip(), re.I):
        meta_title = ''      # the exporting application's default, not the real title
    if landscape:
        slides = []
        for n, (pg, lines, ims) in enumerate(pages, 1):
            scale = 540.0 / pg.height       # sizes as on a 16:9 PowerPoint slide (960 × 540 pt)
            shapes = page_slide(pg, lines, ims, pdf, media, counter, scale)
            warn = []
            if not lines and ims:
                warn.append('page without text (scanned?): only its image was kept')
            if pg.unknown_glyphs > 5:
                warn.append('some text of this page could not be read (font without a character map): compare with the PDF')
            slides.append({'index': n, 'hidden': False, 'layout': 'PDF', 'shapes': shapes, 'notes': '', 'warn': warn})
        first = [sh for s in slides[:1] for sh in s['shapes'] if sh['kind'] == 'text']
        first = [sh for sh in first if sh['role'] == 'title'] or first
        title = meta_title or (' '.join(p['text'] for p in first[0]['paragraphs']) if first else '') or name
        kind = 'pdf-slides'
        aspect = round(ratios[len(ratios) // 2], 3)
    else:
        blocks, title = doc_blocks(pages, pdf, media, counter)
        slides, title = to_slides(blocks, title or meta_title or name[:1].upper() + name[1:])
        if unknown > 5 and slides:
            slides[0].setdefault('warn', []).append('some text could not be read (font without a character map): compare with the PDF')
        kind = 'document'
        aspect = 1.778
    data = {'source': os.path.basename(path), 'title': title, 'aspect': aspect, 'kind': kind, 'slides': slides}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'extracted.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    d = extract_pdf(sys.argv[1], sys.argv[2])
    print(f'{d["kind"]}: {len(d["slides"])} slides -> {sys.argv[2]}/extracted.json')
