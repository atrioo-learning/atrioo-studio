#!/usr/bin/env python3
"""Initial and final test (pre/post) built from the course content, with any AI assistant and no cost.

    python3 converter/assessment.py courses/<id> --prompt-only [--n 6]   -> courses/<id>/tests-prompt.md
    python3 converter/assessment.py courses/<id> --apply answer.txt      -> test slides added to course.json
    python3 converter/assessment.py courses/<id> --remove                -> test slides taken out

The same questions go at the start (test "pre", the learner's starting point) and before the end
(test "post", what was learnt). They are ordinary quiz slides marked with "test": in the learner
version the initial test does not show the answer, and the SCORM package reports both scores and
every answer to the LMS. Questions are written by the AI; the trainer checks them in Studio.
"""
import argparse
import json
import os
import re
import sys

MIN_Q, MAX_Q, MAX_OPTIONS = 3, 10, 4
TEXT = {
    'es': {'pre': 'Test inicial', 'post': 'Test final', 'q': 'Pregunta {i} de {n}',
           'pre_sub': '{n} preguntas para ver de qué punto partimos. No cuentan para nota.',
           'post_sub': 'Las mismas {n} preguntas del principio: así vemos lo aprendido.',
           'pre_note': 'Test inicial: que cada uno responda sin ayuda. No muestres la respuesta: la pregunta se repite en el test final.',
           'post_note': 'Test final. Respuesta correcta: {ans}. Muestra la respuesta y compara con el test inicial.',
           'lang': 'Spanish'},
    'en': {'pre': 'Initial test', 'post': 'Final test', 'q': 'Question {i} of {n}',
           'pre_sub': '{n} questions to see where we start from. They do not count towards a grade.',
           'post_sub': 'The same {n} questions as at the start: this shows what was learnt.',
           'pre_note': 'Initial test: everyone answers on their own. Do not show the answer: the question comes back in the final test.',
           'post_note': 'Final test. Correct answer: {ans}. Show the answer and compare with the initial test.',
           'lang': 'English'},
    'fr': {'pre': 'Test de positionnement', 'post': 'Test final', 'q': 'Question {i} sur {n}',
           'pre_sub': '{n} questions pour situer votre point de départ. Elles ne sont pas notées.',
           'post_sub': 'Les mêmes {n} questions qu’au début : on mesure ce qui a été acquis.',
           'pre_note': 'Test de positionnement : chacun répond seul. Ne montrez pas la réponse : la question revient au test final.',
           'post_note': 'Test final. Bonne réponse : {ans}. Montrez la réponse et comparez avec le test de positionnement.',
           'lang': 'French'},
}
SKIP_KEYS = {'type', 'image', 'fit', 'imageSide', 'pollId', 'correct', 'results', 'timer', 'url', 'start', 'logo'}


def strip(s):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', str(s))).strip()


def _texts(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            if k not in SKIP_KEYS:
                yield from _texts(v)
    elif isinstance(x, list):
        for v in x:
            yield from _texts(v)


def digest(course, limit=14000):
    """The course as plain text, one block per slide (test slides left out)."""
    out = []
    for i, s in enumerate(course['slides']):
        if s.get('test'):
            continue
        body = ' · '.join(t for t in (strip(x) for x in _texts({k: v for k, v in s.items() if k != 'label'})) if t)
        if body:
            out.append(f'[{i + 1}] {body}')
    text = '\n'.join(out)
    return text if len(text) <= limit else text[:limit] + '\n[…]'


def lang_of(course):
    return (course.get('languages') or ['en'])[0]


def build_prompt(course, n=6):
    lang = TEXT.get(lang_of(course), TEXT['en'])['lang']
    return f'''You write the initial and final test of a live training course. The same questions are asked
before the course (to see where each learner starts) and after it (to measure what they learnt).

Write {n} multiple-choice questions in {lang} about the course below.

Rules:
- Each question checks one learning objective or key idea of THIS course, not general knowledge.
- Someone who has not taken the course should find it hard; someone who has, should get it right.
- 3 or 4 options per question, exactly one correct. Wrong options are plausible, not silly.
- No "all of the above", "none of the above", trick questions or negatives such as "which is NOT".
- Options of similar length; the correct one is not always the longest. Vary its position.
- Short: a question of at most 25 words, options of at most 12 words. Plain text, no HTML.
- Use only facts that are in the course. Do not invent figures.

Answer with JSON only, in this exact shape (correct = index of the right option, 0 = first):
{{"questions": [{{"question": "…", "options": ["…", "…", "…"], "correct": 0}}]}}

Course: {strip(course.get('title', ''))}
{digest(course)}
'''


def parse_answer(text):
    """Questions found in an AI answer, or ValueError with a reason in Spanish (shown in Studio)."""
    text = (text or '').strip()
    cands = re.findall(r'```(?:json)?\s*\n(.*?)\n```', text, re.S) + [text]
    if '{' in text:
        cands.append(text[text.index('{'):text.rindex('}') + 1])
    obj = None
    for c in cands:
        try:
            obj = json.loads(c)
            break
        except ValueError:
            continue
    if obj is None:
        raise ValueError('No encuentro el JSON en la respuesta: pega la respuesta completa de la IA.')
    qs = obj.get('questions') if isinstance(obj, dict) else obj
    if not isinstance(qs, list):
        raise ValueError('La respuesta no tiene la lista "questions".')
    if not MIN_Q <= len(qs) <= MAX_Q:
        raise ValueError(f'Hacen falta entre {MIN_Q} y {MAX_Q} preguntas (hay {len(qs)}).')
    out = []
    for k, q in enumerate(qs, 1):
        if not isinstance(q, dict):
            raise ValueError(f'La pregunta {k} no tiene el formato esperado.')
        question = strip(q.get('question', ''))
        opts = [strip(o) for o in q.get('options', []) if strip(o)] if isinstance(q.get('options'), list) else []
        correct = q.get('correct')
        if not question:
            raise ValueError(f'A la pregunta {k} le falta el enunciado.')
        if not 2 <= len(opts) <= MAX_OPTIONS:
            raise ValueError(f'La pregunta {k} necesita de 2 a {MAX_OPTIONS} opciones (tiene {len(opts)}).')
        if len(set(o.lower() for o in opts)) != len(opts):
            raise ValueError(f'La pregunta {k} tiene opciones repetidas.')
        if not isinstance(correct, int) or isinstance(correct, bool) or not 0 <= correct < len(opts):
            raise ValueError(f'La pregunta {k} no indica bien cuál es la respuesta correcta.')
        out.append({'question': question[:300], 'options': [o[:160] for o in opts], 'correct': correct})
    return out


def remove_tests(course):
    return dict(course, slides=[s for s in course['slides'] if not s.get('test')])


def test_slides(questions, kind, lang):
    T = TEXT.get(lang, TEXT['en'])
    n = len(questions)
    out = [{'type': 'section', 'label': T[kind], 'title': T[kind], 'subtitle': T[kind + '_sub'].format(n=n), 'test': kind}]
    for i, q in enumerate(questions, 1):
        ans = 'ABCD'[q['correct']] + ') ' + q['options'][q['correct']]
        out.append({'type': 'quiz', 'label': f'{T[kind]} {i}', 'title': T[kind], 'kicker': T['q'].format(i=i, n=n),
                    'pollId': f'{kind}-{i}', 'question': q['question'], 'options': q['options'], 'correct': q['correct'],
                    'test': kind, 'notes': {'cue': 'POLL', 'text': [T[kind + '_note'].format(ans=ans)]}})
    return out


def apply_tests(course, questions):
    """The course with the initial test after the cover and the final test before a closing slide."""
    lang = lang_of(course)
    slides = remove_tests(course)['slides']
    taken = {s.get('pollId') for s in slides}
    if any(f'{k}-{i}' in taken for k in ('pre', 'post') for i in range(1, len(questions) + 1)):
        raise ValueError('El curso ya usa identificadores pre-N o post-N en otras preguntas.')
    first = 1 if slides and slides[0].get('type') == 'cover' else 0
    last = len(slides) - 1 if len(slides) > first and slides[-1].get('type') == 'closing' else len(slides)
    pre, post = test_slides(questions, 'pre', lang), test_slides(questions, 'post', lang)
    return dict(course, slides=slides[:first] + pre + slides[first:last] + post + slides[last:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('course_dir')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--prompt-only', action='store_true', help='write tests-prompt.md for any AI assistant')
    g.add_argument('--apply', metavar='FILE', help='add the questions of an AI answer as initial and final test')
    g.add_argument('--remove', action='store_true', help='take the test slides out')
    ap.add_argument('--n', type=int, default=6, help=f'number of questions ({MIN_Q}-{MAX_Q}, default 6)')
    a = ap.parse_args()
    path = os.path.join(a.course_dir, 'course.json')
    with open(path, encoding='utf-8') as f:
        course = json.load(f)
    if a.prompt_only:
        p = os.path.join(a.course_dir, 'tests-prompt.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(build_prompt(course, max(MIN_Q, min(MAX_Q, a.n))))
        print(f'Wrote {p}: paste it into an AI assistant, save the answer, then run --apply <file>')
        return
    if a.remove:
        new = remove_tests(course)
    else:
        with open(a.apply, encoding='utf-8') as f:
            try:
                new = apply_tests(course, parse_answer(f.read()))
            except ValueError as e:
                sys.exit(str(e))
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'build'))
    from validate import validate
    errs = validate(new)
    if errs:
        sys.exit('The result is not valid:\n  - ' + '\n  - '.join(errs))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(new, f, ensure_ascii=False, indent=2)
        f.write('\n')
    tests = sum(1 for s in new['slides'] if s.get('test') and s['type'] == 'quiz') // 2
    print(f'{path}: {len(new["slides"])} slides, ' + (f'initial and final test with {tests} questions' if tests else 'no tests'))


if __name__ == '__main__':
    main()
