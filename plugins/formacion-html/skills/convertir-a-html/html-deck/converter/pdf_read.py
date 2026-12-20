"""Minimal PDF reader, standard library only: objects, streams, fonts, positioned text runs and images.

Enough for text-based PDFs exported from PowerPoint, Keynote, Word, Google Docs or a browser. Not supported:
encrypted files, scanned pages (images of text: no OCR), vertical writing. Used by pdf_extract.py.

    for page in Pdf(path).pages():
        page.width, page.height     # points
        page.runs                   # [{'x', 'y', 'x2', 'size', 'text', 'bold', 'italic'}]  y = baseline from the top
        page.images                 # [{'x', 'y', 'w', 'h', 'xobj'}]  box from the top-left, in points
"""
import re
import struct
import zlib

# ------------------------------------------------------------------ objects


class Name(str):
    pass


class Ref(tuple):
    pass


class Stream:
    def __init__(self, d, raw):
        self.dict, self.raw = d, raw


class PdfError(Exception):
    pass


WS = b' \t\r\n\f\x00'
DELIM = b'()<>[]{}/%'
TOKEN = re.compile(rb'''
    (?P<ws>[ \t\r\n\f\x00]+|%[^\r\n]*)
  | (?P<dict><<|>>)
  | (?P<arr>[\[\]])
  | (?P<name>/[^ \t\r\n\f\x00()<>\[\]{}/%]*)
  | (?P<num>[+-]?(?:\d+\.?\d*|\.\d+))
  | (?P<str>\()
  | (?P<hex><[0-9A-Fa-f \t\r\n\f]*>)
  | (?P<kw>[^ \t\r\n\f\x00()<>\[\]{}/%]+)
''', re.X)
ESC = {b'n': b'\n', b'r': b'\r', b't': b'\t', b'b': b'\b', b'f': b'\f', b'(': b'(', b')': b')', b'\\': b'\\'}


def literal(data, i):
    """Literal string starting after '(' at i. Returns (bytes, end)."""
    out, depth = bytearray(), 1
    n = len(data)
    while i < n:
        c = data[i:i + 1]
        if c == b'\\':
            nx = data[i + 1:i + 2]
            if nx in ESC:
                out += ESC[nx]
                i += 2
            elif nx and nx in b'01234567':
                m = re.match(rb'[0-7]{1,3}', data[i + 1:i + 4])
                out.append(int(m.group(), 8) & 255)
                i += 1 + len(m.group())
            elif nx == b'\r':
                i += 3 if data[i + 2:i + 3] == b'\n' else 2
            elif nx == b'\n':
                i += 2
            else:
                i += 1
            continue
        if c == b'(':
            depth += 1
        elif c == b')':
            depth -= 1
            if depth == 0:
                return bytes(out), i + 1
        out += c
        i += 1
    return bytes(out), n


def tokens(data, i=0):
    """Yield (kind, value, end) from i."""
    n = len(data)
    while i < n:
        m = TOKEN.match(data, i)
        if not m:
            i += 1
            continue
        k = m.lastgroup
        if k == 'ws':
            i = m.end()
            continue
        if k == 'str':
            v, i = literal(data, m.end())
            yield 'str', v, i
            continue
        i = m.end()
        v = m.group()
        if k == 'name':
            yield 'name', Name(re.sub(rb'#([0-9A-Fa-f]{2})', lambda x: bytes([int(x.group(1), 16)]), v[1:]).decode('latin-1')), i
        elif k == 'num':
            yield 'num', (float(v) if b'.' in v else int(v)), i
        elif k == 'hex':
            h = re.sub(rb'\s', b'', v[1:-1])
            if len(h) % 2:
                h += b'0'
            yield 'str', bytes.fromhex(h.decode()), i
        else:
            yield k, v, i


def parse(data, i=0):
    """One object starting at i (dicts, arrays, refs). Returns (object, end)."""
    it = tokens(data, i)
    stack = []      # (container, kind)
    pending = []    # numbers that may become a ref "n g R"

    def emit(v):
        if stack:
            stack[-1].append(v)
            return None
        return v

    for kind, v, end in it:
        if kind == 'num':
            pending.append((v, end))
            if not stack and len(pending) == 1:
                # a bare number, unless "n g R" follows
                rest = data[end:end + 24]
                if not re.match(rb'\s+\d+\s+R\b', rest):
                    return v, end
            continue
        if kind == 'kw' and v == b'R' and len(pending) >= 2:
            num, gen = pending[-2][0], pending[-1][0]
            del pending[-2:]
            for p in pending:
                emit(p[0])
            pending.clear()
            r = emit(Ref((num, gen)))
            if r is not None:
                return r, end
            continue
        for p in pending:
            r = emit(p[0])
            if r is not None:
                return r, p[1]
        pending.clear()
        if kind == 'dict' and v == b'<<':
            stack.append([])
            continue
        if kind == 'arr' and v == b'[':
            stack.append(['['])
            continue
        if kind == 'dict' and v == b'>>':
            items = stack.pop()
            d = {}
            for k in range(0, len(items) - 1, 2):
                d[items[k]] = items[k + 1]
            r = emit(d)
            if r is not None:
                return r, end
            continue
        if kind == 'arr' and v == b']':
            items = stack.pop()[1:]
            r = emit(items)
            if r is not None:
                return r, end
            continue
        if kind == 'kw':
            val = {b'true': True, b'false': False, b'null': None}.get(v, v)
            r = emit(val)
            if r is not None:
                return r, end
            continue
        r = emit(v)
        if r is not None:
            return r, end
    if pending and not stack:
        return pending[0][0], pending[0][1]
    raise PdfError('unexpected end of data')


# ------------------------------------------------------------------ filters

def png_unpredict(data, columns, colors=1, bpc=8):
    bpp = max(1, colors * bpc // 8)
    row = (columns * colors * bpc + 7) // 8
    out, prev = bytearray(), bytearray(row)
    for k in range(0, len(data), row + 1):
        ft, line = data[k], bytearray(data[k + 1:k + 1 + row])
        if len(line) < row:
            line += bytes(row - len(line))
        for i in range(row):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out += line
        prev = line
    return bytes(out)


def inflate(data):
    try:
        return zlib.decompress(data)
    except zlib.error:
        d = zlib.decompressobj()
        try:
            return d.decompress(data)       # truncated or with trailing junk: keep what decodes
        except zlib.error:
            return b''


def a85(data):
    data = re.sub(rb'\s', b'', data)
    if data.startswith(b'<~'):
        data = data[2:]
    data = data.split(b'~>')[0]
    out, group = bytearray(), []
    for c in data:
        if c == ord('z') and not group:
            out += b'\0\0\0\0'
            continue
        group.append(c - 33)
        if len(group) == 5:
            n = 0
            for g in group:
                n = n * 85 + g
            out += struct.pack('>I', n & 0xffffffff)
            group = []
    if group:
        k = len(group)
        group += [84] * (5 - k)
        n = 0
        for g in group:
            n = n * 85 + g
        out += struct.pack('>I', n & 0xffffffff)[:k - 1]
    return bytes(out)


def lzw(data):
    out, table = bytearray(), [bytes([i]) for i in range(256)] + [b'', b'']
    bits, buf, nbits, prev = 9, 0, 0, None
    for byte in data:
        buf = (buf << 8) | byte
        nbits += 8
        while nbits >= bits:
            code = (buf >> (nbits - bits)) & ((1 << bits) - 1)
            nbits -= bits
            if code == 256:
                table, bits, prev = table[:258], 9, None
                continue
            if code == 257:
                return bytes(out)
            if prev is None:
                entry = table[code]
            elif code < len(table):
                entry = table[code]
                table.append(prev + entry[:1])
            else:
                entry = prev + prev[:1]
                table.append(entry)
            out += entry
            prev = entry
            if len(table) + 1 >= (1 << bits) and bits < 12:
                bits += 1
    return bytes(out)


IMAGE_FILTERS = ('DCTDecode', 'JPXDecode', 'CCITTFaxDecode', 'JBIG2Decode')


# ------------------------------------------------------------------ document

class Pdf:
    def __init__(self, path_or_bytes):
        self.data = path_or_bytes if isinstance(path_or_bytes, bytes) else open(path_or_bytes, 'rb').read()
        if not self.data.lstrip()[:5] == b'%PDF-':
            raise PdfError('not a PDF file')
        self.offsets = {}
        for m in re.finditer(rb'(?<![0-9])(\d{1,10})\s+(\d{1,5})\s+obj\b', self.data):
            self.offsets[int(m.group(1))] = m.end()      # the last definition wins (incremental updates)
        self.cache, self.objstm = {}, {}
        self.fonts = {}
        if self._encrypted():
            raise PdfError('encrypted PDF')

    def _encrypted(self):
        for m in re.finditer(rb'/Encrypt\s*(\d+\s+\d+\s+R|<<)', self.data):
            return True
        return False

    def get(self, num):
        if num in self.cache:
            return self.cache[num]
        self.cache[num] = None   # guards loops
        obj = None
        if num in self.offsets:
            try:
                obj = self._load(self.offsets[num])
            except (PdfError, ValueError, IndexError):
                obj = None
        if obj is None:
            obj = self._from_objstm(num)
        self.cache[num] = obj
        return obj

    def r(self, v):
        """Resolve references."""
        seen = 0
        while isinstance(v, Ref) and seen < 32:
            v = self.get(v[0])
            seen += 1
        return v

    def _load(self, off):
        obj, end = parse(self.data, off)
        if isinstance(obj, dict):
            m = re.match(rb'\s*stream\r?\n', self.data[end:end + 20])
            if m:
                start = end + m.end()
                length = self.r(obj.get('Length'))
                raw = None
                if isinstance(length, int) and self.data[start + length:start + length + 30].lstrip().startswith(b'endstream'):
                    raw = self.data[start:start + length]
                if raw is None:
                    stop = self.data.find(b'endstream', start)
                    raw = self.data[start:stop].rstrip(b'\r\n') if stop >= 0 else self.data[start:]
                return Stream(obj, raw)
        return obj

    def _from_objstm(self, num):
        if not self.objstm:
            self.objstm['_'] = True
            for n, off in list(self.offsets.items()):
                head = self.data[off:off + 200]
                if b'/ObjStm' not in head:
                    continue
                s = self.get(n)
                if not isinstance(s, Stream):
                    continue
                try:
                    body = self.decode(s)
                    count, first = int(s.dict.get('N', 0)), int(s.dict.get('First', 0))
                    nums = [int(x) for x in body[:first].split()]
                    for k in range(min(count, len(nums) // 2)):
                        self.objstm.setdefault(nums[2 * k], (body, first + nums[2 * k + 1]))
                except (ValueError, PdfError):
                    continue
        hit = self.objstm.get(num)
        if not hit:
            return None
        try:
            return parse(hit[0], hit[1])[0]
        except PdfError:
            return None

    def decode(self, s, stop_at_image=False):
        """Stream data after its filters. Image codecs (JPEG…) are left as they are."""
        data = s.raw
        filters = self.r(s.dict.get('Filter'))
        parms = self.r(s.dict.get('DecodeParms'))
        if not isinstance(filters, list):
            filters = [filters] if filters else []
        if not isinstance(parms, list):
            parms = [parms] * len(filters)
        for f, p in zip(filters, parms):
            f = self.r(f)
            p = self.r(p) or {}
            if f in ('FlateDecode', 'Fl'):
                data = inflate(data)
            elif f in ('ASCIIHexDecode', 'AHx'):
                h = re.sub(rb'\s', b'', data).split(b'>')[0]
                data = bytes.fromhex((h + b'0' * (len(h) % 2)).decode())
            elif f in ('ASCII85Decode', 'A85'):
                data = a85(data)
            elif f in ('LZWDecode', 'LZW'):
                data = lzw(data)
            elif f in IMAGE_FILTERS or f in ('DCT', 'CCF'):
                return data
            else:
                raise PdfError(f'unsupported filter {f}')
            pred = self.r(p.get('Predictor', 1)) if isinstance(p, dict) else 1
            if pred and pred >= 10:
                data = png_unpredict(data, self.r(p.get('Columns', 1)), self.r(p.get('Colors', 1)), self.r(p.get('BitsPerComponent', 8)))
        return data

    # -------------------------------------------------------------- pages
    def catalog(self):
        for m in re.finditer(rb'/Root\s+(\d+)\s+\d+\s+R', self.data):
            pass
        roots = re.findall(rb'/Root\s+(\d+)\s+\d+\s+R', self.data)
        for num in reversed(roots):
            c = self.get(int(num))
            if isinstance(c, dict) and c.get('Pages'):
                return c
        for num in sorted(self.offsets):
            o = self.get(num)
            if isinstance(o, dict) and o.get('Type') == 'Catalog':
                return o
        raise PdfError('no document catalog')

    def page_dicts(self):
        out = []

        def walk(node, inherited, depth=0):
            node = self.r(node)
            if not isinstance(node, dict) or depth > 50:
                return
            inh = dict(inherited)
            for k in ('Resources', 'MediaBox', 'CropBox', 'Rotate'):
                if k in node:
                    inh[k] = node[k]
            if node.get('Type') == 'Pages' or 'Kids' in node:
                for kid in self.r(node.get('Kids')) or []:
                    walk(kid, inh, depth + 1)
            else:
                out.append((node, inh))
        walk(self.catalog().get('Pages'), {})
        return out

    def title(self):
        for m in re.finditer(rb'/Info\s+(\d+)\s+\d+\s+R', self.data):
            info = self.get(int(m.group(1)))
            if isinstance(info, dict) and isinstance(self.r(info.get('Title')), bytes):
                return text_string(self.r(info['Title']))
        return ''

    def pages(self):
        for node, inh in self.page_dicts():
            yield Page(self, node, inh)


def text_string(b):
    if b[:2] in (b'\xfe\xff', b'\xff\xfe'):
        return b.decode('utf-16', 'replace').strip()
    if b[:3] == b'\xef\xbb\xbf':
        return b[3:].decode('utf-8', 'replace').strip()
    return b.decode('cp1252', 'replace').strip()


# ------------------------------------------------------------------ fonts

GLYPHS = {
    'space': ' ', 'exclam': '!', 'quotedbl': '"', 'numbersign': '#', 'dollar': '$', 'percent': '%', 'ampersand': '&',
    'quotesingle': "'", 'parenleft': '(', 'parenright': ')', 'asterisk': '*', 'plus': '+', 'comma': ',', 'hyphen': '-',
    'period': '.', 'slash': '/', 'zero': '0', 'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6',
    'seven': '7', 'eight': '8', 'nine': '9', 'colon': ':', 'semicolon': ';', 'less': '<', 'equal': '=', 'greater': '>',
    'question': '?', 'at': '@', 'bracketleft': '[', 'backslash': '\\', 'bracketright': ']', 'asciicircum': '^',
    'underscore': '_', 'grave': '`', 'braceleft': '{', 'bar': '|', 'braceright': '}', 'asciitilde': '~',
    'bullet': '•', 'endash': '–', 'emdash': '—', 'quoteleft': '‘', 'quoteright': '’', 'quotedblleft': '“',
    'quotedblright': '”', 'quotesinglbase': '‚', 'quotedblbase': '„', 'ellipsis': '…', 'exclamdown': '¡',
    'questiondown': '¿', 'guillemotleft': '«', 'guillemotright': '»', 'guilsinglleft': '‹', 'guilsinglright': '›',
    'ordfeminine': 'ª', 'ordmasculine': 'º', 'degree': '°', 'copyright': '©', 'registered': '®', 'trademark': '™',
    'euro': '€', 'Euro': '€', 'sterling': '£', 'yen': '¥', 'section': '§', 'paragraph': '¶', 'periodcentered': '·',
    'middot': '·', 'multiply': '×', 'divide': '÷', 'minus': '−', 'plusminus': '±', 'dagger': '†', 'daggerdbl': '‡',
    'fi': 'fi', 'fl': 'fl', 'ff': 'ff', 'ffi': 'ffi', 'ffl': 'ffl', 'germandbls': 'ß', 'AE': 'Æ', 'ae': 'æ', 'OE': 'Œ',
    'oe': 'œ', 'Oslash': 'Ø', 'oslash': 'ø', 'dotlessi': 'ı', 'nbspace': ' ', 'nonbreakingspace': ' ',
    'arrowright': '→', 'arrowleft': '←', 'checkmark': '✓', 'uni00A0': ' ', 'cent': '¢', 'brokenbar': '¦',
    'logicalnot': '¬', 'mu': 'µ', 'onehalf': '½', 'onequarter': '¼', 'threequarters': '¾', 'Eth': 'Ð', 'eth': 'ð',
    'Thorn': 'Þ', 'thorn': 'þ', 'perthousand': '‰', 'florin': 'ƒ', 'circumflex': 'ˆ', 'tilde': '˜',
}
ACCENTS = {'acute': '́', 'grave': '̀', 'circumflex': '̂', 'dieresis': '̈', 'tilde': '̃',
           'ring': '̊', 'cedilla': '̧', 'caron': '̌'}


def glyph_char(name):
    if name in GLYPHS:
        return GLYPHS[name]
    m = re.fullmatch(r'uni([0-9A-Fa-f]{4})+', name)
    if m:
        return ''.join(chr(int(name[3 + 4 * k:7 + 4 * k], 16)) for k in range((len(name) - 3) // 4))
    m = re.fullmatch(r'u([0-9A-Fa-f]{4,6})', name)
    if m:
        return chr(int(m.group(1), 16))
    if len(name) == 1:
        return name
    import unicodedata
    for acc, comb in ACCENTS.items():
        if name.endswith(acc) and len(name) == len(acc) + 1:
            return unicodedata.normalize('NFC', name[0] + comb)
    base = name.split('.')[0].split('_')[0]
    if base != name:
        return glyph_char(base)
    return ''


def parse_cmap(data):
    """ToUnicode CMap -> ({code bytes: text}, code lengths)."""
    m, lengths = {}, set()
    text = data.decode('latin-1')
    for blk in re.findall(r'begincodespacerange(.*?)endcodespacerange', text, re.S):
        for lo in re.findall(r'<([0-9A-Fa-f]+)>\s*<[0-9A-Fa-f]+>', blk):
            lengths.add(len(lo) // 2)

    def u(h):
        h = re.sub(r'\s', '', h)
        b = bytes.fromhex(h + '0' * (len(h) % 2))
        try:
            return b.decode('utf-16-be')
        except UnicodeDecodeError:
            return ''
    for blk in re.findall(r'beginbfchar(.*?)endbfchar', text, re.S):
        for src, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f\s]*)>', blk):
            m[bytes.fromhex(src)] = u(dst)
            lengths.add(len(src) // 2)
    for blk in re.findall(r'beginbfrange(.*?)endbfrange', text, re.S):
        for lo, hi, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f\s]*>|\[[^\]]*\])', blk):
            n = len(lo) // 2
            lengths.add(n)
            a, b = int(lo, 16), int(hi, 16)
            if b - a > 65536:
                continue
            if dst.startswith('['):
                for k, d in enumerate(re.findall(r'<([0-9A-Fa-f\s]*)>', dst)):
                    m[(a + k).to_bytes(n, 'big')] = u(d)
            else:
                h = re.sub(r'\s', '', dst[1:-1])
                base = int(h, 16) if h else 0
                width = len(h)
                for k in range(b - a + 1):
                    v = base + k
                    m[(a + k).to_bytes(n, 'big')] = u(format(v, f'0{width}x')) if width <= 8 else u(h)
    return m, sorted(lengths) or [1]


class Font:
    def __init__(self, pdf, d):
        d = pdf.r(d) or {}
        self.name = str(pdf.r(d.get('BaseFont')) or '')
        low = self.name.lower()
        self.bold = bool(re.search(r'bold|black|heavy|semibold|demi|w[6-9]\b', low))
        self.italic = bool(re.search(r'italic|oblique', low))
        self.type0 = d.get('Subtype') == 'Type0'
        self.cmap, self.lengths = {}, [2] if self.type0 else [1]
        self.widths, self.dw, self.first = {}, 1000 if self.type0 else 500, 0
        self.known = True
        tu = pdf.r(d.get('ToUnicode'))
        if isinstance(tu, Stream):
            try:
                self.cmap, lengths = parse_cmap(pdf.decode(tu))
                if not self.type0:
                    self.lengths = [1]
                elif lengths:
                    self.lengths = lengths
            except (PdfError, ValueError):
                self.cmap = {}
        self.enc = {}
        if self.type0:
            desc = pdf.r((pdf.r(d.get('DescendantFonts')) or [None])[0]) or {}
            fd = pdf.r(desc.get('FontDescriptor')) or {}
            self._flags(pdf, fd)
            self.dw = pdf.r(desc.get('DW', 1000))
            w = pdf.r(desc.get('W')) or []
            k = 0
            while k < len(w):
                a = pdf.r(w[k])
                nxt = pdf.r(w[k + 1]) if k + 1 < len(w) else None
                if isinstance(nxt, list):
                    for j, x in enumerate(nxt):
                        self.widths[a + j] = pdf.r(x)
                    k += 2
                elif k + 2 < len(w):
                    for c in range(a, int(nxt) + 1):
                        self.widths[c] = pdf.r(w[k + 2])
                    k += 3
                else:
                    break
            if not self.cmap:
                enc = pdf.r(d.get('Encoding'))
                self.known = isinstance(enc, str) and 'UCS2' in enc
        else:
            fd = pdf.r(d.get('FontDescriptor')) or {}
            self._flags(pdf, fd)
            self.first = pdf.r(d.get('FirstChar', 0)) or 0
            for k, x in enumerate(pdf.r(d.get('Widths')) or []):
                self.widths[self.first + k] = pdf.r(x)
            if fd.get('MissingWidth'):
                self.dw = pdf.r(fd['MissingWidth'])
            enc = pdf.r(d.get('Encoding'))
            base = 'cp1252'
            diffs = []
            if isinstance(enc, dict):
                b = pdf.r(enc.get('BaseEncoding'))
                if b == 'MacRomanEncoding':
                    base = 'mac_roman'
                diffs = pdf.r(enc.get('Differences')) or []
            elif enc == 'MacRomanEncoding':
                base = 'mac_roman'
            for c in range(256):
                try:
                    self.enc[c] = bytes([c]).decode(base)
                except UnicodeDecodeError:
                    self.enc[c] = ''
            if 'Symbol' in self.name or 'Dingbats' in self.name or 'Wingdings' in self.name:
                self.enc.update({0xb7: '•', 0x6c: '•', 0xa7: '•', 0x6e: '▪', 0xfc: '✓', 0xd8: '➢'})
            code = 0
            for x in diffs:
                x = pdf.r(x)
                if isinstance(x, int):
                    code = x
                else:
                    ch = glyph_char(str(x))
                    if ch or code not in self.enc:
                        self.enc[code] = ch
                    code += 1

    def _flags(self, pdf, fd):
        flags = pdf.r(fd.get('Flags', 0)) or 0
        if isinstance(flags, int) and flags & (1 << 18):
            self.bold = True
        if isinstance(flags, int) and flags & (1 << 6):
            self.italic = True
        if (pdf.r(fd.get('FontWeight')) or 0) >= 600:
            self.bold = True

    def decode(self, s):
        """bytes -> [(text, code, single_byte_space)]"""
        out = []
        i = 0
        while i < len(s):
            hit = None
            for n in self.lengths:
                c = s[i:i + n]
                if c in self.cmap:
                    hit = (self.cmap[c], c)
                    break
            if hit is None:
                n = self.lengths[0] if self.type0 else 1
                c = s[i:i + n]
                if self.type0:
                    hit = ('', c)
                else:
                    hit = (self.enc.get(c[0], ''), c)
            text, c = hit
            code = int.from_bytes(c, 'big') if c else 0
            out.append((text, code, len(c) == 1 and c == b' '))
            i += max(1, len(c))
        return out

    def width(self, code):
        return self.widths.get(code, self.dw) / 1000.0


# ------------------------------------------------------------------ page content

def mult(a, b):
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3],
            a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


IDENT = [1, 0, 0, 1, 0, 0]
OPS = re.compile(rb'''
    (?P<ws>[ \t\r\n\f\x00]+|%[^\r\n]*)
  | (?P<num>[+-]?(?:\d+\.?\d*|\.\d+))
  | (?P<name>/[^ \t\r\n\f\x00()<>\[\]{}/%]*)
  | (?P<str>\()
  | (?P<hex><(?!<)[0-9A-Fa-f \t\r\n\f]*>)
  | (?P<open>\[|<<)
  | (?P<close>\]|>>)
  | (?P<op>[A-Za-z'"*0-9]+|[^ \t\r\n\f\x00()<>\[\]{}/%])
''', re.X)


class Page:
    def __init__(self, pdf, node, inh):
        self.pdf = pdf
        box = pdf.r(inh.get('CropBox')) or pdf.r(inh.get('MediaBox')) or [0, 0, 612, 792]
        box = [float(pdf.r(v)) for v in box]
        self.x0, self.y0 = min(box[0], box[2]), min(box[1], box[3])
        self.width, self.height = abs(box[2] - box[0]), abs(box[3] - box[1])
        self.rotate = (pdf.r(inh.get('Rotate')) or 0) % 360
        self.runs, self.images, self.unknown_glyphs = [], [], 0
        self.edges = []      # drawn axis-aligned edges: ('h', y, x1, x2) / ('v', x, y1, y2), top-down coordinates
        contents = pdf.r(node.get('Contents'))
        parts = contents if isinstance(contents, list) else [contents]
        data = b'\n'.join(pdf.decode(pdf.r(p)) for p in parts if isinstance(pdf.r(p), Stream))
        base = [1, 0, 0, 1, -self.x0, -self.y0]
        if self.rotate == 90:
            base = mult(base, [0, -1, 1, 0, 0, self.width])
            self.width, self.height = self.height, self.width
        elif self.rotate == 180:
            base = mult(base, [-1, 0, 0, -1, self.width, self.height])
        elif self.rotate == 270:
            base = mult(base, [0, 1, -1, 0, self.height, 0])
            self.width, self.height = self.height, self.width
        self._run(data, pdf.r(inh.get('Resources')) or {}, base, 0)

    def _font(self, res, name):
        fonts = self.pdf.r(res.get('Font')) or {}
        ref = fonts.get(name)
        key = ref if isinstance(ref, Ref) else id(ref)
        if key not in self.pdf.fonts:
            self.pdf.fonts[key] = Font(self.pdf, ref)
        return self.pdf.fonts[key]

    def _run(self, data, res, ctm, depth):
        if depth > 8:
            return
        pdf = self.pdf
        stack, gs = [], [ctm]
        path, cur = [], None     # pending path segments in page space (x1, y1, x2, y2), current point
        tm = lm = IDENT
        font, fs, tc, tw, th, tl, rise = None, 12, 0, 0, 1, 0, 0
        n, i = len(data), 0
        while i < n:
            m = OPS.match(data, i)
            if not m:
                i += 1
                continue
            k = m.lastgroup
            i = m.end()
            if k == 'ws':
                continue
            if k == 'num':
                v = m.group()
                stack.append(float(v) if b'.' in v else int(v))
                continue
            if k == 'name':
                stack.append(Name(m.group()[1:].decode('latin-1')))
                continue
            if k == 'str':
                v, i = literal(data, i)
                stack.append(v)
                continue
            if k == 'hex':
                h = re.sub(rb'\s', b'', m.group()[1:-1])
                stack.append(bytes.fromhex((h + b'0' * (len(h) % 2)).decode()))
                continue
            if k == 'open':
                stack.append(m.group())
                continue
            if k == 'close':
                opener = b'[' if m.group() == b']' else b'<<'
                items = []
                while stack and stack[-1] != opener:
                    items.append(stack.pop())
                if stack:
                    stack.pop()
                items.reverse()
                if opener == b'<<':
                    stack.append({items[j]: items[j + 1] for j in range(0, len(items) - 1, 2)})
                else:
                    stack.append(items)
                continue
            op = m.group()
            a = stack
            try:
                if op == b'q':
                    gs.append(list(gs[-1]))
                elif op == b'Q':
                    if len(gs) > 1:
                        gs.pop()
                elif op == b'cm' and len(a) >= 6:
                    gs[-1] = mult([float(x) for x in a[-6:]], gs[-1])
                elif op == b're' and len(a) >= 4:
                    x, y, w_, h_ = (float(v) for v in a[-4:])
                    c = gs[-1]
                    pts = [self._pt(c, x, y), self._pt(c, x + w_, y), self._pt(c, x + w_, y + h_), self._pt(c, x, y + h_)]
                    for j in range(4):
                        path.append(pts[j] + pts[(j + 1) % 4])
                    cur = pts[0]
                elif op == b'm' and len(a) >= 2:
                    cur = self._pt(gs[-1], float(a[-2]), float(a[-1]))
                elif op == b'l' and len(a) >= 2 and cur:
                    nxt = self._pt(gs[-1], float(a[-2]), float(a[-1]))
                    path.append(cur + nxt)
                    cur = nxt
                elif op in (b'f', b'F', b'f*', b'S', b's', b'B', b'B*', b'b', b'b*'):
                    self._edges(path)
                    path, cur = [], None
                elif op == b'n':
                    path, cur = [], None
                elif op == b'BT':
                    tm = lm = IDENT
                elif op == b'Tf' and len(a) >= 2:
                    font, fs = self._font(res, a[-2]), float(a[-1])
                elif op == b'Td' and len(a) >= 2:
                    lm = tm = mult([1, 0, 0, 1, float(a[-2]), float(a[-1])], lm)
                elif op == b'TD' and len(a) >= 2:
                    tl = -float(a[-1])
                    lm = tm = mult([1, 0, 0, 1, float(a[-2]), float(a[-1])], lm)
                elif op == b'Tm' and len(a) >= 6:
                    lm = tm = [float(x) for x in a[-6:]]
                elif op == b'T*':
                    lm = tm = mult([1, 0, 0, 1, 0, -tl], lm)
                elif op == b'TL' and a:
                    tl = float(a[-1])
                elif op == b'Tc' and a:
                    tc = float(a[-1])
                elif op == b'Tw' and a:
                    tw = float(a[-1])
                elif op == b'Tz' and a:
                    th = float(a[-1]) / 100
                elif op == b'Ts' and a:
                    rise = float(a[-1])
                elif op in (b'Tj', b"'", b'"', b'TJ') and font:
                    if op == b"'":
                        lm = tm = mult([1, 0, 0, 1, 0, -tl], lm)
                    elif op == b'"' and len(a) >= 3:
                        tw, tc = float(a[-3]), float(a[-2])
                        lm = tm = mult([1, 0, 0, 1, 0, -tl], lm)
                    items = a[-1] if op == b'TJ' and a and isinstance(a[-1], list) else [a[-1]] if a else []
                    for it in items:
                        if isinstance(it, (int, float)):
                            tm = mult([1, 0, 0, 1, -it / 1000.0 * fs * th, 0], tm)
                            if it < -180:     # a wide gap inside TJ is a space
                                self._emit(' ', tm, gs[-1], fs, th, rise, font, 0)
                        elif isinstance(it, bytes):
                            for text, code, sp in font.decode(it):
                                adv = (font.width(code) * fs + tc + (tw if sp else 0)) * th
                                if not text and code:
                                    self.unknown_glyphs += 1
                                self._emit(text, tm, gs[-1], fs, th, rise, font, adv)
                                tm = mult([1, 0, 0, 1, adv, 0], tm)
                elif op == b'Do' and a:
                    self._xobject(res, a[-1], gs[-1], depth)
                elif op == b'BI':
                    j = data.find(b'ID', i)
                    e = re.compile(rb'\sEI(?=[\s]|$)').search(data, j + 3) if j >= 0 else None
                    i = e.end() if e else n
            except (TypeError, ValueError, IndexError, ZeroDivisionError):
                pass
            stack = []

    def _pt(self, c, x, y):
        return (x * c[0] + y * c[2] + c[4], self.height - (x * c[1] + y * c[3] + c[5]))

    def _edges(self, path):
        for x1, y1, x2, y2 in path[:4000]:
            if abs(y1 - y2) < 0.8 and abs(x1 - x2) > 2:
                self.edges.append(('h', (y1 + y2) / 2, min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) < 0.8 and abs(y1 - y2) > 2:
                self.edges.append(('v', (x1 + x2) / 2, min(y1, y2), max(y1, y2)))

    def _emit(self, text, tm, ctm, fs, th, rise, font, adv):
        trm = mult(mult([fs * th, 0, 0, fs, 0, rise], tm), ctm)
        size = (trm[2] ** 2 + trm[3] ** 2) ** 0.5
        if size < 0.5:
            return
        x, y = trm[4], self.height - trm[5]
        end = mult(mult([1, 0, 0, 1, adv, 0], tm), ctm)
        if abs(trm[1]) > abs(trm[0]) * 0.5:   # rotated text (vertical labels): skip
            return
        r = self.runs[-1] if self.runs else None
        x2 = end[4]
        # extend the previous run when this glyph continues it on the same baseline
        if r and r['font'] is font and abs(r['size'] - size) < 0.1 and abs(r['y'] - y) < size * 0.2 \
                and -size * 0.3 <= x - r['x2'] <= size * 0.12:
            r['text'] += text
            r['x2'] = max(r['x2'], x2)
            return
        self.runs.append({'x': x, 'y': y, 'x2': max(x2, x), 'size': round(size, 1), 'text': text, 'font': font,
                          'bold': font.bold, 'italic': font.italic})

    def _xobject(self, res, name, ctm, depth):
        xo = self.pdf.r((self.pdf.r(res.get('XObject')) or {}).get(name))
        if not isinstance(xo, Stream):
            return
        st = xo.dict.get('Subtype')
        if st == 'Image':
            # the unit square through the CTM
            pts = [(ctm[4], ctm[5]), (ctm[0] + ctm[4], ctm[1] + ctm[5]), (ctm[2] + ctm[4], ctm[3] + ctm[5]),
                   (ctm[0] + ctm[2] + ctm[4], ctm[1] + ctm[3] + ctm[5])]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            self.images.append({'x': min(xs), 'y': self.height - max(ys), 'w': max(xs) - min(xs), 'h': max(ys) - min(ys),
                                'xobj': xo, 'name': str(name)})
        elif st == 'Form':
            try:
                data = self.pdf.decode(xo)
            except PdfError:
                return
            mat = [float(self.pdf.r(v)) for v in (self.pdf.r(xo.dict.get('Matrix')) or IDENT)]
            self._run(data, self.pdf.r(xo.dict.get('Resources')) or res, mult(mat, ctm), depth + 1)


# ------------------------------------------------------------------ images

def png(width, height, rows, mode):
    """rows: raw pixel bytes, mode: 'L', 'RGB', 'RGBA', 'LA'."""
    ct = {'L': 0, 'RGB': 2, 'LA': 4, 'RGBA': 6}[mode]
    bpp = {'L': 1, 'RGB': 3, 'LA': 2, 'RGBA': 4}[mode]
    stride = width * bpp
    raw = b''.join(b'\0' + rows[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, ct, 0, 0, 0)) \
        + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b'')


def image_file(pdf, xo):
    """(bytes, extension) for an image XObject, or None when its format is not supported."""
    d = xo.dict
    filters = pdf.r(d.get('Filter'))
    filters = filters if isinstance(filters, list) else [filters]
    last = pdf.r(filters[-1]) if filters else None
    if last in ('DCTDecode', 'DCT'):
        data = pdf.decode(xo)
        return (data, 'jpg') if data[:2] == b'\xff\xd8' else None
    if last in ('JPXDecode', 'CCITTFaxDecode', 'JBIG2Decode', 'CCF'):
        return None
    try:
        data = pdf.decode(xo)
    except PdfError:
        return None
    w, h = int(pdf.r(d.get('Width', 0))), int(pdf.r(d.get('Height', 0)))
    bpc = int(pdf.r(d.get('BitsPerComponent', 8)) or 8)
    if not w or not h or bpc != 8:
        return None
    cs = pdf.r(d.get('ColorSpace'))
    n, palette = None, None
    if isinstance(cs, list) and cs:
        kind = pdf.r(cs[0])
        if kind == 'ICCBased':
            icc = pdf.r(cs[1])
            n = int(pdf.r(icc.dict.get('N', 3))) if isinstance(icc, Stream) else 3
        elif kind == 'Indexed' and len(cs) >= 4:
            base = pdf.r(cs[1])
            if isinstance(base, list):
                base = pdf.r(base[0])
            lut = pdf.r(cs[3])
            lut = pdf.decode(lut) if isinstance(lut, Stream) else lut
            bn = 1 if base in ('DeviceGray', 'CalGray') else 3 if base in ('DeviceRGB', 'CalRGB', 'ICCBased') else None
            if not bn or not isinstance(lut, bytes):
                return None
            palette = (lut, bn)
            n = 1
        elif kind in ('CalRGB',):
            n = 3
        elif kind in ('CalGray',):
            n = 1
    else:
        n = {'DeviceRGB': 3, 'DeviceGray': 1, 'DeviceCMYK': 4}.get(cs)
    if n not in (1, 3, 4) or len(data) < w * h * n:
        return None
    data = data[:w * h * n]
    if palette:
        lut, bn = palette
        data = b''.join(lut[i * bn:(i + 1) * bn] or b'\0' * bn for i in data)
        n = bn
    if n == 4:   # CMYK -> RGB, naive
        out = bytearray()
        for k in range(0, len(data), 4):
            c, m, y, kk = data[k:k + 4]
            out += bytes((255 - min(255, c + kk), 255 - min(255, m + kk), 255 - min(255, y + kk)))
        data, n = bytes(out), 3
    mode = 'L' if n == 1 else 'RGB'
    smask = pdf.r(d.get('SMask'))
    if isinstance(smask, Stream):
        try:
            alpha = pdf.decode(smask)
            if int(pdf.r(smask.dict.get('Width', 0))) == w and int(pdf.r(smask.dict.get('Height', 0))) == h and len(alpha) >= w * h:
                merged = bytearray()
                for p in range(w * h):
                    merged += data[p * n:(p + 1) * n]
                    merged.append(alpha[p])
                data, mode = bytes(merged), 'LA' if n == 1 else 'RGBA'
        except PdfError:
            pass
    return png(w, h, data, mode), 'png'
