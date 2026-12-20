# atrioo Studio

A **Claude Code** plugin that turns static training material into **interactive HTML presentations** for live training.

Input: **PowerPoint (.pptx, .ppt) · PDF · Word (.docx, .doc) · Text (.txt, .md)**

Sample output: [`examples/interactive-course-example.html`](examples/interactive-course-example.html) (download it and open it in your browser).

## What it does

Claude converts the original and redesigns it as a training session:

- **Entrance animations** on every slide
- **Live activities**: poll, quiz, rating scale, word cloud, open question. The trainer adds the answers from the meeting chat, with no server.
- **Click activities**: flip cards, sentence rewrites, drag and sort, quadrants, branching scenarios, action plan
- Objectives, key ideas and timed trainer notes
- **Keeps the look of each original**: colours, font, logo and cover photo from the PowerPoint, Word file or PDF, including colours applied by hand. The atrioo style is only used when the file has no look of its own (plain text or a PDF without colour).
- **Two files**: `deck.html` for the trainer (notes and presenter view) and `deck-learner.html` for learners
- Optional **SCORM 1.2** package to upload to an LMS
- One single HTML file per version: it works offline and loads nothing from outside

| Key | Action |
|---|---|
| ← → | Navigate |
| N | Trainer notes |
| P | Presenter view |
| F | Full screen |
| L | Language |
| A | Accessible mode |
| R | Reading mode |

## Installation

In Claude Code:

```
/plugin marketplace add atrioo-learning/atrioo-studio
/plugin install atrioo-studio@atrioo-studio
```

Requirements: **Python 3.9 or later**. No external libraries.
**.ppt and .doc** files need [LibreOffice](https://www.libreoffice.org). You can also save the file as .pptx or .docx instead.

## Usage

Ask Claude in your own words:

> Turn `safety-course.pptx` into an interactive HTML presentation

> Make this PDF into dynamic slides with polls and a final quiz

> Convert the Word file to HTML as it is, with no added activities

You can also call the skill directly with `/atrioo-studio:html-presentation-creator`.

## How it works

```
original ──converter──▶ course.json ──Claude adds activities──▶ course.json ──build──▶ deck.html + deck-learner.html
```

The **html-deck** engine lives in `plugins/atrioo-studio/skills/html-presentation-creator/html-deck/`:

| Folder | Purpose |
|---|---|
| `converter/` | PPTX, Word, PDF and text → `course.json` |
| `schema/` | The `course.json` contract: every slide type |
| `build/` | Validates and builds the HTML (and SCORM) |
| `engine/` | Template, styles, animations and activity logic |

To update the engine from its own repository: `tools/sync-engine.sh /path/to/html-deck`

## Licences

- Plugin and html-deck engine: [MIT](LICENSE)
- Lato font: SIL Open Font License (`engine/fonts/lato/OFL.txt`)
- qrcode-generator 1.4.4: MIT (`engine/vendor/qrcode.js`)
