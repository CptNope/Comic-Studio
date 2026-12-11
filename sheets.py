#!/usr/bin/env python3
"""sheets.py: paint, redraw and choose a project's reference sheets (characters, props, creatures, places).

A project is a folder with a _cast/ folder: comics/ itself, or a series folder such as
comics/lantern-street/. Its sheets are _cast/sheets/<id>.png, described in _cast/cast.json
({"<id>": "description"}). New paintings never replace a sheet by themselves: they are kept as takes
in _cast/sheet-takes/<id>/take-NN.png, and `use` makes one the sheet (the old sheet is kept in
_cast/sheets-old/).

    python sheets.py paint comics/lantern-street ivy --takes 3                  paint from the description
    python sheets.py paint comics place_station --kind place --text "a tiled subway platform at night"
    python sheets.py edit  comics/lantern-street ivy --text "add a scar on her left cheek" --takes 2
    python sheets.py edit  comics/lantern-street ivy_old --from-sheet ivy --takes 3   a new sheet drawn from another
    python sheets.py use   comics/lantern-street ivy 2                          make take 2 the sheet
    python sheets.py job   comics/_cast/jobs/x.sheets.json                       run a queued list

paint uses the project's panel workflow (MOSS-Image by default) from text. edit redraws the current
sheet (or --from <take>) with Qwen-Image-Edit-2511, keeping everything but the change you describe;
with --from-sheet it draws a different sheet id from another sheet (the same person older, a parent,
a sibling), described by its own cast.json entry, so the face carries over.
The studio queues these as {"cmd": "pipeline", "config": "<project>/_cast/jobs/<name>.sheets.json"}.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import time
import types
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = ('character', 'creature', 'prop', 'place')
SIZE = {'character': (1536, 1024), 'creature': (1536, 1024), 'prop': (1536, 1024), 'place': (1536, 1024)}
LAYOUT = {
    'character': ("character reference sheet of {d}. The same person shown five times in a row: full body front view, "
                  "three-quarter view, side view and back view, standing in a neutral pose, arms slightly away from the "
                  "body, plus three head close-ups (front, three-quarter, side) stacked on the right. Identical face, "
                  "hair, clothes and props in every view. Plain light grey background, even studio lighting"),
    'creature': ("creature reference sheet of {d}. The same creature shown in a row: front view, three-quarter view, side "
                 "view and back view, plus close-ups of the head and one distinctive detail on the right. Identical "
                 "design in every view. Plain light grey background, even lighting"),
    'prop': ("prop reference sheet of {d}. The same object shown from the front, the side, the back and at a three-quarter "
             "angle, plus a close-up of its most distinctive detail. Identical design in every view, no hands holding it. "
             "Plain light grey background, even lighting"),
    'place': ("establishing view of {d}. A wide, clear shot that shows the whole place, its layout, materials, light and "
              "mood, eye level, no people, nothing moving, a location reference for a comic"),
}
NEGATIVE = ("text, letters, words, labels, captions, names, numbers, watermark, signature, logo, speech bubble, panel "
            "borders, multiple panels, comic page layout, different people, inconsistent costume, cropped head, cut off "
            "feet, photorealistic, 3D render, extra fingers, deformed hands, busy background")
EDIT_TEXT = ("Picture 1 is a reference sheet for a comic. Change it like this: {t}. Keep everything else exactly the same: "
             "the same {who}, the same layout and views, poses, proportions, colours, line style and plain background. "
             "No text, no labels.")
FROM_TEXT = ("Picture 1 is the reference sheet of {src}. Draw a new reference sheet in exactly the same layout, "
             "views, poses, line style, colouring and plain background, of {dst}. Keep the face shape, eyes, nose and "
             "family likeness of Picture 1 and change everything the new description changes{t}. No text, no labels.")
DEFAULT_STYLE = ("comic book art, bold black ink outlines with brush-like line weight, flat colours, 1990s independent "
                 "comic look")


# ---------------------------------------------------------------- project files
def cast_dir(project):
    return os.path.join(os.path.abspath(project), '_cast')


def load_cast(project):
    f = os.path.join(cast_dir(project), 'cast.json')
    return json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}


def sheet_file(project, sid):
    for ext in ('.png', '.jpg', '.jpeg'):
        f = os.path.join(cast_dir(project), 'sheets', sid + ext)
        if os.path.exists(f):
            return f
    return None


def takes_dir(project, sid):
    return os.path.join(cast_dir(project), 'sheet-takes', sid)


def takes(project, sid):
    fs = glob.glob(os.path.join(takes_dir(project, sid), 'take-*.png'))
    return sorted(fs, key=lambda f: int(re.search(r'take-(\d+)', f).group(1)))


def next_numbers(project, sid, n):
    used = {int(re.search(r'take-(\d+)', f).group(1)) for f in takes(project, sid)}
    out, k = [], 0
    while len(out) < n:
        k += 1
        if k not in used:
            out.append(k)
    return out


def log_path(project, sid):
    return os.path.join(takes_dir(project, sid), 'takes.json')


def read_log(project, sid):
    f = log_path(project, sid)
    return json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}


def write_log(project, sid, log):
    os.makedirs(takes_dir(project, sid), exist_ok=True)
    json.dump(log, open(log_path(project, sid), 'w', encoding='utf-8'), indent=1)


def kind_of(project, sid, given=None):
    if given in KINDS:
        return given
    k = read_log(project, sid).get('kind')
    if k in KINDS:
        return k
    return 'place' if sid.startswith('place_') else 'character'


def project_settings(project):
    """style, negative and workflow: project.yaml first, else the project's newest issue.yaml."""
    import yaml
    out = {}
    py = os.path.join(os.path.abspath(project), 'project.yaml')
    if os.path.exists(py):
        out = yaml.safe_load(open(py, encoding='utf-8')) or {}
    issues = sorted(glob.glob(os.path.join(os.path.abspath(project), '*', 'issue.yaml')), key=os.path.getmtime, reverse=True)
    for f in issues:
        try:
            d = yaml.safe_load(open(f, encoding='utf-8')) or {}
        except Exception:
            continue
        for k in ('style', 'negative', 'workflow'):
            if not out.get(k) and d.get(k):
                out[k] = d[k] if k != 'workflow' else os.path.normpath(os.path.join(os.path.dirname(f), d[k]))
        if out.get('style') and out.get('workflow'):
            break
    if out.get('workflow') and not os.path.isabs(out['workflow']):
        out['workflow'] = os.path.normpath(os.path.join(os.path.abspath(project), out['workflow']))
    return out


def find_workflow(project, settings):
    for f in (settings.get('workflow'), os.path.join(os.path.abspath(project), 'moss-comic_api.json'),
              os.path.join(HERE, 'comics', 'moss-comic_api.json')):
        if f and os.path.exists(f):
            return f
        if f and os.path.exists(os.path.join(HERE, 'comics', os.path.basename(f))):
            return os.path.join(HERE, 'comics', os.path.basename(f))
    raise SystemExit('No panel workflow found (moss-comic_api.json).')


def seed_for(sid, take, salt=''):
    return int(hashlib.sha1(f'sheet|{sid}|{take}|{salt}'.encode()).hexdigest()[:8], 16)


def paint_prompt(project, sid, kind, extra=''):
    cast = load_cast(project)
    desc = ' '.join(str(cast.get(sid) or sid.replace('place_', '').replace('_', ' ')).split())
    if extra:
        desc = f'{desc}, {extra.strip()}'
    style = ' '.join(str(project_settings(project).get('style') or DEFAULT_STYLE).split())
    style = re.sub(r',?\s*no (text|letters|speech balloons|captions|sound effects|panel borders)\b', '', style).replace('panel art', 'art')
    return f"{LAYOUT[kind].format(d=desc.rstrip('.'))}. {style}. No text, no labels, no names."


# ---------------------------------------------------------------- ComfyUI
def server(url):
    sys.path.insert(0, HERE)
    import comfy
    return comfy.find_server(url)


def run_ns(c, project):
    return types.SimpleNamespace(cfg={'edit_model': 'qwen', 'palette_lock_references': False, 'game': 'sheets',
                                      'job_timeout': 900},
                                 out=os.path.join(cast_dir(project), 'jobs', '_work'), server=c,
                                 log=lambda m: print(time.strftime('%H:%M:%S'), m, flush=True))


def paint(project, sid, kind=None, n=1, extra='', url=None):
    """n new takes of a sheet from its description, with the project's text-to-image workflow."""
    sys.path.insert(0, HERE)
    import comfy
    import pipeline
    kind = kind_of(project, sid, kind)
    settings = project_settings(project)
    wf_path = find_workflow(project, settings)
    workflow = json.load(open(wf_path, encoding='utf-8'))
    prompt = paint_prompt(project, sid, kind, extra)
    negative = NEGATIVE + (', ' + settings['negative_extra'] if settings.get('negative_extra') else '')
    w, h = SIZE[kind]
    c = server(url)
    run = run_ns(c, project)
    log = read_log(project, sid)
    log['kind'] = kind
    ok = True
    for take in next_numbers(project, sid, n):
        rows = [{'name': sid, 'prompt': prompt, 'negative': negative, 'width': w, 'height': h}]
        m, jobs = comfy.build_jobs({'game': 'sheets', 'batch': 1, 'seeds': [0, 1]}, wf_path, workflow, rows)
        j = jobs[0]
        seed_key = 'seed' if 'seed' in workflow[m['seed']]['inputs'] else 'noise_seed'
        seed = seed_for(sid, take, extra)
        j['workflow'][m['seed']]['inputs'][seed_key] = seed
        dest = os.path.join(takes_dir(project, sid), f'take-{take:02d}.png')
        t0 = time.time()
        try:
            pid = c.post_json('/prompt', {'prompt': j['workflow'], 'client_id': uuid.uuid4().hex})['prompt_id']
            pipeline.wait_image(run, pid, dest)
        except Exception as e:
            ok = False
            print(f'! {sid} take {take} failed: {e}', flush=True)
            continue
        log.setdefault('takes', {})[str(take)] = {'how': 'painted', 'seed': seed, 'prompt': prompt,
                                                  'made': time.strftime('%Y-%m-%d %H:%M')}
        write_log(project, sid, log)
        print(f'Done sheet {sid} take {take} in {time.time() - t0:.0f} s', flush=True)
    write_log(project, sid, log)
    return ok


def edit(project, sid, text, n=1, src=None, url=None, from_sheet=None, kind=None):
    """n new takes of a sheet redrawn with a change, from the current sheet or one of its takes; with
    from_sheet, from another sheet (that sheet's current image) into this id's own description."""
    sys.path.insert(0, HERE)
    import pipeline
    from PIL import Image
    if from_sheet:
        base = sheet_file(project, from_sheet)
        if not base:
            raise SystemExit(f'{from_sheet}: no sheet to draw {sid} from. Paint and choose it first.')
    elif src in (None, '', 'current'):
        base = sheet_file(project, sid)
    else:
        base = os.path.join(takes_dir(project, sid), f'take-{int(src):02d}.png')
    if not base or not os.path.exists(base):
        raise SystemExit(f'{sid}: no sheet (or take {src}) to redraw. Paint one first.')
    kind = kind_of(project, sid, kind)
    who = {'character': 'person', 'creature': 'creature', 'prop': 'object', 'place': 'place'}[kind]
    if from_sheet:
        cast = load_cast(project)
        desc = lambda i: ' '.join(str(cast.get(i) or i.replace('_', ' ')).split()).rstrip('.')
        t = text.strip().rstrip('.')
        prompt = FROM_TEXT.format(src=desc(from_sheet), dst=desc(sid), t=(': ' + t) if t else '')
    else:
        prompt = EDIT_TEXT.format(t=text.strip().rstrip('.'), who=who)
    iw, ih = Image.open(base).size
    k = max(1, (iw * ih / 1.15e6) ** .5)
    w, h = int(iw / k) // 16 * 16, int(ih / k) // 16 * 16
    c = server(url)
    run = run_ns(c, project)
    log = read_log(project, sid)
    log['kind'] = kind
    ok = True
    for take in next_numbers(project, sid, n):
        seed = seed_for(sid, take, text + (from_sheet or ''))
        dest = os.path.join(takes_dir(project, sid), f'take-{take:02d}.png')
        t0 = time.time()
        try:
            wf = pipeline.edit_prompt_qwen(run, prompt, [base], w, h, seed, f'sheet_{sid}_t{take}')
            pid = c.post_json('/prompt', {'prompt': wf, 'client_id': uuid.uuid4().hex})['prompt_id']
            pipeline.wait_image(run, pid, dest)
        except Exception as e:
            ok = False
            print(f'! {sid} take {take} failed: {e}', flush=True)
            continue
        log.setdefault('takes', {})[str(take)] = {'how': 'drawn from ' + from_sheet if from_sheet else 'redrawn',
                                                  'change': text, 'from': from_sheet or src or 'current',
                                                  'seed': seed, 'made': time.strftime('%Y-%m-%d %H:%M')}
        write_log(project, sid, log)
        print(f'Done sheet {sid} take {take} ({"from " + from_sheet if from_sheet else "redrawn"}) in {time.time() - t0:.0f} s', flush=True)
    return ok


def use(project, sid, take):
    """Make a take the sheet. The old sheet goes to _cast/sheets-old/<id>-<time>.<ext>."""
    src = os.path.join(takes_dir(project, sid), f'take-{int(take):02d}.png')
    if not os.path.exists(src):
        raise SystemExit(f'{sid}: no take {take}')
    sheets = os.path.join(cast_dir(project), 'sheets')
    os.makedirs(sheets, exist_ok=True)
    old = sheet_file(project, sid)
    while old:
        keep = os.path.join(cast_dir(project), 'sheets-old')
        os.makedirs(keep, exist_ok=True)
        ext = os.path.splitext(old)[1]
        shutil.move(old, os.path.join(keep, f"{sid}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}{ext}"))
        old = sheet_file(project, sid)
    shutil.copy2(src, os.path.join(sheets, sid + '.png'))
    log = read_log(project, sid)
    log['used'] = int(take)
    write_log(project, sid, log)
    print(f'{sid}: take {take} is now the sheet', flush=True)
    return True


def run_job(path, url=None):
    """A queued list: {"project": "comics/x", "items": [{"id", "mode": "paint"|"edit"|"use", "kind", "text", "takes",
    "from", "from_sheet", "take", "keep_existing"}]}. Items run in order, so a sheet drawn from another can follow it in
    the same list. "use" makes take N (default 1) the sheet, and by default only when there is no sheet yet, so a list
    can chain stages overnight without overriding a sheet you chose."""
    job = json.load(open(path, encoding='utf-8'))
    project = job.get('project') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(path))))
    if not os.path.isabs(project):
        project = os.path.join(HERE, project)
    ok = True
    for it in job.get('items', []):
        sid = str(it['id'])
        if not re.match(r'^[A-Za-z0-9_-]{1,60}$', sid):
            print(f'! bad sheet id {sid!r}', flush=True)
            ok = False
            continue
        if it.get('mode') == 'use':           # make a take the sheet (keep_existing: only if there's no sheet yet)
            if it.get('keep_existing', True) and sheet_file(project, sid):
                print(f'{sid}: already has a sheet; kept', flush=True)
                continue
            try:
                ok &= use(project, sid, int(it.get('take', 1)))
            except SystemExit as e:
                print(f'! {e}', flush=True)
                ok = False
            continue
        n = max(1, min(int(it.get('takes', 1)), 6))
        fs = it.get('from_sheet')
        if fs and not re.match(r'^[A-Za-z0-9_-]{1,60}$', str(fs)):
            print(f'! bad sheet id {fs!r}', flush=True)
            ok = False
            continue
        if it.get('mode') == 'edit' or fs:
            try:
                ok &= edit(project, sid, str(it.get('text', '')), n, it.get('from'), url, fs, it.get('kind'))
            except SystemExit as e:
                print(f'! {e}', flush=True)
                ok = False
        else:
            ok &= paint(project, sid, it.get('kind'), n, str(it.get('text', '') or ''), url)
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('action', choices=['paint', 'edit', 'use', 'job', 'prompt'])
    ap.add_argument('project', help='the project folder (holds _cast/), or for job the .sheets.json file')
    ap.add_argument('id', nargs='?')
    ap.add_argument('take', nargs='?', type=int)
    ap.add_argument('--kind', choices=KINDS)
    ap.add_argument('--text', default='', help='paint: extra description; edit: the change to make')
    ap.add_argument('--takes', type=int, default=1)
    ap.add_argument('--from', dest='src', help='edit: a take number to start from (default: the current sheet)')
    ap.add_argument('--from-sheet', dest='from_sheet', help='edit: draw this id from another sheet (older, a relative)')
    ap.add_argument('--url', help='ComfyUI URL (default: find it)')
    a = ap.parse_args(argv)
    if a.action == 'job':
        return 0 if run_job(a.project, a.url) else 1
    if not a.id:
        ap.error('which sheet id?')
    if a.action == 'prompt':
        print(paint_prompt(a.project, a.id, kind_of(a.project, a.id, a.kind), a.text))
        return 0
    if a.action == 'use':
        return 0 if use(a.project, a.id, a.take) else 1
    if a.action == 'edit':
        if not a.text and not a.from_sheet:
            ap.error('edit needs --text "the change" (or --from-sheet <id>)')
        return 0 if edit(a.project, a.id, a.text, a.takes, a.src, a.url, a.from_sheet, a.kind) else 1
    return 0 if paint(a.project, a.id, a.kind, a.takes, a.text, a.url) else 1


if __name__ == '__main__':
    sys.exit(main())
