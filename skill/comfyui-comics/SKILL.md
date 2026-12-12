---
name: comfyui-comics
description: Make comic book issues with the user's local ComfyUI and fix them in the Comic Studio browser editor. Use for writing or painting comic issues, panels, covers, lettering and balloons, picking takes, repainting panels, face consistency, importing old panel art, or setting up or changing Comic Studio.
---

# ComfyUI comics (Comic Studio)

One `issue.yaml` per issue (story, cast, places, pages, captions, balloons) becomes a finished
1990s-style comic: panels painted locally by ComfyUI (every take kept), lettered pages, newsstand
cover, back cover, print and reader PDFs. The **studio** (a local web page) lets the user pick takes,
reframe art, drag balloons, re-aim tails, change words and queue new paintings; its edits live in
`edits.json` and survive every rebuild.

Everything needed is the Comic Studio repository, github.com/CptNope/Comic-Studio. The packaged
`comfyui-comics.skill` also carries a copy of it in `kit/` and its docs in `references/`; when this
skill is installed from the repo's `skill/` folder instead, use a checkout of the repo (clone it if the
computer doesn't have one) and its `docs/`. Read `README.md` for setup and commands, `install.md` for
every download link and the installer (`setup/install.py`, `Install.bat`, `install.sh`),
`issue-format.md` for every issue field, `studio.md` for the editor, `how-it-works.md` for file
formats, take rules, queue jobs and server endpoints, and `ROADMAP.md` for planned work.

**Setting up a new computer:** run `python setup/install.py` from the repo (it asks before each step:
Python packages, finding ComfyUI, copying the queue add-on, the `COMIC_STUDIO_DIR` check, model
downloads with sizes), then `python setup/check.py` with ComfyUI open. Model downloads are large
(13 GB needed, 31 GB optional): get the user's go-ahead first.

## Projects and reference sheets

A **project** is a comic series: `comics/<series>/` with a `project.yaml` (`name:`, and the series
canon every issue starts from: `style`, `negative`, `characters`, `places`, `names`, `sheet_ids`,
`engine`, `takes`, `headroom`, `workflow`) or a `_cast/` folder, holding its issues and its own `_cast/`
(`sheets/<id>.png`, `cast.json` descriptions, `comic-bible.md`, `sheet-takes/<id>/take-NN.png` with
`takes.json`, `sheets-old/`). Issues kept directly in `comics/` are the "Main" project (named by
`comics/project.yaml`). The studio has a project menu and a + Project button (name, look, optional issue 1 from the template); issues of a series folder are addressed as
`<project>~<issue>`. In the studio's Bible the user edits a sheet's description and kind, paints new
versions, redraws with a change, uploads a picture, and picks the version in use. From the command
line: `sheets.py paint|edit|use <project dir> <id>`; the studio queues
`{"cmd": "pipeline", "config": "<project>/_cast/jobs/<name>.sheets.json"}`. New versions never
replace a sheet until chosen; after a character's sheet changes, rebuild face cards
(`faces.py cards <project>/_cast/sheets <project>/_cast/cards`).

## Where it lives

The **comic root** is a folder holding `comic.py`, `comics/` and `queue/`. Either:

- **Standalone:** `comic-studio/` next to ComfyUI's `output` folder (Comfy Desktop:
  `Documents\ComfyUI\comic-studio`), a clone of the repo or a copy of `kit/`. Its jobs are run by the
  `comic_studio_queue` add-on (`comfyui-node/comic_studio_queue`), or set `COMIC_STUDIO_DIR`.
- **With the sprite tools:** if the comfyui-sprites setup exists (`sprite-tools/` with the
  `sprite_queue` add-on), comics can live in `sprite-tools/` instead; that add-on runs the same jobs.
  Don't point two add-ons at one queue folder.

Look for an existing root before installing anything. When copying Comic Studio files into a root that
already has them, diff first and never replace a newer file with an older one (the engine files
`comfy.py`, `pipeline.py`, `models.py`, `pixel_clean.py` are shared with comfyui-sprites).
Installing the add-on writes code that runs at every ComfyUI start: do it only when the user asks,
let them see the file, and ask before restarting ComfyUI. Model downloads (about 13 GB for
MOSS-Image, listed in `setup/moss.models.json`) need the user's go-ahead.

Scripts that paint must run on the computer with ComfyUI (Claude Code there, or the desktop app's
device shell), or go through the queue: write `queue/<name>.job.json`, then wait for `.done` /
`.failed` and read `<name>.log` and `<name>.result.json`. Building (`comic.py build`), `check`,
`faces.py` and `import_takes.py` need only Python with Pillow and PyYAML (OpenCV 4.8+ and NumPy for
faces), so they also run in a cloud sandbox on staged files. `python setup/check.py` reports what is
missing.

## Jobs

```json
{"cmd": "pipeline", "config": "comics/<issue>/issue.yaml"}                                   paint missing panels, then build with PDFs
{"cmd": "pipeline", "config": "comics/<issue>/issue.yaml", "skip_finalize": true}            paint only
{"cmd": "pipeline", "config": "comics/<issue>/issue.yaml", "only": ["p02_1", "p02_1"], "skip_finalize": true}   two new takes
{"cmd": "pipeline", "config": "comics/<issue>/issue.yaml", "only": ["build"]}                build only
{"cmd": "pipeline", "config": "comics/<issue>/issue.facefix.json"}                          redraw weak faces
```

Jobs run one at a time in file-name order, so name a series of jobs so they sort (A-..., B-...).
For long runs, keep Claude's token use low: queue everything, then schedule check-ins instead of
polling.

## Workflow that works (tested on WALLROT #2)

Let MOSS-Image draw and **choose**; don't make Qwen redraw whole panels. Qwen-Image-Edit at low
strength changes nothing, at high strength it pastes the reference sheet in; drawing panels from
sheets gave duplicate people and copied backgrounds, and Qwen can't put a scar on a chosen side
(mirror the sheet instead).

1. **Series canon:** put the look and every description in the project's `project.yaml`
   (`style`, `negative`, `characters`, `places`, `names`, `cast_avoid` for each character's never
   list, and `engine`/`takes`/`headroom`): every issue starts from it, so issues never drift apart
   through copied text. An issue adds era words with `style_extra` instead of replacing `style`. Give each look of a
   character its own name (`ARIN@12`, `ARIN@19`) instead of editing a description between issues.
   `names:` lists every proper name (people, places, the title) so `check` can catch them in prompts.
2. **Sheets:** one reference sheet per recurring character look, prop, creature and place in the
   project's `_cast/sheets/<id>.png`, described in its `_cast/cast.json` (looks only, no names; paint
   them from the studio's Bible or with `sheets.py`). Name sheets after the cast (`ARIN@12` →
   `arin_12`, place `brightwater` → `place_brightwater`) and panels get their sheets from `cast` and
   `place` with no `refs:` (or map names with `sheet_ids:`). Set each sheet's kind (character,
   creature, prop, place): only characters get face cards. Draw a character's later looks and their
   relatives **from** an approved sheet (`sheets.py edit <project> arin_19 --from-sheet arin_12`, or
   the studio's "Start from another sheet"), so the face carries over; check every view, because
   Qwen often leaves the first figure as the source person and ages only a little (paint a relative
   from words instead, and keep drawing-from for small changes to one person). Check every sheet with the
   user before a run; a derived sheet can only be queued once its source sheet is chosen. Put the
   series bible in the project's `_cast/comic-bible.md`.
3. **Script:** start from `comics/_template/issue.yaml` (`comics/lantern-street/example-01` is a complete small
   issue; put it in the series folder). Run `comic.py check` and read the prompts and its
   consistency warnings (descriptions an issue replaces, cast with no sheet, names in prompts). Keep
   readable names (places, signs, titles) out of `art`, `places` and `characters`: the model paints
   them as text. Keep lettering short. Three wordings go wrong every time (check flags the first
   two): "panel" in `art` ("his face fills the panel") draws a comic page of repeated faces, so write
   "a huge close-up portrait of ..., a plain dark background"; a hand, palm or face with nobody in
   `cast` gets a stranger's; and a solo action ("the king hammers iron") gets a helper doing it, so
   write "one man alone: the king swings the hammer himself, no other people" and `avoid` the helper. Name cast members by role ("the priest"), never re-describe their looks in
   `art` or start it with a bare "she"/"he": both paint the same person twice (check flags them).
4. **Paint:** `engine: moss`, `takes: 3`, `headroom: true`, queued with `skip_finalize`. About 1–2
   min a take on an 8 GB RTX 3070 Ti, so a 31-panel issue is roughly 1.5–2.5 h.
5. **Pick by likeness:** once, get the face models (`python models.py fetch setup/faces.models.json
   comics setup/faces.download.log`) and run `python faces.py cards comics/_cast/sheets
   comics/_cast/cards` (a series' cards go in `<project>/_cast/cards`; rebuild them after a sheet
   changes). Then `python faces.py plan comics/<issue>` writes `picks.json`,
   `faces-scores.json` (shown in the studio), `faces-report.txt` and `issue.facefix.json` for faces
   below 0.30. The face fix is optional and small. The picker also docks takes with more faces than
   the cast (`crowd: true` exempts a panel), a cast member twice, or a comic-page grid; the studio
   tags them and `faces-report.txt` marks panels where even the best take has one ("look at this
   panel"). Reword those and queue 3 retakes named to sort right after the running job. A `pick:` in
   `issue.yaml` (with `focus`/`zoom` to crop a stray figure) survives later `plan` runs.
6. **Build** with `--quick` (no PDFs) so the issue opens in the studio; `out/report.txt` lists
   panels whose lettering covers too much.
7. **Hand fixes in the studio:** `Edit comic.bat` (Windows, `serve.ps1`, nothing to install) or
   `./edit-comic.sh` / `python comics/studio/serve.py` (any OS), at http://127.0.0.1:8790/ (to
   8799). The user picks takes, reframes, moves and rewords lettering, adds direction or rewrites the
   full prompt and paints 1 or 3 new takes or a whole page, then **Rebuild pages**. A restart of the
   server is needed after updating `serve.ps1` or `serve.py`. The face picker judges likeness, not
   storytelling, so the user should review every page.

## Bringing in other art

`python import_takes.py comics/<issue> <source issue folder or image folder> --label "old canon"`
(`--pattern "i01_{id}.png"` for a flat folder) copies images in as takes from 11 up, labelled in
`takes-source.json` and in the studio (✓ marks the take the source issue used). Imports are never
overwritten by new paintings and don't count toward `takes:`; painted takes stay the default unless
picked. Matching is by panel id, so check that the source's script has the same scenes first.

## Changing Comic Studio

- `comic.py` applies `edits.json` on every build and writes `out/layout.json`; the studio's
  canvas preview mirrors comic.py's lettering, so a drawing change in one needs the same change in
  the other (compare with Built page, C). An unedited build must stay pixel-identical to before.
- `serve.ps1` and `serve.py` must keep the same endpoints (see how-it-works.md). `serve.ps1` must
  stay ASCII and use `ConvertTo-Json -InputObject`.
- Test off Windows: `python comic.py build comics/lantern-street/example-01/issue.yaml --quick`, then
  `python comics/studio/serve.py --no-browser --token test` and drive it with Playwright; check
  that saves write `edits.json` and queue buttons write job files.
- Don't push to the user's repos without their approval.
