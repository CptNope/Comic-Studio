# How it works

This page is for anyone changing Comic Studio or wiring it into something else: what each part
does, which files it reads and writes, and the rules that keep hand edits safe.

## The parts

| Part | Job |
| --- | --- |
| `comic.py` | Reads `issue.yaml`, builds a prompt per panel, paints missing panels through ComfyUI (`generate`), then letters and lays out the book (`build`). Applies `edits.json` on every build and writes `out/layout.json`. |
| `comfy.py` | Small ComfyUI client: finds the server, uploads images, queues API-format workflows, downloads results. |
| `pipeline.py` | The queue's entry point. Hands `issue.yaml` files to `comic.py`, runs face fixes (`*.facefix.json`) and model downloads (`*.models.json` with `"only": ["download"]`). It also holds the reference-based (Qwen-Image-Edit) painting used by the `qwen` engine. |
| `models.py` | Resumable downloads into ComfyUI's `models` folder. |
| `pixel_clean.py` | Imported by `pipeline.py` (shared engine; not used by comics directly). |
| `faces.py` | YuNet face detection plus SFace recognition: ID cards from reference sheets, scores every take, picks the best, lists weak faces. |
| `import_takes.py` | Copies outside images in as labelled takes. |
| `sheets.py` | Paints reference sheets from their descriptions (the project's text-to-image workflow), redraws them with a change (Qwen-Image-Edit-2511), and makes a version the sheet. |
| `comfyui-node/comic_studio_queue` | A ComfyUI custom node with no nodes: a background thread that watches `queue/` and runs `pipeline.py` jobs with ComfyUI's own Python and URL. |
| `comics/studio/` | `studio.html` (the editor, one file, no build step), `serve.ps1` (Windows PowerShell server) and `serve.py` (Python server). Both servers have the same endpoints. |

The engine files (`comfy.py`, `pipeline.py`, `models.py`, `pixel_clean.py`) are shared with the
comfyui-sprites game-art tools, which is why `pipeline.py` knows about sprites. Slimming that down is
on the [roadmap](../ROADMAP.md).

## Projects

A project is a comic series: `comics/` itself (id `_`, the "Main" project) or a folder
`comics/<id>/` that has a `project.yaml` or a `_cast/` folder and no `issue.yaml` of its own. Its
issues are the folders inside it with an `issue.yaml`. The studio calls an issue of a series folder
`<project>~<issue>` (for example `lantern-street~example-01`); issues directly in `comics/` keep
their plain name.

`project.yaml` is optional: `name` (shown in the studio), and for new sheets `style` and
`workflow` (otherwise the newest issue's `style` and `workflow` are used).

It is also the **series canon**: every issue of the project starts from its `style`, `negative`,
`negative_extra`, `characters`, `places`, `sheet_ids`, `cast_avoid`, `names`, `engine`, `takes`, `headroom`,
`workflow`, `seed`, `smart_balloons` and `text_size`, so issue 7 is painted from exactly the same
descriptions as issue 1 without copying them between issue files. An issue's own value wins; for
`characters`, `places` and `sheet_ids` an issue adds or replaces single entries, and `comic.py check`
lists every entry an issue replaces (the same goes for `cast_avoid`). `names` from both are joined. A relative `workflow` in
`project.yaml` is relative to the project folder. Issues in a series folder
find shared files (`moss-comic_api.json`, `fonts/`) in `comics/` when they aren't in the series
folder, and their default `cast_file` / `sheets_dir` (`../_cast/...`) point at the series' own
`_cast/`. `faces.py plan` uses the series' own `_cast/cards` when it exists.

## Files a project's `_cast/` collects

| File | Written by | What it holds |
| --- | --- | --- |
| `sheets/<id>.png` | you, the studio, `sheets.py use` | The sheet in use. |
| `cast.json` | you, the studio | `{"<id>": "description"}`. `cast.bak.json` is the version before the studio's last save. |
| `comic-bible.md` | you | The series bible. |
| `sheet-takes/<id>/take-NN.png` | `sheets.py`, the studio (uploads) | Every version of a sheet. |
| `sheet-takes/<id>/takes.json` | `sheets.py`, the studio | `kind`, `used` (the version in use) and `takes`: how each version was made (`painted` with its prompt and seed, `redrawn` with the change, `drawn from <id>` for a sheet drawn from another, `uploaded` with the file name). `faces.py cards` makes ID cards only for kind `character` (or no kind). |
| `sheets-old/` | the studio, `sheets.py use` | Sheets that were replaced. |
| `jobs/<name>.sheets.json` | the studio, you | Queued sheet paintings: `{"project": "comics/x", "items": [{"id", "mode": "paint", "edit" or "use", "kind", "text", "takes", "from", "from_sheet", "take", "keep_existing"}]}`. Items run in order. `from_sheet` draws the item's id from another sheet's current image (that sheet must already be chosen). `use` makes take `take` (default 1) the sheet, only if it has none yet unless `keep_existing` is false, so one list can chain stages unattended. |
| `cards/` | `faces.py cards` | Face ID cards for likeness picking. |

## Files an issue folder collects

| File | Written by | What it holds |
| --- | --- | --- |
| `issue.yaml` | you | The script. See [issue-format.md](issue-format.md). |
| `panels/<id>/take-NN.png` | `comic.py generate`, `import_takes.py` | Every painting of a panel. Never deleted or overwritten. |
| `panels/takes.json` | `comic.py generate` | Seed and prompt used for each take. |
| `edits.json` | the studio | Hand edits (below). `edits.bak.json` is the version before the last save. |
| `picks.json` | `faces.py plan` (or you) | `{panel id: take number}`: the default take per panel. |
| `faces-scores.json` | `faces.py plan` | `{panel id: {take: {score, faces, faces_found, extra, dupes, grid}}}`, shown on the studio's takes. |
| `faces-weak.json`, `faces-report.txt`, `issue.facefix.json` | `faces.py plan` | Panels whose best face is below 0.30, and a ready-made face-fix job. |
| `takes-source.json` | `import_takes.py` | `{panel id: {take: label}}` for imported takes. |
| `refs.json` | optional | `{panel id: [sheet ids]}` when you'd rather not list `refs` in the script. |
| `out/` | `comic.py build` | `pages/page-NN.png`, `pages/cover.png`, the print and reader PDFs, `overview.png`, `takes.png` (numbered proof sheet), `report.txt` (warnings), `layout.json`. |

## Which take is used

For each panel, the first of these that exists:

1. the studio's pick (`edits.json` → `panels.<id>.pick`)
2. `pick:` in `issue.yaml`
3. `picks.json`
4. the newest **painted** take (an imported take only if nothing has been painted yet)

## Take numbers

Painted takes are numbered from 1 in the first free slot. Imported takes start at 11. `takes:` counts
painted takes only, so importing old art never stops new painting, and a new painting never
overwrites an import. Listing a panel id twice in `--only` (or in a queue job's `only`) paints two
new takes.

## `edits.json`

Everything the studio changes. `comic.py` applies it on every build, so edits survive rebuilds, new
takes and script changes. Anything not listed is placed automatically.

```jsonc
{
  "panels": {
    "p03_2": {
      "pick": 2,                 // take to use
      "focus": [0.4, 0.3],       // crop centre, fractions of the art
      "zoom": 1.25,              // >= 1
      "direction": "close-up on her face",   // added to the prompt for NEW takes
      "avoid": "a second copy of her",       // added to the negative for new takes
      "prompt": "..."            // replaces the whole prompt for new takes
    }
  },
  "items": {
    "p03_2/b0_1": {              // panel / item: cap, sfx, or b<row>_<n> for balloons
      "x": 0.42, "y": 0.31,      // fractions of the panel (centre, for sound effects)
      "wrap": 0.35,              // balloon width, fraction of the panel
      "tip": [0.86, 0.41],       // where the tail points
      "text": "New words",
      "kind": "shout",           // talk, shout, thought, radio
      "size": 1.2, "angle": -8, "color": "#FF9A2E",   // sound effects
      "hide": true
    }
  },
  "extra": {                     // balloons added in the studio
    "p03_2": [{"id": "x1", "kind": "talk", "text": "...", "x": 0.6, "y": 0.2, "wrap": 0.3, "tip": [0.7, 0.5]}]
  }
}
```

## `out/layout.json`

What the build produced, so the studio can draw an exact live preview: page size, fonts, style and
negative words, every page and panel (box, art file, focus, zoom, takes, pick, prompt, refs, faces
found) and every lettering item (id, kind, speaker, text, wrapped lines, box, tail tip, whether it
was edited). Its top level also carries `scores` (from `faces-scores.json`), `sources` (from
`takes-source.json`) and the build's `warnings`.

## Studio server endpoints

Both servers listen on 127.0.0.1 (port 8790–8799). Saving and queueing need the `X-Studio-Token`
header, a fresh random key baked into the page each run, so other sites can't write to your files.

| Request | Does |
| --- | --- |
| `GET /` | The studio page. |
| `GET /issues.json` | Issues with an `issue.yaml`: id, built or not, panel count, last build time. |
| `GET /c/<issue>/<file>` | A file inside the issue (`?thumb=1` for a small JPEG). Missing `edits.json`, `faces-scores.json`, `takes-source.json` return `{}`. |
| `GET /takes/<issue>/<panel id>` | The panel's take files. |
| `GET /status/<issue>` | The studio's recent queue jobs for the issue, with the last log lines. |
| `GET /projects.json` | Every project with its name, issues, number of sheets and look (style words). |
| `POST /projects` | `{"name", "style", "issue": true}`: make `comics/<slug>/` with `project.yaml`, an empty `_cast/` and a bible stub, and issue 1 from the template if asked. |
| `GET /p/<project>/cast.json` | The project's sheets: descriptions, files, kinds, number of versions. |
| `GET /p/<project>/sheet/<id>` | One sheet: description, kind, current file, every version, the version in use. |
| `GET /p/<project>/f/<file under _cast>` | A sheet or version image (`?thumb=1` for a small JPEG). |
| `GET /p/<project>/bible.md`, `/p/<project>/status` | The series bible; the project's queued sheet jobs. |
| `PUT /p/<project>/cast/<id>` | `{"desc", "kind"}`: save a sheet's description and kind. |
| `PUT /p/<project>/upload/<id>` | A PNG or JPEG body: a new version, made the sheet. |
| `POST /p/<project>/use/<id>?take=N` | Make version N the sheet. |
| `POST /p/<project>/paint/<id>` | `{"mode": "paint" or "edit", "text", "takes", "kind", "from"}`: queue new versions. `from` is `current`, a version number, or `sheet:<other id>` to draw this sheet from another one (then `text` may be empty). |
| `GET /fonts/<file>` | Lettering fonts, so the preview matches the build. |
| `PUT /save/<issue>` | Writes `edits.json` (keeps `edits.bak.json`). |
| `POST /queue/<issue>/build` | Queues a build with edits. |
| `POST /queue/<issue>/take?ids=p01_1,p01_1` | Queues new takes (an id twice gets two). |

## The queue

A job is a JSON file in `queue/` named `<name>.job.json`. The add-on renames it to `.running`, runs
it, appends output to `<name>.log`, writes `<name>.result.json`, and finally renames the job to
`.done` or `.failed`. Jobs run one at a time in file-name order, so `A-...` runs before `B-...`.

| Job | Runs |
| --- | --- |
| `{"cmd": "pipeline", "config": "comics/x/issue.yaml"}` | Paint missing panels, then build with PDFs. |
| `... "only": ["p01_1", "cover"], "skip_finalize": true` | One new take of each, no build. |
| `... "only": ["build"]` | Build only. |
| `{"cmd": "pipeline", "config": "comics/x/issue.facefix.json"}` | Redraw weak faces (adds takes). |
| `{"cmd": "pipeline", "config": "comics/x/_cast/jobs/<name>.sheets.json"}` | Paint or redraw reference sheets (adds versions). |
| `{"cmd": "pipeline", "config": "setup/moss.models.json", "only": ["download"]}` | Background model download. |
| `{"cmd": "status"}`, `{"cmd": "check"}` | ComfyUI status; sprite-tools model check. |

While a job runs, the add-on keeps the computer awake (Windows `SetThreadExecutionState`, macOS
`caffeinate`; `COMIC_STUDIO_ALLOW_SLEEP=1` turns it off). A job still marked `.running` when ComfyUI
starts was cut off by a crash or restart: it goes back in the queue with `_resumed` counted in the
job file, and painting skips takes that already exist, so it carries on where it stopped. A job cut
off three times is marked `.failed` instead. (A repeated `only` list, like `["p02_1", "p02_1"]`,
means "this many new takes", so a resumed one may paint a few more than asked.)

The add-on only accepts those commands, builds arguments from known fields, allows only letters,
digits and `_ : . -` in ids, and refuses any path outside the comic-studio folder.

## Face matching

`faces.py cards` finds the largest face on each reference sheet and saves an ID card. `faces.py plan`
detects faces in every take, compares each with the ID cards of the panel's sheets, and picks the take
with the best score. Likeness alone picks the wrong take when the model paints the same person twice,
adds a stranger, or draws a comic page, so a take also loses points for:

| Problem | How it's found | Cost |
| --- | --- | --- |
| Extra faces | More faces than the panel's cast has people. Skipped for crowds (`crowd: true`, or art mentioning a crowd, people, soldiers, rulers...); `faces: n` sets the count. | `EXTRA_COST` 0.12 a face, `SOLO_COST` 0.25 when the art says the person is alone |
| Duplicates | A face that is nobody's best match but scores above `DUPE_SIM` (0.38) and within `DUPE_GAP` (0.22) of someone's best face (0.12 in a crowd, where look-alike extras are normal). | `DUPE_COST` 0.15 each |
| A grid | Pairs of straight edges a few pixels apart (panel gutters) running down to the bottom edge over most of the height. | `GRID_COST` 0.30 |

`faces-scores.json` records `faces_found`, `extra`, `dupes` and `grid` per take, and the studio shows
them as red tags. `faces-report.txt` marks panels whose best take still has one of these problems
("look at this panel"): reword the art and paint new takes, or pick by hand. The face detector misses
faces in profile and sometimes finds one in a carving, so the tags are a guide, not a verdict.
A panel's sheets are its `refs`, else its line in `refs.json`, else the sheets of its `cast` and
`place` that exist (see [issue-format.md](issue-format.md#sheets-for-a-panel)). Sheets of kind
creature, prop or place (in `sheet-takes/<id>/takes.json`), ids starting with `place_`, and the
creature and crowd names in `NO_FACE` get no ID card.

The face fix (`issue.facefix.json`) crops around each weak face and redraws only that area with
Qwen-Image-Edit-2511 and the character's sheet, as a new take. It needs these files in ComfyUI's
`models` folder: `diffusion_models/qwen_image_edit_2511_int8_convrot.safetensors`,
`text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors`, `vae/qwen_image_vae.safetensors`,
`loras/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors`. The `qwen` engine uses the same
files to paint whole panels with reference sheets attached.

## Changing the studio

`studio.html` is plain HTML, CSS and JavaScript in one file: no framework, no build. Its canvas
preview mirrors `comic.py`'s lettering (fonts, balloon shapes, tails), so if you change how
`comic.py` draws something, change the preview to match and compare with **Built page (C)**.
For quick testing without Windows or ComfyUI:

```sh
python comic.py build comics/lantern-street/example-01/issue.yaml --quick
python comics/studio/serve.py --no-browser
```
