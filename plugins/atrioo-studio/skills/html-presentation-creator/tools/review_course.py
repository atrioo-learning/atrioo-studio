#!/usr/bin/env python3
"""Review a redesigned course before you build it: is it a live session, or still a text deck?

usage: python3 review_course.py <course>

Prints what to fix, slide by slide, and exits with 1 while something must be fixed:
- too many text slides (bullets, image-text, columns, table, quote): at most 40% of the content slides;
- three or more text slides in a row with nothing for the group to do;
- the same activity type three times in a row (four for quiz), or one type for more than 20% of the activities;
- a stretch of 5 content slides without any activity;
- learning goals with a single line, empty sections, "Slide N" titles;
- a practice in pairs or groups that the goals or the agenda announce and no later slide has;
- titles that are sentences, and slides with more than about 120 words on screen;
- text too long for its box (it would shrink to an unreadable size): bullets, model parts,
  comparison cells, role-play scenarios, flip cards.
It also points at text slides that look like one of the visual types (model, compare, conversation,
role-play, flip cards). Standard library only.
"""
import json
import os
import re
import sys

TEXT = {'bullets', 'image-text', 'columns', 'table', 'quote'}
FRAME = {'cover', 'section', 'closing', 'objectives', 'video'}
VISUAL = {'model', 'compare', 'conversation', 'role-play'}
MAX_TEXT_SHARE = 0.40
MAX_TYPE_SHARE = 0.20      # one activity type, of the activities (models and comparisons apart)
SERIES = {'quiz': 4}        # how many in a row are fine: a short series of quiz questions, otherwise 2


def plain(x):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', x or '')).strip()


def words(x):
    return len(plain(x).split())


def texts(s):
    out = []
    for k in ('bullets', 'paragraphs', 'points', 'items'):
        for b in s.get(k) or []:
            out.append(b if isinstance(b, str) else ' '.join(str(v) for v in (b.values() if isinstance(b, dict) else [b])))
    for col in s.get('columns') or []:
        out += [x for x in col.get('bullets') or [] if isinstance(x, str)]
    if s.get('text'):
        out.append(s['text'])
    return out


def hint(s):
    """Which visual type a text slide looks like, if any."""
    t = ' '.join(plain(x) for x in [s.get('title', '')] + texts(s)).lower()
    lines = texts(s)
    if re.search(r'\b(vs\.?|versus|instead of|before and after|do\'?s and don\'?ts|myth|fact)\b', t):
        return 'compare (two sides, row by row)'
    if re.search(r'\b(dialogue|dialog|conversation|says?:|replies|manager \w+ and)\b', t) or sum(1 for x in lines if re.match(r'^\s*[A-Z][a-z]+:\s', plain(x))) >= 2:
        return 'conversation (messages on a phone, one by one)'
    if re.search(r'\b(role[- ]?play|in pairs|in trios|observer|scenario)\b', t):
        return 'role-play (roles, rounds, scenarios)'
    # a model is a set of parts: said in the title ("The 5 steps of..."), or lines that start with the letters or step numbers.
    # A text that only mentions a model by name ("apply the LEARN model") is not one.
    head = plain(s.get('title', '')).lower()
    if re.search(r'\b(framework|steps?|stages?|phases?|acronym|pillars?)\b', head) or (
            2 <= len(lines) <= 6 and all(re.match(r'^\s*([A-Z])\b[\s:.\-–]', plain(x)) for x in lines)):
        return 'model (one tile per part, built step by step)'
    if any(plain(x).endswith('?') for x in lines) and len(lines) >= 2:
        return 'a question activity (poll, quiz, open-question, word-cloud, flip-cards)'
    return ''


OFF_SCREEN = {'notes', 'explain', 'label', 'pollId', 'chatHint', 'image', 'alt', 'url', 'type', 'theme', 'color', 'tone',
              'result', 'correct', 'icon', 'letter', 'badge', 'from', 'tapLabel', 'ariaLabel'}
MAX_SCREEN_WORDS = 120


def screen_words(x, key=''):
    """Words a slide shows on screen (notes, explain and settings left out)."""
    if key in OFF_SCREEN:
        return 0
    if isinstance(x, str):
        return words(x)
    if isinstance(x, list):
        return sum(screen_words(v) for v in x)
    if isinstance(x, dict):
        return sum(screen_words(v, k) for k, v in x.items())
    return 0


def long_text(i, s):
    """Text that would not fit its box at a readable size."""
    issues = []
    t = s.get('type')
    lim = lambda label, x, n: issues.append(f'{i}: {label} has {words(x)} words (keep it under {n})') if words(x) > n else None
    if t in ('bullets', 'image-text'):
        bl = [b for b in (s.get('bullets') or []) + (s.get('paragraphs') or []) if isinstance(b, str)]
        if len(bl) > (7 if t == 'bullets' else 6):
            issues.append(f'{i}: {len(bl)} bullets (at most {7 if t == "bullets" else 6}): split it or turn it into an activity')
        total = sum(words(b) for b in bl)
        if total > (90 if t == 'bullets' else 60):
            issues.append(f'{i}: {total} words of bullets: too much to read on screen; move detail to the notes')
    if t == 'model':
        for p in s.get('parts') or []:
            lim(f'part "{plain(p.get("name"))}"', ' '.join([p.get('text') or ''] + (p.get('points') or [])), 26 if len(s['parts']) >= 5 else 40)
    if t == 'compare':
        for r in s.get('rows') or []:
            lim('a comparison cell', r.get('left'), 16)
            lim('a comparison cell', r.get('right'), 16)
    if t == 'role-play':
        n = len(s.get('scenarios') or [])
        for sc in s.get('scenarios') or []:
            lim(f'scenario "{plain(sc.get("title"))}"', sc.get('text'), 22 if n >= 4 else 34)
        for r in s.get('roles') or []:
            lim(f'role "{plain(r.get("name"))}"', r.get('task'), 24)
    if t == 'flip-cards':
        for c in s.get('cards') or []:
            lim('a card back', c.get('back'), 40)
    if t == 'conversation':
        for m in s.get('messages') or []:
            lim('a message', m.get('text'), 40)
    return issues


PAIRS = re.compile(r'\b(in pairs|in trios|in small groups|role[- ]?plays?|breakout rooms?|en parejas|por parejas|en tr[ií]os|'
                   r'en grupos peque[ñn]os|juegos? de rol(es)?)\b', re.I)


def broken_promise(slides):
    """A practice in pairs or groups that the goals or the agenda announce and no later slide has."""
    for i, s in enumerate(slides, 1):
        if s.get('type') != 'objectives' and not re.fullmatch(r'(the )?(agenda|contents?|contenidos?|[ií]ndice)', plain(s.get('title')).lower()):
            continue
        for x in texts(s):
            m = PAIRS.search(plain(x))
            if m and not any(o.get('type') == 'role-play' or (o.get('type') not in FRAME and PAIRS.search(plain(' '.join(
                    [str(o.get(k) or '') for k in ('title', 'question', 'text', 'chatHint')] + texts(o))))) for o in slides[i:]):
                return (f'{i}: it announces "{plain(x)[:80]}", but no later slide does it. Add it where it belongs '
                        '(`role-play`, with cases taken from the original).')
    return ''


def review(course):
    slides = course['slides']
    must, should = [], []
    content = [(i, s) for i, s in enumerate(slides, 1) if s.get('type') not in FRAME]
    text = [(i, s) for i, s in content if s.get('type') in TEXT]
    share = len(text) / len(content) if content else 0
    if share > MAX_TEXT_SHARE:
        must.append(f'{len(text)} of {len(content)} content slides are text slides ({share:.0%}); at most {MAX_TEXT_SHARE:.0%}. '
                    'Turn some into activities or visual types (see the hints below), or merge them.')
    run, gap = [], 0
    for i, s in enumerate(slides, 1):
        t = s.get('type')
        if t in TEXT:
            run.append(i)
        elif t not in FRAME:
            run = []
        if len(run) == 3:
            must.append(f'{run[0]}–{run[-1]}: three text slides in a row. Give the group something to do in between.')
        if t in FRAME:
            continue
        gap = 0 if t not in TEXT else gap + 1
        if gap == 5:
            must.append(f'{i - 4}–{i}: five content slides without an activity or a visual type.')
    promise = broken_promise(slides)
    if promise:
        must.append(promise)
    for i, s in enumerate(slides, 1):
        t = s.get('type')
        if t == 'objectives' and len(s.get('items') or s.get('bullets') or []) < 2:
            must.append(f'{i}: learning goals with a single line. Write 2 to 4 concrete goals, or put the goal on the cover subtitle and drop the slide.')
        if re.fullmatch(r'(slide|diapositiva)\s*\d+', plain(s.get('title') or s.get('label') or ''), re.I):
            must.append(f'{i}: the title is "{plain(s.get("title") or s.get("label"))}": give it a real one.')
        if t == 'section' and not plain(s.get('title')):
            must.append(f'{i}: empty section.')
        must += long_text(i, s)
        title = plain(s.get('title') or '')
        if t not in FRAME and title and (len(title.split()) > 12 or re.search(r'([.;]|…|\.\.\.)$', title)):
            must.append(f'{i}: the title is a sentence ("{title[:60]}"): give it a short title, 2 to 8 words, and put the sentence on the slide or in the notes.')
        sw = screen_words(s)
        if t not in FRAME and sw > MAX_SCREEN_WORDS:
            must.append(f'{i}: {sw} words on screen (at most about {MAX_SCREEN_WORDS}): keep the key words, move the explanation to the notes or split the slide.')
        if t in TEXT:
            h = hint(s)
            if h:
                should.append(f'{i} ({t}, "{plain(s.get("title"))[:50]}"): looks like {h}.')
    # variety: the same activity again and again tires the group
    acts = [(i, s.get('type')) for i, s in content if s.get('type') not in TEXT | {'model', 'compare'}]
    k = 0
    while k < len(slides):
        t, j = slides[k].get('type'), k
        while j + 1 < len(slides) and slides[j + 1].get('type') == t:
            j += 1
        if t not in TEXT | FRAME and j - k + 1 > SERIES.get(t, 2):
            must.append(f'{k + 1}–{j + 1}: {j - k + 1} {t} slides in a row. Change some to another type that fits.')
        k = j + 1
    if len(acts) >= 8:
        count = {}
        for _, t in acts:
            count[t] = count.get(t, 0) + 1
        for t, n in sorted(count.items(), key=lambda x: -x[1]):
            if n / len(acts) > MAX_TYPE_SHARE and n > 2:
                must.append(f'{n} of {len(acts)} activities are {t} ({n / len(acts):.0%}); at most {MAX_TYPE_SHARE:.0%}. '
                            'Look in the table of the skill for more specific types (stats, estimate, chain, iceberg, reframe, sort-circles...).')
    used = {s.get('type') for s in slides}
    if not used & VISUAL and len(content) >= 8:
        should.append('No visual type at all (model, compare, conversation, role-play): models, comparisons, dialogues and role plays in the original should use them.')
    return must, should


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(os.path.join(sys.argv[1], 'course.json'), encoding='utf-8') as f:
        course = json.load(f)
    must, should = review(course)
    types = {}
    for s in course['slides']:
        types[s.get('type')] = types.get(s.get('type'), 0) + 1
    print(f'{len(course["slides"])} slides: ' + ', '.join(f'{k} {v}' for k, v in sorted(types.items(), key=lambda x: -x[1])))
    if must:
        print('\nMust fix:')
        print('\n'.join(f'- {x}' for x in must))
    if should:
        print('\nWorth a look:')
        print('\n'.join(f'- {x}' for x in should))
    if not must and not should:
        print('Nothing to fix.')
    sys.exit(1 if must else 0)


if __name__ == '__main__':
    main()
