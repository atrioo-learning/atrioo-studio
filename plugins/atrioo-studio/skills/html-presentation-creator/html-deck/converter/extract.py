#!/usr/bin/env python3
"""Read a .pptx (no AI, standard library only) and describe its content as JSON.

    python3 converter/extract.py deck.pptx out_dir/     -> out_dir/extracted.json + out_dir/media/*

A .pptx is a zip of XML parts. For every visible slide, in presentation order, this collects:
- text shapes with role (title, subtitle, body, other), position and paragraphs (text, inline-HTML, level, bullet, bold, size)
- pictures (exported to media/, with alt text), tables (cell text), charts (categories and values), and anything else
  as "unsupported" (SmartArt, video)
- speaker notes
Positions are fractions of the slide size (0-1) so the mapper can reason about layout.
Placeholders without their own position inherit it from the slide layout, then the master.
"""
import json
import os
import posixpath
import re
import sys
import zipfile
from html import escape
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import brand  # noqa: E402

NS = {
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
}
R_ID = '{%s}id' % NS['r']
R_EMBED = '{%s}embed' % NS['r']
R_LINK = '{%s}link' % NS['r']
VIDEO_HOST = re.compile(r'^https?://([a-z0-9-]+\.)*(youtube\.com|youtu\.be|youtube-nocookie\.com|vimeo\.com)/', re.I)
TITLE_TYPES = {'title', 'ctrTitle'}
SKIP_PH = {'dt', 'ftr', 'sldNum', 'hdr', 'sldImg'}


class Pptx:
    def __init__(self, path):
        self.z = zipfile.ZipFile(path)
        self.names = set(self.z.namelist())
        self._xml, self._rels = {}, {}

    def xml(self, part):
        if part not in self._xml:
            self._xml[part] = ET.fromstring(self.z.read(part)) if part in self.names else None
        return self._xml[part]

    def rels(self, part):
        """{rId: (type, absolute target part)} for a part."""
        if part not in self._rels:
            d, b = posixpath.split(part)
            rp = posixpath.join(d, '_rels', b + '.rels')
            out = {}
            root = self.xml(rp)
            if root is not None:
                for r in root.findall('rel:Relationship', NS):
                    tgt = r.get('Target')
                    if r.get('TargetMode') != 'External':
                        # relative to the part, or absolute from the package root ("/ppt/charts/chart1.xml")
                        tgt = tgt.lstrip('/') if tgt.startswith('/') else posixpath.normpath(posixpath.join(d, tgt))
                    out[r.get('Id')] = (r.get('Type').rsplit('/', 1)[-1], tgt)
            self._rels[part] = out
        return self._rels[part]

    def rel_of_type(self, part, typ):
        for t, tgt in self.rels(part).values():
            if t == typ:
                return tgt
        return None


def ph_info(sp):
    ph = sp.find('.//p:nvPr/p:ph', NS)
    if ph is None:
        return None
    return {'type': ph.get('type', 'body' if ph.get('idx') else 'obj'), 'idx': ph.get('idx')}


def xfrm(sp):
    x = sp.find('./p:spPr/a:xfrm', NS)
    if x is None:
        x = sp.find('./p:xfrm', NS)  # graphicFrame
    if x is None:
        return None
    off, ext = x.find('a:off', NS), x.find('a:ext', NS)
    if off is None or ext is None:
        return None
    return [int(off.get('x')), int(off.get('y')), int(ext.get('cx')), int(ext.get('cy'))]


def inherited_xfrm(pp, layout, ph):
    """Position of a placeholder defined only in the layout or master."""
    for part in (layout, pp.rel_of_type(layout, 'slideMaster') if layout else None):
        root = pp.xml(part) if part else None
        if root is None:
            continue
        for sp in root.iter('{%s}sp' % NS['p']):
            info = ph_info(sp)
            if not info:
                continue
            same_idx = ph['idx'] is not None and info['idx'] == ph['idx']
            same_type = info['type'] == ph['type'] or (info['type'] in TITLE_TYPES and ph['type'] in TITLE_TYPES)
            if same_idx or (ph['idx'] is None and same_type):
                x = xfrm(sp)
                if x:
                    return x
    return None


def run_text(r):
    t = r.find('a:t', NS)
    return t.text or '' if t is not None else ''


def link_of(node, rels):
    """The web or mail address a run links to, or None."""
    h = node.find('a:rPr/a:hlinkClick', NS)
    rid = h.get(R_ID) if h is not None else None
    url = rels.get(rid, (None, None))[1] if rid and rels else None
    return url if url and re.match(r'(https?://|mailto:)[^\s"<>]+$', url) else None


def shape_link(el, rels):
    """The web address a whole shape or picture links to (Insert > Link on the shape), or None."""
    h = el.find('.//p:cNvPr/a:hlinkClick', NS)
    rid = h.get(R_ID) if h is not None else None
    url = rels.get(rid, (None, None))[1] if rid and rels else None
    return url if url and re.match(r'https?://[^\s"<>]+$', url) else None


def paragraphs(tx_body, is_body_ph, rels=None):
    out = []
    for p in tx_body.findall('a:p', NS):
        ppr = p.find('a:pPr', NS)
        lvl = int(ppr.get('lvl', 0)) if ppr is not None else 0
        has_char = ppr is not None and (ppr.find('a:buChar', NS) is not None or ppr.find('a:buAutoNum', NS) is not None)
        no_bullet = ppr is not None and ppr.find('a:buNone', NS) is not None
        numbered = ppr is not None and ppr.find('a:buAutoNum', NS) is not None
        parts, bold_all, ital_all, sizes, any_run = [], True, True, [], False
        for node in p:
            tag = node.tag.split('}')[1]
            if tag in ('r', 'fld'):
                txt = run_text(node)
                if not txt:
                    continue
                any_run = True
                rpr = node.find('a:rPr', NS)
                b = rpr is not None and rpr.get('b') == '1'
                i = rpr is not None and rpr.get('i') == '1'
                if rpr is not None and rpr.get('sz'):
                    sizes.append(int(rpr.get('sz')) / 100)
                bold_all = bold_all and b
                ital_all = ital_all and i
                parts.append((txt, b, i, link_of(node, rels)))
            elif tag == 'br':
                parts.append(('\n', False, False, None))
        text = ''.join(t for t, _, _, _ in parts).strip()
        if not text:
            continue
        html = ''
        for t, b, i, url in parts:
            seg = escape(t, quote=False).replace('\n', '<br>')
            if b and not bold_all and t.strip():
                seg = f'<b>{seg}</b>'
            if i and not ital_all and t.strip():
                seg = f'<i>{seg}</i>'
            if url and t.strip():
                seg = f'<a href="{escape(url)}">{seg}</a>'
            html += seg
        out.append({
            'text': text, 'html': html.strip(), 'level': lvl,
            'bullet': (has_char or (is_body_ph and not no_bullet)) and not text.endswith(':'),
            'numbered': numbered, 'bold': bold_all and any_run,
            'size': max(sizes) if sizes else None,
        })
    return out


def walk_shapes(pp, slide_part, layout, tree, out, media_dir, counter):
    for el in tree:
        tag = el.tag.split('}')[1]
        if tag == 'grpSp':
            walk_shapes(pp, slide_part, layout, el, out, media_dir, counter)
        elif tag == 'sp':
            info = ph_info(el)
            if info and info['type'] in SKIP_PH:
                continue
            tx = el.find('p:txBody', NS)
            if tx is None:
                continue
            pos = xfrm(el) or (inherited_xfrm(pp, layout, info) if info else None)
            role = 'other'
            if info:
                role = {'title': 'title', 'ctrTitle': 'title', 'subTitle': 'subtitle'}.get(info['type'], 'body')
            paras = paragraphs(tx, role == 'body', pp.rels(slide_part))
            link = shape_link(el, pp.rels(slide_part))
            if link and paras and not any('<a ' in p['html'] for p in paras):   # the whole box is a link: keep it on its text
                for p in paras:
                    p['html'] = f'<a href="{escape(link)}">{p["html"]}</a>'
            if paras:
                name = el.find('.//p:cNvPr', NS)
                out.append({'kind': 'text', 'role': role, 'name': name.get('name') if name is not None else '', 'pos': pos, 'paragraphs': paras})
        elif tag == 'pic':
            rels = pp.rels(slide_part)
            vf = el.find('p:nvPicPr/p:nvPr/a:videoFile', NS)
            vurl = rels.get(vf.get(R_LINK), (None, None))[1] if vf is not None and vf.get(R_LINK) else None
            link = shape_link(el, rels)
            cnv0 = el.find('.//p:cNvPr', NS)
            name0 = ((cnv0.get('title') or cnv0.get('descr') or '') if cnv0 is not None else '').strip()
            if vurl and re.match(r'https?://[^\s"<>]+$', vurl) or (link and VIDEO_HOST.match(link)):
                # an online video (Insert > Video > Online) or a picture linking to one: a video, not its poster image
                out.append({'kind': 'video', 'url': vurl if vurl and vurl.startswith('http') else link, 'pos': xfrm(el),
                            'alt': '' if FILE_NAME.match(name0) else name0})
                continue
            blip = el.find('.//a:blip', NS)
            rid = blip.get(R_EMBED) if blip is not None else None
            if not rid and blip is not None:     # an SVG with no PNG copy (Insert > Icons, or a pasted SVG)
                svg = blip.find('.//{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip')
                rid = svg.get(R_EMBED) if svg is not None else None
            target = pp.rels(slide_part).get(rid, (None, None))[1] if rid else None
            cnv = el.find('.//p:cNvPr', NS)
            alt = (cnv.get('descr') or '').strip() if cnv is not None else ''
            if FILE_NAME.match(alt):
                alt = ''        # a file name written by the exporting tool, not a description
            if target and target in pp.names:
                counter[0] += 1
                ext = os.path.splitext(target)[1].lower() or '.bin'
                fname = f'img{counter[0]:03d}{ext}'
                os.makedirs(media_dir, exist_ok=True)
                with open(os.path.join(media_dir, fname), 'wb') as f:
                    f.write(pp.z.read(target))
                out.append({'kind': 'image', 'file': 'media/' + fname, 'alt': alt, 'pos': xfrm(el),
                            'format': ext[1:], 'decorative': not alt, 'link': link})
        elif tag == 'graphicFrame':
            tbl = el.find('.//a:tbl', NS)
            if tbl is not None:
                rows = []
                for tr in tbl.findall('a:tr', NS):
                    rows.append([' '.join(p['text'] for p in paragraphs(tc.find('a:txBody', NS), False)) if tc.find('a:txBody', NS) is not None else ''
                                 for tc in tr.findall('a:tc', NS)])
                out.append({'kind': 'table', 'rows': rows, 'pos': xfrm(el)})
            else:
                uri = el.find('.//a:graphicData', NS)
                kind = (uri.get('uri') or '').rsplit('/', 1)[-1] if uri is not None else 'unknown'
                data = chart_data(pp, slide_part, el) if kind == 'chart' else None
                paras = smartart_paragraphs(pp, slide_part, el) if kind == 'diagram' else None
                if data:
                    out.append(dict(data, kind='chart', pos=xfrm(el)))
                elif paras:     # a SmartArt: its text as a list (level 0 = the shapes, level 1 = the text inside them)
                    out.append({'kind': 'text', 'role': 'body', 'name': 'SmartArt', 'pos': xfrm(el), 'paragraphs': paras,
                                'smartart': True})
                else:
                    out.append({'kind': 'unsupported', 'what': kind, 'pos': xfrm(el)})
        elif tag in ('cxnSp',):
            continue


FILE_NAME = re.compile(r'^[\w ()\-.]+\.(png|jpe?g|gif|svg|bmp|tiff?|emf|wmf|webp)$', re.I)
C_NS = 'http://schemas.openxmlformats.org/drawingml/2006/chart'


def chart_data(pp, slide_part, frame):
    """A chart's title, categories and series from its cached values: {'title', 'labels', 'series': [{'name', 'values'}]}."""
    ref = frame.find('.//{%s}chart' % C_NS)
    rid = ref.get(R_ID) if ref is not None else None
    part = pp.rels(slide_part).get(rid, (None, None))[1] if rid else None
    root = pp.xml(part) if part else None
    if root is None:
        return None
    c = lambda tag: '{%s}%s' % (C_NS, tag)

    def pts(node):
        if node is None:
            return []
        vals = {}
        for pt in node.iter(c('pt')):
            v = pt.find(c('v'))
            vals[int(pt.get('idx', len(vals)))] = (v.text or '') if v is not None else ''
        return [vals[k] for k in sorted(vals)]
    title = ' '.join(t.text or '' for t in root.findall('.//%s//{%s}t' % (c('title'), NS['a']))).strip()
    labels, series = [], []
    for ser in root.iter(c('ser')):
        name = pts(ser.find(c('tx')))
        labels = labels or pts(ser.find(c('cat')))
        vals = pts(ser.find(c('val'))) or pts(ser.find(c('yVal')))
        if vals:
            series.append({'name': name[0] if name else '', 'values': vals})
    if not series:
        return None
    return {'title': title, 'labels': labels or [str(i + 1) for i in range(len(series[0]['values']))], 'series': series}


def notes_text(pp, slide_part):
    npart = pp.rel_of_type(slide_part, 'notesSlide')
    root = pp.xml(npart) if npart else None
    if root is None:
        return ''
    lines = []
    for sp in root.iter('{%s}sp' % NS['p']):
        info = ph_info(sp)
        if not info or info['type'] != 'body':
            continue
        tx = sp.find('p:txBody', NS)
        for p in (paragraphs(tx, False) if tx is not None else []):
            lines.extend(x.strip() for x in p['text'].split('\n') if x.strip())
    return '\n'.join(lines)


DGM = 'http://schemas.openxmlformats.org/drawingml/2006/diagram'


def smartart_paragraphs(pp, slide_part, frame):
    """The text of a SmartArt, in the order of its diagram tree: one paragraph per line, the level
    from the depth in the tree. None when it has no text."""
    ids = frame.find('.//{%s}relIds' % DGM)
    target = pp.rels(slide_part).get(ids.get('{%s}dm' % NS['r']) if ids is not None else None, (None, None))[1]
    root = pp.xml(target) if target in pp.names else None
    if root is None:
        return None
    pts, text = {}, {}
    for pt in root.iter('{%s}pt' % DGM):
        typ = pt.get('type', 'node')
        pts[pt.get('modelId')] = typ
        if typ in ('node', 'asst'):
            t = pt.find('{%s}t' % DGM)
            text[pt.get('modelId')] = [x for x in (paragraphs(t, True) if t is not None else []) if x['text'].strip()]
    kids = {}
    for c in root.iter('{%s}cxn' % DGM):
        if c.get('type', 'parOf') == 'parOf':
            kids.setdefault(c.get('srcId'), []).append((int(c.get('srcOrd') or 0), c.get('destId')))
    out = []

    def walk(mid, depth):
        for _, k in sorted(kids.get(mid, [])):
            if pts.get(k) in ('node', 'asst'):
                for x in text.get(k, []):
                    out.append(dict(x, level=min(depth + x['level'], 2), bullet=True))
                walk(k, depth + 1)
    for mid, typ in pts.items():
        if typ == 'doc':
            walk(mid, 0)
    return out or None


URL_LIKE = re.compile(r'^(https?://|www\.)\S+$', re.I)


def layout_shapes(pp, layout, lroot, W, H, media_dir, cache):
    """What the slide layout itself draws on every slide that uses it: text that is not a placeholder (a fixed
    heading such as "Key Takeaways", a list) and its biggest photo. Designed templates often keep content there."""
    if layout in cache:
        return cache[layout]
    texts, photo = [], None
    tree = lroot.find('p:cSld/p:spTree', NS)
    for el in (tree.iter('{%s}sp' % NS['p']) if tree is not None else []):
        tx = el.find('p:txBody', NS)
        if ph_info(el) or tx is None:
            continue
        paras = [x for x in paragraphs(tx, False, pp.rels(layout)) if x['text'].strip()]
        pos = xfrm(el)
        if not paras or (pos and pos[1] > 0.9 * H) or all(URL_LIKE.match(x['text'].strip()) for x in paras):
            continue      # a footer or a web address
        texts.append({'kind': 'text', 'role': 'other', 'name': 'layout', 'pos': pos, 'paragraphs': paras, 'fromLayout': True})
    for el in (tree.iter('{%s}pic' % NS['p']) if tree is not None else []):
        pos, blip = xfrm(el), el.find('.//a:blip', NS)
        if ph_info(el) or not pos or blip is None or not blip.get(R_EMBED):
            continue
        target = pp.rels(layout).get(blip.get(R_EMBED), (None, None))[1]
        ext = os.path.splitext(target or '')[1].lower()
        if target in pp.names and ext in ('.jpg', '.jpeg', '.png') and pos[2] * pos[3] >= 0.12 * W * H \
                and (photo is None or pos[2] * pos[3] > photo[0][2] * photo[0][3]):
            photo = (pos, target, ext)
    img = None
    if photo:
        os.makedirs(media_dir, exist_ok=True)
        fname = 'layout-' + os.path.splitext(os.path.basename(photo[1]))[0] + photo[2]
        with open(os.path.join(media_dir, fname), 'wb') as f:
            f.write(pp.z.read(photo[1]))
        img = {'kind': 'image', 'file': 'media/' + fname, 'alt': '', 'pos': photo[0], 'format': photo[2][1:],
               'decorative': True, 'link': None, 'fromLayout': True}
    cache[layout] = (texts, img)
    return cache[layout]


def layout_photo(pp, layout, lroot, W, H, media_dir):
    """The big photo that the slide layout itself shows (a cover template often keeps it there, not on the slide)."""
    best = None
    for el in lroot.iter('{%s}pic' % NS['p']):
        pos, blip = xfrm(el), el.find('.//a:blip', NS)
        target = pp.rels(layout).get(blip.get(R_EMBED), (None, None))[1] if blip is not None and blip.get(R_EMBED) else None
        ext = os.path.splitext(target or '')[1].lower()
        if pos and target in pp.names and ext in ('.jpg', '.jpeg', '.png') and pos[2] * pos[3] >= 0.2 * W * H \
                and (best is None or pos[2] * pos[3] > best[0][2] * best[0][3]):
            best = (pos, target, ext)
    if not best:
        return None
    os.makedirs(media_dir, exist_ok=True)
    fname = 'cover-photo' + best[2]
    with open(os.path.join(media_dir, fname), 'wb') as f:
        f.write(pp.z.read(best[1]))
    x, y, w, h = best[0]
    return {'file': 'media/' + fname, 'pos': {'x': round(x / W, 3), 'y': round(y / H, 3), 'w': round(w / W, 3), 'h': round(h / H, 3)}}


def extract(pptx_path, out_dir):
    pp = Pptx(pptx_path)
    pres = 'ppt/presentation.xml'
    root = pp.xml(pres)
    size = root.find('p:sldSz', NS)
    W, H = int(size.get('cx')), int(size.get('cy'))
    rels = pp.rels(pres)
    media_dir = os.path.join(out_dir, 'media')
    counter, slides, lcache = [0], [], {}
    for n, sid in enumerate(root.findall('p:sldIdLst/p:sldId', NS), 1):
        part = rels[sid.get(R_ID)][1]
        sroot = pp.xml(part)
        layout = pp.rel_of_type(part, 'slideLayout')
        lroot = pp.xml(layout) if layout else None
        lname = lroot.find('p:cSld', NS).get('name', '') if lroot is not None else ''
        shapes = []
        walk_shapes(pp, part, layout, sroot.find('p:cSld/p:spTree', NS), shapes, media_dir, counter)
        if lroot is not None and n > 1 and sroot.find('p:cSld', NS) is not None and sroot.get('showMasterSp') != '0':
            ltexts, lphoto = layout_shapes(pp, layout, lroot, W, H, media_dir, lcache)
            big_own = any(s['kind'] == 'image' and s.get('pos') and s['pos'][2] * s['pos'][3] >= 0.06 * W * H for s in shapes)
            shapes = [dict(t, paragraphs=[dict(x) for x in t['paragraphs']]) for t in ltexts] + shapes
            if lphoto and not big_own:
                shapes.append(dict(lphoto))
        for s in shapes:  # positions as fractions
            if s.get('pos'):
                x, y, w, h = s['pos']
                s['pos'] = {'x': round(x / W, 3), 'y': round(y / H, 3), 'w': round(w / W, 3), 'h': round(h / H, 3)}
        slide = {'index': n, 'hidden': sroot.get('show') == '0', 'layout': lname, 'shapes': shapes, 'notes': notes_text(pp, part)}
        if n == 1 and lroot is not None:
            photo = layout_photo(pp, layout, lroot, W, H, media_dir)
            if photo:
                slide['layoutPhoto'] = photo
        slides.append(slide)
    core = pp.xml('docProps/core.xml')
    title = ''
    if core is not None:
        t = core.find('{http://purl.org/dc/elements/1.1/}title')
        title = (t.text or '').strip() if t is not None else ''
    data = {'source': os.path.basename(pptx_path), 'title': title, 'aspect': round(W / H, 3), 'slides': slides,
            'brand': brand.read(pptx_path, media_dir)}   # theme colours, fonts and master logo (None: plain Office)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'extracted.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    d = extract(sys.argv[1], sys.argv[2])
    kinds = {}
    for s in d['slides']:
        for sh in s['shapes']:
            kinds[sh['kind']] = kinds.get(sh['kind'], 0) + 1
    print(f'{len(d["slides"])} slides · {kinds} -> {sys.argv[2]}/extracted.json')
