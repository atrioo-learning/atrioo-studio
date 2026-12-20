"""The look of the original file: theme colours, theme fonts and the logo of the slide master.

read() takes a .pptx, .docx or .pdf and returns what it finds: the theme, completed with the colours and
fonts applied by hand on the slides or the page (corporate files often keep Office's theme and paint over it).
The original's look is always used, even the plain Office one; atrioo's look only where the file has none
(text, Markdown, a PDF without colour). course_theme() turns that into the "theme" of course.json, adjusted so text stays readable
on white (contrast at least 4.5:1, titles 7:1). Standard library only.
"""
import colorsys
from collections import Counter
import os
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile

A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
R_EMBED = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'
SLOTS = ('dk1', 'lt1', 'dk2', 'lt2', 'accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6')
# accent1 of Office's own themes (2007, 2013, 2023) and of LibreOffice: no brand behind them
OFFICE_ACCENT1 = {'4F81BD', '4472C4', '156082', '5B9BD5', '729FCF', '18A303'}
OFFICE_FONTS = {'Calibri', 'Calibri Light', 'Aptos', 'Aptos Display', 'Cambria', 'Arial', 'Times New Roman', ''}
LOGO_TYPES = {'.png': 'png', '.jpg': 'jpg', '.jpeg': 'jpg', '.gif': 'gif', '.svg': 'svg'}
ATRIOO = {'primary': '#3730A3', 'accent': '#4F46E5', 'highlight': '#F59E0B', 'surface': '#EEF2FF', 'ink': '#1E2328', 'ink2': '#4A5560'}


# ---------------------------------------------------------------- reading the package

def _rels(z, part):
    d, b = posixpath.split(part)
    rp = posixpath.join(d, '_rels', b + '.rels')
    if rp not in z.namelist():
        return {}
    out = {}
    for r in ET.fromstring(z.read(rp)).findall(REL + 'Relationship'):
        if r.get('TargetMode') == 'External':
            continue
        t = r.get('Target')
        t = t.lstrip('/') if t.startswith('/') else posixpath.normpath(posixpath.join(d, t))
        out[r.get('Id')] = (r.get('Type').rsplit('/', 1)[-1], t)
    return out


def _theme_part(z):
    names = z.namelist()
    if 'ppt/presentation.xml' in names:   # the theme of the first slide master
        for typ, tgt in _rels(z, 'ppt/presentation.xml').values():
            if typ == 'slideMaster':
                for t2, tgt2 in _rels(z, tgt).values():
                    if t2 == 'theme':
                        return tgt2, tgt
    for n in ('word/theme/theme1.xml', 'ppt/theme/theme1.xml'):
        if n in names:
            return n, None
    return None, None


def _colour(el):
    if el is None:
        return None
    for c in el:
        v = c.get('val') if c.tag == A + 'srgbClr' else c.get('lastClr') if c.tag == A + 'sysClr' else None
        if v and re.fullmatch(r'[0-9A-Fa-f]{6}', v):
            return v.upper()
    return None


def _used_parts(z):
    """Slide layouts and masters, each with the number of slides that use it (most used first)."""
    use = Counter()
    for typ, slide in _rels(z, 'ppt/presentation.xml').values():
        if typ != 'slide':
            continue
        for t, layout in _rels(z, slide).values():
            if t == 'slideLayout':
                use[layout] += 1
                for t2, master in _rels(z, layout).values():
                    if t2 == 'slideMaster':
                        use[master] += 1
    return use


def _logo(z, parts, media_dir, slide_w, slide_h):
    """The logo: a small picture near an edge of the masters and layouts the slides use.
    Many templates keep it on each layout rather than on the master; the picture on most slides wins, then the smallest."""
    seen = {}
    for part, weight in parts.items():
        if part not in z.namelist():
            continue
        root, rels, here = ET.fromstring(z.read(part)), _rels(z, part), set()
        for pic in root.iter(P + 'pic'):
            blip = pic.find('.//' + A + 'blip')
            xf = pic.find('.//' + A + 'xfrm')        # not './/a:ext': an a:extLst of the picture can come first
            off, ext = (xf.find(A + 'off'), xf.find(A + 'ext')) if xf is not None else (None, None)
            if blip is None or off is None or ext is None or blip.get(R_EMBED) not in rels:
                continue
            x, y, w, h = (int(off.get('x', 0)), int(off.get('y', 0)), int(ext.get('cx', 0)), int(ext.get('cy', 0)))
            if not (w and h) or w * h > 0.12 * slide_w * slide_h:      # backgrounds and big pictures are not logos
                continue
            edge = min(x, y, slide_w - x - w, slide_h - y - h) < 0.12 * min(slide_w, slide_h)
            target = rels[blip.get(R_EMBED)][1]
            kind = LOGO_TYPES.get(os.path.splitext(target)[1].lower())
            if edge and kind and target in z.namelist() and target not in here:
                here.add(target)
                n, area, _ = seen.get(target, (0, w * h, kind))
                seen[target] = (n + weight, min(area, w * h), kind)
    best = max(((n, -area, t, k) for t, (n, area, k) in seen.items()), default=None)
    best = best and (None, best[2], best[3])
    if not best:
        return None
    data = z.read(best[1])
    if len(data) > 1500000:
        return None
    os.makedirs(media_dir, exist_ok=True)
    name = 'brand-logo.' + best[2]
    with open(os.path.join(media_dir, name), 'wb') as f:
        f.write(data)
    return 'media/' + name


W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
# parts whose colours and fonts are applied by hand: slides, layouts and masters, or the Word body and styles
USAGE_PARTS = re.compile(r'^(ppt/(slides|slideLayouts|slideMasters)/[^/]+\.xml|word/(document|styles|header\d*|footer\d*)\.xml)$')
HEX = re.compile(r'[0-9A-Fa-f]{6}')


def _usage(z):
    """Colours and fonts set directly on shapes and text (not through the theme), most used first.
    Many corporate files keep Office's theme and paint everything by hand: this is where their look lives."""
    colors, fonts = Counter(), Counter()
    for n in z.namelist():
        if not USAGE_PARTS.match(n):
            continue
        weight = 3 if n.startswith(('ppt/slides/', 'word/document')) else 1
        try:
            root = ET.fromstring(z.read(n))
        except ET.ParseError:
            continue
        if n == 'word/styles.xml':
            # only what the text really uses: the defaults, Normal and the headings (not the dozens of unused styles)
            keep = [root.find(W + 'docDefaults')] + [s for s in root.findall(W + 'style')
                                                     if re.fullmatch(r'Normal|Title|Heading[1-3]', s.get(W + 'styleId') or '')]
            elements = [el for k in keep if k is not None for el in k.iter()]
        else:
            elements = root.iter()
        for el in elements:
            t, v = el.tag, None
            if t == A + 'srgbClr':
                v = el.get('val')
            elif t == W + 'color':
                v = el.get(W + 'val')
            elif t == W + 'shd':
                v = el.get(W + 'fill')
            elif t == A + 'latin' or t == W + 'rFonts':
                f = el.get('typeface') if t == A + 'latin' else el.get(W + 'ascii')
                if f and not f.startswith('+'):          # +mj-lt / +mn-lt point back to the theme
                    fonts[f] += weight
                continue
            if v and HEX.fullmatch(v):
                colors[v.upper()] += weight
    return colors, fonts


def _palette(colors, fonts):
    """Theme slots and fonts from the colours and fonts most used in the file."""
    order = [c for c, _ in colors.most_common()]
    vivid = [c for c in order if _sat('#' + c) > 0.25 and _lum('#' + c) < 0.85]
    darks = [c for c in vivid if _lum('#' + c) < 0.08]           # navy, bottle green...: titles
    accents = [c for c in vivid if c not in darks] or darks
    pal = {}
    if accents:
        pal['accent1'] = accents[0]
        rest = [c for c in accents[1:] if min(abs(_hue('#' + c) - _hue('#' + accents[0])),
                                             360 - abs(_hue('#' + c) - _hue('#' + accents[0]))) > 40]
        if rest:
            pal['accent2'] = rest[0]
    if darks and darks[0] != pal.get('accent1'):
        pal['dk2'] = darks[0]
    blacks = [c for c in order if _lum('#' + c) < 0.05 and _sat('#' + c) <= 0.25]
    if blacks:
        pal['dk1'] = blacks[0]
    used = [f for f, _ in fonts.most_common() if re.fullmatch(r"[A-Za-z0-9 \-]{2,40}", f)]
    return pal, ({'minor': used[0], 'major': used[1] if len(used) > 1 else used[0]} if used else {})


def _pdf_font(name):
    """'ABCDEF+OpenSans-Bold' -> 'Open Sans', 'ArialMT' -> 'Arial', 'TimesNewRomanPSMT' -> 'Times New Roman'."""
    n = re.sub(r'^[A-Z]{6}\+', '', name)
    n = re.split(r'[-,]', n)[0]
    n = re.sub(r'(PSMT|MT|PS)$', '', n)
    return re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', n).strip()


PDF_RGB = re.compile(rb'(?<![\w.])(\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\s+(?:rg|RG|scn?|SCN?)\b')
PDF_CMYK = re.compile(rb'(?<![\w.])(\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\s+[kK]\b')


def read_pdf(path):
    """The look of a PDF: the colours of its fill and stroke operators and the fonts of its pages."""
    from pdf_read import Pdf, Stream, PdfError
    try:
        pdf = Pdf(path)
        pages = pdf.page_dicts()
    except (PdfError, OSError, ValueError):
        return None
    colors, fonts = Counter(), Counter()
    for node, inh in pages[:60]:
        try:
            contents = pdf.r(node.get('Contents'))
            parts = contents if isinstance(contents, list) else [contents]
            data = b'\n'.join(pdf.decode(pdf.r(p)) for p in parts if isinstance(pdf.r(p), Stream))
        except (PdfError, ValueError, TypeError):
            continue
        for m in PDF_RGB.finditer(data):
            rgb = [float(x) for x in m.groups()]
            if all(0 <= v <= 1 for v in rgb):
                colors[_hex(rgb).lstrip('#')] += 1
        for m in PDF_CMYK.finditer(data):
            c, y_, k = float(m.group(1)), float(m.group(3)), float(m.group(4))
            mm = float(m.group(2))
            if all(0 <= v <= 1 for v in (c, mm, y_, k)):
                colors[_hex([(1 - c) * (1 - k), (1 - mm) * (1 - k), (1 - y_) * (1 - k)]).lstrip('#')] += 1
        res = pdf.r(inh.get('Resources')) or {}
        for ref in (pdf.r(res.get('Font')) or {}).values():
            d = pdf.r(ref) or {}
            name = _pdf_font(str(pdf.r(d.get('BaseFont')) or ''))
            if name and name not in ('Symbol', 'Zapf Dingbats'):
                fonts[name] += 1
    pal, used = _palette(colors, fonts)
    if not pal and not used:
        return None
    return {'name': '', 'colors': pal, 'fonts': used, 'logo': None}


def read(path, media_dir):
    """{"name", "colors": {slot: "RRGGBB"}, "fonts": {"major", "minor"}, "logo": "media/..."} or None.
    The theme of the file, completed with the colours and fonts applied by hand when the theme is Office's own."""
    if path.lower().endswith('.pdf'):
        return read_pdf(path)
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        return None
    part, master = _theme_part(z)
    if not part:
        return None
    theme = ET.fromstring(z.read(part))
    scheme = theme.find('.//' + A + 'clrScheme')
    colors = {}
    if scheme is not None:
        for s in SLOTS:
            c = _colour(scheme.find(A + s))
            if c:
                colors[s] = c
    fonts = {}
    for k in ('major', 'minor'):
        f = theme.find(f'.//{A}{k}Font/{A}latin')
        if f is not None and f.get('typeface'):
            fonts[k] = f.get('typeface')
    logo = None
    if master:
        size = ET.fromstring(z.read('ppt/presentation.xml')).find(P + 'sldSz')
        if size is not None:
            logo = _logo(z, _used_parts(z) or Counter({master: 1}), media_dir, int(size.get('cx')), int(size.get('cy')))
    # Office's own theme says little: the colours and fonts painted on the slides or the page say more
    pal, used = _palette(*_usage(z))
    if colors.get('accent1') in OFFICE_ACCENT1 and pal.get('accent1'):
        colors = dict(colors, **pal)
    if set(fonts.values()) <= OFFICE_FONTS and used:
        fonts = used
    # even the plain Office look is the original's: it is used as it is, never replaced
    return {'name': theme.get('name', ''), 'fonts': fonts, 'logo': logo, 'colors': colors}


# ---------------------------------------------------------------- colours

def _rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hex(c):
    return '#' + ''.join(f'{round(max(0, min(1, v)) * 255):02X}' for v in c)


def _lum(h):
    def ch(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b='#FFFFFF'):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def darken_to(h, ratio):
    """The same hue, darker until it reaches the contrast ratio against white."""
    hh, ll, ss = colorsys.rgb_to_hls(*_rgb(h))
    while contrast(_hex(colorsys.hls_to_rgb(hh, ll, ss))) < ratio and ll > 0.02:
        ll -= 0.02
    return _hex(colorsys.hls_to_rgb(hh, ll, ss))


def mix(h, other='#FFFFFF', t=0.9):
    a, b = _rgb(h), _rgb(other)
    return _hex(tuple(x * (1 - t) + y * t for x, y in zip(a, b)))


def _sat(h):
    r, g, b = _rgb(h)
    return colorsys.rgb_to_hls(r, g, b)[2] if max(r, g, b) - min(r, g, b) > 0.08 else 0


def _hue(h):
    return colorsys.rgb_to_hls(*_rgb(h))[0] * 360


def course_theme(found, org=''):
    """The "theme" of course.json for what read() found; atrioo's look where nothing was found."""
    from html import escape
    theme = {'font': 'Lato', 'logo': {'html': escape(org)}}
    if not found:
        return theme
    c = {k: '#' + v for k, v in (found.get('colors') or {}).items()}
    brand = [c[k] for k in ('accent1', 'dk2', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6') if k in c and _sat(c[k]) > 0.25]
    if brand:
        main = brand[0]
        # titles: the dark brand colour of the theme (dk2) when it has colour, otherwise the main one, darkened
        title_src = c['dk2'] if 'dk2' in c and _sat(c['dk2']) > 0.25 else main
        cols = {'primary': darken_to(title_src, 7),
                'accent': darken_to(main, 4.5), 'surface': mix(main, '#FFFFFF', 0.9)}
        other = [x for x in brand[1:] if min(abs(_hue(x) - _hue(main)), 360 - abs(_hue(x) - _hue(main))) > 40]
        if other:
            cols['highlight'] = other[0]
        if 'dk1' in c and _lum(c['dk1']) < 0.05:
            cols['ink'] = c['dk1']
            cols['ink2'] = mix(c['dk1'], '#FFFFFF', 0.25)
        theme['colors'] = cols
    font = (found.get('fonts') or {}).get('minor') or (found.get('fonts') or {}).get('major')
    if font and re.fullmatch(r"[A-Za-z0-9 \-]{2,40}", font):
        theme['font'] = font
    if found.get('logo'):
        theme['logo'] = {'image': found['logo'], 'alt': org}
    theme['source'] = 'original'
    return theme
