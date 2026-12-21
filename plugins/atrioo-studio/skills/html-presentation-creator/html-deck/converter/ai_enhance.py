#!/usr/bin/env python3
"""AI step of the converter: improve a rule-converted course.json (phase 3).

The AI never writes HTML. It receives the schema, the course.json made by the rules and the
conversion report, and returns a new course.json that:
  - turns activity candidates into activity types (multiple choice -> flip-cards or branching, ...),
  - adds `explain` (key idea for the learner version) to every content slide,
  - structures trainer notes as {cue, time, text[]} with clicks and arrow presses,
  - keeps every piece of the original content and invents no facts or figures.
The result is validated; errors go back to the AI for repair (up to --repairs times).

Three ways to run it (the engine is independent of the AI provider):

    # 1. Write the prompt and paste it into any AI assistant; save its answer to a file
    python3 converter/ai_enhance.py courses/<id> --prompt-only
    # 2. Import that answer (JSON or text containing a ```json block)
    python3 converter/ai_enhance.py courses/<id> --apply answer.txt
    # 3. Call Claude directly (needs ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN)
    python3 converter/ai_enhance.py courses/<id> [--model claude-opus-5-5] [--effort high] [--batch]

To save output tokens the AI answers only with what changes ({"keep": n} for an unchanged slide,
"set" for changed fields); expand() rebuilds the full course. --batch halves the price (Message
Batches API) at the cost of waiting for the batch.

The rule version is kept as course.rules.json; a summary goes to ai-report.md.
Standard library only.
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'build'))
from validate import validate  # noqa: E402

sys.path.insert(0, HERE)
import ai_provider  # noqa: E402  (Claude API, Amazon Bedrock or Google Cloud: see ai_provider.py)

DEFAULT_MODEL = ai_provider.model()

GUIDELINES = """\
You are an instructional designer preparing a slide deck for LIVE online training (Microsoft Teams).
You edit a course.json file; a separate engine renders it to an interactive HTML presentation.
You never write HTML pages, CSS or JavaScript: you only fill course.json, following the JSON Schema.

## What to do
1. Keep ALL the content of the original: every title, bullet, table cell, quote and every
   sentence of the trainer notes must still be somewhere in the result (you may move it into
   another field, e.g. a question bullet becomes a flip-card, a note becomes notes.text).
   Keep slide order. Keep image paths exactly as they are and never invent one; you may leave out
   a decorative photo when an activity takes the place of its slide.
2. Turn the "activity candidates" of the conversion report into activity types of the schema
   when the content supports it:
   - multiple-choice question with one right answer -> `quiz` (`correct` = index, 0 = A);
   - multiple-choice where each option has a consequence to discuss -> `flip-cards` (front = the option,
     backTitle + back = the consequence; result "good" / "meh" / "bad"), or `branching` when the
     choice leads to further decisions;
   - opinion question with options -> `poll`; "rate / how much" -> `scale`;
     "in one word" -> `word-cloud`; open reflection ("what will you change?") -> `open-question`.
     Live questions need a unique `pollId` (lowercase, hyphens) and a `chatHint` saying how to
     answer in the meeting chat (e.g. "Type A, B or C in the chat");
   - lists of situations to classify -> `sort-circles` or `quadrants`;
   - "how stressed / how is your energy" -> `traffic-light` or `scale`;
   - closing commitments -> `action-plan`.
   Content that is not an activity also has visual types: a model, acronym or set of steps
   (each part with a name and a short text) -> `model` (`flow: true` for a process); weak vs strong,
   before vs after, myth vs fact -> `compare`; role-play instructions (roles, rounds, scenarios)
   -> `role-play`; a written dialogue (chat, call, meeting) of up to 12 lines -> `conversation`
   (`chat-scenario` for 3 lines or fewer with reactions). Use them instead of `bullets` or `table` when the content has that shape.
   More specific types, for content with these shapes:
   - 2 to 8 items that each have their own explanation (stages of a journey, areas, options, the
     tabs of a case: assumptions, what the team can do, what the person can do) -> `explore`
     (tiles to click, each shows its detail in a panel); much better than a long list or table;
   - figures or research results in the original -> `stats` (2 or 3 figures, `cite` with the source);
     a figure the group can guess first -> `estimate` (they guess, then the real value is revealed);
   - a process with a strategy or option at each stage -> `chain`;
   - what others see versus what lies underneath (behaviour and its causes) -> `iceberg`;
   - a thought or sentence and a better way to see or say it -> `reframe` (`rewrite` to improve wording);
   - one message said to different people or in different styles -> `style-switch`;
   - naming feelings -> `emotion-wheel`; physical signals of stress or emotion -> `body-map`;
   - a short calming or focusing exercise -> `breathing`; self-check in levels -> `traffic-light`;
   - what I control, influence or cannot control -> `sort-circles`;
   - a poll, survey or evaluation form in an external tool with a link or QR code in the original -> `poll-qr` (no "options" for a form).
   `stats`, `chat-scenario`, `section` and `closing` take an optional `image` (a photo already in
   the course): a section shows it across the whole slide, a closing on the right.
   Vary the activities: prefer the most specific type that fits, and avoid the same activity type
   three times in a row.
   Do not force an activity: a plain list stays `bullets`. At most one new activity per 3 slides.
3. Add `explain` to every slide except cover and section: one or two plain sentences with the
   key idea, written for a learner reviewing the deck alone (no "as you can see", no clicks).
4. Rewrite trainer notes as {"cue", "time", "text": [...]}: cue in capitals (WELCOME, FRAME,
   DATA, INTERACT, CLICK, STORY, VOTE, BUILD, REVEAL, EXERCISE, POLL, REFLECT, PLAN, CLOSE),
   time like "~3 min", text = short paragraphs saying what to do and say, including which
   clicks or arrow presses reveal each step. Slides without notes get notes too.
5. Do not invent facts, figures, studies, names of real organizations or quotes. If an example
   needs a number, mark it as illustrative in the notes. Consequences on flip-cards must
   follow from the original notes or from common sense, never from invented data.
6. Inline HTML is allowed only with these tags: b, strong, i, em, br, span, u, small, sup, sub.
   No attributes with event handlers, no links, no scripts.
7. Write in the language of the course (field "languages"[0]). Keep "id", "title", "org",
   "languages", "source" and "theme" unchanged, except "source.converter" which becomes
   "rules-0.1+ai". If "org" is empty and the original names its organisation, you may fill it in.

## Output
Reply with one ```json code block and no commentary. To save length, do not repeat what stays the same:
{"source": {...},            only the top-level fields you change (normally just "source")
 "slides": [ ... ]}          the complete new list of slides, in order, where each item is either
  - {"keep": 3}                              original slide 3, unchanged;
  - {"keep": 3, "set": {"explain": "...", "notes": {...}}}
                                             original slide 3 with these fields replaced or added
                                             (a field set to null is removed);
  - a complete new slide object              a new slide, or one whose type changes.
Every original slide must appear once (as keep, set or rewritten), in the original order.
"""


# ---------------------------------------------------------------- prompt

def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def build_prompt(course_dir, course_file):
    course = read(course_file)
    report_path = os.path.join(course_dir, 'conversion-report.md')
    report = read(report_path) if os.path.exists(report_path) else '(no conversion report)'
    # compact: the same information in less than half the tokens
    schema = json.dumps(json.loads(read(os.path.join(ROOT, 'schema', 'course.schema.json'))),
                        ensure_ascii=False, separators=(',', ':'))
    system = GUIDELINES + '\n## JSON Schema of course.json\n```json\n' + schema + '\n```\n'
    user = ('## Conversion report\n' + report + '\n\n## Current course.json (each slide has its number in "#", '
            'only for reference: do not output it)\n```json\n' + numbered(json.loads(course)) +
            '\n```\n\nReturn the improved course.')
    return system, user


def numbered(course):
    """course.json with each slide's number in "#", so the AI can answer with {"keep": n}."""
    c = dict(course, slides=[dict({'#': i}, **sl) if isinstance(sl, dict) else sl
                             for i, sl in enumerate(course.get('slides', []), 1)])
    return json.dumps(c, ensure_ascii=False, indent=1)


def repair_prompt(course, errors, short=True):
    """Ask to fix a course that does not validate. short: the answer may use {"keep": n} on the slides
    numbered here (the API loop expands it against this course); otherwise the complete course."""
    how = ('Answer in the same short form as before, where {"keep": n} and "set" now refer to the slides '
           'numbered below.' if short else 'Return the complete course.json, without "keep" items.')
    return ('The course.json you returned (expanded below, slides numbered in "#") does not pass validation:\n- '
            + '\n- '.join(errors) + '\n\nFix only these problems. ' + how +
            ' One ```json code block, no commentary.\n\n```json\n' + numbered(course) + '\n```')


def expand(old, answer, origins=None):
    """The full course from a short answer: top-level fields not given are kept, and in "slides"
    {"keep": n} is original slide n, and {"keep": n, "set": {...}} that slide with fields replaced
    (null removes one). A complete course.json (no keep items) comes back as it is. origins, if given,
    gets the original slide number of each new slide (0 = new or rewritten)."""
    new = dict(old)
    new.update({k: v for k, v in answer.items() if k != 'slides'})
    slides, used = [], []
    for item in answer.get('slides', []):
        if isinstance(item, dict) and 'keep' in item:
            n = item['keep']
            if not isinstance(n, int) or not 1 <= n <= len(old['slides']):
                raise ValueError(f'"keep": {n!r} is not a slide number between 1 and {len(old["slides"])}')
            sl = dict(old['slides'][n - 1])
            for k, v in (item.get('set') or {}).items():
                if v is None:
                    sl.pop(k, None)
                else:
                    sl[k] = v
            slides.append(sl)
            used.append(n)
            if origins is not None:
                origins.append(n)
        else:
            if origins is not None:
                origins.append(0)
            if isinstance(item, dict):
                item = {k: v for k, v in item.items() if k != '#'}
            slides.append(item)
    if used != sorted(used) or len(set(used)) != len(used):
        raise ValueError(f'slides out of order or repeated: keep {used}')
    new['slides'] = slides
    return new


# ---------------------------------------------------------------- answer parsing

def extract_json(text):
    """Return the course object found in an AI answer (raw JSON or a ```json block)."""
    text = text.strip()
    blocks = re.findall(r'```(?:json)?\s*\n(.*?)\n```', text, re.S)
    candidates = blocks + [text]
    if '{' in text:
        candidates.append(text[text.index('{'):text.rindex('}') + 1])
    first = None
    for c in candidates:
        try:
            obj = json.loads(c)
        except ValueError as e:
            first = first or e      # the first candidate is the ```json block, if there is one
            continue
        if isinstance(obj, dict) and 'slides' in obj:
            return obj
    where = ''
    if isinstance(first, json.JSONDecodeError):
        line = (blocks[0] if blocks else text).splitlines()[first.lineno - 1:first.lineno] or ['']
        where = f': {first.msg} at line {first.lineno}, column {first.colno} of the {"json block" if blocks else "answer"}: {line[0].strip()[:120]}'
    elif first:
        where = f': {first}'
    raise ValueError(f'no course.json found in the answer{where}')


# ---------------------------------------------------------------- checks

def _texts(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            if k not in ('type', 'image', 'fit', 'imageSide', 'result', 'next', 'end', 'cue', 'time'):
                yield from _texts(v)
    elif isinstance(x, list):
        for v in x:
            yield from _texts(v)


def _norm(s):
    s = re.sub(r'<[^>]+>', ' ', s)
    s = s.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\W+', ' ', s).strip().lower()


def lost_content(old, new):
    """Original strings (of 3+ words) whose words no longer appear in order in the new course."""
    hay = ' ' + ' '.join(_norm(t) for t in _texts(new.get('slides', []))) + ' '
    lost = []
    for t in _texts(old.get('slides', [])):
        # sentence by sentence: the AI may split a note into several paragraphs
        for sent in re.split(r'(?<=[.!?:])\s+', t):
            n = _norm(sent)
            # drop list markers like "a" in "A) Fix it" that the AI may move to a letter field
            n = re.sub(r'^[a-f] ', '', n)
            if len(n.split()) >= 3 and f' {n} ' not in hay:
                lost.append(sent)
    return lost


def check_unchanged(old, new):
    errs = []
    for k in ('id', 'org', 'languages', 'theme'):
        if k == 'org' and not old.get('org'):
            continue     # an empty organisation may be filled in (it names the logo and the plan footer)
        if old.get(k) != new.get(k):
            errs.append(f'"{k}" must not change' + (': leave it out of the answer and edit "theme" in course.json itself'
                                                   if k == 'theme' else ''))
    # pictures: the AI may drop some (an activity can replace a photo slide) but never bring new ones
    old_imgs = {s['image'] for s in old['slides'] if s.get('image')}
    new_imgs = {s['image'] for s in new.get('slides', []) if isinstance(s, dict) and isinstance(s.get('image'), str) and s.get('image')}
    extra = sorted(new_imgs - old_imgs)
    if extra:
        errs.append(f'images not in the original: {extra}. Use only these: {sorted(old_imgs)}')
    return errs


def all_errors(old, new):
    return validate(new) + check_unchanged(old, new)


# ---------------------------------------------------------------- Claude API (raw HTTP: stdlib only)

def credentials():
    """Fail early, before building anything, when the AI platform is not configured."""
    try:
        ai_provider.name()
        miss = ai_provider.missing()
    except ai_provider.ProviderError as e:
        sys.exit(str(e))
    if miss:
        sys.exit(f'Missing {miss} for HD_AI_PROVIDER={ai_provider.name()}. For the Claude API:\n'
                 '  - sign in with `ant auth login`, then: export ANTHROPIC_AUTH_TOKEN=$(ant auth print-credentials --access-token)\n'
                 '  - or export ANTHROPIC_API_KEY=...\n'
                 'Or use --prompt-only with any AI assistant and import its answer with --apply.')


def call_claude(system, user, model, effort, max_tokens=64000):
    """One streamed Messages API request; returns the answer text."""
    body = {
        'model': model,
        'max_tokens': max_tokens,
        'stream': True,
        'system': system,
        'messages': [{'role': 'user', 'content': user}],
        'output_config': {'effort': effort},
        'fallbacks': 'default',  # server-side fallback if the model declines (Claude API only)
    }
    credentials()
    try:
        url, headers, data = ai_provider.prepare(body)
    except ai_provider.ProviderError as e:
        sys.exit(str(e))
    req = urllib.request.Request(url, data, headers, method='POST')
    parts, stop, usage = [], None, {}
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            for raw in r:
                line = raw.decode('utf-8').rstrip('\n')
                if not line.startswith('data:'):
                    continue
                ev = json.loads(line[5:])
                t = ev.get('type')
                if t == 'content_block_delta' and ev['delta'].get('type') == 'text_delta':
                    parts.append(ev['delta']['text'])
                    print('.', end='', flush=True, file=sys.stderr)
                elif t == 'message_start':
                    usage.update(ev['message'].get('usage', {}))
                elif t == 'message_delta':
                    stop = ev['delta'].get('stop_reason') or stop
                    usage.update(ev.get('usage', {}))
                elif t == 'error':
                    sys.exit(f'API error: {ev.get("error")}')
    except urllib.error.HTTPError as e:
        sys.exit(f'API error {e.code}: {e.read().decode("utf-8", "replace")[:800]}')
    except urllib.error.URLError as e:
        sys.exit(f'Cannot reach the API: {e.reason}')
    print(file=sys.stderr)
    print(f'  model {model}, stop {stop}, tokens in {usage.get("input_tokens")} / out {usage.get("output_tokens")}',
          file=sys.stderr)
    if stop == 'refusal':
        sys.exit('The model declined the request.')
    if stop == 'max_tokens':
        sys.exit('The answer was cut off (max_tokens): split the course or raise --max-tokens.')
    return ''.join(parts)


def _api(method, url, body=None):
    try:
        headers = {'anthropic-version': ai_provider.API_VERSION, **ai_provider.anthropic_headers()}
    except ai_provider.ProviderError as e:
        sys.exit(str(e))
    data = None
    if body is not None:
        headers['content-type'] = 'application/json'
        data = json.dumps(body).encode('utf-8')
    req = urllib.request.Request(url, data, headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read().decode('utf-8')
    except urllib.error.HTTPError as e:
        sys.exit(f'API error {e.code}: {e.read().decode("utf-8", "replace")[:800]}')
    except urllib.error.URLError as e:
        sys.exit(f'Cannot reach the API: {e.reason}')


def call_batch(system, user, model, effort, max_tokens=64000):
    """The same request through the Message Batches API: half the price, the answer comes when the batch
    ends (usually minutes, at most 24 hours). No server-side fallback in batches: on a refusal, run again
    without --batch. The batch is deleted once its result has been read."""
    if not ai_provider.supports_batch():
        sys.exit(f'--batch only works with the Claude API (HD_AI_PROVIDER=anthropic), not {ai_provider.name()}.')
    base = ai_provider.anthropic_url('/v1/messages/batches')
    params = {'model': model, 'max_tokens': max_tokens, 'system': system,
              'messages': [{'role': 'user', 'content': user}], 'output_config': {'effort': effort}}
    batch = json.loads(_api('POST', base, {'requests': [{'custom_id': 'enhance', 'params': params}]}))
    bid, wait = batch['id'], float(os.environ.get('HD_BATCH_POLL', '30'))
    print(f'  batch {bid} sent; checking every {wait:g} s (Ctrl+C stops waiting, the batch goes on in the Console)',
          file=sys.stderr)
    while batch.get('processing_status') != 'ended':
        time.sleep(wait)
        batch = json.loads(_api('GET', f'{base}/{bid}'))
        print('.', end='', flush=True, file=sys.stderr)
    print(file=sys.stderr)
    lines = [json.loads(x) for x in _api('GET', batch.get('results_url') or f'{base}/{bid}/results').splitlines() if x.strip()]
    res = next((x['result'] for x in lines if x.get('custom_id') == 'enhance'), None)
    _api('DELETE', f'{base}/{bid}')
    if not res or res.get('type') != 'succeeded':
        sys.exit(f'The batch request did not succeed: {json.dumps(res)[:600]}')
    msg = res['message']
    stop, usage = msg.get('stop_reason'), msg.get('usage', {})
    print(f'  model {msg.get("model", model)}, stop {stop}, tokens in {usage.get("input_tokens")} / out '
          f'{usage.get("output_tokens")} (batch price)', file=sys.stderr)
    if stop == 'refusal':
        sys.exit('The model declined the request. Run again without --batch (it can fall back to another model).')
    if stop == 'max_tokens':
        sys.exit('The answer was cut off (max_tokens): split the course or raise --max-tokens.')
    return ''.join(b.get('text', '') for b in msg.get('content', []) if b.get('type') == 'text')


# ---------------------------------------------------------------- write

def _origins_by_label(old, new):
    """Without the keep numbers: each new slide's original, matched by label or title (0 = none)."""
    seen, out = set(), []
    keyed = {}
    for n, o in enumerate(old['slides'], 1):
        for k in (o.get('label'), o.get('title')):
            if k and k not in keyed:
                keyed[k] = n
    for s in new['slides']:
        n = next((keyed[k] for k in (s.get('label'), s.get('title')) if k in keyed and keyed[k] not in seen), 0)
        if n:
            seen.add(n)
        out.append(n)
    return out


def summarize(old, new, lost, attempts, origins=None):
    rows = []
    olds = old['slides']
    if not origins or len(origins) != len(new['slides']):
        origins = _origins_by_label(old, new)
    for i, s in enumerate(new['slides']):
        o = olds[origins[i] - 1] if origins[i] else {}
        change = []
        if o.get('type') != s.get('type'):
            change.append(f'{o.get("type", "new")} → **{s["type"]}**')
        if s.get('explain') and not o.get('explain'):
            change.append('explain')
        n = s.get('notes') or {}
        if n.get('cue') and not (o.get('notes') or {}).get('cue'):
            change.append(f'notes {n["cue"]} {n.get("time", "")}'.strip())
        rows.append(f'| {i + 1} | {s["type"]} | {s.get("label", "")} | {", ".join(change) or "-"} |')
    out = [f'# AI enhancement: {new.get("title", "")}', '',
           f'Slides: {len(olds)} → {len(new["slides"])}. Validation attempts: {attempts}.', '',
           '| # | Type | Label | Changes |', '|---|---|---|---|', *rows, '']
    if len(olds) != len(new['slides']):
        out.append('**Slide count changed**: review the order.\n')
    dropped = [n for n in range(1, len(olds) + 1) if n not in set(origins)]
    if dropped:
        out += ['## Original slides not kept as they were', '',
                'Removed, merged into another slide or rewritten as a new one:', '']
        out += [f'- {n}. {olds[n - 1].get("label") or olds[n - 1].get("title") or olds[n - 1].get("type")}' for n in dropped]
        out.append('')
    imgs_new = {s.get('image') for s in new['slides'] if isinstance(s, dict)}
    gone = sorted({s['image'] for s in olds if s.get('image')} - imgs_new)
    if gone:
        out += ['## Pictures no longer used', '', 'They stay in media/ but are not in the deck:', '']
        out += [f'- {g}' for g in gone]
        out.append('')
    if lost:
        out += ['## Original text not found word for word', '',
                'Check that these were kept (the AI may have reworded them):', '']
        out += [f'- {t}' for t in lost]
        out.append('')
    out += ['## Review before the session', '',
            '- Read every `explain` and every flip-card consequence: the AI may simplify.',
            '- Figures that are not in the original must be marked as illustrative.',
            '- Translations (i18n/*.json) are not updated by this step.', '']
    return '\n'.join(out)


def write_result(course_dir, old, new, attempts, build_it, origins=None):
    new.setdefault('source', {})['converter'] = 'rules-0.1+ai'
    cpath = os.path.join(course_dir, 'course.json')
    backup = os.path.join(course_dir, 'course.rules.json')
    if not os.path.exists(backup):
        shutil.copyfile(cpath, backup)
    with open(cpath, 'w', encoding='utf-8') as f:
        json.dump(new, f, ensure_ascii=False, indent=2)
        f.write('\n')
    lost = lost_content(old, new)
    with open(os.path.join(course_dir, 'ai-report.md'), 'w', encoding='utf-8') as f:
        f.write(summarize(old, new, lost, attempts, origins))
    print(f'Wrote {cpath} (rules version kept in course.rules.json)')
    print(f'Report: {os.path.join(course_dir, "ai-report.md")}' + (f' — {len(lost)} texts to check' if lost else ''))
    if build_it:
        from build import build
        build(course_dir)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('course_dir')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--prompt-only', action='store_true', help='write ai-prompt.md and stop')
    g.add_argument('--apply', metavar='FILE', help='import an AI answer from a file')
    ap.add_argument('--model', default=DEFAULT_MODEL)
    ap.add_argument('--effort', default='high', choices=['low', 'medium', 'high', 'xhigh', 'max'])
    ap.add_argument('--max-tokens', type=int, default=64000)
    ap.add_argument('--repairs', type=int, default=2, help='validation repair rounds (API mode)')
    ap.add_argument('--no-build', action='store_true')
    ap.add_argument('--batch', action='store_true',
                    help='use the Message Batches API: half the price, the answer may take minutes (up to 24 h)')
    a = ap.parse_args()

    cdir = a.course_dir.rstrip('/')
    cpath = os.path.join(cdir, 'course.json')
    if not os.path.exists(cpath):
        sys.exit(f'{cpath} not found')
    # Always start from the rule version, so running the step twice does not stack edits.
    src = os.path.join(cdir, 'course.rules.json')
    src = src if os.path.exists(src) else cpath
    old = json.loads(read(src))
    system, user = build_prompt(cdir, src)

    if a.prompt_only:
        p = os.path.join(cdir, 'ai-prompt.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('# Instructions\n\n' + system + '\n# Task\n\n' + user + '\n')
        print(f'Wrote {p}: paste it into an AI assistant, save the answer, then run --apply <file>')
        return

    if a.apply:
        origins = []
        try:
            new = expand(old, extract_json(read(a.apply)), origins)
        except ValueError as e:
            sys.exit(str(e))
        errs = all_errors(old, new)
        if errs:
            print('The answer does not pass validation:\n  - ' + '\n  - '.join(errs))
            p = os.path.join(cdir, 'ai-repair-prompt.md')
            with open(p, 'w', encoding='utf-8') as f:
                f.write(repair_prompt(new, errs, short=False))
            sys.exit(f'Nothing written. A repair prompt is in {p}')
        write_result(cdir, old, new, 1, not a.no_build, origins)
        return

    call = call_batch if a.batch else call_claude
    print(f'Asking {a.model} (effort {a.effort}{", batch: half price, may take a while" if a.batch else ""})…',
          file=sys.stderr)
    text = call(system, user, a.model, a.effort, a.max_tokens)
    base = old          # what {"keep": n} refers to: the original, then the course sent back for repair
    for attempt in range(1, a.repairs + 2):
        origins = [] if base is old else None   # keep numbers point at the original only on the first answer
        try:
            new = expand(base, extract_json(text), origins)
            errs = all_errors(old, new)
        except ValueError as e:
            errs, new = [f'the answer is not valid: {e}'], None
        if not errs:
            write_result(cdir, old, new, attempt, not a.no_build, origins)
            return
        print(f'Attempt {attempt}: {len(errs)} problems', file=sys.stderr)
        if attempt > a.repairs:
            break
        if new is not None:
            base = new
        text = call(system, repair_prompt(base, errs), a.model, a.effort, a.max_tokens)
    sys.exit('Still invalid after repairs; course.json left unchanged:\n  - ' + '\n  - '.join(errs))


if __name__ == '__main__':
    main()
