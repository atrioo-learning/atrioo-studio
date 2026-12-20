#!/usr/bin/env python3
"""SCORM 1.2 package from a built learner deck, for courses that also live in an LMS.

    python3 build/scorm.py courses/demo-remote-teams         -> dist/demo-remote-teams/<id>-scorm.zip
    python3 build/build.py courses/demo-remote-teams --scorm  (same, after building)

The zip holds imsmanifest.xml and index.html: the learner deck with engine/js/scorm.js after deck.js.
The deck still needs nothing else (fonts and images are inside it). In the LMS it reports completion
(last slide reached), the slide where the learner left off, the time spent and, if the course has
quiz questions (type quiz in polls), the share answered correctly as a score out of 100.
"""
import argparse
import io
import json
import os
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BRIDGE = os.path.join(ROOT, 'engine', 'js', 'scorm.js')


def manifest(ident, title):
    t = escape(title)
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{escape(ident)}" version="1.0"
  xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>1.2</schemaversion>
  </metadata>
  <organizations default="org-1">
    <organization identifier="org-1">
      <title>{t}</title>
      <item identifier="item-1" identifierref="res-1" isvisible="true">
        <title>{t}</title>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="res-1" type="webcontent" adlcp:scormtype="sco" href="index.html">
      <file href="index.html"/>
    </resource>
  </resources>
</manifest>
'''


def with_bridge(learner_html):
    """The learner deck with the SCORM bridge as the last script of the page."""
    with open(BRIDGE, encoding='utf-8') as f:
        js = f.read().replace('</', '<\\/')
    i = learner_html.rindex('</body>')
    return learner_html[:i] + '<script>\n' + js + '</script>\n' + learner_html[i:]


def package(learner_html, course_id, title):
    """Bytes of the SCORM 1.2 zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('imsmanifest.xml', manifest('atrioo-' + course_id, title))
        z.writestr('index.html', with_bridge(learner_html))
    return buf.getvalue()


def make(course_dir, dist_dir=None):
    """Write <id>-scorm.zip next to the built decks and return its path (builds first if needed)."""
    course_dir = os.path.abspath(course_dir)
    with open(os.path.join(course_dir, 'course.json'), encoding='utf-8') as f:
        course = json.load(f)
    slug = course.get('id') or os.path.basename(course_dir)
    dist_dir = dist_dir or os.path.join(ROOT, 'dist', slug)
    learner = os.path.join(dist_dir, 'deck-learner.html')
    if not os.path.exists(learner):
        from build import build
        build(course_dir, dist_dir)
    with open(learner, encoding='utf-8') as f:
        data = package(f.read(), slug, course['title'])
    out = os.path.join(dist_dir, slug + '-scorm.zip')
    with open(out, 'wb') as f:
        f.write(data)
    print(f'{slug}: SCORM 1.2 package {len(data) // 1024} KB -> {out}')
    return out


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('course_dir')
    ap.add_argument('--dist', help='folder with the built decks (default dist/<id>)')
    a = ap.parse_args()
    make(a.course_dir, a.dist)
