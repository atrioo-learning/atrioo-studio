#!/usr/bin/env python3
"""Rule-based mapping: extracted.json (from extract.py) -> course.json with generic slide types. No AI.

This is the deterministic baseline of the converter: it keeps every piece of content, puts it in the
closest generic type (cover, section, bullets, image-text, columns, quote, table; charts become tables) and lists in a report
what a person or the AI step should improve (activity candidates, missing alt text, unsupported objects).
"""
import os
import re
import sys
from html import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brand  # noqa: E402

QUOTE_OPEN = ('“', '"', '«', '„', '‘')
OPTION = re.compile(r'^\s*([A-Da-d]|[1-4])[\)\.:]\s+')
MAX_BULLETS = 8
ICON_AREA = 0.03      # a picture smaller than this share of the slide is an icon or a logo


def plain(s):
    return re.sub(r'<[^>]+>', '', s)


def words(s):
    return len(plain(s).split())


def join_sentences(htmls):
    """Paragraphs -> one line; a full stop between two sentences when the first one has none."""
    out = ''
    for h in htmls:
        last = plain(out).rstrip()
        if out and len(last.split()) > 3 and not re.search(r'[.!?:;…»”"]$', last):   # not after a figure like "× 10"
            out += '.'
        out += (' ' if out else '') + h
    return out


def label_of(text, n):
    t = plain(text).strip() or f'Slide {n}'
    return t if len(t) <= 42 else t[:40].rsplit(' ', 1)[0] + '…'


class Mapper:
    def __init__(self, extracted):
        self.x = extracted
        self.report = []        # (slide number, source summary, type, [notes])
        self.section_no = 0

    # ---------------------------------------------------------- helpers
    def find_title(self, shapes):
        """Title placeholder, else the biggest short text near the top."""
        for s in shapes:
            if s['kind'] == 'text' and s['role'] == 'title':
                return s
        cands = [s for s in shapes if s['kind'] == 'text' and s['role'] != 'subtitle' and len(s['paragraphs']) == 1
                 and words(s['paragraphs'][0]['text']) <= 14 and (s.get('pos') or {}).get('y', 1) < 0.35
                 and not s['paragraphs'][0]['text'].startswith(QUOTE_OPEN)]
        if not cands:
            return None
        return max(cands, key=lambda s: (s['paragraphs'][0].get('size') or 0, -(s.get('pos') or {}).get('y', 0)))

    @staticmethod
    def to_bullets(paras):
        """Paragraphs -> bullet items with one sub-level (deeper levels are flattened into it)."""
        items = []
        for p in paras:
            if p['level'] > 0 and items:
                last = items[-1]
                if isinstance(last, str):
                    last = items[-1] = {'text': last, 'sub': []}
                last['sub'].append(p['html'])
            else:
                items.append(p['html'])
        return items

    @staticmethod
    def area(s):
        pos = s.get('pos') or {}
        return pos.get('w', 1) * pos.get('h', 1)

    @staticmethod
    def overlap_x(a, b):
        """Share of the narrower box's width that the two boxes share horizontally."""
        pa, pb = a['pos'], b['pos']
        inter = min(pa['x'] + pa['w'], pb['x'] + pb['w']) - max(pa['x'], pb['x'])
        return inter / max(min(pa['w'], pb['w']), 0.001)

    def decoration(self, shapes):
        """Icons and logos (small pictures), the wordmark next to a logo and step numbers drawn in circles:
        left out, they are design, not content. Returns (shapes kept, whether step numbers were found)."""
        icons = [s for s in shapes if s['kind'] == 'image' and self.area(s) < ICON_AREA]
        keep = [s for s in shapes if s not in icons]
        for ic in icons:
            alt = (ic.get('alt') or '').lower()
            keep = [s for s in keep if not (alt and s['kind'] == 'text' and len(s['paragraphs']) == 1
                                            and words(s['paragraphs'][0]['text']) <= 3
                                            and s['paragraphs'][0]['text'].lower() in alt)]
        steps = False
        texts = [s for s in keep if s['kind'] == 'text' and s.get('pos')]
        for s in texts:
            if len(s['paragraphs']) == 1 and re.fullmatch(r'\d{1,2}[.)]?', s['paragraphs'][0]['text'].strip()):
                a = s['pos']
                if any(t is not s and a['x'] + a['w'] - 0.01 <= t['pos']['x'] <= a['x'] + a['w'] + 0.1
                       and t['pos']['y'] < a['y'] + a['h'] and a['y'] < t['pos']['y'] + t['pos']['h'] for t in texts):
                    keep.remove(s)
                    steps = True
        return keep, steps

    @staticmethod
    def heading_like(box, nxt=None):
        if len(box['paragraphs']) != 1 or words(box['paragraphs'][0]['text']) > 8:
            return False
        p = box['paragraphs'][0]
        size, nsize = p.get('size') or 0, (nxt['paragraphs'][0].get('size') or 0) if nxt else 0
        return p['bold'] or (size and nsize and size >= nsize * 1.15)

    def columns_of(self, texts):
        """Text boxes laid out as 2-4 columns or cards -> (columns, note) or None. Boxes as wide as the slide
        are a note line; boxes in one column are split into cards at each heading-like box."""
        cand = [t for t in texts if t.get('pos')]
        wide = [t for t in cand if t['pos']['w'] > 0.6]
        narrow = sorted([t for t in cand if t not in wide], key=lambda t: t['pos']['x'])
        clusters = []
        for t in narrow:
            for c in clusters:
                if any(self.overlap_x(t, o) > 0.5 for o in c):
                    c.append(t)
                    break
            else:
                clusters.append([t])
        if not 2 <= len(clusters) <= 4 or len(wide) > 2:
            return None
        note_words = sum(words(p['text']) for t in wide for p in t['paragraphs'])
        if note_words > 35 or any(sum(len(t['paragraphs']) for t in c) < 2 for c in clusters):
            return None
        tops = [min(t['pos']['y'] for t in c) for c in clusters]
        if max(tops) - min(tops) > 0.18:
            return None
        cols = []
        for c in clusters:
            c.sort(key=lambda t: t['pos']['y'])
            cards = []
            for k, t in enumerate(c):
                if not cards or (self.heading_like(t, c[k + 1] if k + 1 < len(c) else None) and cards[-1]['body']):
                    cards.append({'head': None, 'body': []})
                if cards[-1]['head'] is None and not cards[-1]['body'] and self.heading_like(t, c[k + 1] if k + 1 < len(c) else None):
                    cards[-1]['head'] = t['paragraphs'][0]['html']
                else:
                    cards[-1]['body'].extend(t['paragraphs'])
            col = {}
            if len(cards) == 1:
                card = cards[0]
                ps = card['body']
                if card['head']:
                    col['heading'] = card['head']
                elif len(ps) > 1 and (ps[0]['bold'] or (not ps[0]['bullet'] and words(ps[0]['text']) <= 6)):
                    col['heading'], ps = ps[0]['html'], ps[1:]     # the heading is the first line of the box
                plain_ps = [p['html'] for p in ps if not p['bullet']]
                bul = [p for p in ps if p['bullet']]
                if plain_ps:
                    col['paragraphs'] = plain_ps
                if bul:
                    col['bullets'] = self.to_bullets(bul)
            else:
                col['bullets'] = [(f'<b>{cd["head"]}</b>: ' if cd['head'] else '') + ' '.join(p['html'] for p in cd['body'])
                                  for cd in cards]
            cols.append(col)
        note = join_sentences([p['html'] for t in sorted(wide, key=lambda t: t['pos']['y']) for p in t['paragraphs']])
        return cols, note

    @staticmethod
    def pair_heads(texts):
        """Bold short box + the box right under it -> one paragraph "<b>head</b>: text" (steps, cards)."""
        out, skip = [], set()
        for i, t in enumerate(texts):
            if i in skip:
                continue
            nxt = texts[i + 1] if i + 1 < len(texts) else None
            if nxt and t.get('pos') and nxt.get('pos') and len(t['paragraphs']) == 1 and t['paragraphs'][0]['bold'] \
                    and words(t['paragraphs'][0]['text']) <= 8 and not nxt['paragraphs'][0]['bold'] \
                    and abs(nxt['pos']['x'] - t['pos']['x']) < 0.02 and 0 <= nxt['pos']['y'] - t['pos']['y'] < 0.15:
                head = t['paragraphs'][0]
                body = ' '.join(p['html'] for p in nxt['paragraphs'])
                out.append(dict(head, html=f'<b>{head["html"]}</b>: {body}', text=head['text'] + ': ' + body, bold=False))
                skip.add(i + 1)
            else:
                out.extend(t['paragraphs'])
        return out

    @staticmethod
    def split_lines(paras):
        """A paragraph made of short lines (Shift+Enter between them) -> one paragraph per line."""
        out = []
        for p in paras:
            lines = [x for x in re.split(r'<br\s*/?>|\n', p['html']) if plain(x).strip()]
            if len(lines) > 1 and all(words(plain(x)) <= 14 for x in lines):
                out.extend(dict(p, html=x.strip(), text=plain(x).strip()) for x in lines)
            else:
                out.append(p)
        return out

    @staticmethod
    def list_like(paras):
        """Two to eight short lines written without bullets: still a list, not prose."""
        return 2 <= len(paras) <= 8 and all(words(p['text']) <= 14 and '<br' not in p['html'] for p in paras)

    @staticmethod
    def notes(text):
        lines = [escape(x, quote=False) for x in text.split('\n') if x.strip()]
        return {'text': lines} if lines else None

    # ---------------------------------------------------------- one slide
    def map_slide(self, sl, n, first):
        shapes = [s for s in sl['shapes'] if not (s['kind'] == 'text' and not s['paragraphs'])]
        shapes, steps = self.decoration(shapes)
        warn = []
        for s in shapes:
            if s['kind'] == 'unsupported':
                warn.append(f'object not converted ({s["what"]}): rebuild it as an image or a table')
        title_sh = self.find_title(shapes)
        title = escape(title_sh['paragraphs'][0]['text'], quote=False) if title_sh else ''
        rest = [s for s in shapes if s is not title_sh and s['kind'] != 'unsupported']
        texts = [s for s in rest if s['kind'] == 'text']
        images = [s for s in rest if s['kind'] == 'image']
        tables = [s for s in rest if s['kind'] == 'table']
        charts = [s for s in rest if s['kind'] == 'chart']
        videos = [s for s in rest if s['kind'] == 'video']
        paras = [p for s in texts for p in s['paragraphs']]
        out = {'label': label_of(title or (paras[0]['text'] if paras else ''), n)}
        nt = self.notes(sl['notes'])
        if nt:
            out['notes'] = nt
        else:
            warn.append('no speaker notes: add trainer instructions')

        def done(typ, **kw):
            r = {'type': typ, 'label': out['label']}
            r.update(kw)
            if 'notes' in out:
                r['notes'] = out['notes']
            return r

        # 1 cover: first slide, a title and little else
        # (a first slide that is already a list of three or more points is content, not a cover)
        small = all((im.get('pos') or {}).get('w', 1) * (im.get('pos') or {}).get('h', 1) < 0.06 for im in images)   # logos
        # later covers: one file with several sessions repeats the cover (same layout as slide 1, or a layout
        # named like a title slide) with each session's title; its photo is the cover photo
        lay = re.sub(r'^\d+_', '', (sl.get('layout') or '').strip())     # PowerPoint copies a layout as 2_Title, 3_Title...
        again = not first and lay and lay != 'PDF' and self.x.get('kind') != 'document' and not tables and not videos and not charts and texts and \
            (lay == getattr(self, 'cover_layout', None) or re.search(r'(?i)^(title slide|title|portada|diapositiva de t[ií]tulo|cover)$', lay)) and \
            (not small or re.search(r'(?i)\b(unit|session|module|part|day|lesson|unidad|sesi[oó]n|m[oó]dulo|parte|d[ií]a)\s*\d', ' '.join(p['text'] for p in paras)))
        if (first and small and title or again) and not tables and not videos and sum(words(p['text']) for p in paras) <= 25 \
                and sum(1 for p in paras if p.get('bullet')) < 3 and (title or again):
            if again and not title:      # no title placeholder: the top text box is the title
                top = min(texts, key=lambda s: (s.get('pos') or {}).get('y', 1))
                title = ' '.join(p['text'] for p in top['paragraphs']).strip()
                texts = [s for s in texts if s is not top]
            sub = next((s for s in texts if s['role'] == 'subtitle'), None) or next((s for s in texts if s['role'] == 'body'), None) \
                or (max(texts, key=lambda s: max(p.get('size') or 0 for p in s['paragraphs'])) if texts else None)
            ws = plain(title).split()
            k = max(1, -(-len(ws) // 3))  # up to 3 lines
            lines = [' '.join(ws[i:i + k]) for i in range(0, len(ws), k)]
            parts = [x.strip() for x in re.split(r'(?<=[,:;])\s+', plain(title)) if x.strip()]
            if 2 <= len(parts) <= 3 and all(len(x.split()) <= 4 for x in parts):   # a short title with a comma breaks there
                lines = parts
            r = done('cover', titleWords=lines)
            if sub:
                r['subtitle'] = ' '.join(p['html'] for p in sub['paragraphs'])
            if sl.get('layoutPhoto'):     # the photo of the original cover, kept in its layout
                r['image'] = sl['layoutPhoto']['file']
            big = [im for im in images if (im.get('pos') or {}).get('w', 0) * (im.get('pos') or {}).get('h', 0) >= 0.06]
            if big:                       # a photo placed on the cover itself
                r['image'] = max(big, key=lambda i: i['pos']['w'] * i['pos']['h'])['file']
            if first:
                self.cover_layout = lay
            return r, warn

        # 1b slides every training deck has, recognised by their words or their layout's name
        alltext = plain(' '.join([title] + [p['text'] for p in paras])).strip()
        if not first and not videos and not tables:
            if re.fullmatch(r"(?i)(questions?|q\s*&\s*a|any questions)\s*\??", alltext) \
                    or (not alltext and re.search(r'(?i)question|q\s*&\s*a', sl.get('layout') or '')):
                r = done('section', title=title or 'Questions?')
                r['label'] = r['title'] = r['title'] if r['title'].rstrip().endswith('?') else r['title'].rstrip() + '?'
                return r, warn
            if re.fullmatch(r"(?i)(thank\s*you|thanks)( (very much|for (your|listening|joining|attending)[^.!]*))?[.!]*", alltext):
                return done('closing', big=[escape(alltext, quote=False)]), warn
            goal_title = re.search(r'(?i)^(in this (class|session|course|module|unit|lesson|workshop),? you will|'
                                   r'(learning )?(objectives|goals|outcomes)|by the end of (this|the))', plain(title))
            if goal_title and paras and len(paras) <= 8:
                items = [p['html'] for p in paras if p['text'].strip()]
                return done('objectives', title=title, items=items), warn

        # 2 video: an online video in the slide (or a picture linking to YouTube / Vimeo) becomes a video slide;
        # it opens inside the deck. Short text stays as its caption.
        if videos:
            v = max(videos, key=lambda i: (i.get('pos') or {}).get('w', 0) * (i.get('pos') or {}).get('h', 0))
            if len(videos) > 1:
                warn.append(f'{len(videos)} videos: only the largest was kept (the others: ' + ', '.join(x['url'] for x in videos if x is not v) + ')')
            r = done('video', url=v['url'])
            if title:
                r['title'] = title
            if v.get('alt'):
                r['playLabel'] = escape(v['alt'], quote=False)
            if paras:
                if sum(words(p['text']) for p in paras) <= 40:
                    r['caption'] = join_sentences([p['html'] for p in paras])
                else:
                    warn.append('text next to the video was left out: move it to the notes or to another slide')
            if images or tables or charts:
                warn.append('the slide also has images, tables or charts: only the video was kept')
            return r, warn

        # 2 chart: its data as a table, when the slide is mostly the chart
        for ch in charts:
            data = ', '.join(f'{l}: {v}' for l, v in zip(ch['labels'], ch['series'][0]['values']))
            if tables or sum(words(p['text']) for p in paras) > 40 or len(ch['labels']) > 8:
                warn.append(f'chart not converted: rebuild it as an image, a table or a poll ({ch["title"] or "data"}: {data})')
                continue
            multi = len(ch['series']) > 1
            header = [ch['title'] if not multi else ''] + [x['name'] or 'Valor' for x in ch['series']]
            if not multi and not header[0]:
                header = ['', ch['series'][0]['name'] or 'Valor']
            rows = [[l] + [x['values'][i] if i < len(x['values']) else '' for x in ch['series']] for i, l in enumerate(ch['labels'])]
            tables = [{'rows': [header] + rows}]
            warn.append('chart turned into a table: check it, or rebuild it as an image or a poll')
            break

        # 2 table
        if tables:
            rows = tables[0]['rows']
            w = max(len(r) for r in rows)
            rows = [r + [''] * (w - len(r)) for r in rows]
            if len(tables) > 1:
                warn.append('several tables: only the first one was kept')
            if len(rows) - 1 > 8:
                warn.append(f'table has {len(rows) - 1} rows: only 8 kept, split it into several slides')
            cell = lambda c: escape(c, quote=False).replace('\n', '<br>')   # a line break inside a cell is kept
            r = done('table', title=title or 'Table', header=[cell(c) for c in rows[0]],
                     rows=[[cell(c) for c in row] for row in rows[1:9]])
            if paras:
                r['note'] = join_sentences([p['html'] for p in paras])
            return r, warn

        # 3 quote: text in quotation marks, no title placeholder
        q = next((p for p in paras if p['text'].startswith(QUOTE_OPEN)), None)
        attribution = lambda p: re.match(r'^[—–-]\s*', p['text'])
        only_quote = q and all(p is q or attribution(p) for p in paras)     # a quote slide that also has a title
        if q and (not (title_sh and title_sh['role'] == 'title') or only_quote) and not images:
            r = done('quote', text=q['html'])
            who = next((p for p in paras if p is not q and re.match(r'^[—–-]\s*', p['text'])), None)
            if who:
                parts = re.sub(r'^[—–-]\s*', '', who['text']).split(',', 1)
                r['author'] = escape(parts[0].strip(), quote=False)
                if len(parts) > 1:
                    r['role'] = escape(parts[1].strip(), quote=False)
            return r, warn

        # 3b model: a SmartArt of 2-6 shapes, each with text inside (an acronym, steps, a framework).
        # Text boxes laid one under each shape (examples, one per part) go into the parts, left to right.
        sa = next((t for t in texts if t.get('smartart')), None)
        tops = [k for k, p in enumerate(sa['paragraphs']) if p['level'] == 0] if sa else []
        if sa and 2 <= len(tops) <= 6 and all(b - a > 1 for a, b in zip(tops, tops[1:] + [len(sa['paragraphs'])])):
            others = sorted([t for t in texts if t is not sa and t.get('pos')], key=lambda t: t['pos']['x'])
            extra = sum(words(p['text']) for t in texts if t is not sa for p in t['paragraphs'])
            if len(others) in (0, len(tops)) or extra <= 35:
                parts = []
                for a, b in zip(tops, tops[1:] + [len(sa['paragraphs'])]):
                    kids = [p['html'] for p in sa['paragraphs'][a + 1:b]]
                    part = {'name': sa['paragraphs'][a]['html'], 'points': kids[:4]}
                    if len(kids) > 4:
                        part['text'] = ' '.join(kids[4:])
                    parts.append(part)
                initials = ''.join(plain(x['name'])[:1] for x in parts)
                if initials.isalpha() and initials.isupper() and re.search(r'\b' + initials + r'\b', plain(title)):
                    for x in parts:
                        x['letter'] = plain(x['name'])[:1]
                r = done('model', title=title or out['label'], parts=parts)
                if others and len(others) == len(tops):
                    for x, t in zip(parts, others):
                        x['text'] = ' '.join(filter(None, [x.get('text'), join_sentences([p['html'] for p in t['paragraphs']])]))
                elif others:
                    r['note'] = join_sentences([p['html'] for t in others for p in t['paragraphs']])
                warn.append('SmartArt turned into a model: check the parts')
                return r, warn

        # 4 image (+ text)
        if images:
            img = max(images, key=lambda i: (i.get('pos') or {}).get('w', 0) * (i.get('pos') or {}).get('h', 0))
            if len(images) > 1:
                gone = [i['alt'] for i in images if i is not img and i.get('alt')]
                warn.append(f'{len(images)} images: only the largest was kept'
                            + (' (the others: ' + '; '.join(gone) + ')' if gone else ''))
            if img['format'] in ('emf', 'wmf'):
                warn.append(f'image {img["file"]} is {img["format"].upper()}: browsers cannot show it, export it as PNG')
            if not img['alt']:
                warn.append(f'image {img["file"]} has no alt text: describe it, or mark it decorative')
            r = done('image-text', title=title, image=img['file'], alt=escape(img['alt']),
                     fit='contain' if img['format'] in ('png', 'svg', 'gif') else 'cover')
            if img.get('link'):   # a picture that links to a page: the link goes under it, it opens inside the deck
                host = re.sub(r'^https?://(www\.)?', '', img['link']).split('/')[0]
                r['caption'] = f'<a href="{escape(img["link"])}">{escape(img["alt"] or host, quote=False)}</a>'
            if paras:
                r['imageSide'] = 'right' if (img.get('pos') or {}).get('x', 1) >= 0.35 else 'left'
                paras = self.split_lines(paras)
                if all(p['bullet'] for p in paras) or self.list_like(paras):
                    r['bullets'] = [b if isinstance(b, str) else b['text'] for b in self.to_bullets(paras)
                                    for b in ([b] + [x for x in (b.get('sub') or [])] if isinstance(b, dict) else [b])]
                else:
                    r['paragraphs'] = [p['html'] for p in paras]
            return r, warn

        # 5 columns: 2-4 columns or cards of text boxes side by side (an optional line across the slide is the note)
        cols = self.columns_of(texts)
        if cols:
            r = done('columns', title=title or out['label'], columns=cols[0])
            if cols[1]:
                r['note'] = cols[1]
            return r, warn

        # 6 section: a title and at most a short line
        # (not the last part of a long list cut in several, "(3/3)": one bullet left is still a list)
        if title and sum(words(p['text']) for p in paras) <= 15 and len(paras) <= 1 \
                and not (re.search(r'\(\d+/\d+\)$', re.sub(r'<[^>]+>', '', title)) and paras and paras[0].get('bullet')):
            self.section_no += 1
            r = done('section', title=title, number=f'{self.section_no:02d}')
            if paras:
                r['subtitle'] = paras[0]['html']
            return r, warn

        if not paras:
            warn.append('empty slide (no text, image or table): left as a section, check it')
            return done('section', title=title or out['label']), warn

        # 7 bullets (default)
        options = [p for p in paras if OPTION.match(p['text'])]
        if len(options) >= 2:
            warn.append('looks like a multiple-choice question: candidate for quiz (one correct answer), poll (opinion), flip-cards (consequence of each option) or branching')
        # labels inside a drawing (much smaller than the text, one or two words) are not points of the list
        body = max((p.get('size') or 0 for t in texts for p in t['paragraphs']), default=0)
        tiny = [t for t in texts if body and len(t['paragraphs']) == 1 and words(t['paragraphs'][0]['text']) <= 2
                and (t['paragraphs'][0].get('size') or body) <= body * 0.65]
        if tiny and len(tiny) < len(texts):
            warn.append('small labels left out: ' + ', '.join(t['paragraphs'][0]['text'] for t in tiny))
            texts = [t for t in texts if t not in tiny]
        # a line on its own under a list (or under numbered steps): the key message, not one more point
        key = None
        if texts:
            last = max(texts, key=lambda t: (t.get('pos') or {}).get('y', 0))
            others = [p for t in texts if t is not last for p in t['paragraphs']]
            is_list = sum(1 for p in others if p['bullet'] or p.get('numbered')) >= 2
            wide_after_steps = steps and (last.get('pos') or {}).get('w', 0) > 0.6 and len(texts) > 2
            if len(last['paragraphs']) == 1 and not last['paragraphs'][0]['bullet'] and (wide_after_steps or is_list) \
                    and all((t.get('pos') or {}).get('y', 0) < (last.get('pos') or {}).get('y', 0) for t in texts if t is not last):
                key = last['paragraphs'][0]['html']
                texts = [t for t in texts if t is not last]
        paras = self.pair_heads(texts)
        items = self.to_bullets(paras)
        r = done('bullets', title=title or out['label'])
        if key:
            r['key'] = key
        if len(items) > MAX_BULLETS:     # nothing is dropped: a long list goes in two columns
            half = (len(items) + 1) // 2
            warn.append(f'{len(items)} bullets: put in two columns, consider splitting the slide')
            r = done('columns', title=title or out['label'], columns=[{'bullets': items[:half]}, {'bullets': items[half:]}])
            if key:
                r['note'] = key
            return r, warn
        r['bullets'] = items
        if steps or (paras and all(p.get('numbered') for p in paras if p['level'] == 0)):
            r['numbered'] = True
        if sum(words(p['text']) for p in paras) > 90:
            warn.append('a lot of text: the font will shrink to fit; consider shortening or splitting')
        return r, warn

    # ---------------------------------------------------------- whole deck
    def course(self, cid, title=None, org='', lang='en'):
        slides, first = [], True
        for sl in self.x['slides']:
            if sl['hidden']:
                self.report.append((sl['index'], None, ['hidden slide: skipped']))
                continue
            s, warn = self.map_slide(sl, sl['index'], first)
            first = False
            slides.append(s)
            self.report.append((sl['index'], s['type'], warn))
        meta = self.x.get('title') or ''
        if re.fullmatch(r'(microsoft )?(powerpoint )?(presentation|presentaci[oó]n)( de powerpoint)?|untitled|sin t[ií]tulo|slide \d+', meta.strip(), re.I):
            meta = ''      # the default title Office writes, not the course's
        t = title or meta or (plain(' '.join(slides[0].get('titleWords', []))) if slides else '') or cid
        return {
            'id': cid, 'title': t, 'org': org, 'languages': [lang],
            'source': {'file': self.x['source'], 'converter': 'rules-0.1'},
            'theme': brand.course_theme(self.x.get('brand'), org),   # the original's look, or atrioo's
            'slides': slides,
        }

    def report_md(self, course):
        lines = [f'# Conversion report: {self.x["source"]}', '',
                 f'{len(course["slides"])} slides converted to generic types. Activity types are not created automatically:',
                 'the AI step (or a person) turns the candidates below into activities and adds `explain` for learners.', '',
                 '| # | Type | To review |', '|---|---|---|']
        for n, typ, warn in self.report:
            lines.append(f'| {n} | {typ or "—"} | {"<br>".join(warn) if warn else "OK"} |')
        if abs(self.x.get('aspect', 1.778) - 1.778) > 0.05:
            lines += ['', f'Source aspect ratio is {self.x["aspect"]}: the HTML deck is 16:9, check image crops.']
        return '\n'.join(lines) + '\n'
