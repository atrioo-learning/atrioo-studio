"""The look of the original file: theme colours, theme fonts and the logo of the slide master.

read() takes a .pptx or .docx and returns what it finds (or None for the plain Office theme, which is
no brand). course_theme() turns that into the "theme" of course.json, adjusted so text stays readable
on white (contrast at least 4.5:1, titles 7:1). Standard library only.
"""
import colorsys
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


def _logo(z, master, media_dir, slide_w, slide_h):
    """The smallest picture of the slide master that sits near an edge: usually the logo."""
    if not master or master not in z.namelist():
        return None
    root, rels, best = ET.fromstring(z.read(master)), _rels(z, master), None
    for pic in root.iter(P + 'pic'):
        blip = pic.find('.//' + A + 'blip')
        off, ext = pic.find('.//' + A + 'off'), pic.find('.//' + A + 'ext')
        if blip is None or off is None or ext is None or blip.get(R_EMBED) not in rels:
            continue
        x, y, w, h = (int(off.get('x', 0)), int(off.get('y', 0)), int(ext.get('cx', 0)), int(ext.get('cy', 0)))
        if not (w and h) or w * h > 0.12 * slide_w * slide_h:      # backgrounds and big pictures are not logos
            continue
        edge = min(x, y, slide_w - x - w, slide_h - y - h) < 0.12 * min(slide_w, slide_h)
        target = rels[blip.get(R_EMBED)][1]
        kind = LOGO_TYPES.get(os.path.splitext(target)[1].lower())
        if edge and kind and target in z.namelist() and (best is None or w * h < best[0]):
            best = (w * h, target, kind)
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


def read(path, media_dir):
    """{"name", "colors": {slot: "RRGGBB"}, "fonts": {"major", "minor"}, "logo": "media/..."} or None."""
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
            logo = _logo(z, master, media_dir, int(size.get('cx')), int(size.get('cy')))
    office = colors.get('accent1') in OFFICE_ACCENT1 and set(fonts.values()) <= OFFICE_FONTS
    if office and not logo:
        return None
    out = {'name': theme.get('name', ''), 'fonts': fonts, 'logo': logo}
    out['colors'] = {} if office else colors
    return out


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
    if font and font not in ('Calibri', 'Aptos', '') and re.fullmatch(r"[A-Za-z0-9 \-]{2,40}", font):
        theme['font'] = font
    if found.get('logo'):
        theme['logo'] = {'image': found['logo'], 'alt': org}
    theme['source'] = 'original'
    return theme
