COMIC STUDIO: fix a comic by hand, without losing anything when it's rebuilt
============================================================================

Double-click "Edit comic.bat" (Windows) or run ./edit-comic.sh (macOS, Linux). A small window opens
(the studio's server, this computer only) and the studio opens in your browser at http://localhost:8790/. Close the window to stop it.
An issue shows up once it has been built at least once ("Make comic.bat" or comic.py build).

WHAT YOU CAN DO
  Pick takes        Click a panel; its takes are on the right with their face-match scores (higher is
                    closer to the character sheets). Click one to use it.
  Reframe the art   "Frame art" (A): drag inside a panel to move the picture, scroll to zoom in.
  Lettering         Drag a balloon, caption or sound effect to move it. Red dot: drag to re-aim the
                    tail (it can point any way). Green dot: drag to make it wider or narrower (sound
                    effects: bigger or smaller). Change the words, the kind (talk, shout, thought,
                    radio), a sound effect's angle and colour on the right. Alt+drag lets it leave
                    the panel. Del hides it.
  Add a balloon     "Add balloon" (N), then click in a panel and type.
  New takes         None of the takes work? Type extra direction (and things to avoid) for a panel,
                    then "Paint 1 new take" or "Paint 3". "Full prompt" lets you rewrite the whole
                    prompt for that panel. "New take of every panel on this page" repaints a page.
                    New takes are added beside the old ones; nothing is lost. The [expand] icon on a take (or
                    double-click) shows it full size.
  Source art        Each panel lists the reference sheets sent to the painter with it; click one to
                    see it full size.
  Bible (B)         Every cast, prop, creature and place sheet with what it shows (from
                    comics\_cast\sheets and cast.json), your series bible (comics\_cast\comic-bible.md)
                    and the issue's style words.
  Rebuild pages     Makes the real pages and PDFs with your edits. The view refreshes when it's done.
  Faces (F)         Shows the faces comic.py found (balloons try to stay off them).
  Built page (C)    Shows the last built page instead of the live preview, to compare.
  Undo / redo       Ctrl+Z / Ctrl+Y. PgUp / PgDn change page.

WHERE EDITS GO
  Everything saves by itself to <issue>\edits.json (the previous version is kept as edits.bak.json).
  comic.py applies it on every build, so your edits survive rebuilds, new takes and words changed in
  issue.yaml. Anything you didn't touch is still placed automatically. Delete edits.json to start over.
  The live view is a close preview; the rebuilt page is the real thing (same layout, same fonts).

NEEDS
  ComfyUI open for rebuilds and new takes (they go through the queue like "Make comic.bat").
  Windows: PowerShell (built in), nothing to install. macOS / Linux: Python 3 with Pillow
  (comics/studio/serve.py, which Edit comic.bat can also use: python comics\studio\serve.py).
