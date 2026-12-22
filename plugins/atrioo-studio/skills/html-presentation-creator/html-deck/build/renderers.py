"""Slide renderers: one function per slide type.

Each renderer receives the slide dict from course.json and a context (theme, logo)
and returns the inner HTML of the <section>. Text fields accept a small subset of
inline HTML (<b>, <i>, <em>, <br>, <span style>) and are inserted as-is: the
content file is trusted input written by the author or the AI pipeline, and the
validator (build/validate.py) rejects anything else.

Common fields on every slide (handled in render_slide):
  type, label (short name used in navigation), notes {cue, time, text[]}, explain
"""
import re
import json
from html import escape

CHECK_SVG = '<svg viewBox="0 0 20 20"><path d="M4 10.5l4 4 8-9"/></svg>'
ARROW_SVG = '<svg width="44" height="30" viewBox="0 0 44 30"><path d="M0 9h26V0l18 15-18 15v-9H0z" fill="currentColor"/></svg>'
ICONS = {
    'chat-check': '<svg width="64" height="64" viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M10 14h36a6 6 0 0 1 6 6v16a6 6 0 0 1-6 6H28l-12 10V42h-6a6 6 0 0 1-6-6V20a6 6 0 0 1 6-6z"/><path d="M22 28l6 6 12-12"/></svg>',
}


def a(s):
    """Escape for an attribute value."""
    return escape(str(s), quote=True)


def d(ms):
    return f' style="--d:{ms}"'


def heading(s, cls='title'):
    k = f'<span class="kicker">{s["kicker"]}</span>' if s.get('kicker') else ''
    return f'<h2 class="{cls} rise">{s["title"]}{k}</h2>'


def cfg_script(obj):
    """Activity data the engine reads at runtime (see cfg() in engine/js/deck.js)."""
    j = json.dumps(obj, ensure_ascii=False).replace('</', '<\\/')
    return f'<script type="application/json" class="cfg">{j}</script>'


# ---------------------------------------------------------------- content slides

def cover(s, c):
    words = ''.join(f'<span class="w rise"{d(150 + 150 * i)}>{w}</span>' for i, w in enumerate(s['titleWords']))
    bubbles = ''.join(f'<div class="bub b{i + 1}">{b}</div>' for i, b in enumerate(s.get('art', {}).get('bubbles', [])[:4]))
    badge = s.get('badge')
    badge_html = (f'<div class="badge pop"{d(1600)}><div class="dot">{badge["mark"]}</div><div><b>{badge["title"]}</b><br>'
                  f'<span style="color:var(--ink-2)">{badge["text"]}</span></div></div>') if badge else ''
    # the original's own cover photo when it has one; otherwise drawn art in the theme colours
    photo = (f'<div class="cover-photo" aria-hidden="true"><img src="{c.asset(s["image"])}" alt=""></div>' if s.get('image')
             else f'<div class="cover-photo art{"" if bubbles else " default-art"}" aria-hidden="true">{bubbles}</div>')
    return f'''{c.logo('left rise')}
  <div class="cover-text">
    <h1>{words}</h1>
    <div class="rule"></div>
    <p class="sub rise"{d(1100)}>{s.get('subtitle', '')}</p>
    {f'<p class="url rise"{d(1300)}>{s["url"]}</p>' if s.get('url') else ''}
  </div>
  {photo}
  {badge_html}'''


def objectives(s, c):
    n = len(s['items'])
    # a few short goals fill the slide with large type; more, or longer ones, keep the compact grid
    roomy = n <= 6 and sum(len(re.sub(r'<[^>]+>', '', t)) for t in s['items']) <= 320
    grid = (f'<div class="grid roomy fit{" two" if n > 4 else ""}{" odd" if n % 2 else ""}" data-grow="30" style="--n:{(n + 1) // 2 if n > 4 else n}">'
            if roomy else '<div class="grid">')
    items = '\n    '.join(f'<div class="item rise"{d(150 + 100 * i)}><span class="num">{CHECK_SVG}</span>{t}</div>' for i, t in enumerate(s['items']))
    return f'''{c.logo()}
  {heading(s)}
  {grid}
    {items}
  </div>'''


def stats(s, c):
    circ = 326.73  # 2 * pi * 52
    cards = []
    for i, st in enumerate(s['stats']):
        if 'value' in st:
            off = round(circ * (1 - st['value'] / 100), 1)
            vis = (f'<div class="ring"><svg viewBox="0 0 130 130"><circle class="bg" cx="65" cy="65" r="52"/>'
                   f'<circle class="fg" cx="65" cy="65" r="52" style="--target:{off};--d:{300 + 200 * i}"/></svg>'
                   f'<div class="val"><span data-count="{st["value"]}">{st["value"]}</span>{st.get("unit", "%")}</div></div>')
        else:
            vis = f'<div class="icon3">{ICONS.get(st.get("icon", "chat-check"), ICONS["chat-check"])}</div>'
        cards.append(f'<div class="card rise"{d(150 + 150 * i)}>\n      {vis}\n      <p>{st["text"]}</p>\n    </div>')
    icons = ''.join(f'<span>{x}</span>' for x in s.get('panelIcons', []))
    art = (f'<img class="pop"{d(200)} src="{c.asset(s["image"])}" alt="{a(s.get("alt", ""))}">' if s.get('image')
           else f'<div class="art-panel pop"{d(200)} aria-hidden="true">{icons}</div>')     # a photo of the original, or the drawing
    return f'''<div class="panel">{art}</div>
  {c.logo()}
  {heading(s)}
  <div class="stats" style="--n:{len(cards)}">
    {chr(10).join(cards)}
  </div>
  {f'<div class="key rise"{d(800)}>{ARROW_SVG}{s["key"]}</div>' if s.get('key') else ''}
  {f'<p class="cites cite">{s["cite"]}</p>' if s.get('cite') else ''}'''


def closing(s, c):
    big = ''.join(f'<span class="rise"{d(100 + 250 * i)}>{x}</span>' for i, x in enumerate(s['big']))
    pts = '\n    '.join(f'<div class="pop"{d(700 + 150 * i)}><b>{p["title"]}</b>{p["text"]}</div>' for i, p in enumerate(s.get('points', [])))
    photo = f'<div class="cl-photo pop"{d(300)} aria-hidden="true"><img src="{c.asset(s["image"])}" alt=""></div>' if s.get('image') else ''
    return f'''<div class="blob"></div>
  {photo}
  {c.logo()}
  <div class="big">{big}</div>
  <div class="three{' with-photo' if photo else ''}">
    {pts}
  </div>
  {f'<p class="next rise"{d(1200)}>{s["nextLabel"]} <b>{s["next"]}</b></p>' if s.get('next') else ''}'''


# ---------------------------------------------------------------- activities

def estimate(s, c):
    g = s.get('initial', 15)
    gv = f'<span class="gv">{g}</span>'
    tr = s.get('truth', 50)
    ticks = ''.join(f'<span>{x}</span>' for x in s.get('ticks', ['None', '25%', '50%', '75%', 'All of it']))
    return f'''{c.logo()}
  {heading(s)}
  <p class="q rise"{d(150)}>{s['question']}</p>
  {f'<span class="chip hint rise"{d(300)}>{s["hint"]}</span>' if s.get('hint') else ''}
  <div class="scale rise"{d(400)}>
    <div class="guess-label">{s.get('guessLabel', 'Group guess:')} {gv}%</div>
    <div class="track"><div class="fill"></div></div>
    <div class="thumb">{gv}</div>
    <input type="range" min="0" max="100" value="{g}" aria-label="{a(s.get('sliderLabel', 'Group guess percentage'))}">
    <div class="ticks">{ticks}</div>
    <div class="truth step" style="left:{tr}%"><div class="zone" style="width:calc(1152px * {round(1 - tr / 100, 3)})"></div><div class="bar"></div><div class="tag">{s['truthLabel']}</div></div>
  </div>
  <div class="answer step">
    <div class="big">{s['answer']['big']}</div>
    <p><span class="delta">{s['answer']['delta'].replace('{guess}', gv)}</span> {s['answer']['text']}</p>
  </div>'''


def quadrants(s, c):
    ax = s['axes']
    qs = []
    for i, q in enumerate(s['quadrants'][:4]):
        lis = ''.join(f'<li>{x}</li>' for x in q.get('items', []))
        qs.append(f'<div class="q4 {"abcd"[i]} pop"{d(300 + 150 * i)} tabindex="0" role="button"><span class="plus">+</span><h3>{q["title"]}</h3><ul>{lis}</ul><p class="desc">{q["desc"]}</p></div>')
    foot = s.get('foot')
    foot_html = (f'<div class="foot rise"{d(900)}><b>{foot["text"]}</b>' + (f'<span class="cite">{foot["cite"]}</span>' if foot.get('cite') else '') + '</div>') if foot else ''
    return f'''{c.logo()}
  {heading(s)}
  <div class="wrap">
    <span class="axis ax-self rise"{d(200)}>{ax['top'][0]}</span><span class="axis ax-soc rise"{d(200)}>{ax['top'][1]}</span>
    <span class="axis ax-rec rise"{d(200)}>{ax['side'][0]}</span><span class="axis ax-reg rise"{d(200)}>{ax['side'][1]}</span>
    <div class="grid">
      {chr(10).join(qs)}
    </div>
  </div>
  {foot_html}'''


def emotion_wheel(s, c):
    return f'''{c.logo()}
  {heading(s)}
  <svg class="wheel pop"{d(150)} viewBox="0 0 600 600" aria-label="{a(s.get('ariaLabel', 'Emotion wheel'))}"></svg>
  <div class="wside">
    <p class="lead rise"{d(200)}>{s['lead']}</p>
    {f'<span class="chip rise"{d(300)}>{s["hint"]}</span>' if s.get('hint') else ''}
    <h4 class="rise"{d(350)}>{s.get('namedLabel', 'Your group named:')}</h4>
    <div class="named"><span class="empty">Nothing yet</span></div>
    <button class="mini reset">↺ Reset</button>
  </div>
  {cfg_script({'groups': s['groups'], 'hub': s.get('hub', ['How do', 'you feel?'])})}'''


def chat_scenario(s, c):
    msgs = []
    for m in s['messages']:
        body = f'<div class="msg {m["from"]}"><div class="who">{m["who"]}</div>{m["text"]}</div>'
        if m.get('typing'):
            msgs.append(f'<div class="reply-wrap step"><div class="msg {m["from"]} typing"><i></i><i></i><i></i></div>{body}</div>')
        else:
            msgs.append(body.replace(f'class="msg {m["from"]}"', f'class="msg {m["from"]} step"', 1))
    emos = '\n      '.join(f'<button class="emo">{r} <span class="n">0</span></button>' for r in s['reactions'])
    ph = (f'<div class="ph pop photo"{d(150)}><img src="{c.asset(s["image"])}" alt="{a(s.get("alt", ""))}"></div>' if s.get('image')
          else f'<div class="ph pop art-chat"{d(150)} aria-hidden="true"><span>{s.get("artIcon", "💬")}</span></div>')
    return f'''{ph}
  {c.logo()}
  {heading(s)}
  <p class="scen rise"{d(250)}>{s['scenario']}</p>
  <div class="win rise"{d(350)}>
    {chr(10).join(msgs)}
  </div>
  <div class="feel step">
    <h4>{s['question']}</h4>
    <div class="emos">
      {emos}
    </div>
  </div>'''


def flip_cards(s, c):
    cards = []
    wide = '' if s.get('quote') or s.get('hint') else ' wide'      # nothing on the left: the cards take the whole width
    for i, k in enumerate(s['cards']):
        big = ' big' if len(re.sub(r'<[^>]+>', ' ', k['front']).split()) <= 4 else ''   # a short front: large, centred
        cards.append(f'<div class="card {k["result"]} pop"{d(300 + 100 * i)} tabindex="0" role="button"><div class="inner">'
                     f'<div class="face front{big}"><span class="letter">{k.get("letter", "ABCDEF"[i])}</span>{k["front"]}<span class="tap">{s.get("tapLabel", "click to reveal")}</span></div>'
                     f'<div class="face back"><h4>{k["backTitle"]}</h4>{k["back"]}</div></div></div>')
    return f'''{c.logo()}
  {heading(s)}
  {f'<p class="quote rise"{d(150)}>{s["quote"]}</p>' if s.get('quote') else ''}
  {f'<p class="lbl rise"{d(250)}><span class="chip">{s["hint"]}</span></p>' if s.get('hint') else ''}
  <p class="ask rise{wide}"{d(200)}>{s['ask']}</p>
  <div class="cards{wide}" style="--n:{3 if len(cards) == 3 and wide else 2}">
    {chr(10).join(cards)}
  </div>'''


def chain(s, c):
    stages = '\n    '.join(f'<div class="stage step" data-k="{i}" tabindex="0" role="button"><div class="chev">{st["name"]}</div><div class="ex">{st["example"]}</div></div>' for i, st in enumerate(s['stages']))
    strats = '\n      '.join(f'<div class="st" data-k="{x["stage"]}"><b>{x["title"]}</b>{x["text"]}</div>' for x in s['strategies'])
    br = ''.join(f'<div>{x}</div>' for x in s.get('brackets', []))
    hint = f' <span class="cite" style="font-weight:400">{s["strategiesHint"]}</span>' if s.get('strategiesHint') else ''
    return f'''{c.logo()}
  {heading(s)}
  {f'<div class="brackets rise"{d(300)}>{br}</div>' if br else ''}
  <div class="flow">
    {stages}
  </div>
  <div class="strats step">
    <h4>{s.get('strategiesTitle', 'Strategies')}{hint}</h4>
    <div class="chips">
      {strats}
    </div>
  </div>
  {f'<p class="q step">{s["question"]}</p>' if s.get('question') else ''}'''


def body_map(s, c):
    return f'''{c.logo()}
  {heading(s)}
  <svg class="fig pop"{d(150)} viewBox="0 0 360 600" aria-label="{a(s.get('ariaLabel', 'Body silhouette with signal points'))}">
    <g class="silhouette">
      <circle cx="180" cy="78" r="52"/>
      <rect x="163" y="124" width="34" height="34" rx="10"/>
      <path d="M98 172 Q180 142 262 172 L272 335 Q180 362 88 335 Z"/>
      <path d="M100 176 Q62 206 56 300 L50 392 Q63 404 77 394 L86 302 Q94 244 114 218 Z"/>
      <path d="M260 176 Q298 206 304 300 L310 392 Q297 404 283 394 L274 302 Q266 244 246 218 Z"/>
      <path d="M92 332 L110 575 L162 575 L176 382 L184 382 L198 575 L250 575 L268 332 Z"/>
    </g>
    <g class="spots"></g>
  </svg>
  <div class="bside">
    <p class="lead rise"{d(200)}>{s['lead']}</p>
    <div class="signals"></div>
    {f'<div class="insight step">{s["insight"]}</div>' if s.get('insight') else ''}
  </div>
  {cfg_script({'points': s['points']})}'''


def reframe(s, c):
    tabs = ''.join(f'<button class="tab{" on" if i == 0 else ""}">{s.get("tabLabel", "Thought")} <span>{i + 1}</span></button>' for i in range(len(s['thoughts'])))
    lab = s.get('labels', ['React', 'Reframe'])
    return f'''{c.logo()}
  {heading(s)}
  <div class="tabs rise"{d(150)}>{tabs}</div>
  <p class="sit rise"{d(200)}>{s['situation']}</p>
  <div class="rcard pop"{d(250)}>
    <div class="side-l"><span class="tag t-r">{lab[0]}</span><p class="thought th-r"></p><span class="feel-r"></span></div>
    <div class="side-r"><span class="tag t-f">{lab[1]}</span><p class="thought th-f"></p><span class="feel-f"></span></div>
  </div>
  <div class="rslider rise"{d(350)}>
    <span>{lab[0]}</span>
    <div class="rtrack"><div class="rfill"></div><div class="rthumb"></div><input type="range" min="0" max="100" value="0" aria-label="{a(s.get('sliderLabel', 'From reactive to reframed thought'))}"></div>
    <span>{lab[1]}</span>
  </div>
  <div class="intensity rise"{d(450)}><span>{s.get('intensityLabel', 'Stress level')}</span><div class="ibar"><i></i></div></div>
  {cfg_script({'thoughts': s['thoughts'], 'reactFeel': s.get('reactFeel', ''), 'reframeFeel': s.get('reframeFeel', '')})}'''


def iceberg(s, c):
    below_pos = [(190, 250), (150, 320), (150, 390), (200, 460)]
    below = '\n        '.join(
        f'<text class="lab lab-below" x="{below_pos[i][0] if i < 4 else 150}" y="{below_pos[i][1] if i < 4 else 250 + 70 * i}">{escape(x)}</text>'
        for i, x in enumerate(s['below'][:5]))
    above = '\n      '.join(f'<text class="lab" x="28" y="{88 + 26 * i}" fill="#1E2328" font-weight="400">{escape(x)}</text>' for i, x in enumerate(s['above'][:3]))
    paras = '\n    '.join(f'<p class="rise"{d(250 + 100 * i)}>{p}</p>' for i, p in enumerate(s.get('paragraphs', [])))
    tips = '\n      '.join(f'<div class="tip">{x}</div>' for x in s.get('tips', []))
    return f'''{c.logo()}
  {heading(s)}
  <svg class="berg pop"{d(150)} viewBox="0 0 560 590" aria-label="{a(s.get('ariaLabel', 'Iceberg'))}">
    <defs>
      <linearGradient id="sea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2A9BD6"/><stop offset="1" stop-color="#1E1B4B"/></linearGradient>
      <linearGradient id="ice" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#CFE9F7"/></linearGradient>
      <linearGradient id="iceU" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7FCBEF" stop-opacity=".85"/><stop offset="1" stop-color="#2A85BC" stop-opacity=".6"/></linearGradient>
      <clipPath id="clipR"><rect x="0" y="0" width="560" height="590" rx="40"/></clipPath>
    </defs>
    <g clip-path="url(#clipR)">
      <rect width="560" height="170" fill="#EAF6FD"/>
      <rect y="170" width="560" height="420" fill="url(#sea)"/>
      <path d="M210 170 L250 95 L272 112 L300 60 L330 118 L352 104 L382 170 Z" fill="url(#ice)" stroke="#BFDDEF" stroke-width="2"/>
      <path d="M150 170 L410 170 L470 300 L430 450 L320 545 L220 530 L120 420 L95 290 Z" fill="url(#iceU)"/>
      <path class="wave" d="M-40 170 Q 0 160 40 170 T 120 170 T 200 170 T 280 170 T 360 170 T 440 170 T 520 170 T 600 170 T 680 170 V180 H-40 Z" fill="#2A9BD6" opacity=".55"/>
      <text class="lab" x="28" y="60" fill="#3730A3">{escape(s['aboveLabel'])}</text>
      {above}
      <g class="below">
        {below}
      </g>
      <text class="lab" x="28" y="570" fill="#C7D2FE" font-weight="400" font-size="15">{escape(s['belowLabel'])}</text>
    </g>
  </svg>
  <div class="text">
    {paras}
    {f'<h4 class="rise"{d(450)}>{s["question"]}</h4>' if s.get('question') else ''}
    <div class="tips step">
      {tips}
    </div>
  </div>'''


def rewrite(s, c):
    segs = '\n      '.join(f'<span class="seg" tabindex="0" role="button"><span class="p">{x["before"]}</span><span class="w">{x["after"]}</span></span>' for x in s['segments'])
    ml = s.get('meterLabels', ['Before', 'After'])
    n = len(s['segments'])
    return f'''{c.logo()}
  {heading(s)}
  {f'<span class="chip hint rise"{d(150)}>{s["hint"]}</span>' if s.get('hint') else ''}
  <div class="speech pop"{d(250)}>
    <span class="who">{s.get('who', 'Message:')}</span>
    <p class="sent">
      {segs}
    </p>
  </div>
  <div class="meter rise"{d(400)}>
    <div class="mrow"><span class="ml">{ml[0]}</span><div class="mbar"><i class="mp"></i></div><b class="mpn">{n}</b></div>
    <div class="mrow"><span class="ml">{ml[1]}</span><div class="mbar"><i class="mw"></i></div><b class="mwn">0</b></div>
  </div>
  {f'<p class="fact rise"{d(500)}>{s["fact"]}</p>' if s.get('fact') else ''}
  {cfg_script({'beforeLabel': ml[0], 'afterLabel': ml[1]})}'''


END_CODE = {'good': 'g', 'mixed': 'a', 'bad': 'r'}


def branching(s, c):
    nodes = {}
    for k, n in s['nodes'].items():
        if 'end' in n:
            nodes[k] = {'end': END_CODE.get(n['end'], n['end']), 'title': n['title'], 'text': n['text'], 'lens': n.get('lesson', '')}
        else:
            nodes[k] = {'text': n['text'], 'opts': [[o['text'], o['next']] for o in n['options']]}
    return f'''{c.logo()}
  {heading(s)}
  <div class="path rise"{d(150)}><h5>{s.get('pathLabel', 'Your path')}</h5><ol class="trail"></ol><button class="mini back">← Step back</button><button class="mini restart">↺ Restart</button></div>
  <div class="node pop"{d(250)}></div>
  {cfg_script({'nodes': nodes})}'''


def breathing(s, c):
    sec = s.get('seconds', 4)
    rows = ''.join(f'<div data-p="{i}"><span>{p}</span><span>{sec}s</span></div>' for i, p in enumerate(['Breathe in', 'Hold', 'Breathe out', 'Hold']))
    return f'''{c.logo()}
  {heading(s)}
  <div class="round rise"{d(300)}>Round<b class="rn">0 / {s.get('rounds', 4)}</b></div>
  <div class="ring-wrap"><div class="halo"></div><div class="core"></div></div>
  <div class="read"><div class="phase">Ready?</div><div class="count">Click start, then follow the circle</div></div>
  <div class="box rise"{d(300)}>{rows}</div>
  <button class="go">▶ Start</button>
  {cfg_script({'seconds': sec, 'rounds': s.get('rounds', 4)})}'''


def poll_qr(s, c):
    opts = '\n    '.join(f'<div class="opt rise"{d(300 + 80 * i)}><i>{i + 1}</i>{o}</div>' for i, o in enumerate(s.get('options') or []))
    shown = s.get('urlText') or s['url'].split('://', 1)[-1]
    return f'''<div class="panel"></div>
  {c.logo()}
  {heading(s, 'ptitle')}
  <div class="qr pop"{d(250)} data-url="{a(s['url'])}"></div>
  <p class="code rise"{d(400)}>{s.get('scanLabel', 'Scan the QR or go to')}<br><b>{shown}</b></p>
  <div class="side">
    {f'<span class="chip rise"{d(150)}>{s["hint"]}</span>' if s.get('hint') else ''}
    <h4 class="rise"{d(200)}>{s['question']}</h4>
    {opts}
  </div>'''


def style_switch(s, c):
    stops = ''.join(f'<button class="stop">{x}</button>' for x in s['styles'])
    ppl = []
    for i, p in enumerate(s['people'][:2]):
        ppl.append(f'<div class="person rise"{d(350 + 100 * i)}><div class="av{" av2" if i else ""}">{p.get("initial", p["name"][0])}</div>'
                   f'<div class="pi"><h4>{p["name"]}</h4><p class="pr">{p["preference"]}</p></div><span class="fit"></span>'
                   f'<div class="react"><span class="em"></span><p class="rt"></p></div></div>')
    return f'''{c.logo()}
  {heading(s)}
  <div class="msgcard pop"{d(150)}><span class="who">{s.get('messageLabel', 'Your message')}</span><p class="msg"></p></div>
  <div class="style rise"{d(250)}>
    <div class="stops">{stops}</div>
    <div class="strack"><i></i></div>
  </div>
  <div class="people">
    {chr(10).join(ppl)}
  </div>
  {cfg_script({'variants': s['variants'], 'messageLabel': s.get('messageLabel', 'Your message')})}'''


ZONE = {'control': 'c', 'influence': 'i', 'outside': 'x'}


def sort_circles(s, c):
    z = s['zones']
    cards = '\n    '.join(f'<div class="ccard" data-z="{ZONE[k["zone"]]}">{k["text"]}</div>' for k in s['cards'])
    return f'''{c.logo()}
  {heading(s)}
  <div class="rings pop"{d(150)}>
    <div class="ring r3"><span>{z['outside']}</span></div>
    <div class="ring r2"><span>{z['influence']}</span></div>
    <div class="ring r1"><span>{z['control']}</span></div>
  </div>
  <div class="tray rise"{d(300)}><h5>{s.get('trayTitle', 'Drag each situation into a circle')}</h5></div>
  <div class="cards">
    {cards}
  </div>
  {f'<p class="remember step">{s["remember"]}</p>' if s.get('remember') else ''}'''


def traffic_light(s, c):
    lv = s['levels']
    lamps = ''.join(f'<button class="lamp {k}" aria-label="{a(lv[k]["aria"])}"></button>' for k in ('red', 'amber', 'green'))
    panels = []
    for k in ('red', 'amber', 'green'):
        L = lv[k]
        sig = ''.join(f'<li>{x}</li>' for x in L['signals'])
        ph = f'<p class="phrase">{L["phrase"]}</p>' if L.get('phrase') else ''
        panels.append(f'<div class="lv lv-{k}"><h4><i></i>{L["name"]}</h4><h5>{s.get("signalsLabel", "Signals")}</h5><ul>{sig}</ul>'
                      f'<div class="act"><b>{s.get("actionLabel", "Action:")}</b> {L["action"]}</div>{ph}</div>')
    ph = s.get('placeholder', {'title': 'Click a light', 'text': ''})
    return f'''{c.logo()}
  {heading(s)}
  <div class="light pop"{d(150)}>
    {lamps}
  </div>
  <div class="lpanel rise"{d(250)}>
    <div class="lv lv-none on"><h4>{ph['title']}</h4><p>{ph['text']}</p></div>
    {chr(10).join(panels)}
  </div>'''


def action_plan(s, c):
    flds = []
    for i, f in enumerate(s['fields']):
        lab = f'<span>{i + 1} · <span>{f["label"]}</span></span>'
        if f.get('type') == 'select':
            opts = f'<option value="">{f.get("placeholder", "Choose…")}</option>' + ''.join(f'<option>{o}</option>' for o in f['options'])
            flds.append(f'<label class="fld">{lab}\n      <select data-f="{a(f["key"])}">{opts}</select></label>')
        else:
            flds.append(f'<label class="fld">{lab}<textarea data-f="{a(f["key"])}" rows="2" placeholder="{a(f.get("placeholder", ""))}"></textarea></label>')
    return f'''{c.logo()}
  {heading(s)}
  <div class="form rise"{d(150)}>
    {chr(10).join(flds)}
  </div>
  <div class="pbtns rise"{d(300)}><button class="pbtn pdf">⬇ Save as PDF</button><button class="pbtn txt">⬇ Download as text</button><span class="priv">{s.get('privacy', 'Your answers stay on your device.')}</span></div>
  {cfg_script({'sheetTitle': s.get('sheetTitle', 'My Action Plan'), 'fileName': s.get('fileName', 'my-action-plan')})}'''


# ---------------------------------------------------------------- registry
# type -> (renderer, section CSS class, engine hook or None)
TYPES = {
    'cover':          (cover,          's-cover',   None),
    'objectives':     (objectives,     's-obj',     None),
    'stats':          (stats,          's-why',     None),
    'closing':        (closing,        's-close',   None),
    'estimate':       (estimate,       's-quiz',    'quiz'),
    'quadrants':      (quadrants,      's-dom',     'domains'),
    'emotion-wheel':  (emotion_wheel,  's-wheel',   'wheel'),
    'chat-scenario':  (chat_scenario,  's-chat',    'emotions'),
    'flip-cards':     (flip_cards,     's-resp',    'flip'),
    'chain':          (chain,          's-gross',   'gross'),
    'body-map':       (body_map,       's-body',    'body'),
    'reframe':        (reframe,        's-reframe', 'reframe'),
    'iceberg':        (iceberg,        's-ice',     'ice'),
    'rewrite':        (rewrite,        's-pw',      'pw'),
    'branching':      (branching,      's-branch',  'branch'),
    'breathing':      (breathing,      's-breath',  'breath'),
    'poll-qr':        (poll_qr,        's-poll',    'poll'),
    'style-switch':   (style_switch,   's-rm',      'rm'),
    'sort-circles':   (sort_circles,   's-circle',  'circle'),
    'traffic-light':  (traffic_light,  's-stress',  'stress'),
    'action-plan':    (action_plan,    's-plan',    'plan'),
}
# Generic content types live in generic.py (imported last: it reuses the helpers above).
from generic import GENERIC_TYPES  # noqa: E402
from polls import POLL_TYPES  # noqa: E402
TYPES.update(GENERIC_TYPES)
TYPES.update(POLL_TYPES)


def notes_html(n):
    if not n:
        return ''
    paras = n.get('text', [])
    if isinstance(paras, str):
        paras = [paras]
    out = []
    for i, p in enumerate(paras):
        pre = ''
        if i == 0 and (n.get('cue') or n.get('time')):
            pre = (f'<span class="cue">{n["cue"]}</span> ' if n.get('cue') else '') + (f'<span class="time">{n["time"]}</span> ' if n.get('time') else '')
        out.append(f'    <p>{pre}{p}</p>')
    return '  <aside class="notes">\n' + '\n'.join(out) + '\n  </aside>'


def render_slide(s, n, c):
    fn, cls, hook = TYPES[s['type']]
    body = fn(s, c)
    if isinstance(body, tuple):  # renderer picked a layout variant: extra class on the section
        body, variant = body
        cls += ' ' + variant
    hook_attr = f' data-hook="{hook}"' if hook else ''
    explain = f'  <aside class="explain">{s["explain"]}</aside>\n' if s.get('explain') else ''
    return (f'<!-- {n} {s["type"]} -->\n<section class="slide {cls}" data-title="{a(s["label"])}"{hook_attr}>\n  {body}\n'
            f'{explain}{notes_html(s.get("notes"))}\n</section>\n')
