# The studio

Fix a comic by hand without losing anything when it's rebuilt.

## Open it

- **Windows:** double-click `Edit comic.bat`. A small window opens (the studio's server, this computer
  only); close it to stop. Nothing to install.
- **macOS / Linux:** `./edit-comic.sh`, or `python3 comics/studio/serve.py` (needs Pillow).

Your browser opens `http://127.0.0.1:8790/` (the next free port up to 8799 if that one is taken).
An issue shows up once it has been built at least once.

![The studio](images/studio-lettering.jpg)

The page list is on the left, the page in the middle, and on the right whatever you selected: a
balloon, caption or sound effect, then its panel (takes, framing, source art, repainting), then
the queue and the last build's warnings.

## What you can do

### Pick takes
Click a panel. Its takes are on the right; click one to use it. ⤢ (or double-click) shows it full
size. With face matching set up, each take shows its face-match score (higher is closer to the
character sheets; red is weak). Imported takes carry a label, e.g. "old version"; ✓ marks the take
that version used.

### Reframe the art
**Frame art** (A): drag inside a panel to move the picture, scroll to zoom in. The **Art zoom**
slider and **Reset framing** are on the right.

### Lettering
- Drag a balloon, caption or sound effect to move it.
- **Red dot:** drag to re-aim the tail. It can point any way, including out of the panel.
- **Green dot:** drag to make a balloon wider or narrower, or a sound effect bigger or smaller.
- On the right: the words, the kind (talk, shout, thought, radio), a sound effect's angle and colour,
  **Reset tail**, **Hide**, **Reset**.
- Alt+drag lets it leave the panel. Arrow keys nudge (Shift: further). Del hides it.

### Add a balloon
**Add balloon** (N), click in a panel, type.

### Paint new takes
None of the takes work?

- Type extra direction ("close-up on her face, the door behind her") and things to avoid ("a second
  copy of her, text on signs"), then **Paint 1 new take** or **Paint 3**.
- **Full prompt** shows the exact prompt; edit it to rewrite it completely for this panel.
  **Back to the script's prompt** undoes that.
- **New take of every panel on this page** repaints the whole page.

New takes appear beside the old ones (nothing is lost) as ComfyUI finishes them, about a minute each
on an 8 GB GPU. ComfyUI must be open with the queue add-on.

### Source art
Each panel lists the reference sheets sent to the painter with it (its `refs`). Click one to see it.

### Bible (B)
- **Cast, props & places:** every sheet in `comics/_cast/sheets` with its description from
  `comics/_cast/cast.json`. Green border: used in this issue.
- **Comic bible:** your `comics/_cast/comic-bible.md`, rendered (headings, lists, tables).
- **This issue's style:** the style and negative words every prompt gets.

### Rebuild pages
Queues a real build with your edits. The view refreshes when it's done. The live view is a close
preview; the rebuilt page is the real thing (same layout, same fonts).

### Compare
**Faces** (F) outlines the faces the build found (balloons try to stay off them).
**Built page** (C) shows the last built page instead of the live preview.

## Keys

| Key | Does |
| --- | --- |
| V / A / N | Select / Frame art / Add balloon |
| B | Bible |
| F / C | Faces / Built page |
| PgUp / PgDn | Previous / next page |
| + / − / 0 | Zoom in / out / fit |
| Arrows (Shift) | Nudge the selected item |
| Del | Hide the selected item (removes an added balloon) |
| Ctrl+Z / Ctrl+Y (⌘ on Mac) | Undo / redo |
| Ctrl+S | Save now (it also saves by itself) |
| Esc | Close an overlay, leave a text box, clear the selection |

## Where edits go

Everything saves by itself to `<issue>/edits.json`; the previous version is kept as
`edits.bak.json`. `comic.py` applies it on every build, so edits survive rebuilds, new takes and
words changed in `issue.yaml`. Anything you didn't touch is still placed automatically. Delete
`edits.json` to start over. The format is in [how-it-works.md](how-it-works.md#editsjson).
