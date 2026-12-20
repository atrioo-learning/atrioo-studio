---
name: html-presentation-creator
description: Turns a PowerPoint (PPTX/PPT), PDF, Word file (DOCX/DOC), TXT or Markdown into an interactive HTML training presentation in a single file, with animations and live activities (polls, quizzes, rating scales, word clouds, flip cards, drag and sort, sentence rewrites), trainer notes, a presenter view and a learner version. Use it when the user wants to turn static slides or a document into dynamic HTML, convert course material into web slides, or prepare live training (for example on Teams). Also in other languages ("convierte este PowerPoint en HTML interactivo").
---

# Turn training material into an interactive HTML presentation

Use the **html-deck** engine, bundled in `html-deck/` inside this skill's folder (call that folder `<skill>`). It only needs Python 3.9+ with the standard library, no `pip install`.

The result is two self-contained HTML files that work offline and when opened straight from disk:
- `deck.html`: the trainer version (notes, presenter view, live questions)
- `deck-learner.html`: the learner version, without notes

**Core rule: do not write HTML, CSS or JavaScript.** Your job is to fill in `course.json`. The engine draws the slides and the animations.

## 1. Convert the original

Create a working folder next to the original, for example `<name>-html/`. Always pass `--out` and `--no-build`: without them, the converter writes inside the plugin's folder.

```bash
# PowerPoint
python3 <skill>/html-deck/converter/pptx2course.py "<file>.pptx" --lang en --out "<work>/course" --no-build
# Word, PDF, Markdown or plain text
python3 <skill>/html-deck/converter/doc2course.py "<file>" --lang en --out "<work>/course" --no-build
```

- `--lang` is the language of the original (`en`, `es`, and so on). Optional: `--org "Company"` and `--title "..."`.
- **.ppt and .doc** (old formats): convert them first with LibreOffice (`soffice --headless --convert-to pptx|docx`). If it is not installed, ask the user to save the file as .pptx or .docx.
- If the PDF is a scan with no text, tell the user.

This creates `course/` with `course.json`, `media/` and `conversion-report.md`.

### The look of the original

**The presentation must look like the original, not like the atrioo style.** The converter fills in `theme` in `course.json` from the file:
- **PPTX and Word:** the theme colours and fonts, completed with the ones applied by hand on slides and text, and the logo from the slide master or the slide layouts. A large photo in the layout of the first slide becomes the cover photo (`image` on the cover slide).
- **PDF:** the colours and fonts used on its pages.
- `"source": "original"` means the look comes from the file.

Check `theme` before you go on:
- If it has `"source": "original"`, keep it. Do not replace it with your own colours or with atrioo's.
- If you can see the original (images of the slides or the PDF) and `theme` does not match it, fix it in `course.json`: `theme.colors` (`primary` = titles, `accent` = main colour, `highlight` = second colour, `surface` = soft background, `ink` = text; all `#RRGGBB`), `theme.font` (font name) and `"source": "original"`.
- If `theme` has no `source`, the file has no look of its own (plain text, Markdown or a PDF without colour) and the atrioo style would be used. **Ask the user** for their colours, font and logo before you build. If they do not give them, go on with the atrioo style and tell them.
- If the user gives colours, a font or a logo, put them in `theme`: the logo goes in `theme.logo.image` as a path inside `media/`, with `alt`.

The font is used when the computer showing the presentation has it installed. Otherwise Lato is used, which is embedded; the presentation never downloads fonts.

## 2. Turn static slides into dynamic ones

Generate the design instructions:

```bash
python3 <skill>/html-deck/converter/ai_enhance.py "<work>/course" --prompt-only
```

Read **all** of `<work>/course/ai-prompt.md`. It holds the teaching rules, the JSON schema with every slide type, the conversion report (with the activity candidates) and the current `course.json`. **Act as the instructional designer** following those rules and write your answer to `<work>/course/ai-answer.md`, in the format it asks for (a ```json block with `keep` / `set` / new slides).

Extra guidelines:
- Add `objectives` after the cover and `closing` at the end if they are missing.
- Turn content into activities where it fits: questions → `quiz` / `poll` / `flip-cards`; ratings → `scale`; "in one word" → `word-cloud`; reflection → `open-question`; sorting → `sort-circles` / `quadrants`; sentences to improve → `rewrite`; commitments → `action-plan`. At most one new activity for every 3 slides.
- `flip-cards` works best with 2 or 4 cards.
- Every live activity needs a unique `pollId` and a `chatHint` ("Type A, B or C in the chat").
- **Do not make up data**, figures, studies or quotes.
- Write in the language of the course.

Apply the answer, which also validates it:

```bash
python3 <skill>/html-deck/converter/ai_enhance.py "<work>/course" --apply "<work>/course/ai-answer.md" --no-build
```

If there are validation errors, fix `ai-answer.md` and apply it again. For later small changes you can edit `course.json` directly and validate it with `python3 <skill>/html-deck/build/validate.py "<work>/course/course.json"`.

If the user asks for a faithful conversion with no activities, skip this step.

## 3. Build

```bash
python3 <skill>/html-deck/build/build.py "<work>/course" --out "<work>"
```

Optional: `--scorm` also creates a SCORM 1.2 package to upload to an LMS.

**Pre and post test** (optional, when the user asks for it): run `python3 <skill>/html-deck/converter/assessment.py "<work>/course" --prompt-only`, write the answer as the generated file says, apply it with `--apply` and build again.

## 4. Review and deliver

- If you have a browser or a preview, open `deck.html` (from a local `127.0.0.1` server if local files cannot be inspected) and step through the slides with `window.deck.go(n)`. Check that the text fits and that the activities respond.
- Give the paths of `deck.html` and `deck-learner.html` and explain the controls: **← →** navigate · **N** notes · **P** presenter view · **F** full screen · **L** language · **A** accessible mode · **R** reading mode.
- Sum up what you did: the number of slides, which activities you added and on which slides. Talk to the user in their own language.
