---
name: html-presentation-creator
description: Turns a PowerPoint (PPTX/PPT), PDF, Word file (DOCX/DOC), TXT or Markdown into an interactive HTML training presentation in a single file, with animations and live activities (polls, quizzes, rating scales, word clouds, flip cards, drag and sort, sentence rewrites), trainer notes, a presenter view and a learner version. Use it when the user wants to turn static slides or a document into dynamic HTML, convert course material into web slides, or prepare live training (for example on Teams). Also in other languages ("convierte este PowerPoint en HTML interactivo").
---

# Turn training material into an interactive HTML presentation

Use the **html-deck** engine, bundled in `html-deck/` inside this skill's folder. Call that folder `<skill>`: it is the folder that holds this SKILL.md (for example `~/.agents/skills/html-presentation-creator`, or the plugin folder in Claude Code). It only needs Python 3.9+ with the standard library, no `pip install`. The commands below use `python3`; on Windows, if `python3` is not found, use `python` or `py -3`.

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
- If `theme` has no `source`, the file has no look of its own (plain text, Markdown or a PDF without colour). **Ask the user** for their colours, font and logo, or offer the ready-made looks (see "Choose a look" in step 4). If they give neither, show them the looks before you build.
- If the user gives colours, a font or a logo, put them in `theme`: the logo goes in `theme.logo.image` as a path inside `media/`, with `alt`. Edit `theme` in `course.json` itself, never in `ai-answer.md` (`--apply` refuses a changed theme). If `org` is empty, set it too: it is the logo's accessible name and goes on the action plan.

The font is used when the computer showing the presentation has it installed. Otherwise Lato is used, which is embedded; the presentation never downloads fonts.

## 2. Look at the original

The converter only reads text and pictures. Diagrams, icons, coloured boxes and layout carry meaning it cannot see, so look at the slides before you design:

```bash
python3 <skill>/tools/render_original.py "<file>" "<work>/original"
```

It uses LibreOffice, or on macOS PowerPoint, Keynote, Word or Pages (the app opens for a moment; tell the user), and writes `slide-NN.png` plus contact sheets `sheet-N.png` with 12 numbered slides each. Read every contact sheet, and open single slides where the detail matters. If it cannot render, or you cannot view images, design from the text and the pictures in `course/media/`, and say so in your summary.

While you look, note:
- slides whose content is a picture or a diagram (a model, a process, icons with labels): the converter left them empty or as plain text;
- slides the conversion got wrong: empty sections ("Slide 13"), a "Thank you" kept as bullets, learning goals shown as one big section;
- **several sessions in one file** (a cover, "Unit 2", a new set of goals, "Questions" and "Thank you" again). Then ask the user whether they want one presentation per session or one presentation for everything, before you design. One per session is usually better. Make a course for each session with:

  ```bash
  python3 <skill>/tools/split_course.py "<work>/course" <first> <last> "<work>/unit-1/course" --id <id>-unit-1 --title "<title>: Unit 1"
  ```

  Then redesign and build each one in its own folder.

## 3. Design the live session

**Choose the path first:**
- **A. Redesign the slides** (below): a PowerPoint, or a PDF made from slides, where each slide already carries one idea.
- **B. Design from the text** (section 3B): a Word file, a text or Markdown file, a PDF of documents (a report, a guide, an article, a manual), or slides that are walls of text. Converting a text gives a few slides full of paragraphs; redesigning those would keep the walls. Read the whole text and design the session from scratch.

### 3A. Redesign the slides

Generate the design instructions:

```bash
python3 <skill>/html-deck/converter/ai_enhance.py "<work>/course" --prompt-only
```

Read **all** of `<work>/course/ai-prompt.md`. It holds the teaching rules, the JSON schema with every slide type, the conversion report and the current `course.json`. **Act as the instructional designer.** Follow its rules, except the ones this skill changes below, and write your answer to `<work>/course/ai-answer.md` in the format it asks for (a ```json block with `keep` / `set` / new slides).

**This skill changes three rules of `ai-prompt.md`:**
- You do **not** have to keep every slide. Drop slides that add nothing (empty dividers, repeated logos), merge thin slides that belong together, split slides that are too dense. Keep the order of the slides you keep (`keep` numbers must go up).
- There is **no limit** of one activity per 3 slides. Aim for interaction at least every 2 or 3 slides, as long as each activity serves the content. **At most 40% of the content slides may stay as text** (bullets, image-text, columns, table, quote), and never three in a row: a text slide is the exception, not the default. For each one ask whether it is really a model, a comparison, a dialogue, a question to the group or a set of cards.
- "Do not force an activity" still holds, but a slide that asks the group to do something (Discuss, Reflect, Share, Match, Apply, a question to the room) **is** an activity: turn it into the matching interactive type instead of leaving it as text.

Pictures: `--apply` refuses image paths that are not in the original, but you may leave out a picture. A stock photo next to a few bullets is decoration: when an activity, a model or a comparison carries the content better, drop the photo. Keep pictures that carry meaning (a diagram, a screenshot, a chart, a photo the trainer talks about).

**Rebuild what the conversion lost**, using what you saw:
- an empty or wrong slide becomes what the original shows: "Questions?" → `section`, "Thank you" → `closing`, "In this class, you will" → `objectives`;
- a diagram becomes a real slide type: a model, an acronym or a set of steps (2 to 6 parts) → `model`, with `flow: true` for a process; a 2×2 model → `quadrants`; weak versus strong, before versus after → `compare`;
- text that was a list in the original but came out as paragraphs becomes `bullets`.

Every new slide needs a short `label` (the name in the slide list), as well as its `type`.

**Choose rich types for the activities**:

| The original has | Use |
|---|---|
| a written dialogue (chat, call, meeting), up to 12 lines | `conversation` (a phone screen, one message per arrow press, questions to discuss at the end) |
| a short exchange of 3 lines or fewer, to react to | `chat-scenario` (with reaction buttons) |
| "Discuss what went wrong" | `chat-scenario`, `flip-cards` or `open-question` |
| a question with one right answer, a "match these" task | `quiz` (one per question) |
| "how well do you...", self assessment | `scale` |
| "in one word", "what comes to mind" | `word-cloud` |
| "share your experience", reflection questions | `open-question` |
| situations to classify | `sort-circles` or `quadrants` |
| weak sentences or feedback to improve | `rewrite` |
| one message said in different ways | `style-switch` |
| a decision with consequences | `branching` or `flip-cards` |
| role play instructions | `role-play` (roles, rounds, time and up to 4 scenarios), with clear steps in the notes |
| a model, acronym or framework the session teaches | `model` (one tile per part, built one by one) |
| ineffective versus effective, myth versus fact | `compare` (row by row) |
| commitments, next steps, action planning | `action-plan` |
| a famous line | `quote` |
| 2 to 8 items that each have their own explanation (stages, areas, options, the tabs of a case) | `explore` (tiles to click, each one shows its detail in a panel) |
| figures or research results | `stats` (2 or 3 figures with the source in `cite`) |
| a figure the group could guess first | `estimate` (they guess on a slider, then the real value appears) |
| a process with a strategy at each stage | `chain` |
| what others see versus what lies underneath | `iceberg` |
| a thought and a better way to see it | `reframe` |
| naming feelings | `emotion-wheel` |
| physical signals of stress or emotion | `body-map` |
| a short calming or focusing exercise | `breathing` |
| self check in levels (energy, stress, readiness) | `traffic-light` |
| what I control, influence or cannot control | `sort-circles` |
| a poll, survey or evaluation form in an external tool, with a link or QR code | `poll-qr` (leave `options` out for a form) |

Also:
- Add `objectives` after the cover and `closing` at the end if they are missing.
- **Vary the activities.** Before you settle on `open-question`, `poll` or `bullets`, check the table for a more specific type. Never use the same activity type three times in a row, and no type for more than a fifth of the activities (models and comparisons apart).
- Photos of the original have good places: next to `stats` and `chat-scenario`, across a `section` slide, or on the right of the `closing` (`image`). Use them there instead of dropping them.
- `flip-cards` works best with 2 or 4 cards.
- Every live activity needs a unique `pollId` and a `chatHint` ("Type A, B or C in the chat").
- Use the original speaker notes: they say what the trainer does. Turn them into the notes of each slide.
- **Do not make up data**, figures, studies or quotes. Options, scenarios and consequences come from the original or from common sense.
- Write in the language of the course.

Apply the answer, which also validates it:

```bash
python3 <skill>/html-deck/converter/ai_enhance.py "<work>/course" --apply "<work>/course/ai-answer.md" --no-build
```

If there are validation errors, fix `ai-answer.md` and apply it again. For later small changes you can edit `course.json` directly and validate it with `python3 <skill>/html-deck/build/validate.py "<work>/course/course.json"`.

**Review the design** before you build:

```bash
python3 <skill>/html-deck/converter/live_design.py "<work>/course"
```

It lists what must be fixed (too much text, text slides in a row, the same activity again and again, single line goals, "Slide N" titles, text too long for its box, a practice in pairs that the agenda announces and no slide has) and the text slides that look like a visual type. Fix every "Must fix" item, in `course.json` or with a new answer, and run it again until it ends without one. Look at every "Worth a look" item and change it unless you have a reason; say that reason in your summary.

If the user asks for a faithful conversion with no activities, skip the redesign but still fix what the conversion lost.

### 3B. Design from the text

**1. Read all of it.** Write the whole text of the original, in order, to one file and read it from start to end before you plan anything:

```bash
python3 <skill>/tools/source_text.py "<work>/course"
```

It writes `<work>/course/source.md` and prints the word count. Also generate and read `ai-prompt.md` as in 3A (`ai_enhance.py --prompt-only`): you need its rules and the JSON schema of every slide type. Its conversion of the text into slides is only rough material.

**2. Understand it.** Before you write any slide, answer for yourself: who is it for, what should they be able to do afterwards, what are the 3 to 5 big ideas, and what in the text is a model, a list of steps, a comparison, a case, a figure, a question or an example (see the table below).

**3. Write a storyboard** in `<work>/course/storyboard.md`:
- one line on the audience and the goal, and 2 to 4 learning goals;
- 3 to 5 parts, each opened by a `section` slide;
- for each slide: its one idea (one sentence), its type from the tables below, what is on screen (at most about 40 words) and what goes to the notes;
- an activity at least every 2 or 3 slides; open with something that involves the group (`estimate`, `poll`, `word-cloud`), close with `action-plan` and `closing`.

Size: roughly one content slide for every 60 to 100 words of teaching text, usually 12 to 30 slides. If the text would need more than 35, ask the user whether to make one presentation per part (then design each part as its own course) or to keep the essentials.

**4. Write every slide new.** In `ai-answer.md`, the `slides` list holds only complete new slides, no `keep`. Short text on screen, the explanation in the notes (`notes.text`: what the trainer says) and in `explain` (for the learner). Every key idea of the text must be on a slide or in its notes, and nothing may be invented: no figures, studies, names or quotes that are not in the text. Then apply, review and build as in 3A. The report of `--apply` lists original texts not found word for word: with a text that is expected; check only that no key idea was lost.

**From text to slides.** The same shapes appear in any text; give each its type:

| The text has | Use |
|---|---|
| "three principles", "the five keys", a framework or acronym | `model` (one tile per part) |
| a sequence of steps, a structure, a process | `model` with `flow: true`, or `chain` when each stage has its own strategy |
| traps, mistakes or myths and how to avoid them | `compare` (mistake versus better way) or `flip-cards` (the mistake on the front, the fix on the back) |
| different people, situations, roles or options, each with its own advice | `explore` |
| a figure, a rule of thumb, a research result | `estimate` (the group guesses first) or `stats` |
| a definition or a key term | `flip-cards` (the term on the front) or a `quiz` on it |
| an example, a case, a short story | `conversation`, `chat-scenario` or `explore` (the tabs of the case) |
| questions for the reader to reflect on | `open-question`, `scale` or `traffic-light` |
| a self check or review questions | `scale`, `quiz` or `action-plan` |
| something to apply after the session | `action-plan` |
| a strong sentence of the author | `quote` |
| what is visible versus what lies underneath | `iceberg` |

## 4. Build

**Web links** (when the course links to web pages): many sites refuse to be shown inside another page and would stay blank in the deck's viewer. Check them first:

```bash
python3 <skill>/html-deck/converter/link_check.py "<work>/course"
```

It looks at each linked page. Pages that allow it open live in the deck; for the others it saves a snapshot (Chrome, Edge or Chromium needed) that the deck shows with an "Open the real page" button, or, without a snapshot, the deck opens the page in a new tab. Tell the user which links became snapshots and that a snapshot shows the page as it was today.


### Choose a look

Do this when the course has no look of its own (no `source` in `theme`), or when the user asks for another look. Skip it when the original's look is kept.

```bash
python3 <skill>/html-deck/converter/themes.py "<work>/course" --samples "<work>/looks"
```

It writes `<work>/looks/themes.html`: the cover and three of the course's own slides in each of 10 ready-made looks (colours, font and the colours of model parts, all readable on white). Give the user that path and ask them to pick a name. If you have a browser, look at the page yourself first and recommend one that fits the topic and the audience. Then apply it:

```bash
python3 <skill>/html-deck/converter/themes.py "<work>/course" --apply <name>
```

It keeps the logo and `org`. If the user gave their own colours instead, put them in `theme` as described in step 1. `python3 <skill>/html-deck/converter/themes.py --list` lists the looks in text.

### Build the deck

```bash
python3 <skill>/html-deck/build/build.py "<work>/course" --out "<work>"
```

Optional: `--scorm` also creates a SCORM 1.2 package to upload to an LMS.

**Pre and post test** (optional, when the user asks for it): run `python3 <skill>/html-deck/converter/assessment.py "<work>/course" --prompt-only`, write the answer as the generated file says, apply it with `--apply` and build again.

## 5. Review and deliver

- If you have a browser or a preview, open `deck.html` (from a local `127.0.0.1` server if local files cannot be inspected) and step through the slides with `window.deck.go(n)`. Check that the text fits and that the activities respond.
- Give the paths of `deck.html` and `deck-learner.html` and explain the controls: **← →** navigate · **N** notes · **P** presenter view · **F** full screen · **L** language · **A** accessible mode · **R** reading mode.
- Compare a few slides with the pictures in `<work>/original/`: the deck should carry the same content, with more interaction.
- Sum up what you did: the number of slides, which activities you added and on which slides, and what you dropped or merged. Talk to the user in their own language.
