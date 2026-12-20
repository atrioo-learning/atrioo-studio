#!/usr/bin/env python3
"""Pictures of the original's slides or pages, so the designer can see what the text alone does not say.

usage: python3 render_original.py <original> <outDir>

Writes <outDir>/original.pdf when it can, then slide-NN.png for every slide and sheet-N.png contact
sheets (12 numbered slides each). Tries, in order:
  1. LibreOffice (soffice), on any system;
  2. on macOS, Microsoft PowerPoint or Keynote (for .ppt/.pptx) and Microsoft Word or Pages (for .doc/.docx);
  3. a PDF original is used as it is.
PDF pages become PNG files with pdftoppm (poppler) or, on macOS, with the bundled pdf2png.swift.
Prints what it made, or why it could not. Standard library only.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd, timeout=600):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def with_soffice(src, out_pdf):
    soffice = shutil.which('soffice') or shutil.which('libreoffice') or \
        next((p for p in ('/Applications/LibreOffice.app/Contents/MacOS/soffice',) if os.path.exists(p)), None)
    if not soffice:
        return False
    tmp = tempfile.mkdtemp()
    if not run([soffice, '--headless', '--convert-to', 'pdf', '--outdir', tmp, src]):
        return False
    made = [f for f in os.listdir(tmp) if f.endswith('.pdf')]
    if not made:
        return False
    shutil.move(os.path.join(tmp, made[0]), out_pdf)
    return True


def osa_escape(s):
    return s.replace('\\', '\\\\').replace('"', '\\"')


def with_mac_app(src, out_pdf):
    if sys.platform != 'darwin':
        return False
    ext = os.path.splitext(src)[1].lower()
    s, o = osa_escape(os.path.abspath(src)), osa_escape(os.path.abspath(out_pdf))
    scripts = []
    if ext in ('.ppt', '.pptx') and os.path.exists('/Applications/Microsoft PowerPoint.app'):
        scripts.append(f'''tell application "Microsoft PowerPoint"
  open (POSIX file "{s}")
  set p to active presentation
  save p in (POSIX file "{o}") as save as PDF
  close p saving no
end tell''')
    if ext in ('.ppt', '.pptx') and any(os.path.exists(f'/Applications/{a}.app') for a in ('Keynote', 'Keynote Creator Studio')):
        scripts.append(f'''tell application "Keynote"
  set d to open (POSIX file "{s}")
  export d to (POSIX file "{o}") as PDF
  close d saving no
end tell''')
    if ext in ('.doc', '.docx') and os.path.exists('/Applications/Microsoft Word.app'):
        scripts.append(f'''tell application "Microsoft Word"
  open (POSIX file "{s}")
  set d to active document
  save as d file name "{o}" file format format PDF
  close d saving no
end tell''')
    if ext in ('.doc', '.docx') and os.path.exists('/Applications/Pages.app'):
        scripts.append(f'''tell application "Pages"
  set d to open (POSIX file "{s}")
  export d to (POSIX file "{o}") as PDF
  close d saving no
end tell''')
    for script in scripts:
        if run(['osascript', '-e', script]) and os.path.exists(out_pdf):
            return True
    return False


def pages_to_png(pdf, out_dir):
    if shutil.which('pdftoppm') and run(['pdftoppm', '-png', '-r', '96', pdf, os.path.join(out_dir, 'slide')]):
        for f in os.listdir(out_dir):        # slide-1.png -> slide-01.png
            if f.startswith('slide-') and f.endswith('.png'):
                n = f[6:-4]
                if n.isdigit():
                    os.rename(os.path.join(out_dir, f), os.path.join(out_dir, f'slide-{int(n):02d}.png'))
        return 'pdftoppm'
    if sys.platform == 'darwin' and shutil.which('swift') and \
            run(['swift', os.path.join(HERE, 'pdf2png.swift'), pdf, out_dir], timeout=900):
        return 'pdf2png.swift'
    return None


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    pdf = os.path.join(out_dir, 'original.pdf')
    if src.lower().endswith('.pdf'):
        shutil.copyfile(src, pdf)
        how = 'the original PDF'
    elif with_soffice(src, pdf):
        how = 'LibreOffice'
    elif with_mac_app(src, pdf):
        how = 'an Office or iWork app'
    else:
        sys.exit('Could not render the original: no LibreOffice, and no PowerPoint, Keynote, Word or Pages on macOS. '
                 'Design from the text and the pictures in media/ instead.')
    tool = pages_to_png(pdf, out_dir)
    sheets = sorted(f for f in os.listdir(out_dir) if f.startswith('sheet-'))
    if tool:
        print(f'Rendered with {how}; pictures with {tool}: {out_dir}/slide-NN.png'
              + (f', contact sheets {", ".join(sheets)}' if sheets else ''))
    else:
        print(f'Rendered with {how} to {pdf}, but could not turn it into pictures (no pdftoppm). '
              'Open the PDF pages directly if your tools can read PDFs.')


if __name__ == '__main__':
    main()
