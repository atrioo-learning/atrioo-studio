// SCORM 1.2 bridge. build/scorm.py adds it to the learner deck inside a SCORM package, after deck.js.
// It reports to the LMS: completion (last slide reached), where the learner left off, time spent and,
// when the course has quiz questions, the share answered correctly. With an initial and final test
// (converter/assessment.py) it reports both scores as objectives pre-test and post-test, the final one as
// the course score, and every answer as an interaction. Outside an LMS it does nothing.
(function () {
  'use strict';
  function find(w) {
    for (var k = 0; w && k < 10; k++) {
      try { if (w.API) return w.API; } catch (e) { /* a cross-origin parent */ }
      if (w.parent === w) break;
      w = w.parent;
    }
    return null;
  }
  var api = find(window);
  if (!api && window.opener) { try { api = find(window.opener); } catch (e) { api = null; } }
  if (!api || !window.deck) return;
  if (String(api.LMSInitialize('')) !== 'true') return;

  var get = function (k) { try { return String(api.LMSGetValue(k) || ''); } catch (e) { return ''; } };
  var set = function (k, v) { try { api.LMSSetValue(k, String(v)); } catch (e) { /* not supported by this LMS */ } };
  var commit = function () { try { api.LMSCommit(''); } catch (e) { /* ignore */ } };

  var t0 = Date.now(), closed = false;
  var status = get('cmi.core.lesson_status');
  var complete = status === 'completed' || status === 'passed';
  if (!complete) set('cmi.core.lesson_status', 'incomplete');

  // quiz slides: their test (pre = initial, post = final, '' = an ordinary question) and right option
  var quiz = {};
  [].forEach.call(document.querySelectorAll('.slide'), function (el, i) {
    if (el.dataset.hook !== 'mcq') return;
    var c = {};
    try { c = JSON.parse(el.querySelector('script.cfg').textContent); } catch (e) { c = {}; }
    quiz[i] = { test: c.test || '', id: c.pollId || 'q' + (i + 1), correct: c.correct };
  });
  var count = function (t) { var n = 0; for (var k in quiz) if (quiz[k].test === t) n++; return n; };
  var hasTests = count('post') > 0 || count('pre') > 0;

  // kept between sessions: answers {slide index: right?} and how many interactions were written
  var saved = {};
  try { saved = JSON.parse(get('cmi.suspend_data') || '{}'); } catch (e) { saved = {}; }
  var answers = saved.a || {}, written = saved.n || 0;
  var pct = function (t) {
    var n = 0, ok = 0;
    for (var k in quiz) if (quiz[k].test === t) { n++; if (answers[k]) ok++; }
    return n ? Math.round(ok / n * 100) : null;
  };
  var answered = function (t) { for (var k in quiz) if (quiz[k].test === t && !(k in answers)) return false; return true; };
  function objective(n, id, t) {
    if (!count(t)) return;
    set('cmi.objectives.' + n + '.id', id);
    set('cmi.objectives.' + n + '.score.min', 0);
    set('cmi.objectives.' + n + '.score.max', 100);
    set('cmi.objectives.' + n + '.score.raw', pct(t));
    set('cmi.objectives.' + n + '.status', answered(t) ? 'completed' : 'incomplete');
  }
  function score() {
    // with an initial and final test, the course score is the final test; otherwise all quiz questions
    var raw = hasTests ? pct('post') : pct('');
    if (raw !== null) {
      set('cmi.core.score.min', 0);
      set('cmi.core.score.max', 100);
      set('cmi.core.score.raw', raw);
    }
    if (hasTests) { objective(0, 'pre-test', 'pre'); objective(1, 'post-test', 'post'); }
    set('cmi.suspend_data', JSON.stringify({ a: answers, n: written }));
  }
  function record(d) {   // one interaction per answer: the evidence of each learner's answers
    var q = quiz[d.slide] || {}, n = written++, p = 'cmi.interactions.' + n + '.';
    set(p + 'id', (q.id || 'q' + (d.slide + 1)).replace(/[^A-Za-z0-9_.-]/g, '-'));
    if (q.test) set(p + 'objectives.0.id', q.test === 'pre' ? 'pre-test' : 'post-test');
    set(p + 'time', new Date().toTimeString().slice(0, 8));
    set(p + 'type', 'choice');
    if (typeof q.correct === 'number') set(p + 'correct_responses.0.pattern', 'abcd'.charAt(q.correct));
    set(p + 'student_response', 'abcd'.charAt(d.pick));
    set(p + 'result', d.correct ? 'correct' : 'wrong');
  }

  function at(i) {
    set('cmi.core.lesson_location', i + 1);
    if (!complete && i === window.deck.n - 1) { complete = true; set('cmi.core.lesson_status', 'completed'); }
    commit();
  }

  // pick up where the learner left off (the deck has already written #1 in the address, so it is not read)
  var loc = parseInt(get('cmi.core.lesson_location'), 10);
  if (loc > 1 && loc <= window.deck.n) window.deck.go(loc - 1);
  at(window.deck.i);

  addEventListener('deck:slide', function (e) { at(e.detail.i); });
  addEventListener('deck:answer', function (e) { answers[e.detail.slide] = !!e.detail.correct; record(e.detail); score(); commit(); });

  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function finish() {
    if (closed) return;
    closed = true;
    var s = Math.round((Date.now() - t0) / 1000);
    set('cmi.core.session_time', pad(Math.floor(s / 3600)) + ':' + pad(Math.floor(s / 60) % 60) + ':' + pad(s % 60));
    set('cmi.core.exit', complete ? '' : 'suspend');
    commit();
    try { api.LMSFinish(''); } catch (e) { /* ignore */ }
  }
  addEventListener('pagehide', finish);
  addEventListener('beforeunload', finish);
})();
