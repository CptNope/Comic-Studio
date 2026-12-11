# The studio

Fix a comic by hand without losing anything when it's rebuilt.

## Open it

- **Windows:** double-click `Edit comic.bat`. A small window opens (the studio's server, this computer
  only); close it to stop. Nothing to install.
- **macOS / Linux:** `./edit-comic.sh`, or `python3 comics/studio/serve.py` (needs Pillow).

Your browser opens `http://127.0.0.1:8790/` (the next free port up to 8799 if that one is taken).
An issue shows up once it has been built at least once.

![The studio](images/studio-lettering.jpg)

The two menus at the top pick the **project** (a comic series) and the **issue**. A project with no
built issue yet still opens: its sheets and bible are under **Bible** (B).

**+ Project** starts a new series: give it a name (its folder is made from it, e.g.
`comics/rust-and-static/`), set its look (the style words for its panels and sheets, or copy
another project's), and choose whether to start issue 1 from the template. It opens on its empty
reference sheets, ready for **+ New sheet**.

The page list is on the left, the page in the middle, and on the right whatever you selected: a
balloon, caption or sound effect, then its panel (takes, framing, source art, repainting), then
the queue and the last build's warnings.

## What you can do

### Pick takes
Click a panel. Its takes are on the right; click one to use it. ⤢ (or double-click) shows it full
size. With face matching set up, each take shows its face-match score (higher is closer to the
character sheets; red is weak). A red tag on a take means a problem face matching found: `+1 face`
(more faces than the panel's cast), `twin` (someone in the cast appears twice) or `grid` (drawn as a
comic page); those takes lose points when picking. Imported takes carry a label, e.g. "old version"; ✓ marks the take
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
Each panel lists the reference sheets sent to the painter with it (its `refs`). Click one to open it
in the sheet editor.

### Bible (B)
- **Cast, props & places:** every reference sheet of the project with its kind, number of versions
  and description. Green border: used in this issue. Click one to edit it; **+ New sheet** makes one.
- **Comic bible:** the project's `_cast/comic-bible.md`, rendered (headings, lists, tables).
- **This issue's style:** the style and negative words every prompt gets.

### Reference sheets
Click a sheet in the Bible (or a panel's source art) to open it:

- **About it:** the kind (character, creature, prop, place) and the description. The description is
  what every painting starts from and what the painter is told about the sheet, so keep it to looks.
  **Save description** writes it to `_cast/cast.json` (the old file is kept as `cast.bak.json`).
- **Paint new versions:** 1 or 3 from the description in the project's style, with optional extra
  direction. Characters, creatures and props come out as turnaround sheets; places as a wide view.
- **Redraw with a change:** say what to change and pick where to start (the current sheet or any
  version); everything else is kept. Mirroring a sheet works better than asking for left or right.
  **Start from another sheet** draws this sheet from a different one, using this sheet's own
  description: the same person older, a parent, a sibling. The face carries over, so a character's
  later looks stay recognisably them. Check every view: in tests on Lanternfall, Qwen-Image-Edit often
  left the first full-body figure as the source person and aged a face only a little, so a relative
  (a brother, a parent) usually comes out better painted from words, with "the same face as his
  brother" in the description, and drawing from a sheet is best kept for small changes to one person.
- **Use your own picture:** drop a PNG or JPEG on the box (or choose a file). It becomes the sheet
  right away and is also kept as a version.
- **Versions:** every painting, redraw and upload, newest first, with how it was made. **Use this**
  makes one the sheet; the replaced sheet goes to `_cast/sheets-old/`.

Paintings and redraws go through the ComfyUI queue like new takes (about a minute each) and show up
under Versions when they're done. If you use face matching, rebuild the ID cards after changing a
character's sheet.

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
| B | Bible (reference sheets, series bible, issue style) |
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
