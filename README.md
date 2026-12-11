# Comic Studio

**Write a comic as one text file, paint every panel with your own ComfyUI, then fix anything by hand in a browser editor. Your edits survive every rebuild.**

Comic Studio turns an `issue.yaml` (story, cast, places, pages, captions, balloons) into a finished
1990s-style comic book: cover with trade dress, lettered interior pages, a back cover, print and
reader PDFs. Panels are painted locally by ComfyUI, every take is kept, and the **studio** lets you pick
takes, reframe art, drag balloons, re-aim tails, change words and ask for new paintings, all without
touching the script or losing work.

![The studio: drag a balloon, re-aim its tail, change its words](docs/images/studio-lettering.jpg)

> The example series in `comics/lantern-street` uses simple placeholder art so it works without a GPU.
> Real issues are painted by ComfyUI.

---

## Contents

- [What it does](#what-it-does)
- [How it fits together](#how-it-fits-together)
- [Try it in two minutes (no GPU)](#try-it-in-two-minutes-no-gpu)
- [Full setup: paint panels with ComfyUI](#full-setup-paint-panels-with-comfyui) · [every download link](docs/install.md)
- [Make your first issue](#make-your-first-issue)
- [The studio](#the-studio)
- [Projects and reference sheets](#projects-and-reference-sheets)
- [Keep faces consistent (optional)](#keep-faces-consistent-optional)
- [Bring in art from anywhere](#bring-in-art-from-anywhere)
- [Command line](#command-line)
- [Folder layout](#folder-layout)
- [Troubleshooting](#troubleshooting)
- [Claude skill](#claude-skill)
- [Roadmap](ROADMAP.md) · [Issue file reference](docs/issue-format.md) · [Studio guide](docs/studio.md) · [How it works](docs/how-it-works.md)

---

## What it does

- **One file per issue.** Write the story as pages and panels in `issue.yaml`: what each shot shows,
  who is in it, where, the mood, captions, balloons (talk, shout, thought, radio), sound effects.
- **Paints locally.** Each panel becomes a prompt for ComfyUI (MOSS-Image by default, about 45 s a
  panel on an 8 GB laptop GPU). Nothing leaves your machine.
- **Never loses a take.** Every painting is kept (`take-01.png`, `take-02.png`, ...). Pick the best,
  paint more, compare old and new.
- **Letters and lays out the book.** Page layouts (splash, grids, stacks or automatic tiling),
  balloons placed to stay off faces, tails aimed at speakers, captions, sound effects, a newsstand
  cover with masthead, price, corner box, starburst and barcode, and a back-cover ad or next-issue
  preview.
- **Fix it by hand, safely.** The studio saves hand edits to `edits.json`, and every build applies
  them, so changing the script or repainting a panel doesn't undo your work.
- **Repaint from the editor.** Add direction or rewrite a panel's prompt, then paint 1 or 3 new takes,
  or a new take of every panel on a page. They queue to ComfyUI and appear when done.
- **Several series in one place.** Each project (a comic series) has its own issues, reference
  sheets and bible; switch between them from the studio's project menu.
- **Make and fix reference sheets in the studio.** Describe a character, creature, prop or place and
  paint turnaround sheets with ComfyUI, redraw a sheet with a change ("add a scar on his left
  cheek"), or drop in your own picture. Every version is kept; the sheet changes only when you say.
- **Series bible at hand.** Every sheet with its description, your series bible (Markdown) and the
  issue's style words, one key away (B).
- **Optional face matching.** Scores every take against character sheets and picks the best
  likeness; weak faces can be redrawn automatically.
- **Imports outside art.** Bring panels from older runs or other tools in as labelled takes.
- **Print-ready output.** Page PNGs, a 300 dpi print PDF, a screen-size reader PDF, an overview and a
  numbered proof sheet of every take.

![Every take of a panel, its source art and repaint controls](docs/images/studio-takes.jpg)

## How it fits together

```
 issue.yaml ──► comic.py generate ──► ComfyUI (via the queue add-on) ──► panels/<id>/take-NN.png
     │                                                                        │
     └──────────────────────► comic.py build ◄────────────────────────────────┘
                                   │   ▲
                 out/ pages, PDFs, │   │ edits.json (picks, framing, balloons, words, new-take direction)
                 layout.json       ▼   │
                               the studio (browser) ── "Paint new take" / "Rebuild" ──► queue/
```

- `comic.py` paints missing panels (through ComfyUI) and builds the book.
- The **queue add-on** (`comfyui-node/comic_studio_queue`) runs inside ComfyUI and picks up job files
  dropped into `queue/`, so the studio and the launchers can start paintings without a terminal.
- The **studio** is a small local web page served by `serve.ps1` (Windows, nothing to install) or
  `serve.py` (any OS with Python). It reads `out/layout.json` and writes `edits.json`.

## Try it in two minutes (no GPU)

You need Python 3.10+ and Git.

```sh
git clone https://github.com/CptNope/Comic-Studio comic-studio
cd comic-studio
pip install pillow pyyaml
python comic.py build comics/lantern-street/example-01/issue.yaml      # letters and lays out the example
```

Then open the studio:

- **Windows:** double-click `Edit comic.bat`
- **macOS / Linux:** `./edit-comic.sh` (or `python3 comics/studio/serve.py`)

It opens `http://127.0.0.1:8790/` in your browser. Drag a balloon, pick take 2 of panel `p01_2`,
press **B** for the bible and click a sheet to see what you can do with it. Edits save by themselves. To see them on the real pages, run the build
command again (the studio's **Rebuild pages** button does this through ComfyUI once it's set up).

The finished book is in `comics/lantern-street/example-01/out/`.

![The example issue: cover, two pages, next-issue preview](docs/images/example-overview.jpg)

## Full setup: paint panels with ComfyUI

**The quick way:** run the installer. It installs the Python packages, finds ComfyUI, copies the
queue add-on, checks that the add-on will find this folder, offers each model download (with its
size) and runs the checks. It asks before every step.

| Windows | macOS / Linux |
| --- | --- |
| double-click `Install.bat` | `./install.sh` |

(Or `python setup/install.py --help`.) **[docs/install.md](docs/install.md)** has every program and
model with a direct download link, where each file goes, and what to copy when you move to another
computer. The steps below are the same thing by hand.

### 1. Requirements

| | |
| --- | --- |
| ComfyUI | Recent ComfyUI or Comfy Desktop with native MOSS-Image support |
| GPU | 8 GB VRAM works (tested on an RTX 3070 Ti laptop, about 45 s a panel) |
| Disk | About 13 GB for the MOSS-Image files |
| Python packages | `pillow`, `pyyaml` in ComfyUI's Python (usually there already); `opencv-python` 4.8+ and `numpy` only for face matching |

### 2. Put this folder where the add-on can find it

Clone the repo **next to ComfyUI's `output` folder**, named `comic-studio`:

- Comfy Desktop (Windows): `Documents\ComfyUI\comic-studio`
- Portable / manual install: `ComfyUI/comic-studio` (beside `output/` and `models/`)

Anywhere else works too: set the environment variable `COMIC_STUDIO_DIR` to the folder before
starting ComfyUI.

### 3. Install the queue add-on

Copy `comfyui-node/comic_studio_queue` into the `custom_nodes` folder ComfyUI actually loads and
restart ComfyUI. On Comfy Desktop that is the install's own
`...\ComfyUI-Installs\ComfyUI\ComfyUI\custom_nodes`, not `Documents\ComfyUI\custom_nodes`.
ComfyUI's console then says:

```
[comic_studio_queue] watching ...\comic-studio\queue (server http://127.0.0.1:8188)
```

The add-on only runs a fixed set of commands (`pipeline`, `generate`, `status`, `check`), builds
their arguments from known fields, and refuses any path outside the comic-studio folder.

### 4. Download the models

From the comic-studio folder, point the downloader at ComfyUI's `models` folder (it resumes if
interrupted and skips files you already have):

```sh
python models.py fetch setup/moss.models.json ../models setup/moss.download.log
```

`../models` is right when this folder sits next to ComfyUI's `output` folder; otherwise give the full
path. Or download by hand:

| File | Folder | Size |
| --- | --- | --- |
| [moss_image_sft_int8_convrot.safetensors](https://huggingface.co/Comfy-Org/MOSS-Image/resolve/main/diffusion_models/moss_image_sft_int8_convrot.safetensors) | `models/diffusion_models` | 5.4 GB |
| [qwen3.5_9b_w4a8_gptq.safetensors](https://huggingface.co/Comfy-Org/MOSS-Image/resolve/main/text_encoders/qwen3.5_9b_w4a8_gptq.safetensors) | `models/text_encoders` | 7.3 GB |
| [flux2-vae_small.safetensors](https://huggingface.co/Comfy-Org/MOSS-Image/resolve/main/vae/flux2-vae_small.safetensors) | `models/vae` | 0.25 GB |

The panel workflow is `comics/moss-comic_api.json` (25 steps, CFG 2.5, er_sde). An issue can point
`workflow:` at any API-format ComfyUI workflow with the same node names.

### 5. Check it

```sh
python setup/check.py
```

It checks the Python packages, finds the running ComfyUI, and confirms it has every node and model
the panel workflow uses. Then paint the example's missing art for real:
`Make comic.bat` → `example-01` → type `p01_1` (one new take of that panel).

## Make your first issue

1. In the studio press **+ Project**, name your series and set its look; leave "Start issue 1 from
   the template" on. (By hand: a folder `comics/my-comic/` with a `project.yaml` saying
   `name: My Comic`, and `comics/_template` copied into it as `my-comic-01`.) Then edit the issue's
   `issue.yaml`. The [issue file reference](docs/issue-format.md) explains every field;
   `comics/lantern-street/example-01` is a complete small issue. (Issues kept directly in `comics/`
   work too; they form the "Main" project.)
2. Open the studio, pick your project and make its reference sheets under **Bible → + New sheet**:
   describe each recurring character, prop and place, paint 3 versions, use the best.
3. Check it: `python comic.py check comics/my-comic/my-comic-01/issue.yaml` prints every prompt and
   finds mistakes.
4. Paint and build: **Windows** `Make comic.bat` (type `my-comic\my-comic-01`, press Enter);
   **macOS / Linux** `./make-comic.sh my-comic/my-comic-01`. A fresh 8-page issue is about 30 panels, roughly
   25 minutes at one take each. You can close the window; ComfyUI keeps going.
5. Open the studio and fix what needs fixing. **Rebuild pages** makes the final book.

Writing tips that matter:

- **Never put readable names in art prompts.** The model paints them as text. Describe places
  ("a grey concrete hospital"), keep names in captions and balloons.
- **Keep lettering short.** `out/report.txt` warns when lettering covers more than 60% of a panel.
- **Paint 3 takes per panel** (`takes: 3`) when you have time; picking is faster than fixing.
- **Copy `style` and `negative` from issue to issue** so the books match.

## The studio

| | |
| --- | --- |
| **Pick takes** | Click a panel; its takes are on the right (with face-match scores if you use them). Click one to use it. ⤢ or double-click shows it full size. |
| **Reframe art** | Frame art (A): drag inside a panel to move the picture, scroll to zoom. |
| **Lettering** | Drag balloons, captions and sound effects. Red dot re-aims the tail (any direction), green dot changes width (or size for sound effects). Change words, kind, angle and colour on the right. Alt+drag lets it leave the panel. Del hides it. |
| **Add a balloon** | Add balloon (N), click in a panel, type. |
| **New takes** | Add direction and things to avoid, or open **Full prompt** and rewrite it, then **Paint 1 new take** or **Paint 3**. **New take of every panel on this page** repaints a page. |
| **Source art** | The reference sheets used for the panel; click to enlarge. |
| **Projects** | The first menu switches between series; the second between that series' issues. **+ Project** starts a new series: its name, its look (or copy another project's), and optionally issue 1 from the template. |
| **Bible (B)** | The project's reference sheets (click one to edit, paint, redraw or replace it), its series bible (`_cast/comic-bible.md`), and the issue's style and negative words. |
| **Rebuild pages** | Queues a real build with your edits; the view refreshes when it's done. |
| **Faces (F) / Built page (C)** | Show detected faces; compare the live preview with the last built page. |
| **Undo / redo** | Ctrl+Z / Ctrl+Y (⌘ on Mac). PgUp / PgDn change page, arrows nudge (Shift: further). |

Everything saves to `<issue>/edits.json` (the previous version is kept as `edits.bak.json`). Delete
it to start over. Full guide: [docs/studio.md](docs/studio.md).

![The bible: every reference sheet and what it shows](docs/images/studio-bible.jpg)

## Projects and reference sheets

A **project** is one comic series: a folder `comics/<series>/` with a `project.yaml` (or just a
`_cast/` folder) holding its issues and its `_cast/`. Issues kept directly in `comics/` are the
"Main" project (name it with `comics/project.yaml`). Each project has its own:

```
comics/lantern-street/
  project.yaml           name: Lantern Street   (optional: the series canon every issue shares)
  _cast/
    sheets/<id>.png      the reference sheet in use for each character, creature, prop, place
    cast.json            {"<id>": "what it shows"}: the words the painter and the studio use
    comic-bible.md       the series bible, shown in the studio
    sheet-takes/<id>/    every painted, redrawn or uploaded version (take-NN.png + takes.json)
    sheets-old/          sheets you replaced, kept just in case
  example-01/            an issue
```

In the studio's **Bible → Cast, props & places**, click a sheet (or **+ New sheet**) to:

- **Edit its description and kind** (character, creature, prop, place). The description is what
  every painting of it starts from, so keep it to looks only.
- **Paint new versions** (1 or 3) from the description in the project's style: a turnaround for
  characters, creatures and props, a wide establishing view for places.
- **Redraw with a change** from the current sheet or any version, keeping everything else
  (Qwen-Image-Edit-2511; see [docs/how-it-works.md](docs/how-it-works.md#face-matching) for its files).
- **Use your own picture:** drop a PNG or JPEG; it becomes the sheet at once.

![A reference sheet: its description, new paintings, a redraw with a change, or your own picture](docs/images/studio-sheet.jpg)

- **Start from another sheet** to draw a character older or a relative from an approved sheet, so
  the face carries over.

New versions never replace the sheet by themselves: press **Use this** on the one you want. From the
command line: `python sheets.py paint comics/lantern-street ivy --takes 3`,
`python sheets.py edit comics/lantern-street ivy --text "add a red scarf"`,
`python sheets.py edit comics/lantern-street ivy_old --from-sheet ivy --takes 3`,
`python sheets.py use comics/lantern-street ivy 2`.

**Keep a long series consistent.** Put the look and every description in the project's
`project.yaml` (`style`, `negative`, `characters`, `places`, `names`): every issue starts from it, so
nothing is copied between issue files. Name sheets after the cast (`ARIN@12` → `arin_12.png`) and
panels need no `refs:`. `python comic.py check` lists any description an issue replaces, cast with no
sheet yet, and names that would be painted as text. See [docs/issue-format.md](docs/issue-format.md#series-canon).

## Keep faces consistent (optional)

MOSS paints from text, so a character's face can drift between panels. Comic Studio can score every
take against reference sheets and pick the closest:

1. Make a reference sheet for each character (above). A panel's sheets come from its `cast`
   (or list them with `refs: [ivy, kai]`).
2. Get the face models (once): `python models.py fetch setup/faces.models.json comics setup/faces.download.log`
   and `pip install opencv-python numpy`.
3. Make ID cards (again whenever a sheet changes):
   `python faces.py cards comics/lantern-street/_cast/sheets comics/lantern-street/_cast/cards`.
4. After painting: `python faces.py plan comics/my-comic/my-comic-01`. It writes `picks.json` (best take per
   panel), `faces-scores.json` (shown in the studio), `faces-report.txt`, and `issue.facefix.json`
   listing faces below 0.30.
5. Optional: queue `{"cmd": "pipeline", "config": "comics/my-comic-01/issue.facefix.json"}` to redraw
   those faces with Qwen-Image-Edit-2511 (extra model download; see [docs/how-it-works.md](docs/how-it-works.md)).

## Bring in art from anywhere

Older runs, another model, hand-drawn panels: add them as labelled takes.

```sh
# from another issue folder (matched by panel id); the take it used is marked ✓
python import_takes.py comics/my-comic-01 comics/my-comic-01-old --label "old version"
# from a flat folder of images named by panel id
python import_takes.py comics/my-comic-01 ~/Downloads/panels --pattern "{id}.png" --label "hand drawn"
```

Imports are copied to `take-11.png` onward, labelled in the studio, never overwritten by new
paintings, and don't count toward `takes:`. Running it twice skips images already there.

## Command line

Run from the comic-studio folder, with ComfyUI's Python if you paint without the queue.

```sh
python comic.py check    comics/my-comic-01/issue.yaml              # validate, print every prompt
python comic.py build    comics/my-comic-01/issue.yaml [--quick]    # letter and lay out (no ComfyUI); --quick skips PDFs
python comic.py generate comics/my-comic-01/issue.yaml              # paint panels with no art
python comic.py generate comics/my-comic-01/issue.yaml --only p02_1 cover --takes 2   # new takes
python comic.py all      comics/my-comic-01/issue.yaml [--url http://127.0.0.1:8188]   # paint, then build
python faces.py plan     comics/my-comic-01                          # pick takes by likeness
python import_takes.py   <issue folder> <source> --label "..."       # import outside art
python sheets.py paint   comics/<series> <sheet id> [--kind place] [--takes 3] [--text "extra"]
python sheets.py edit    comics/<series> <sheet id> --text "the change" [--from 2]
python sheets.py use     comics/<series> <sheet id> <version>
```

Queue jobs (drop into `queue/` as `<name>.job.json`; ComfyUI must be open):

```json
{"cmd": "pipeline", "config": "comics/my-comic-01/issue.yaml"}
{"cmd": "pipeline", "config": "comics/my-comic-01/issue.yaml", "only": ["p02_1", "p02_1"], "skip_finalize": true}
{"cmd": "pipeline", "config": "comics/my-comic-01/issue.yaml", "only": ["build"]}
```

An id listed twice gets two new takes. Each job leaves `<name>.log`, `<name>.result.json` and ends as
`.done` or `.failed`.

## Folder layout

```
comic-studio/
  comic.py               paint + build (the main tool)
  faces.py               face matching (optional)
  import_takes.py        bring outside art in as takes
  sheets.py              paint, redraw and choose reference sheets
  comfy.py, pipeline.py, models.py, pixel_clean.py
                         ComfyUI client, queue entry point, model downloads (shared engine)
  Install.bat / install.sh           set this computer up (setup/install.py)
  Edit comic.bat / edit-comic.sh      open the studio
  Make comic.bat / make-comic.sh      paint and build an issue through the queue
  comfyui-node/comic_studio_queue/   the ComfyUI add-on
  setup/                 installer, checker, model download lists (moss, qwen, faces)
  skill/                 the Claude skill (comfyui-comics) and its packaged .skill file
  queue/                 job files (made for you)
  comics/
    _template/issue.yaml start a new issue from this
    lantern-street/      an example series: project.yaml, _cast/, example-01/ (placeholder art)
    _cast/               reference sheets for issues kept directly in comics/ ("Main")
    _models/             face models (downloaded)
    fonts/               Bangers and Comic Neue (SIL Open Font License)
    moss-comic_api.json  the panel workflow
    studio/              studio.html, serve.ps1, serve.py
    <your series>/       project.yaml, _cast/, and its issues:
    <your issue>/        (directly in comics/, or inside a series folder)
      issue.yaml         you write this
      edits.json         the studio writes this
      panels/<id>/take-NN.png    every painting
      out/               pages/, PDFs, overview.png, takes.png, report.txt, layout.json
```

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Jobs sit in `queue/` as `.job.json` | ComfyUI isn't open, or the add-on isn't loaded: look for `[comic_studio_queue] watching` in ComfyUI's console. Check it watches this folder (`COMIC_STUDIO_DIR`). |
| The studio lists no issues | An issue shows once it has been built (`python comic.py build ...`). |
| A series doesn't show in the project menu | It needs a `project.yaml` or a `_cast/` folder, and no `issue.yaml` of its own. |
| The studio doesn't show a new feature | Close the studio window and start it again: the page and its server go together. |
| Studio won't start: no free port | Another studio is open; it uses 8790–8799. Close it or pass `--port`. |
| Windows blocks `serve.ps1` | `Edit comic.bat` runs it with `-ExecutionPolicy Bypass` for that one process. Or use `python comics\studio\serve.py`. |
| Text painted into the art | Remove names from `art:`, `place` and character descriptions; add the word to `avoid:`. |
| "lettering covers 70% of the panel" | Cut words, split the balloon, or give the panel a bigger box. |
| Same person twice in one panel | Add "a second copy of <name>" to the panel's avoid in the studio and paint a new take; face matching also penalises duplicates. |
| A model is missing | `python setup/check.py` says which one; compare with the table in setup step 4. |

## Claude skill

`skill/` holds **comfyui-comics**, a skill that teaches Claude how Comic Studio works, so you can ask
it to set up a computer, start a series, write and paint an issue, or fix pages. Add the
`skill/comfyui-comics` folder to Claude Code's skills, or `skill/comfyui-comics.skill` to the Claude
app: see [skill/README.md](skill/README.md).

## Credits

- Fonts: [Bangers](https://fonts.google.com/specimen/Bangers) and [Comic Neue](https://comicneue.com/), SIL Open Font License (`comics/fonts/*-OFL.txt`).
- Panel model: [MOSS-Image](https://huggingface.co/OpenMOSS-Team/MOSS-Image-SFT) by OpenMOSS, ComfyUI files from [Comfy-Org/MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image).
- Face detection and recognition: YuNet and SFace from [opencv_zoo](https://github.com/opencv/opencv_zoo).
- Each model has its own license; check its page before commercial use.

Made by [Jeremy Anderson](https://jeremyanderson.tech) for the WALLROT comic series.
