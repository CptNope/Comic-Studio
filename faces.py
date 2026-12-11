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

Likeness alone picks the wrong take when the model paints the same person twice, adds a stranger,
or draws a whole comic page instead of one picture, so each take also loses points for:
  - extra faces: more faces than the panel's cast has people (skipped for crowd panels: `crowd: true`,
    or art that mentions a crowd, people, soldiers and the like; `faces: <n>` sets the count by hand)
  - duplicates: a face that isn't anyone's best match but still looks like someone in the cast
  - a grid: straight panel gutters running down to the bottom edge
These show in faces-scores.json (`faces_found`, `extra`, `dupes`, `grid`) for the studio's take picker.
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
EXTRA_COST = 0.12     # per face beyond the panel's head count
SOLO_COST = 0.25      # ... when the art says the person is alone ("alone", "only", "exactly one", "no other")
DUPE_GAP = 0.22       # a duplicate scores within this much of the person's best face
CROWD_GAP = 0.12      # ... in a crowd, where look-alike extras are expected, only near-identical faces count
SOLO_WORDS = ('alone', 'by himself', 'by herself', 'on his own', 'on her own', 'exactly one', 'one person',
              'one man', 'one woman', 'one head', 'single face', 'only one', 'no other', 'no one else', 'nobody else')
DUPE_COST = 0.15      # per duplicate of a cast member
GRID_COST = 0.30      # a take that came out as a multi-panel page
CROWD_WORDS = ('crowd', 'people', 'folk', 'villagers', 'townsfolk', 'soldiers', 'guards', 'knights', 'rulers',
               'kings', 'priests', 'priestesses', 'sailors', 'miners', 'children', 'singers', 'crew', 'line of',
               'column of', 'army', 'family', 'families', 'everyone', 'others', 'gathered', 'audience', 'mourners')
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


def issue_panels(idir, with_panels=False):
    """Each panel's sheets, worked out the way comic.py does (refs, refs.json, or its cast and place).
    with_panels: (id, refs, panel) so the scorer can read the panel's art, crowd and faces."""
    try:
        sys.path.insert(0, HERE)
        import comic
        iss = comic.Issue(os.path.join(idir, 'issue.yaml'))
        return iss.d, [(p['id'], comic.auto_refs(iss, p)) + ((p,) if with_panels else ()) for p in iss.all_art()]
    except ImportError:
        pass
    import yaml
    d = yaml.safe_load(open(os.path.join(idir, 'issue.yaml'), encoding='utf-8'))
    refs_file = os.path.join(idir, 'refs.json')
    extra = json.load(open(refs_file, encoding='utf-8')) if os.path.exists(refs_file) else {}
    panels = ([dict(d['cover'], id='cover')] if d.get('cover') else []) + [p for pg in d['pages'] for p in pg['panels']]
    return d, [(p['id'], list(p.get('refs') or extra.get(p['id'], []))) + ((p,) if with_panels else ()) for p in panels]


def head_count(panel, people):
    """How many faces the panel should have, or None for a crowd (any number is fine)."""
    if panel.get('faces') is not None:
        return int(panel['faces'])
    if panel.get('crowd'):
        return None
    text = art_text(panel)
    # "no other people", "without guards": a crowd word after a negation doesn't make a crowd
    text = re.sub(r'\b(no|not|without|nor|empty of)\s+(other\s+|more\s+|any\s+)?\w+', ' ', text)
    if any(re.search(r'\b' + re.escape(w) + r'\b', text) for w in CROWD_WORDS):
        return None
    return len(people)


def art_text(panel):
    return ' '.join(str(panel.get(k) or '') for k in ('art', 'notes')).lower()


def is_solo(panel):
    t = art_text(panel)
    return any(w in t for w in SOLO_WORDS)


def grid_gutters(img, cover=0.58, margin=0.04):
    """Columns where a straight panel gutter (two edges a few pixels apart) runs down to the bottom
    edge over most of the height: the model drew a comic page, not one picture. Architecture's long
    lines rarely reach the bottom as a pair; horizontal lines (steps, horizons) are ignored."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    g = cv2.resize(g, (g.shape[1] // 2, g.shape[0] // 2)).astype(np.int16)
    H, W = g.shape
    e = (np.abs(g[:, 1:] - g[:, :-1]) > 24).astype(np.float32)
    k = cv2.blur(e, (1, 7)) > 0.3                 # bridge short breaks down each column
    cand = np.where(k.mean(axis=0) >= cover)[0]
    cand = cand[(cand > W * margin) & (cand < W * (1 - margin))]
    groups = []
    for x in cand:
        if groups and x - groups[-1][-1] <= 1:
            groups[-1].append(x)
        else:
            groups.append([x])
    cent = [int(np.mean(gp)) for gp in groups]
    found = []
    for x0, x1 in zip(cent, cent[1:]):
        if not 2 <= x1 - x0 <= 12:
            continue
        ys = np.where(k[:, x0] & k[:, x1])[0]
        if len(ys) >= cover * H and ys[-1] >= .97 * H:
            found.append(x0 * 2)
    return found


def takes(idir, pid):
    fs = glob.glob(os.path.join(idir, 'panels', pid, 'take-*.png'))
    return sorted(fs, key=lambda f: int(re.search(r'take-(\d+)', f).group(1)))


def score_take(path, people, ids, grid=False, gap=DUPE_GAP):
    """Each character's best face in the take: {cid: (similarity, face row)}, the number of faces
    found, the number of duplicates, and (grid=True) the gutters of a take drawn as a comic page."""
    img = cv2.imread(path)
    found = detect(img, 0.5)
    feats = [feature(img, f) for f in found]
    best = {}
    sims = [[sim(ids[cid], ft) for ft in feats] for cid in people]
    for i, cid in enumerate(people):
        j = int(np.argmax(sims[i])) if feats else -1
        best[cid] = (sims[i][j], found[j]) if j >= 0 else (0.0, None)
    # give each cast member their own face (best pairs first), so two look-alikes aren't counted as one
    used, placed = set(), set()
    for v, i, j in sorted(((sims[i][j], i, j) for i in range(len(people)) for j in range(len(feats))), reverse=True):
        if i not in placed and j not in used:
            placed.add(i)
            used.add(j)
    # a face that is nobody's best match but still looks like someone in the cast: the same person twice
    dupes = sum(1 for j in range(len(feats)) if j not in used and
                any(sims[i][j] > DUPE_SIM and sims[i][j] > best[c][0] - gap for i, c in enumerate(people)))
    gutters = grid_gutters(img) if grid else []
    return best, len(found), dupes, gutters


def score(idir, cards_dir, threshold):
    d, panels = issue_panels(idir, with_panels=True)
    ids = {os.path.splitext(os.path.basename(f))[0]: np.load(f) for f in glob.glob(os.path.join(cards_dir, '*.npy'))}
    picks, report, weak, scores = {}, [], {}, {}
    for pid, refs, panel in panels:
        people = [r for r in refs if r in ids]
        tk = takes(idir, pid)
        if not tk or not people:
            continue
        want = head_count(panel, people)
        cost = SOLO_COST if want is not None and is_solo(panel) else EXTRA_COST
        rows = []
        for t in tk:
            if '_broken' in t:
                continue
            best, n, dupes, gutters = score_take(t, people, ids, grid=True, gap=DUPE_GAP if want is not None else CROWD_GAP)
            extra = max(0, n - want) if want is not None else 0
            s = (sum(v[0] for v in best.values()) / len(people) - DUPE_COST * dupes
                 - cost * min(extra, 3) - (GRID_COST if gutters else 0))
            rows.append((s, t, best, n, {'faces_found': n, 'extra': extra, 'dupes': dupes, 'grid': bool(gutters)}))
        rows.sort(key=lambda r: -r[0])
        if not rows:
            continue
        # every take's score, for the comic studio's take picker
        scores[pid] = {str(int(re.search(r'take-(\d+)', r[1]).group(1))):
                       dict({'score': round(r[0], 3), 'faces': {c: round(v[0], 3) for c, v in r[2].items()}}, **r[4])
                       for r in rows}
        s, t, best, n, flags = rows[0]
        num = int(re.search(r'take-(\d+)', t).group(1))
        picks[pid] = num
        tnum = lambda path: int(re.search(r'take-(\d+)', path).group(1))
        note = lambda f: ''.join([f" +{f['extra']} face" if f['extra'] else '', f" {f['dupes']} dupe" if f['dupes'] else '',
                                  ' GRID' if f['grid'] else ''])
        line = (f"{pid}: take {num} score {s:.2f} (" + ', '.join(f"{c} {v[0]:.2f}" for c, v in best.items())
                + ")" + note(flags) + " | others: " + ', '.join("t%d %.2f%s" % (tnum(r[1]), r[0], note(r[4])) for r in rows[1:]))
        if flags['extra'] or flags['dupes'] or flags['grid']:
            line += '   <- the best take still has a problem: look at this panel'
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
