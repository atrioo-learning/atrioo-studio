#!/usr/bin/env python3
"""Word (.docx) or text (.md / .txt) -> extracted.json, the same format extract.py makes from a PPTX.

A document has no slides, so they are cut here and the rule mapper (to_course.py) does the rest:

  - Cover: the Title / Subtitle styles of Word, or a first heading that appears only once, or the
    file name. A short first paragraph becomes the subtitle.
  - Sections and slides: with two heading levels or more, the top level makes section slides and
    the next one content slides (deeper headings become bold lines). With one level, every heading
    is a slide. Without headings, short lines on their own (or bold / large ones in Word) count as headings.
  - A slide holds at most one table or one image, and about 6 points of text (90 words); longer
    parts go on to more slides with the same title and "(2/3)". Tables over 8 rows are split with
    their header repeated. A page break (Word) or a line with --- (text) forces a new slide.
  - Trainer notes: paragraphs that start with "Notas:", "Nota:", "Notes:", "Note:",
    "Notas del formador:" or "Trainer notes:" (and, in text files, the lines right after them).

    python3 converter/doc_extract.py file.docx|file.md|file.txt out_dir

Standard library only.
"""
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from html import escape

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = {'w': W, 'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
      'v': 'urn:schemas-microsoft-com:vml', 'pr': 'http://schemas.openxmlformats.org/package/2006/relationships'}
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NOTE = re.compile(r'^\s*(notas? del formador|notas?|notes?|trainer notes|speaker notes)\s*:\s*', re.I)
QUOTES = ('“', '"', '«', '„', '‘')
MAX_POINTS, MAX_WORDS, MAX_ROWS = 6, 90, 8
IMG_TYPES = ('png', 'jpg', 'jpeg', 'gif', 'svg', 'webp', 'emf', 'wmf', 'bmp', 'tif', 'tiff')


def w(tag):
    return '{%s}%s' % (W, tag)


def para(text, html=None, level=0, bullet=False, numbered=False, bold=False, size=None):
    return {'kind': 'para', 'text': text, 'html': html if html is not None else escape(text, quote=False),
            'level': level, 'bullet': bullet, 'numbered': numbered, 'bold': bold, 'size': size}


def nwords(s):
    return len(s.split())


# ------------------------------------------------------------------ Word

class Docx:
    def __init__(self, path):
        self.z = zipfile.ZipFile(path)
        self.names = set(self.z.namelist())
        self.styles = self._styles()
        self.numfmt = self._numbering()
        self.rels = self._rels()

    def xml(self, name):
        return ET.fromstring(self.z.read(name)) if name in self.names else None

    def _styles(self):
        """styleId -> (name in lower case, outline level or None); based-on chains resolved."""
        root, raw = self.xml('word/styles.xml'), {}
        if root is None:
            return {}
        for s in root.findall('w:style', NS):
            sid = s.get(w('styleId'))
            name = s.find('w:name', NS)
            ol = s.find('w:pPr/w:outlineLvl', NS)
            based = s.find('w:basedOn', NS)
            raw[sid] = ((name.get(w('val')) if name is not None else sid or '').lower(),
                        int(ol.get(w('val'))) if ol is not None else None,
                        based.get(w('val')) if based is not None else None)
        out = {}
        for sid, (name, ol, based) in raw.items():
            seen = {sid}
            while ol is None and based in raw and based not in seen:
                seen.add(based)
                ol = raw[based][1]
                based = raw[based][2]
            out[sid] = (name, ol)
        return out

    def _numbering(self):
        """(numId, ilvl) -> number format ('bullet', 'decimal', ...)."""
        root = self.xml('word/numbering.xml')
        if root is None:
            return {}
        absf = {}
        for a in root.findall('w:abstractNum', NS):
            for lvl in a.findall('w:lvl', NS):
                f = lvl.find('w:numFmt', NS)
                absf[(a.get(w('abstractNumId')), lvl.get(w('ilvl')))] = f.get(w('val')) if f is not None else 'bullet'
        out = {}
        for n in root.findall('w:num', NS):
            a = n.find('w:abstractNumId', NS)
            if a is None:
                continue
            for (aid, ilvl), f in absf.items():
                if aid == a.get(w('val')):
                    out[(n.get(w('numId')), ilvl)] = f
        return out

    def _rels(self):
        root = self.xml('word/_rels/document.xml.rels')
        out = {}
        if root is not None:
            for r in root.findall('pr:Relationship', NS):
                t = r.get('Target')
                if r.get('TargetMode') != 'External':
                    out[r.get('Id')] = os.path.normpath(os.path.join('word', t)).replace('\\', '/') if not t.startswith('/') else t[1:]
        return out


def docx_blocks(path, media_dir):
    d = Docx(path)
    body = d.xml('word/document.xml').find('w:body', NS)
    blocks, counter = [], [0]

    def image(rid, alt):
        target = d.rels.get(rid)
        if not target or target not in d.names:
            return
        counter[0] += 1
        ext = os.path.splitext(target)[1].lower() or '.bin'
        fname = f'img{counter[0]:03d}{ext}'
        os.makedirs(media_dir, exist_ok=True)
        with open(os.path.join(media_dir, fname), 'wb') as f:
            f.write(d.z.read(target))
        blocks.append({'kind': 'image', 'file': 'media/' + fname, 'alt': alt or '', 'format': ext[1:]})

    def runs(p):
        """Text runs of a paragraph (with hyperlinks, insertions, fields' results); images go to blocks."""
        parts = []
        for r in p.iter(w('r')):
            rpr = r.find('w:rPr', NS)

            def on(tag):
                e = rpr.find('w:' + tag, NS) if rpr is not None else None
                return e is not None and e.get(w('val'), 'true') not in ('0', 'false', 'none')
            b, i = on('b'), on('i')
            sz = rpr.find('w:sz', NS) if rpr is not None else None
            size = int(sz.get(w('val'))) / 2 if sz is not None else None
            for el in r:
                tag = el.tag.split('}')[1]
                if tag == 't':
                    parts.append((el.text or '', b, i, size))
                elif tag == 'tab':
                    parts.append(('\t', b, i, size))
                elif tag in ('br', 'cr'):
                    if el.get(w('type')) == 'page':
                        parts.append(('\f', False, False, None))
                    else:
                        parts.append(('\n', False, False, None))
                elif tag == 'drawing':
                    blip = el.find('.//a:blip', NS)
                    doc = el.find('.//wp:docPr', NS)
                    alt = (doc.get('descr') or doc.get('title') or '') if doc is not None else ''
                    if blip is not None:
                        parts.append(('\x00img', blip.get('{%s}embed' % R), alt, None))
                elif tag == 'pict':
                    im = el.find('.//v:imagedata', NS)
                    if im is not None:
                        parts.append(('\x00img', im.get('{%s}id' % R), im.get('{urn:schemas-microsoft-com:office:office}title') or '', None))
        return parts

    def paragraph(p):
        ppr = p.find('w:pPr', NS)
        sid = ppr.find('w:pStyle', NS).get(w('val')) if ppr is not None and ppr.find('w:pStyle', NS) is not None else ''
        sname, outline = d.styles.get(sid, (sid.lower(), None))
        ol = ppr.find('w:outlineLvl', NS) if ppr is not None else None
        if ol is not None:
            outline = int(ol.get(w('val')))
        if ppr is not None and ppr.find('w:pageBreakBefore', NS) is not None:
            blocks.append({'kind': 'break'})
        num = ppr.find('w:numPr', NS) if ppr is not None else None
        level, fmt = 0, None
        if num is not None and num.find('w:numId', NS) is not None and num.find('w:numId', NS).get(w('val')) != '0':
            il = num.find('w:ilvl', NS)
            level = int(il.get(w('val'))) if il is not None else 0
            fmt = d.numfmt.get((num.find('w:numId', NS).get(w('val')), str(level)), 'bullet')
        parts = []
        for x in runs(p):
            if x[0] == '\x00img':
                image(x[1], x[2])
            else:
                parts.append(x)
        # split at page breaks inside the paragraph
        chunks, cur = [], []
        for x in parts:
            if x[0] == '\f':
                chunks.append(cur)
                cur = []
            else:
                cur.append(x)
        chunks.append(cur)
        for k, ps in enumerate(chunks):
            if k:
                blocks.append({'kind': 'break'})
            text = ''.join(t for t, *_ in ps).strip()
            if not text:
                continue
            real = [x for x in ps if x[0].strip()]
            bold_all = bool(real) and all(x[1] for x in real)
            ital_all = bool(real) and all(x[2] for x in real)
            html = ''
            for t, b, i, _ in ps:
                seg = escape(t, quote=False).replace('\n', '<br>')
                if b and not bold_all and t.strip():
                    seg = f'<b>{seg}</b>'
                if i and not ital_all and t.strip():
                    seg = f'<i>{seg}</i>'
                html += seg
            html = re.sub(r'</b><b>|</i><i>', '', html).strip()
            # lists typed by hand or written by other apps: "•<tab>text", "1.<tab>text"
            mk = re.match(r'^\s*([•·▪◦‣○■–\-o]|\d{1,2}[.)]?)\t+', text) if not fmt else None
            if mk:
                fmt = 'decimal' if mk.group(1)[0].isdigit() else 'bullet'
                ind = ppr.find('w:ind', NS) if ppr is not None else None
                left = int(ind.get(w('left')) or ind.get(w('start')) or 0) if ind is not None else 0
                level = 1 if left >= 1080 else 0
                text = text[mk.end():]
                hm = re.match(r'^(\s|<[^>]+>)*?([•·▪◦‣○■–\-o]|\d{1,2}[.)]?)\t+', html)
                html = (html[:hm.start(2)] + html[hm.end():]) if hm else html
            text, html = text.replace('\t', ' ').strip(), html.replace('\t', ' ').strip()
            if not text:
                continue
            sizes = [x[3] for x in real if x[3]]
            m = re.match(r'heading (\d)$', sname)
            if sname == 'title':
                blocks.append({'kind': 'title', 'text': text})
            elif sname == 'subtitle':
                blocks.append({'kind': 'subtitle', 'text': text, 'html': html})
            elif m or (outline is not None and outline < 6 and not fmt):
                blocks.append({'kind': 'heading', 'level': int(m.group(1)) if m else outline + 1, 'text': text})
            elif 'quote' in sname and not text.startswith(QUOTES):
                blocks.append(para('“' + text + '”', '“' + html + '”'))
            else:
                if bold_all and not fmt:   # a bold line in a document is a small heading: keep it bold
                    html = '<b>' + html + '</b>'
                b = para(text, html, level=level, bullet=fmt is not None, numbered=fmt not in (None, 'bullet', 'none'),
                         bold=bold_all, size=max(sizes) if sizes else None)
                b['italic'] = ital_all
                blocks.append(b)

    def table(t):
        rows = []
        for tr in t.findall('w:tr', NS):
            rows.append([' '.join(''.join(x.text or '' for x in p.iter(w('t'))).strip() for p in tc.iter(w('p'))).strip()
                         for tc in tr.findall('w:tc', NS)])
        rows = [r for r in rows if any(c for c in r)]
        if rows:
            blocks.append({'kind': 'table', 'rows': rows})
        for blip in t.iter('{%s}blip' % NS['a']):
            image(blip.get('{%s}embed' % R), '')

    def walk(el):
        for c in el:
            tag = c.tag.split('}')[1]
            if tag == 'p':
                paragraph(c)
            elif tag == 'tbl':
                table(c)
            elif tag in ('sdt', 'sdtContent', 'customXml'):
                walk(c)
    walk(body)

    title = ''
    core = d.xml('docProps/core.xml')
    if core is not None:
        t = core.find('{http://purl.org/dc/elements/1.1/}title')
        title = (t.text or '').strip() if t is not None else ''
    if not any(b['kind'] == 'heading' for b in blocks):
        guess_headings(blocks, word=True)
    return blocks, title


# ------------------------------------------------------------------ text / Markdown

def inline_md(s):
    h = escape(s, quote=False)
    h = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda m: '<b>' + (m.group(1) or m.group(2)) + '</b>', h)
    h = re.sub(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)|(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)', lambda m: '<i>' + (m.group(1) or m.group(2)) + '</i>', h)
    h = re.sub(r'`([^`]+)`', r'\1', h)
    h = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', h)   # links: keep the text
    return h


def plain(h):
    return re.sub(r'<[^>]+>', '', h).replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')


def text_blocks(path, media_dir):
    one_per_line = os.path.splitext(path)[1].lower() in ('.txt', '.text')   # plain text: a line is a paragraph
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        lines = f.read().replace('\r\n', '\n').replace('\r', '\n').split('\n')
    base = os.path.dirname(os.path.abspath(path))
    blocks, buf, counter, missing = [], [], [0], []
    in_notes = False

    def flush():
        if buf:
            t = ' '.join(x.strip() for x in buf)
            blocks.append(para(plain(inline_md(t)), inline_md(t)))
            buf.clear()

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()
        s = line.strip()
        i += 1
        if in_notes:
            if s and not re.match(r'^(#{1,6}\s|[-*+]\s|\d+[.)]\s|\||!\[|---+$|\*\*\*+$)', s):
                blocks[-1]['text'] += '\n' + s
                continue
            in_notes = False
        if not s:
            flush()
            continue
        if re.match(r'^(-{3,}|\*{3,}|_{3,})$', s):
            flush()
            blocks.append({'kind': 'break'})
            continue
        m = re.match(r'^(#{1,6})\s+(.*?)\s*#*$', s)
        if m:
            flush()
            blocks.append({'kind': 'heading', 'level': len(m.group(1)), 'text': plain(inline_md(m.group(2)))})
            continue
        m = NOTE.match(s)
        if m:
            flush()
            blocks.append({'kind': 'notes', 'text': s[m.end():].strip()})
            in_notes = True
            continue
        m = re.match(r'^!\[([^\]]*)\]\(([^)\s]+)[^)]*\)$', s)
        if m:
            flush()
            src = os.path.normpath(os.path.join(base, m.group(2)))
            ext = os.path.splitext(src)[1].lower().lstrip('.')
            if os.path.isfile(src) and ext in IMG_TYPES:
                counter[0] += 1
                fname = f'img{counter[0]:03d}.{ext}'
                os.makedirs(media_dir, exist_ok=True)
                with open(src, 'rb') as a, open(os.path.join(media_dir, fname), 'wb') as b:
                    b.write(a.read())
                blocks.append({'kind': 'image', 'file': 'media/' + fname, 'alt': m.group(1), 'format': ext})
            else:
                missing.append(m.group(2))
                blocks.append({'kind': 'missing-image', 'file': m.group(2), 'alt': m.group(1)})
            continue
        if s.startswith('|'):
            flush()
            rows = []
            i -= 1
            while i < len(lines) and lines[i].strip().startswith('|'):
                cells = [c.strip() for c in lines[i].strip().strip('|').split('|')]
                if not all(re.match(r'^:?-{2,}:?$', c) for c in cells if c):
                    rows.append([plain(inline_md(c)) for c in cells])
                i += 1
            if rows:
                blocks.append({'kind': 'table', 'rows': rows})
            continue
        m = re.match(r'^(\s*)([-*+•]|\d+[.)])\s+(.*)$', line)
        if m:
            flush()
            indent = len(m.group(1).replace('\t', '    '))
            txt = m.group(3)
            blocks.append(para(plain(inline_md(txt)), inline_md(txt), level=1 if indent >= 2 else 0, bullet=True,
                               numbered=m.group(2)[0].isdigit()))
            continue
        if s.startswith('>'):
            flush()
            q = s.lstrip('> ').strip()
            if not q.startswith(QUOTES) and not re.match(r'^[—–-]\s', q):
                q = '“' + q + '”'
            blocks.append(para(plain(inline_md(q)), inline_md(q)))
            continue
        if re.match(r'^\s*([A-Da-d]|[1-4])[\)\.:]\s+', s):   # answer options stay one per line
            flush()
        buf.append(s)
        if one_per_line:
            flush()
    flush()
    # a short first line without final punctuation is the title
    first = next((b for b in blocks if b['kind'] != 'break'), None)
    if first and first['kind'] == 'para' and not first['bullet'] and nwords(first['text']) <= 12 \
            and first['text'].rstrip()[-1:] not in '.,;:!?' and not first['text'].startswith(QUOTES):
        blocks[blocks.index(first)] = {'kind': 'title', 'text': first['text']}
    if not any(b['kind'] == 'heading' for b in blocks):
        guess_headings(blocks, word=False)
    return blocks, ''


def guess_headings(blocks, word):
    """No heading styles: short stand-alone lines (bold or large in Word) followed by text are headings."""
    sizes = sorted({b['size'] for b in blocks if b['kind'] == 'para' and b.get('size')})
    body = sizes[0] if sizes else None
    has_big = any(s_ >= body + 2 for s_ in sizes) if body else False
    for k, b in enumerate(blocks):
        if b['kind'] != 'para' or b['bullet'] or nwords(b['text']) > 12 or b['text'].rstrip()[-1:] in '.,;:':
            continue
        if b['text'].startswith(QUOTES) or re.match(r'^[—–-]\s', b['text']) or re.match(r'^\s*([A-Da-d]|[1-4])[\)\.:]\s+', b['text']):
            continue
        nxt = blocks[k + 1] if k + 1 < len(blocks) else None
        if not nxt or nxt['kind'] == 'heading':
            continue
        big = body and b.get('size') and b['size'] >= body + 2
        if word and not (big or (b['bold'] and not has_big)):   # bold body text counts only if nothing is larger
            continue
        if not word and nxt['kind'] == 'para' and not nxt['bullet'] and nwords(nxt['text']) <= 12 and nxt['text'][-1:] not in '.?!':
            continue   # two short lines in a row: probably not a heading
        level = 1
        if word and body and b.get('size') and len(sizes) > 2 and b['size'] < sizes[-1]:
            level = 2
        blocks[k] = {'kind': 'heading', 'level': level, 'text': b['text']}


# ------------------------------------------------------------------ blocks -> slides

def tshape(paras, role='body'):
    return {'kind': 'text', 'role': role, 'pos': None, 'paragraphs': [
        {k: p[k] for k in ('text', 'html', 'level', 'bullet', 'numbered', 'bold', 'size')} for p in paras]}


def to_slides(blocks, file_title=''):
    """Cut the blocks into virtual slides in extract.py's format, with notes and extra warnings."""
    blocks = [b for b in blocks]
    # notes paragraphs in Word: "Notas: ..." -> notes blocks
    for k, b in enumerate(blocks):
        if b['kind'] == 'para' and NOTE.match(b['text']):
            blocks[k] = {'kind': 'notes', 'text': b['text'][NOTE.match(b['text']).end():].strip()}

    # cover
    title, subtitle, k = '', None, 0
    while k < len(blocks) and blocks[k]['kind'] == 'break':
        k += 1
    levels = sorted({b['level'] for b in blocks if b['kind'] == 'heading'})
    if k < len(blocks) and blocks[k]['kind'] == 'title':
        title = blocks[k]['text']
        k += 1
    elif k < len(blocks) and blocks[k]['kind'] == 'heading' and levels and blocks[k]['level'] == levels[0] \
            and sum(1 for b in blocks if b['kind'] == 'heading' and b['level'] == levels[0]) == 1 and len(levels) > 1:
        title = blocks[k]['text']
        k += 1
        levels = levels[1:]
    if k < len(blocks) and blocks[k]['kind'] == 'subtitle':
        subtitle = blocks[k]
        k += 1
    elif k < len(blocks) and blocks[k]['kind'] == 'para' and not blocks[k]['bullet'] and nwords(blocks[k]['text']) <= 20 \
            and (k + 1 >= len(blocks) or blocks[k + 1]['kind'] in ('heading', 'break', 'notes')):
        subtitle = blocks[k]
        k += 1
    title = title or file_title
    cover_notes = ''
    while k < len(blocks) and blocks[k]['kind'] == 'notes':
        cover_notes += ('\n' if cover_notes else '') + blocks[k]['text']
        k += 1
    rest = blocks[k:]

    sec_level = levels[0] if len(levels) >= 2 else None
    slide_level = levels[1] if len(levels) >= 2 else (levels[0] if levels else None)

    slides = []
    cover_shapes = [tshape([para(title)], 'title')]
    if subtitle:
        cover_shapes.append(tshape([para(subtitle['text'], subtitle.get('html'))], 'subtitle'))
    slides.append({'shapes': cover_shapes, 'notes': cover_notes, 'warn': []})

    # group into parts: (heading text or None, is_section, [blocks])
    parts, cur = [], [None, False, []]
    for b in rest:
        if b['kind'] == 'heading' and (b['level'] in (sec_level, slide_level)):
            parts.append(cur)
            cur = [b['text'], b['level'] == sec_level, []]
        elif b['kind'] == 'heading':
            cur[2].append(para(b['text'], '<b>' + escape(b['text'], quote=False) + '</b>', bold=True))
        else:
            cur[2].append(b)
    parts.append(cur)

    for head, is_section, body in parts:
        if head is None and not [b for b in body if b['kind'] not in ('break',)]:
            continue
        chunks, ch = [], None

        def new():
            return {'paras': [], 'image': None, 'table': None, 'notes': [], 'warn': []}

        def full(c, need_text):
            pts = sum(1 for p in c['paras'] if p['level'] == 0)
            wds = sum(nwords(p['text']) for p in c['paras'])
            lim = MAX_POINTS - (2 if c['image'] or c['table'] else 0)
            return need_text and (pts >= lim or wds >= MAX_WORDS)
        ch = new()
        for b in body:
            kind = b['kind']
            if kind == 'break':
                if ch['paras'] or ch['image'] or ch['table']:
                    chunks.append(ch)
                    ch = new()
            elif kind == 'notes':
                ch['notes'].append(b['text'])
            elif kind == 'image':
                if ch['image'] or ch['table'] or full(ch, True):
                    chunks.append(ch)
                    ch = new()
                ch['image'] = b
            elif kind == 'missing-image':
                ch['warn'].append(f'image {b["file"]} not found: upload it with the document or add it later')
            elif kind == 'table':
                rows = b['rows']
                body_rows = rows[1:]
                pieces = [body_rows[j:j + MAX_ROWS] for j in range(0, max(len(body_rows), 1), MAX_ROWS)]
                for j, piece in enumerate(pieces):
                    if ch['image'] or ch['table'] or (ch['paras'] and sum(nwords(p['text']) for p in ch['paras']) > 30):
                        chunks.append(ch)
                        ch = new()
                    ch['table'] = [rows[0]] + piece
                    if len(pieces) > 1:
                        ch['warn'].append(f'table split: rows {j * MAX_ROWS + 1}–{j * MAX_ROWS + len(piece)} of {len(body_rows)}')
            elif kind == 'para':
                # a short line after a table stays with it (the mapper shows it as the table's note)
                caption = ch['table'] and len(ch['paras']) < 2 and sum(nwords(p['text']) for p in ch['paras']) + nwords(b['text']) <= 30
                if (ch['table'] and not caption) or full(ch, b['level'] == 0):
                    chunks.append(ch)
                    ch = new()
                ch['paras'].append(b)
        chunks.append(ch)
        chunks = [c for c in chunks if c['paras'] or c['image'] or c['table'] or c['notes']]
        # notes alone at the end go with the previous chunk
        while len(chunks) > 1 and not (chunks[-1]['paras'] or chunks[-1]['image'] or chunks[-1]['table']):
            chunks[-2]['notes'] += chunks[-1]['notes']
            chunks[-2]['warn'] += chunks[-1]['warn']
            chunks.pop()
        if not chunks:
            chunks = [new()]
        def is_quote(c):
            return bool(c['paras']) and not c['image'] and not c['table'] and c['paras'][0]['text'].startswith(QUOTES) \
                and all(p['text'].startswith(QUOTES) or re.match(r'^[—–-]\s', p['text']) for p in c['paras'])
        numbered = [c for c in chunks if not is_quote(c)]
        n = len(numbered)
        for j, c in enumerate(chunks):
            shapes = []
            quote_only = is_quote(c)
            if quote_only:
                j = -1
            else:
                j = numbered.index(c)
            if head and quote_only:
                # the mapper makes quote slides only without a title: the heading becomes the label
                c['paras'] = [para(head)] + c['paras']
            elif head:
                t = head if n == 1 else f'{head} ({j + 1}/{n})'
                shapes.append(tshape([para(t)], 'title'))
            # a section heading keeps its short intro as one line (the mapper makes a section slide)
            if c['paras']:
                shapes.append(tshape(c['paras'], 'other'))
            if c['image']:
                im = dict(c['image'])
                im['pos'] = {'x': 0.5, 'y': 0.2, 'w': 0.45, 'h': 0.7}
                im['decorative'] = not im['alt']
                shapes.append(im)
            if c['table']:
                w_ = max(len(r) for r in c['table'])
                shapes.append({'kind': 'table', 'rows': [r + [''] * (w_ - len(r)) for r in c['table']], 'pos': None})
            warn = list(c['warn'])
            if n > 1 and j == 0 and len(chunks) > 1:
                warn.append(f'long part split into {n} slides: check where it was cut')
            slides.append({'shapes': shapes, 'notes': '\n'.join(c['notes']), 'warn': warn,
                           'section': bool(is_section)})
    for n, s in enumerate(slides, 1):
        s.update(index=n, hidden=False, layout='DOC')
    return slides, title


def extract_doc(path, out_dir):
    media = os.path.join(out_dir, 'media')
    ext = os.path.splitext(path)[1].lower()
    if ext == '.docx':
        blocks, core_title = docx_blocks(path, media)
    elif ext in ('.md', '.markdown', '.txt', '.text'):
        blocks, core_title = text_blocks(path, media)
    elif ext == '.pdf':
        from pdf_extract import extract_pdf
        return extract_pdf(path, out_dir)
    else:
        raise ValueError(f'unsupported document type: {ext}')
    name = os.path.splitext(os.path.basename(path))[0].replace('_', ' ').replace('-', ' ').strip()
    slides, title = to_slides(blocks, core_title or name[:1].upper() + name[1:])
    data = {'source': os.path.basename(path), 'title': title, 'aspect': 1.778, 'kind': 'document', 'slides': slides}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'extracted.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    d = extract_doc(sys.argv[1], sys.argv[2])
    print(f'{len(d["slides"])} slides -> {sys.argv[2]}/extracted.json')
