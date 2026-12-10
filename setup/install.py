#!/usr/bin/env python3
"""Set up Comic Studio on this computer, step by step. Nothing happens without a yes.

    python setup/install.py                    asks before each step
    python setup/install.py --yes              does every step, core models only
    python setup/install.py --comfyui "D:/ComfyUI" --with faces qwen

Steps:
  1. Python packages (pillow, pyyaml; opencv-python and numpy for face matching)
  2. Find ComfyUI (the folder with models/ and custom_nodes/)
  3. Copy the queue add-on into ComfyUI's custom_nodes
  4. Check that the add-on will find this folder (or tell you how to point it here)
  5. Download the models: MOSS-Image (needed, about 13 GB); face models (optional, 40 MB);
     Qwen-Image-Edit-2511 (optional, about 31 GB: redraw sheets with a change, face fixes)
  6. Run the checker if ComfyUI is open

Every download link is in docs/install.md, if you'd rather download by hand.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETUP = os.path.join(ROOT, 'setup')
sys.path.insert(0, ROOT)
def size(gb):
    return f'{gb:.1f} GB' if gb >= 1 else f'{gb * 1000:.0f} MB'


SETS = {
    'moss': ('MOSS-Image: paints panels and sheets (needed)', 'moss.models.json', None),
    'faces': ('Face models: pick takes by likeness (optional)', 'faces.models.json', os.path.join(ROOT, 'comics')),
    'qwen': ('Qwen-Image-Edit-2511: redraw sheets with a change, face fixes (optional)', 'qwen.models.json', None),
}
A = None


def ask(q, default=True):
    if A.yes:
        print(f'{q} yes')
        return True
    hint = 'Y/n' if default else 'y/N'
    while True:
        r = input(f'{q} [{hint}] ').strip().lower()
        if not r:
            return default
        if r in ('y', 'yes'):
            return True
        if r in ('n', 'no'):
            return False


def step(n, title):
    print(f'\n== {n}. {title}')


def find_comfyui():
    cands = []
    if A.comfyui:
        cands.append(A.comfyui)
    cands += [os.path.dirname(ROOT),                                  # cloned next to ComfyUI's output folder
              os.path.join(os.path.expanduser('~'), 'Documents', 'ComfyUI'),
              os.path.join(os.path.expanduser('~'), 'ComfyUI'),
              os.path.join(os.path.expanduser('~'), 'Desktop', 'ComfyUI')]
    seen = []
    for c in cands:
        c = os.path.abspath(os.path.expanduser(c))
        if c in seen:
            continue
        seen.append(c)
        if os.path.isdir(os.path.join(c, 'models')) and (os.path.isdir(os.path.join(c, 'custom_nodes')) or os.path.isdir(os.path.join(c, 'output'))):
            return c
    return None


def main():
    global A
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--comfyui', help="ComfyUI's folder (the one with models/ and custom_nodes/)")
    ap.add_argument('--custom-nodes', help='custom_nodes folder, if it is not inside the ComfyUI folder')
    ap.add_argument('--models', help='models folder, if it is not inside the ComfyUI folder')
    ap.add_argument('--with', dest='extra', nargs='*', default=None, choices=['faces', 'qwen'],
                    help='optional model sets to download too (default: ask)')
    ap.add_argument('--no-download', action='store_true', help='skip all model downloads')
    ap.add_argument('--yes', '-y', action='store_true', help="answer yes to every step (optional models only with --with)")
    A = ap.parse_args()
    print(f'Comic Studio setup for {ROOT}')
    if sys.version_info < (3, 10):
        print(f'! Python {sys.version.split()[0]}: Comic Studio needs 3.10 or newer. Get it from https://www.python.org/downloads/')

    step(1, 'Python packages')
    want_faces = bool(A.extra and 'faces' in A.extra)
    pkgs = ['pillow>=10', 'pyyaml>=6'] + (['opencv-python>=4.8', 'numpy'] if want_faces else [])
    print('  for this Python: ' + sys.executable)
    if ask(f"  Install {', '.join(pkgs)} with pip?"):
        r = subprocess.run([sys.executable, '-m', 'pip', 'install', *pkgs])
        if r.returncode:
            print('  ! pip failed. Run it yourself: ' + f'"{sys.executable}" -m pip install ' + ' '.join(pkgs))
    print('  Painting runs inside ComfyUI with its own Python, which already has Pillow and PyYAML.')

    step(2, 'Find ComfyUI')
    comfy = find_comfyui()
    if comfy:
        print(f'  Found ComfyUI at {comfy}')
    else:
        print("  Couldn't find ComfyUI. Install it from https://www.comfy.org/download (Comfy Desktop) or")
        print('  https://github.com/comfyanonymous/ComfyUI, then run this again with --comfyui "<its folder>".')
    nodes_dir = A.custom_nodes or (os.path.join(comfy, 'custom_nodes') if comfy else None)
    models_dir = A.models or (os.path.join(comfy, 'models') if comfy else None)

    step(3, 'The queue add-on')
    src = os.path.join(ROOT, 'comfyui-node', 'comic_studio_queue')
    if not nodes_dir:
        print(f'  Skipped (no ComfyUI found). Copy {src} into ComfyUI\'s custom_nodes folder yourself.')
    else:
        dest = os.path.join(nodes_dir, 'comic_studio_queue')
        print(f'  It goes to {dest}. (Comfy Desktop: if ComfyUI\'s startup log lists custom nodes from another')
        print('  custom_nodes folder, use that one with --custom-nodes.)')
        if ask('  Copy the add-on there? It runs inside ComfyUI from its next start.'):
            os.makedirs(nodes_dir, exist_ok=True)
            if os.path.exists(dest):
                shutil.rmtree(dest)
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns('__pycache__'))
            print('  Copied. Restart ComfyUI so it loads it.')

    step(4, 'Can the add-on find this folder?')
    found_by_default = comfy and os.path.normcase(os.path.dirname(ROOT)) == os.path.normcase(comfy) \
        and os.path.basename(ROOT).lower() in ('comic-studio', 'comic_studio')
    if found_by_default:
        print(f'  Yes: {ROOT} sits next to ComfyUI\'s output folder.')
    elif os.environ.get('COMIC_STUDIO_DIR') and os.path.normcase(os.path.abspath(os.environ['COMIC_STUDIO_DIR'])) == os.path.normcase(ROOT):
        print('  Yes: COMIC_STUDIO_DIR points here.')
    else:
        print('  Not yet. Either move this folder next to ComfyUI\'s output folder and name it comic-studio,')
        print(f'  or set the environment variable COMIC_STUDIO_DIR to {ROOT} before ComfyUI starts.')
        if os.name == 'nt' and ask('  Set COMIC_STUDIO_DIR for your Windows user now (setx)?'):
            subprocess.run(['setx', 'COMIC_STUDIO_DIR', ROOT])
            print('  Set. Close and reopen ComfyUI (and any terminal) so it sees it.')

    step(5, 'Models')
    import models as M
    if A.no_download:
        print('  Skipped (--no-download). Every link is in docs/install.md.')
    elif not models_dir:
        print('  Skipped (no ComfyUI found). Every link is in docs/install.md.')
    else:
        for key, (label, fname, root_override) in SETS.items():
            lst = json.load(open(os.path.join(SETUP, fname), encoding='utf-8'))
            root = root_override or models_dir
            missing = M.missing(lst, root)
            gb = sum(float(m.get('gb', 0)) for m in missing)
            print(f'  {label}')
            if not missing:
                print('    all files already there')
                continue
            for m in missing:
                print(f"    {m['file']}  ({size(float(m['gb']))})  -> {os.path.join(root, m['dir'])}")
            optional = key != 'moss'
            if optional and A.yes and not (A.extra and key in A.extra):
                print('    skipped (add --with ' + key + ' to download it)')
                continue
            if ask(f'    Download {size(gb)} now? It resumes if it stops.', default=not optional):
                if key == 'faces' and not want_faces:
                    subprocess.run([sys.executable, '-m', 'pip', 'install', 'opencv-python>=4.8', 'numpy'])
                M.fetch(lst, root, os.path.join(SETUP, key + '.download.log'))

    step(6, 'Check')
    try:
        import comfy as C
        C.find_server(None)
        subprocess.run([sys.executable, os.path.join(SETUP, 'check.py')])
    except BaseException:
        print('  ComfyUI is not open, so the node and model check is skipped. Open ComfyUI, then run:')
        print('    python setup/check.py')

    print('\nDone. Next:')
    print('  - Restart ComfyUI (its console should say "[comic_studio_queue] watching ...").')
    print('  - Open the studio: Edit comic.bat (Windows) or ./edit-comic.sh (macOS, Linux).')
    print('  - Claude users: add the comfyui-comics skill from skill/ (see skill/README.md).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
