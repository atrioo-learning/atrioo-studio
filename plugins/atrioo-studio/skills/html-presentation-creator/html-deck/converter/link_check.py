#!/usr/bin/env python3
"""Check the web links of a course before the training, so the deck knows what to do with each one.

usage: python3 converter/link_check.py <courseDir> [--no-snapshots] [--browser PATH] [--timeout 10] [--allow-private]

Many sites forbid being shown inside another page (X-Frame-Options, CSP frame-ancestors): in the deck's
viewer they stay blank. This looks at the headers of every web page the course links to and writes to
course.json, top level:

  "links": {"https://example.com/guide": {"embed": false, "image": "media/link-01.jpg", "title": "Guide", "checked": "2026-12-20"}}

- embed true: the deck shows the live page in its viewer;
- embed false: the deck shows the snapshot (image) with a button to open the real page, or, with no
  snapshot, opens the page in a new tab with one click;
- a link that could not be checked is left out: the deck shows it in its viewer, as before.

Snapshots are taken with Chrome, Edge or Chromium in headless mode (found on the computer, or --browser),
only for pages that cannot be shown inside the deck, and never for sign-in pages. YouTube and Vimeo are
left alone: the deck plays them itself. Standard library only. Checking sends one request to each linked
site and, for snapshots, opens it in a headless browser.

Safe on a server (Studio): only http and https on ports 80 and 443; names that resolve to private,
loopback, link-local (cloud metadata), multicast or reserved addresses are refused, again at every
redirect (at most 3); the body read stops at 64 KB; at most 30 links per course; snapshots are off unless
asked for, use a throwaway profile with Chrome's own sandbox, and are dropped above 800 KB. A link that
fails is left as it was and never stops the conversion. --allow-private lets intranet pages (any port) be
checked on your own computer; never use it on a server.
"""
import argparse
import datetime
import html
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

UA = 'html-deck-link-check/1.0 (checks whether a linked page can be shown inside a training deck)'
VIDEO_HOST = re.compile(r'(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com|vimeo\.com)$', re.I)
SIGN_IN = re.compile(r'(^|[/._-])(login|log-in|signin|sign-in|sign_in|auth|oauth|sso|account/login)([/._?-]|$)', re.I)
SIGN_IN_TITLE = re.compile(r'\b(sign in|log in|login|iniciar sesi[oó]n|acceder|anmelden|connexion)\b', re.I)
MAX_LINKS, MAX_REDIRECTS, MAX_BODY, MAX_SNAPSHOT = 30, 3, 64_000, 800_000
BROWSERS = [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
]


def norm(url):
    """The form the deck's URL parser gives (a bare domain gets its "/")."""
    u = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path or '/', u.query, u.fragment))


def links_of(course):
    """Web pages the course links to: <a href> in any text, and video slides that point at a web page."""
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get('type') == 'video' and isinstance(o.get('url'), str):
                found.append(o['url'])
            for k, v in o.items():
                if k not in ('notes', 'links'):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and 'href' in o:
            found.extend(html.unescape(m) for m in re.findall(r'href\s*=\s*"(https?://[^"]+)"', o))
    walk(course.get('slides', []))
    out = []
    for u in found:
        host = urllib.parse.urlsplit(u).hostname or ''
        if u.startswith(('http://', 'https://')) and not VIDEO_HOST.search(host) and norm(u) not in out:
            out.append(norm(u))
    return out


def frame_allowed(headers):
    """False when the site forbids being shown in a frame of another site."""
    if headers.get('X-Frame-Options'):
        return False
    for csp in headers.get_all('Content-Security-Policy') or []:
        m = re.search(r'frame-ancestors([^;]*)', csp, re.I)
        if m and '*' not in m.group(1).split():
            return False
    return True


class Refused(Exception):
    pass


def safe_target(url, allow_private=False):
    """Refuse what is not a public web page: other schemes or ports, and (unless allowed) names that
    resolve to private, loopback, link-local, multicast or reserved addresses, in IPv4 and IPv6."""
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password:
        raise Refused('not an http(s) address')
    port = u.port or (443 if u.scheme == 'https' else 80)
    if allow_private:       # your own computer: intranet pages and any port
        return
    if port not in (80, 443):
        raise Refused(f'port {port}')
    try:
        infos = socket.getaddrinfo(u.hostname, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as e:
        raise Refused(f'name not found ({e})')
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split('%')[0])
        if getattr(ip, 'ipv4_mapped', None):
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local or ip.is_loopback or ip.is_private:
            raise Refused(f'{u.hostname} is not a public address')


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def __init__(self, allow_private):
        self.allow_private = allow_private

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_target(newurl, self.allow_private)      # checked again at every hop
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, timeout, allow_private=False):
    """(final url, frame allowed, page title) or None when the page cannot be reached or is refused."""
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'text/html,*/*;q=0.8', 'Accept-Language': 'en,es;q=0.8'})
    try:
        safe_target(url, allow_private)
        opener = urllib.request.build_opener(_Redirects(allow_private))
        with opener.open(req, timeout=timeout) as r:
            body = r.read(MAX_BODY).decode(r.headers.get_content_charset() or 'utf-8', 'replace')
            t = re.search(r'<title[^>]*>(.*?)</title>', body, re.I | re.S)
            title = re.sub(r'\s+', ' ', re.sub(r'[<>]', '', html.unescape(re.sub(r'<[^>]*>', '', t.group(1))))).strip()[:200] if t else ''
            return r.geturl(), frame_allowed(r.headers), title
    except (Refused, urllib.error.URLError, OSError, ValueError, LookupError):
        return None


def find_browser(given=None):
    for b in ([given] if given else []) + BROWSERS + [shutil.which(x) for x in ('google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge', 'msedge', 'chrome')]:
        if b and os.path.exists(b):
            return b
    return None


# what a snapshot must not show: bot checks, consent walls, blocks, and anything with an IP address on it
# (cookie banners are not matched: almost every page carries one in its code, mostly hidden)
NOT_A_PAGE = re.compile(r"captcha|not a robot|no soy un robot|unusual traffic|tr[aá]fico inusual|verify (that )?you are (a )?human|"
                        r"are you a robot|just a moment|access denied|acceso denegado|before you continue|antes de ir a|"
                        r"enable javascript to continue|activa javascript para continuar|"
                        r"\b\d{1,3}(\.\d{1,3}){3}\b|\b[0-9a-f]{1,4}(:[0-9a-f]{1,4}){5,7}\b", re.I)


def snapshot(browser, url, path, timeout=45):
    """A 1280×800 JPEG of the page, taken by a headless browser with a throwaway profile (Chrome's own
    sandbox stays on). The page's text is read first: a bot check, a cookie wall, a block page or anything
    showing an IP address gives no snapshot."""
    prof = tempfile.mkdtemp(prefix='hd-snap-')
    base = [browser, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--mute-audio', '--no-first-run',
            '--no-default-browser-check', '--disable-extensions', '--disable-sync', f'--user-data-dir={prof}',
            '--window-size=1280,800', '--force-prefers-reduced-motion', '--virtual-time-budget=5000']
    try:
        dom = subprocess.run(base + ['--dump-dom', url], capture_output=True, timeout=timeout).stdout.decode('utf-8', 'replace')
        text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<(script|style)[^>]*>.*?</\1>|<[^>]+>', ' ', dom, flags=re.S | re.I)))
        if len(text.strip()) < 40 or NOT_A_PAGE.search(text[:20000]):
            return False
        subprocess.run(base + [f'--screenshot={path}', url], capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    ok = os.path.exists(path) and 2000 < os.path.getsize(path) <= MAX_SNAPSHOT
    if not ok and os.path.exists(path):
        os.remove(path)
    return ok


def check_links(course, course_dir, capture=False, browser=None, timeout=10, allow_private=False, log=None):
    """For Studio and scripts: the course with its "links" filled in (snapshots in course_dir/media only
    if capture). Never raises: on any failure the course comes back as it was."""
    log = log or (lambda *_: None)
    try:
        return _check(dict(course), course_dir, capture, browser, timeout, allow_private, log)
    except Exception as e:      # a link check must never stop a conversion
        log(f'link check skipped: {e}')
        return course


def _check(course, course_dir, capture, browser, timeout, allow_private, log):
    urls = links_of(course)
    if len(urls) > MAX_LINKS:
        log(f'{len(urls)} links: only the first {MAX_LINKS} are checked')
        urls = urls[:MAX_LINKS]
    old = course.get('links') or {}
    for k in list(old):                      # snapshots of links that are no longer in the course
        if k not in urls and old[k].get('image'):
            try:
                os.remove(os.path.join(course_dir, old[k]['image']))
            except OSError:
                pass
    links, today = {}, datetime.date.today().isoformat()
    br = find_browser(browser) if capture else None
    if capture and not br:
        log('No Chrome, Edge or Chromium found: links are checked, but without snapshots.')
    for n, url in enumerate(urls, 1):
        res = fetch(url, timeout, allow_private)
        if res is None:
            if url in old:
                links[url] = old[url]
            log(f'  ? {url}: could not be reached or refused, left as it was')
            continue
        final, allowed, title = res
        entry = {'embed': allowed, 'checked': today}
        if title:
            entry['title'] = title
        sign_in = SIGN_IN.search(urllib.parse.urlsplit(final).path) or SIGN_IN_TITLE.search(title or '')
        if not allowed and br and not sign_in and fetch_ok_for_browser(url, allow_private):
            os.makedirs(os.path.join(course_dir, 'media'), exist_ok=True)
            rel = f'media/link-{n:02d}.jpg'
            if snapshot(br, url, os.path.join(course_dir, rel)):
                entry['image'] = rel
        links[url] = entry
        what = 'shown in the deck' if allowed else ('snapshot in the deck' if entry.get('image') else
                                                   'opens in a new tab' + (' (sign-in page: no snapshot)' if sign_in else ' (no usable snapshot)' if br else ''))
        log(f'  {"✓" if allowed else "→"} {url}: {what}')
    if links:
        course['links'] = links
    else:
        course.pop('links', None)
    return course


def fetch_ok_for_browser(url, allow_private):
    try:
        safe_target(url, allow_private)
        return True
    except Refused:
        return False


def check_course(course_dir, snapshots=True, browser=None, timeout=10, allow_private=False, log=print):
    """Check the links of the course in course_dir and save course.json. Returns the "links" dict."""
    cpath = os.path.join(course_dir, 'course.json')
    with open(cpath, encoding='utf-8') as f:
        course = json.load(f)
    new = check_links(course, course_dir, snapshots, browser, timeout, allow_private, log)
    with open(cpath, 'w', encoding='utf-8') as f:
        json.dump(new, f, ensure_ascii=False, indent=1)
        f.write('\n')
    return new.get('links') or {}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('course')
    ap.add_argument('--no-snapshots', action='store_true', help='only check the headers')
    ap.add_argument('--browser', help='path to Chrome, Edge or Chromium for the snapshots')
    ap.add_argument('--timeout', type=int, default=10)
    ap.add_argument('--allow-private', action='store_true', help='also check intranet pages (your own computer only, never on a server)')
    a = ap.parse_args()
    if not os.path.isfile(os.path.join(a.course, 'course.json')):
        sys.exit(f'no course.json in {a.course}')
    links = check_course(a.course, not a.no_snapshots, a.browser, a.timeout, a.allow_private)
    shown = sum(1 for v in links.values() if v['embed'])
    snaps = sum(1 for v in links.values() if v.get('image'))
    print(f'{len(links)} links checked: {shown} shown in the deck, {snaps} as snapshots, {len(links) - shown - snaps} open in a new tab')


if __name__ == '__main__':
    main()
