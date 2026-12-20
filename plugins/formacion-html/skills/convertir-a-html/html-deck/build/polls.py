"""Live question types: poll · scale · word-cloud · open-question · quiz.

Without a server (file://) the trainer collects answers from the meeting chat and enters them
on the slide (click an option to add a vote, Shift+click or the minus key to remove one; type
words or answers into the box). With Teams Presenter the same slides receive live results
(see docs/contrato-interacciones.md). Every slide carries its public definition in the cfg
script, keyed by `pollId`.
"""
from renderers import a, cfg_script, d, heading

LETTERS = 'ABCDEF'


def _top(s, c):
    hint = f'<span class="chip phint rise"{d(150)}>{s["chatHint"]}</span>' if s.get('chatHint') else ''
    return f'''{c.logo()}
  {heading(s)}
  <p class="pq rise"{d(200)}>{s['question']}</p>
  {hint}'''


def _foot(s, extra=''):
    timer = (f'<button class="ptimer" data-s="{int(s["timer"])}">▶ <span class="tt">{int(s["timer"])}</span> s</button>'
             if s.get('timer') else '')
    return (f'<div class="pfoot rise"{d(400)}><span class="ptot"><b>0</b> <span>answers</span></span>{extra}{timer}'
            f'<button class="preset">↺ Reset</button></div>')


def _public(s, kind, **extra):
    out = {'pollId': s['pollId'], 'kind': kind, 'question': s['question'], 'results': s.get('results', 'live')}
    if s.get('timer'):
        out['timer'] = s['timer']
    out.update(extra)
    return out


def _options(opts, cls='popt'):
    rows = []
    for i, o in enumerate(opts):
        rows.append(f'<button class="{cls} rise" data-k="{i}"{d(250 + 70 * i)}><span class="lt">{LETTERS[i]}</span>'
                    f'<span class="tx">{o}</span><span class="track" aria-hidden="true"><span class="fill"></span></span>'
                    f'<span class="ct"><b>0</b><small>0%</small></span></button>')
    return '\n    '.join(rows)


def poll(s, c):
    pub = _public(s, 'poll', options=s['options'], multiple=bool(s.get('multiple')))
    if s.get('multiple'):
        pub['maxChoices'] = s.get('maxChoices', len(s['options']))
    return f'''{_top(s, c)}
  <div class="popts">
    {_options(s['options'])}
  </div>
  {_foot(s)}
  {cfg_script(pub)}'''


def quiz(s, c):
    pub = _public(s, 'quiz', options=s['options'])
    if s.get('test'):
        pub['test'] = s['test']   # initial (pre) or final (post) test: see converter/assessment.py
    return f'''{_top(s, c)}
  <div class="popts">
    {_options(s['options'])}
  </div>
  {_foot(s, '<button class="preveal">✓ Show answer</button><span class="pright"></span>')}
  {cfg_script(dict(pub, correct=s['correct']))}'''


def scale(s, c):
    lo, hi = s.get('min', 1), s.get('max', 5)
    cols = '\n    '.join(
        f'<button class="sv rise" data-k="{i}"{d(250 + 40 * i)}><span class="col" aria-hidden="true"><span class="fill"></span></span>'
        f'<b class="ct">0</b><span class="v">{v}</span></button>' for i, v in enumerate(range(lo, hi + 1)))
    ends = (f'<div class="sends rise"{d(300)}><span>{s.get("minLabel", "")}</span><span>{s.get("maxLabel", "")}</span></div>'
            if s.get('minLabel') or s.get('maxLabel') else '')
    pub = _public(s, 'scale', min=lo, max=hi, minLabel=s.get('minLabel', ''), maxLabel=s.get('maxLabel', ''))
    return f'''{_top(s, c)}
  <div class="scale" style="--n:{hi - lo + 1}">
    {cols}
  </div>
  {ends}
  {_foot(s, '<span class="pmean">Average <b>–</b></span>')}
  {cfg_script(pub)}'''


def _entry(placeholder, maxlen):
    return (f'<form class="padd rise"{d(300)}><input type="text" maxlength="{maxlen}" placeholder="{a(placeholder)}" '
            f'aria-label="{a(placeholder)}"><button type="submit">+ Add</button></form>')


def word_cloud(s, c):
    ml = min(int(s.get('maxLength', 25)), 25)
    pub = _public(s, 'word-cloud', maxWords=s.get('maxWords', 1), maxLength=ml)
    return f'''{_top(s, c)}
  <div class="cloud" aria-live="off"></div>
  {_entry('Type a word from the chat', ml)}
  {_foot(s)}
  {cfg_script(pub)}'''


def open_question(s, c):
    ml = min(int(s.get('maxLength', 200)), 200)
    pub = _public(s, 'open-question', maxLength=ml)
    return f'''{_top(s, c)}
  <div class="wall"></div>
  {_entry('Type an answer from the chat', ml)}
  {_foot(s)}
  {cfg_script(pub)}'''


POLL_TYPES = {
    'poll':          (poll,          's-vote',  'vote'),
    'quiz':          (quiz,          's-vote s-mcq', 'mcq'),
    'scale':         (scale,         's-scale', 'scale'),
    'word-cloud':    (word_cloud,    's-cloud', 'cloud'),
    'open-question': (open_question, 's-open',  'openq'),
}
