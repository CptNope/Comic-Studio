# The Claude skill

`comfyui-comics` teaches Claude how Comic Studio works: setting it up on a computer, writing issue
files, painting through the queue, picking takes, reference sheets, projects, the studio and its
file formats. With it, you can ask Claude things like "start a new series called Rust & Static with
these three characters" or "repaint the panels on page 3 of issue 2 with Morrow's face closer".

Claude does the painting through your ComfyUI, so it needs to reach the computer that runs ComfyUI:
Claude Code on that computer, or the Claude app with that computer (or its Comic Studio folder)
connected.

## Add it

| Where | How |
| --- | --- |
| **Claude Code** | Copy the `comfyui-comics` folder into `~/.claude/skills/` (all your projects) or into `.claude/skills/` of a project. It uses this repo's files, so keep the repo on the computer. |
| **Claude app** | Add `comfyui-comics.skill` as a skill (it's a zip with the skill, the docs and a copy of the repo's files in `kit/`). |

## Rebuild the .skill file

After changing the repo, rebuild it so the copy inside matches:

```sh
python skill/build_skill.py
```
