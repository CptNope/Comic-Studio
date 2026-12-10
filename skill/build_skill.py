#!/usr/bin/env python3
"""Build skill/comfyui-comics.skill: the Claude skill with a copy of this repo inside it.

    python skill/build_skill.py

The .skill file is a zip with comfyui-comics/SKILL.md, references/ (the docs) and kit/ (the scripts,
studio, add-on, setup and templates), so Claude has everything even on a computer without the repo.
Run it after changing the repo, then commit the new .skill file.
"""
import os
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'comfyui-comics.skill')
SKIP_DIRS = {'.git', '__pycache__', 'skill', 'queue', 'out', '_thumbs', '_work', 'jobs', 'sheets-old', 'cards', 'images'}
SKIP_EXT = ('.pyc', '.part', '.onnx', '.log')


def kit_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        rel = os.path.relpath(base, ROOT)
        for f in sorted(files):
            if f.endswith(SKIP_EXT) or f in ('edits.bak.json', 'cast.bak.json'):
                continue
            yield os.path.join(base, f), os.path.normpath(os.path.join(rel, f)).replace(os.sep, '/')


def main():
    n = 0
    with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(HERE, 'comfyui-comics', 'SKILL.md'), 'comfyui-comics/SKILL.md')
        for f in sorted(os.listdir(os.path.join(ROOT, 'docs'))):
            if f.endswith('.md'):
                z.write(os.path.join(ROOT, 'docs', f), f'comfyui-comics/references/{f}')
        for f in ('README.md', 'ROADMAP.md'):
            z.write(os.path.join(ROOT, f), f'comfyui-comics/references/{f}')
        for full, rel in kit_files():
            if rel.startswith('docs/') or rel in ('README.md', 'ROADMAP.md'):
                continue
            z.write(full, f'comfyui-comics/kit/{rel}')
            n += 1
    print(f'{OUT}: SKILL.md, docs and {n} kit files ({os.path.getsize(OUT) / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
