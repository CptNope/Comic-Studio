# Roadmap

Where Comic Studio is and where it's going. It grew out of making the WALLROT comic series on one
8 GB laptop GPU, so the order follows what slowed that work down most. Ideas and pull requests are
welcome: open an issue to talk about anything here.

**Legend:** ✅ done · 🔨 in progress · 📋 planned · 💡 idea

## 0.1: First public release ✅

- ✅ `issue.yaml` → painted, lettered, laid-out issue with cover, back cover, print and reader PDFs
- ✅ Every take kept; pick by hand, by `pick:`, or by face match
- ✅ MOSS-Image panel workflow for 8 GB GPUs; optional Qwen-Image-Edit engine with reference sheets
- ✅ Face matching (YuNet + SFace): ID cards, per-take scores, duplicate-face penalty, face-fix jobs
- ✅ The studio: take picker, art framing, drag balloons, any-direction tails, words, kinds, sound
  effects, added balloons, undo/redo, autosave, live preview that matches the build
- ✅ Repaint from the studio: direction, avoid, full prompt rewrite, 1 or 3 takes, whole-page takes
- ✅ Bible overlay: sheets with descriptions, series bible (Markdown), issue style
- ✅ `import_takes.py`: older runs and outside art as labelled takes
- ✅ ComfyUI queue add-on, Windows launchers, macOS/Linux launchers and Python studio server
- ✅ Example issue that works with no GPU; setup checker

## 0.1.1: Projects and reference sheets ✅

- ✅ **Projects:** several comic series side by side, each with its own issues, sheets and bible;
  project menu in the studio
- ✅ **Reference sheets in the studio:** edit descriptions and kinds, paint new versions (turnarounds
  or place views), redraw with a change, upload your own picture, choose the version in use; old
  sheets kept
- ✅ `sheets.py` for the same from the command line
- ✅ **New project from the studio:** name, look (or copy another project's), issue 1 from the template
- ✅ **One-step setup:** `setup/install.py` (Install.bat, install.sh) finds ComfyUI, copies the add-on,
  downloads the models with resume and runs the checks; every download link in docs/install.md
- ✅ **The Claude skill in the repo** (`skill/`), with a packaged `.skill` file

## 0.2: Easier to start 📋


- 📋 **New issue from the studio,** and editing the script in a form.
- 📋 **Rebuild face ID cards from the studio** when a character's sheet changes.
- 📋 **Edit the script in the studio.** Panel art, cast and place fields in a form, written back to
  `issue.yaml` (keeping comments).
- ✅ **Generic `NO_FACE`.** Face cards only for sheets of kind character (creatures, props and places
  are skipped by their kind).
- ✅ **Series canon.** `project.yaml` holds the look, descriptions and `names` every issue shares;
  `check` lists replacements, cast without sheets and names that would be painted as text.
- ✅ **Sheets from cast.** Panels get their reference sheets from `cast` and `place` when they have no
  `refs`.
- ✅ **Sheets drawn from sheets.** A character older, or a relative, drawn from an approved sheet
  (studio and `sheets.py edit --from-sheet`).
- 📋 **CI.** GitHub Actions: build the example issue, smoke-test `serve.py`, lint.

## 0.3: Better pages 📋

- 📋 **Page layout editing.** Drag panel borders, swap panels, change a page's layout in the studio.
- 📋 **Balloon chains and joined balloons**, tails between two balloons of the same speaker.
- 📋 **Lettering styles.** Font picker, caption colours per narrator, whisper and electronic balloons.
- 📋 **Panel effects.** Borderless and bleed panels, insets over art, gutters by page.
- 📋 **Webtoon / vertical scroll export** and a **social cut** (one panel per slide, square or 4:5).
- 💡 Print checks: bleed and trim guides, CMYK-safe colour warnings.

## 0.4: Hand-off and collaboration 📋

- 📋 **Layered export** (PSD or layered PNG/ORA: art, balloons, text, sound effects on separate
  layers) for finishing in Photoshop, Krita or PhotoCraft, and **sync back** of edited art as a new
  take.
- 📋 **Review mode.** Share a read-only studio link on your network; comments pinned to panels.
- 💡 **Translations.** Letter the same issue in several languages from one `edits.json`
  (per-language text, same positions).

## Engine 📋

- 📋 **Slim the engine.** Split the ComfyUI client and the comic painting out of `pipeline.py` so
  the repo carries no game-sprite code.
- 📋 **More models.** Tested workflows for FLUX.2 [klein] and Qwen-Image, chosen per issue with
  `engine:`; documented VRAM and speed for each.
- 📋 **Generic script import.** Turn an outline (Markdown or JSON) into `issue.yaml`, with a
  per-series list of names to keep out of prompts.
- 💡 Inpaint a region from the studio (draw a box, describe the fix) instead of a whole new take.
- 💡 Consistency LoRA training helper from approved panels.

## Not planned

- Cloud painting. Comic Studio is local-first: your art and scripts stay on your machine.
- A hosted service or accounts.
