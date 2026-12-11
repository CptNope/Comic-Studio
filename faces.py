"""faces.py: keep comic characters looking like themselves, using OpenCV's YuNet (find faces)
and SFace (compare faces). Runs anywhere OpenCV >= 4.8 is installed; needs no GPU.

    python faces.py cards  <sheets dir> <cards dir>            ID card per character sheet
    python faces.py score  <issue dir> [--threshold 0.30]      score every take, pick the best
    python faces.py plan   <issue dir> [--threshold 0.30]      list faces to redraw (facefix.json)

`cards` takes each sheet's largest face (the head close-up), saves it as <id>.png plus its
face features (<id>.npy). `score` reads each panel's refs (who is in it) from issue.yaml or
refs.json, finds the faces in every take, matches each character to their best face and
writes picks.json ({panel: take}) and faces-report.txt. `plan` writes facefix.json: the faces
whose best match is still below the threshold, for pipeline.py to redraw with Qwen.
"""
import glob
import json
import os
import re
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, 'comics', '_models')
YUNET = os.path.join(MODELS, 'face_detection_yunet.onnx')
SFACE = os.path.join(MODELS, 'face_recognition_sface.onnx')
DUPE_SIM = 0.38       # a second face this close to someone's card is probably a duplicate of them
NO_FACE = ('soldier', 'raider', 'shambler', 'runner', 'crawler', 'dog', 'abomination', 'hiveheart', 'items', 'place_')

_det, _rec = {}, None


def detect(img, score=0.5):
    """Faces as rows of YuNet's output (x, y, w, h, 5 landmarks, score), in img's pixels."""
    h, w = img.shape[:2]
    k = 1280 / max(w, h)
    small = cv2.resize(img, (int(w * k), int(h * k))) if k < 1 else img
    key = (small.shape[1], small.shape[0], score)
    if key not in _det:
        _det[key] = cv2.FaceDetectorYN.create(YUNET, '', (small.shape[1], small.shape[0]), score, 0.3, 50)
    _, f = _det[key].detect(small)
    if f is None:
        return []
    if k < 1:
        f = f.copy()
        f[:, :14] /= k
    return [r for r in f]


def feature(img, face):
    global _rec
    if _rec is None:
        _rec = cv2.FaceRecognizerSF.create(SFACE, '')
    return _rec.feature(_rec.alignCrop(img, face)).flatten()


def sim(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def cards(sheets, out):
    os.makedirs(out, exist_ok=True)
    made = []
    for f in sorted(glob.glob(os.path.join(sheets, '*.png'))):
        cid = os.path.splitext(os.path.basename(f))[0]
        if cid.startswith(NO_FACE) or sheet_kind(sheets, cid) not in (None, 'character'):
            continue
        img = cv2.imread(f)
        faces = detect(img, 0.6)
        if not faces:
            print(f'{cid}: no face found on the sheet')
            continue
        # every confident face on the sheet is the same person: average them for a steadier ID
        faces.sort(key=lambda r: -r[2] * r[3])
        feats = [feature(img, r) for r in faces[:4]]
        np.save(os.path.join(out, cid + '.npy'), np.mean(feats, axis=0))
        x, y, w, h = [int(v) for v in faces[0][:4]]
        pad = int(max(w, h) * .6)
        crop = img[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad]
        cv2.imwrite(os.path.join(out, cid + '.png'), crop)
        made.append(cid)
        print(f'{cid}: card from {len(feats)} face(s)')
    return made


def sheet_kind(sheets, cid):
    """The kind the studio or sheets.py recorded for a sheet (character, creature, prop, place), or None.
    Only characters get face cards: a creature, prop or place has no face to match."""
    f = os.path.join(os.path.dirname(os.path.abspath(sheets)), 'sheet-takes', cid, 'takes.json')
    try:
        return json.load(open(f, encoding='utf-8')).get('kind')
    except (OSError, ValueError):
        return None


def issue_panels(idir):
    """Each panel's sheets, worked out the way comic.py does (refs, refs.json, or its cast and place)."""
    try:
        sys.path.insert(0, HERE)
        import comic
        iss = comic.Issue(os.path.join(idir, 'issue.yaml'))
        return iss.d, [(p['id'], comic.auto_refs(iss, p)) for p in iss.all_art()]
    except ImportError:
        pass
    import yaml
    d = yaml.safe_load(open(os.path.join(idir, 'issue.yaml'), encoding='utf-8'))
    refs_file = os.path.join(idir, 'refs.json')
    extra = json.load(open(refs_file, encoding='utf-8')) if os.path.exists(refs_file) else {}
    panels = ([dict(d['cover'], id='cover')] if d.get('cover') else []) + [p for pg in d['pages'] for p in pg['panels']]
    return d, [(p['id'], list(p.get('refs') or extra.get(p['id'], []))) for p in panels]


def takes(idir, pid):
    fs = glob.glob(os.path.join(idir, 'panels', pid, 'take-*.png'))
    return sorted(fs, key=lambda f: int(re.search(r'take-(\d+)', f).group(1)))


def score_take(path, people, ids):
    """Each character's best face in the take: {cid: (similarity, face row)}."""
    img = cv2.imread(path)
    found = detect(img, 0.5)
    feats = [feature(img, f) for f in found]
    best, dupes = {}, 0
    for cid in people:
        cands = [(sim(ids[cid], ft), f) for ft, f in zip(feats, found)]
        best[cid] = max(cands, key=lambda c: c[0]) if cands else (0.0, None)
        # the same character twice in one panel: a second face that also matches them well
        strong = sorted((c[0] for c in cands), reverse=True)
        if len(strong) > 1 and strong[1] > DUPE_SIM and strong[1] > strong[0] - .12:
            dupes += 1
    return best, len(found), dupes


def score(idir, cards_dir, threshold):
    d, panels = issue_panels(idir)
    ids = {os.path.splitext(os.path.basename(f))[0]: np.load(f) for f in glob.glob(os.path.join(cards_dir, '*.npy'))}
    picks, report, weak, scores = {}, [], {}, {}
    for pid, refs in panels:
        people = [r for r in refs if r in ids]
        tk = takes(idir, pid)
        if not tk or not people:
            continue
        rows = []
        for t in tk:
            if '_broken' in t:
                continue
            best, n, dupes = score_take(t, people, ids)
            s = sum(v[0] for v in best.values()) / len(people) - .15 * dupes
            rows.append((s, t, best, n))
        rows.sort(key=lambda r: -r[0])
        if not rows:
            continue
        # every take's score, for the comic studio's take picker
        scores[pid] = {str(int(re.search(r'take-(\d+)', r[1]).group(1))):
                       {'score': round(r[0], 3), 'faces': {c: round(v[0], 3) for c, v in r[2].items()}} for r in rows}
        s, t, best, n = rows[0]
        num = int(re.search(r'take-(\d+)', t).group(1))
        picks[pid] = num
        tnum = lambda path: int(re.search(r'take-(\d+)', path).group(1))
        line = (f"{pid}: take {num} score {s:.2f} (" + ', '.join(f"{c} {v[0]:.2f}" for c, v in best.items())
                + ") | others: " + ', '.join("t%d %.2f" % (tnum(r[1]), r[0]) for r in rows[1:]))
        report.append(line)
        lows = [(c, v) for c, v in best.items() if v[0] < threshold and v[1] is not None]
        if lows:
            weak[pid] = {'take': t, 'faces': [{'cid': c, 'sim': round(v[0], 3), 'box': [float(x) for x in v[1][:4]]}
                                             for c, v in lows]}
    json.dump(picks, open(os.path.join(idir, 'picks.json'), 'w'), indent=1)
    json.dump(weak, open(os.path.join(idir, 'faces-weak.json'), 'w'), indent=1)
    json.dump(scores, open(os.path.join(idir, 'faces-scores.json'), 'w'), indent=1)
    open(os.path.join(idir, 'faces-report.txt'), 'w').write('\n'.join(report) + '\n')
    print('\n'.join(report))
    print(f'{len(picks)} panels picked, {len(weak)} with a face below {threshold}')
    return picks, weak


def plan(idir, cards_dir):
    weak = json.load(open(os.path.join(idir, 'faces-weak.json'), encoding='utf-8'))
    items = []
    for pid, w in weak.items():
        for f in w['faces']:
            items.append({'panel': pid, 'image': os.path.relpath(w['take'], idir), 'box': f['box'],
                          'ref': os.path.relpath(os.path.join(cards_dir, f['cid'] + '.png'), idir), 'cid': f['cid']})
    json.dump({'items': items}, open(os.path.join(idir, 'issue.facefix.json'), 'w'), indent=1)
    print(len(items), 'faces to redraw ->', os.path.join(idir, 'issue.facefix.json'))


def main():
    a = sys.argv[1:]
    thr = float(a[a.index('--threshold') + 1]) if '--threshold' in a else 0.30
    cards_dir = os.path.join(HERE, 'comics', '_cast', 'cards')
    if len(a) > 1 and a[0] != 'cards':      # a series folder's own cards: <project>/_cast/cards
        own = os.path.join(os.path.dirname(os.path.abspath(a[1].rstrip('/\\'))), '_cast', 'cards')
        if os.path.isdir(own):
            cards_dir = own
    if a[0] == 'cards':
        cards(a[1], a[2])
    elif a[0] == 'score':
        score(a[1], cards_dir, thr)
    elif a[0] == 'plan':
        score(a[1], cards_dir, thr)
        plan(a[1], cards_dir)


if __name__ == '__main__':
    main()
