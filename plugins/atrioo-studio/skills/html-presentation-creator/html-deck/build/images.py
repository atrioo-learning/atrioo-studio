"""Smaller copies of big photos for the deck, so a course with full-size photos does not weigh 20 MB.

Python has no image library in its standard library, so this uses a tool the computer already has:
sips (macOS), ImageMagick (magick or convert) or, on Windows, PowerShell with System.Drawing. With none
of them, or when the tool fails or takes too long, the photo goes into the deck as it is.

- Only JPEG and PNG files over SIZE_MIN bytes. The longest side becomes at most MAX_SIDE pixels.
- A PNG without transparency becomes a JPEG; one with transparency stays a PNG.
- The copy is kept only if it is smaller. The original in media/ is never changed.
- Copies are cached in <course>/.cache/images/, one file per original (its path, size and date in the
  name), so each project keeps its own and a rebuild does not shrink the same photo again.
- Tools are called with an argument list (no shell) and a timeout.
"""
import hashlib
import os
import shutil
import struct
import subprocess
import tempfile

SIZE_MIN = 250_000
MAX_SIDE = 1600
QUALITY = 80
TIMEOUT = 30

PS_SCRIPT = r'''param([string]$In, [string]$Out, [string]$Fmt, [int]$Max, [long]$Q)
Add-Type -AssemblyName System.Drawing
$src = [System.Drawing.Image]::FromFile($In)
try {
  $r = [Math]::Min(1.0, $Max / [Math]::Max($src.Width, $src.Height))
  $w = [int]($src.Width * $r); $h = [int]($src.Height * $r)
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
  $g.DrawImage($src, 0, 0, $w, $h); $g.Dispose()
  if ($Fmt -eq 'jpeg') {
    $codec = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }
    $p = New-Object System.Drawing.Imaging.EncoderParameters 1
    $p.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, $Q)
    $bmp.Save($Out, $codec, $p)
  } else { $bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png) }
  $bmp.Dispose()
} finally { $src.Dispose() }
'''


def _png_has_alpha(path):
    """True for a PNG with an alpha channel or a transparency chunk (then it stays a PNG)."""
    try:
        with open(path, 'rb') as f:
            head = f.read(64 * 1024)
    except OSError:
        return True
    if head[:8] != b'\x89PNG\r\n\x1a\n' or len(head) < 26:
        return True
    color_type = head[25]
    return color_type in (4, 6) or b'tRNS' in head


def _kind(path):
    with open(path, 'rb') as f:
        sig = f.read(8)
    if sig[:3] == b'\xff\xd8\xff':
        return 'jpeg'
    if sig == b'\x89PNG\r\n\x1a\n':
        return 'png'
    return None


def _run(args):
    try:
        r = subprocess.run(args, capture_output=True, timeout=TIMEOUT)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _with_sips(src, dst, fmt):
    sips = shutil.which('sips')
    if not sips:
        return False
    args = [sips, '-Z', str(MAX_SIDE), '--setProperty', 'format', fmt]
    if fmt == 'jpeg':
        args += ['--setProperty', 'formatOptions', str(QUALITY)]
    return _run(args + [src, '--out', dst])


def _with_magick(src, dst, fmt):
    tool = shutil.which('magick') or shutil.which('convert')
    if not tool or (os.name == 'nt' and not tool.lower().endswith('magick.exe')):
        return False          # on Windows, convert.exe is the disk tool, not ImageMagick
    args = [tool, src + '[0]', '-auto-orient', '-resize', f'{MAX_SIDE}x{MAX_SIDE}>', '-strip']
    if fmt == 'jpeg':
        args += ['-background', 'white', '-flatten', '-quality', str(QUALITY)]
    return _run(args + [f'{fmt}:{dst}'])


def _with_powershell(src, dst, fmt):
    if os.name != 'nt':
        return False
    ps = shutil.which('powershell') or shutil.which('pwsh')
    if not ps:
        return False
    fd, script = tempfile.mkstemp(suffix='.ps1')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(PS_SCRIPT)
        return _run([ps, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', script,
                     src, dst, fmt, str(MAX_SIDE), str(QUALITY)])
    finally:
        try:
            os.remove(script)
        except OSError:
            pass


def smaller(path, course_dir):
    """The path of a smaller copy of the photo at path, or path itself when it is small or cannot be shrunk."""
    try:
        st = os.stat(path)
        if st.st_size < SIZE_MIN:
            return path
        kind = _kind(path)
        if kind is None:
            return path
        fmt = 'png' if kind == 'png' and _png_has_alpha(path) else 'jpeg'
        key = hashlib.sha1(f'{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{MAX_SIDE}|{QUALITY}'.encode()).hexdigest()[:16]
        cache = os.path.join(course_dir, '.cache', 'images')
        out = os.path.join(cache, f'{key}.{"jpg" if fmt == "jpeg" else "png"}')
        if os.path.isfile(out):
            return out if os.path.getsize(out) < st.st_size else path
        skip = out + '.keep'          # an earlier try gave nothing smaller: do not try again
        if os.path.isfile(skip):
            return path
        os.makedirs(cache, exist_ok=True)
        tmp = out + '.tmp.' + ('jpg' if fmt == 'jpeg' else 'png')
        for tool in (_with_sips, _with_magick, _with_powershell):
            if tool(path, tmp, fmt) and os.path.isfile(tmp) and 0 < os.path.getsize(tmp):
                break
        else:
            if os.path.exists(tmp):
                os.remove(tmp)
            return path
        if os.path.getsize(tmp) >= st.st_size:
            os.remove(tmp)
            open(skip, 'w').close()
            return path
        os.replace(tmp, out)
        return out
    except Exception:          # a smaller photo is a nice-to-have: never stop a build for it
        return path
