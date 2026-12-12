# The issue file (`issue.yaml`)

One file describes a whole issue: its cover, its pages and panels, who and what is in each panel,
and every caption, balloon and sound effect. `comics/_template/issue.yaml` is a starting point and
`comics/lantern-street/example-01/issue.yaml` is a complete small issue. An issue lives in its
series folder (`comics/<series>/<issue>/`) or directly in `comics/`; see
[how-it-works.md](how-it-works.md#projects).

Paths in the file (logo, workflow, fonts) are relative to the issue's folder, then to `comics/`.

## Book details

| Field | What it does |
| --- | --- |
| `series`, `number`, `title` | Cover masthead and page footers. |
| `publisher`, `month`, `price`, `author` | Cover trade dress (corner box, price lines). `price` can be a list. |
| `logo` | Optional masthead picture. Without it the series name is lettered. `logo_width` (default 1500 px), `logo_pixel_art: false` for smooth scaling. |
| `fonts` | `{text: ..., display: ...}` to replace Comic Neue (balloons) and Bangers (sound effects, cover). |
| `text_size` | Balloon text size in page pixels (default 40; the page is 2063 × 3131). |
| `print_quality` | JPEG quality inside the print PDF (default 88). |

## Painting

| Field | What it does |
| --- | --- |
| `style` | Added to every prompt: the look of the book. Copy it between issues so they match. |
| `style_extra` | Words added after `style` for this issue only (an era, a season), so an issue can add to the series look without replacing it. |
| `negative` | Things the model must never paint (text, panel borders, extra fingers...). `negative_extra` adds more. |
| `cast_avoid` | `NAME: "words"`: what must never be painted on that character (Arin: helmet, beard). Added to the negative of every panel they're in, except any word the panel itself needs (its art, mood, notes, place or style, or another character in it), so one brother's "no silver" doesn't take the other's silver crown away. |
| `workflow` | The ComfyUI API-format workflow (default `../moss-comic_api.json`). |
| `engine` | `moss` (default, text to image) or `qwen` (Qwen-Image-Edit-2511 with reference sheets attached; heavier, better likeness). |
| `takes` | Takes to paint for each new panel (default 1). Three gives you a choice. |
| `headroom` | `true` asks for a calm area at the top of every panel that has lettering. |
| `seed` | Change it to get different paintings of the whole issue. |
| `smart_balloons` | `false` turns off placing balloons away from faces and busy areas. |
| `characters` | `NAME: "looks only"`. A panel lists who is in it with `cast: [NAME, ...]`, and their looks go into its prompt. |
| `places` | `key: "description"`. A panel uses one with `place: key`. |
| `cast_file`, `sheets_dir` | Reference sheets and their descriptions (default `../_cast/cast.json`, `../_cast/sheets`: the series' own `_cast/`). Used by the `qwen` engine, face matching and the studio's Bible, where you can also paint and replace sheets. |
| `sheet_ids` | `NAME: sheet id` (and `place key: sheet id`) when a sheet's id isn't the name in lower case; `""` for something that has no sheet (a crowd, the weather). See [Sheets for a panel](#sheets-for-a-panel). |
| `names` | Names the model must never see: people, places, the title. `comic.py check` warns when one turns up in a prompt (they get painted as text). |

### Series canon

Everything above under Painting (except `style_extra`) can live once in the series' `project.yaml`
instead of in every issue: each issue starts from it (see [how-it-works.md](how-it-works.md#projects)). Put the look
(`style`, `negative`), every description (`characters`, `places`) and `names` there, and an issue
only lists what is new to it. An issue can still replace a description; `comic.py check` lists each
one, so a replacement is always on purpose. This is what keeps issue 7 looking like issue 1.

Give a character a new name for each look they have (`ARIN@12`, `ARIN@19`) rather than changing one
description between issues; balloons still say `ARIN:`, because speakers aren't looked up.

### Sheets for a panel

A panel's reference sheets (shown in the studio, attached by the `qwen` engine and used by face
matching) are its `refs`, else its line in a `refs.json` next to the issue, else worked out from the
panel: each `cast` name's sheet (`sheet_ids`, or the name in lower case with anything else turned
into `_`: `ARIN@12` → `arin_12`) and its `place`'s sheet (`place_<key>`), whichever exist. So with
sheets named after the cast, panels need no `refs` at all. `comic.py check` warns about `refs` with
no sheet, and lists cast members who have no sheet yet.

## Pages

`pages:` is a list. Each page has a `layout` and its `panels` in reading order.

**Layouts:** `splash` (1), `splash-inset` (2: full-page art plus an inset), `stack-2`, `stack-3`,
`wide-2`, `2-wide`, `grid`, `wide-2-wide`, `wide-tall-right`, `wide-wide-2`, `wide-2-2`,
`wide-3-wide`, `grid-6`.
`auto` tiles the page from each panel's `shape` with the least cropping (the default when every
panel has a shape). Leave `layout` out for the default for that many panels, or give your own boxes
as fractions of the page: `[[0, 0, 1, .5], [0, .5, .5, 1], [.5, .5, 1, 1]]`.

### Panel fields

| Field | What it does |
| --- | --- |
| `art` | What happens, framed as a shot: `"close-up: ..."`, `"wide shot: ..."`. |
| `cast`, `place`, `mood`, `notes` | Who is in it, where, the light and feeling, continuity notes. |
| `avoid` | Extra negative words for this panel only. |
| `refs` | Reference sheet ids for this panel (`[ivy, kai]`), shown in the studio and used by the `qwen` engine. |
| `prompt` | Replaces the whole generated prompt (the studio's **Full prompt** does the same without touching the file). |
| `caption` | `"One caption"` or `["Two", "captions"]`. `caption_at: bottom` moves it. |
| `say` | One balloon per line, see below. |
| `sfx` | A sound effect: `"KRNCH"`. `sfx_at: br` (`bl`, `tr`, `tl`, `c`), `sfx_color: "#FF9A2E"`. |
| `shape` | `tall`, `square`, `wide` or `banner`. Normally worked out from the panel's box. |
| `focus` | `[x, y]` where to centre the crop (0..1, default `[0.5, 0.42]`). The studio's Frame art sets this for you. |
| `zoom` | Crop tighter than the panel's box (1 = fit, 1.4 = 40% closer). With `focus`, crops a stray figure out of an otherwise good take. |
| `pick` | Which take to use. The studio's pick wins over this; both win over `picks.json`. |
| `crowd` | `true` when the panel is meant to have more faces than its cast (a crowd, extras). Face matching then doesn't count extra faces against a take. Art that mentions a crowd, people, soldiers, rulers and the like counts as a crowd already. |
| `faces` | How many faces the panel should have, when it isn't the cast's head count. |
| `takes` | Takes to paint for this panel when it's new. |
| `id` | Normally `p<page>_<panel>` (`p03_2`). Set your own if you like. |

### Balloons (`say`)

```yaml
say:
  - "DANA: That's not a rash."                     # talk balloon, tail toward Dana
  - "MORROW!: Get down!"                           # ! shout balloon
  - "KAI~: ...where are the other stops?"          # ~ thought balloon
  - "RADIO: All units, fall back."                 # RADIO square radio balloon
  - ["DANA@0.25: Left side.", "MORROW@0.75: Right side."]   # [ ] one row, side by side
```

`WHO@0.25` aims the tail at a spot across the panel (0 is the left edge, 1 the right). Balloons
avoid faces when they can. In the studio you can drag any of them, re-aim tails in any direction and
change their words; those edits are kept separately (see [how-it-works.md](how-it-works.md)).

## Cover

`cover:` takes the panel fields (`art`, `cast`, `place`, `refs`, `avoid`, `pick`, `focus`) plus:

| Field | What it does |
| --- | --- |
| `blurb` | Lines of cover copy. |
| `burst` | Lines inside the starburst. `burst_at: [x, y]` in page pixels, `burst_size`, `burst_color`, `burst_text_color`. The burst also hides anything painted under it. |
| `corner` | A cast key whose face card (`_cast/cards/<sheet>.png`, made by `faces.py cards`) is the corner box's portrait, its backdrop swapped for halftone dots. Without it, the character with a face card who appears in the most panels. Can also be set at the issue's top level. |
| `corner_face` | A panel id whose art fills the corner box instead. `corner_focus`, `corner_color`, `corner_initials` (the emblem's letters; default the publisher's initials). |
| `tagline` | Small line at the bottom. |
| `barcode` | The text under the barcode (default "DIRECT EDITION ..."). |

## Back cover

```yaml
back:
  type: preview            # next-issue preview
  panel: p08_4             # a panel's art
  headline: "Next issue!"
  bullets: ["Something big is coming."]
```

```yaml
back:
  type: ad                 # a 1990s-style ad, e.g. for your game
  headline: ["PLAY THE", "GAME!"]
  screen: back-screen.png  # or screen_panel: p02_1
  burst: ["Free", "to play!"]
  bullets: ["...", "..."]
  tag: "..."
  cta: "Play now"
  url: "https://example.com"   # clickable in the PDF
  footer: "..."
```

## Rules that keep it looking like a real comic

- **Never put readable names in art prompts.** Places, signs, the comic's title: the model paints
  them as text. Describe instead (`a grey concrete hospital`), and keep names in captions and
  balloons, which are lettered.
- **Keep lettering short.** A panel should be mostly art; `out/report.txt` warns above 60%.
- **One idea per panel.** If the `art` line needs "and then", it's two panels.
- **Frame every shot.** Start `art` with the framing (close-up, medium, wide, very wide, over the
  shoulder, from below). It changes the picture more than any adjective.
- **Describe people the same way every time.** That's what `characters` is for; don't re-describe
  them in `art`. Keep the descriptions in the series' `project.yaml` so every issue uses the same
  words.
- **Never say "panel" in `art`.** "Only his face fills the panel" makes MOSS draw a whole comic
  page, often with the same face several times. Describe the picture: `a huge close-up portrait of
  one gaunt young man's face, from his eyebrows to his chin, a plain dark background`.
- **Put whoever acts in the cast.** A close-up of a hand, a palm or a face needs its owner in `cast`;
  without one the model paints a stranger (a woman's hands holding the flame, not the king's).
- **Solo actions: say the person is alone and does it himself.** "The king hammers iron at the
  forge" gets a blacksmith hammering while the king watches; "one man alone: the bearded king swings
  the hammer himself, no other people" doesn't. Add the stray figure to `avoid` (`blacksmith, second
  man`).
- **Name people by role, once.** Don't describe a cast member's looks again in `art` ("a broad bald
  priest with a short grey beard and a white robe" when the cast already says so): the model paints
  the description and the cast entry as two people. Write "the priest" and let `cast` carry the looks.
  For the same reason, don't start `art` with a bare "she" or "he": say who.
- **Run `comic.py check` before painting.** Read its prompts and its consistency warnings; it also
  flags art that says "panel", art about someone's hand or face with no one in the cast, art that
  starts with a bare pronoun, and art that repeats a cast member's look cues (hair, beard, clothes).
