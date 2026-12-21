# atrioo Studio

An agent skill that turns static training material into **interactive HTML presentations** for live training. It works in **Claude Code, GitHub Copilot, Codex, Gemini** and any other agent that reads Agent Skills (`SKILL.md`).

Input: **PowerPoint (.pptx, .ppt) · PDF · Word (.docx, .doc) · Text (.txt, .md)**

Sample output: [`examples/interactive-course-example.html`](examples/interactive-course-example.html) (download it and open it in your browser).

## What it does

Your agent converts the original and redesigns it as a training session:

- **Entrance animations** on every slide
- **Live activities**: poll, quiz, rating scale, word cloud, open question. The trainer adds the answers from the meeting chat, with no server.
- **Click activities**: flip cards, sentence rewrites, drag and sort, quadrants, branching scenarios, action plan
- Objectives, key ideas and timed trainer notes
- **Keeps the look of each original**: colours, font, logo and cover photo from the PowerPoint, Word file or PDF, including colours applied by hand. When the file has no look of its own (plain text or a PDF without colour), it shows your slides in 10 ready-made looks so you can pick one.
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

**Claude Code** (plugin, with automatic updates):

```
/plugin marketplace add atrioo-learning/atrioo-studio
/plugin install atrioo-studio@atrioo-studio
```

After an update, start a new conversation (or restart the app): one that was already open keeps the old version.

**GitHub Copilot, Codex, Gemini, Cursor and other agents**, with the [GitHub CLI](https://cli.github.com) 2.90 or later:

```bash
gh skill install atrioo-learning/atrioo-studio html-presentation-creator --scope user
```

It asks which agent to install it for; add `--agent github-copilot`, `codex`, `gemini-cli`, `antigravity-cli`, `cursor` and so on to choose it directly. Update it later with `gh skill update`.

**Gemini CLI**, with its own command:

```bash
gemini skills install https://github.com/atrioo-learning/atrioo-studio.git --path plugins/atrioo-studio/skills/html-presentation-creator
```

**By hand**: download this repository and copy the folder `plugins/atrioo-studio/skills/html-presentation-creator` to `~/.agents/skills/` (Codex, Gemini, Copilot) or `~/.copilot/skills/` (Copilot). Keep the folder whole: `SKILL.md` needs the `html-deck` and `tools` folders next to it.

Requirements: **Python 3.9 or later**. No external libraries.
**.ppt and .doc** files need [LibreOffice](https://www.libreoffice.org). You can also save the file as .pptx or .docx instead.

## Usage

Ask your agent in your own words:

> Turn `safety-course.pptx` into an interactive HTML presentation

> Make this PDF into dynamic slides with polls and a final quiz

> Convert the Word file to HTML as it is, with no added activities

In Claude Code you can also call the skill directly with `/atrioo-studio:html-presentation-creator`.

## How it works

```
original ──converter──▶ course.json ──the agent adds activities──▶ course.json ──build──▶ deck.html + deck-learner.html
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
