COMICS: one folder per issue, each with one file you write (issue.yaml)
=======================================================================

  comics\
    my-comic-01\
      issue.yaml        <- the whole issue: story, cast, pages, captions, balloons
      edits.json        <- hand edits from the studio (made for you)
      panels\           <- every painting, every take kept: p02_1\take-01.png, take-02.png ...
      out\              <- the finished book (made for you)
    _template\          <- copy this folder to start a new issue
    example-01\         <- a small working issue (placeholder art)
    _cast\              <- reference sheets, cast.json and comic-bible.md, shared by all issues
    _models\            <- face models (optional, see setup\faces.models.json)
    fonts\, moss-comic_api.json, studio\

MAKE THE BOOK      Make comic.bat (Windows) or ./make-comic.sh (macOS, Linux); ComfyUI open.
FIX IT BY HAND     Edit comic.bat or ./edit-comic.sh
EVERY FIELD        docs\issue-format.md        THE STUDIO   docs\studio.md
