#!/usr/bin/env python3
"""comic.py: make a finished comic issue from one issue file, with your local ComfyUI.

You write the issue file (story, cast, places, pages, captions, balloons). This script
paints every panel that has no art yet, then letters and lays out the book:

  - a 1990s newsstand cover (masthead, corner box, price, starburst, blurb, barcode box)
  - interior pages tiled with black-bordered panels and thin white gutters
  - captions, balloons and sound effects drawn straight onto the art
  - a 1990s-style back cover (a game ad or a next-issue preview)
  - print and reader PDFs, page PNGs, an overview, and a takes proof sheet

    python comic.py all      comics/my-comic-01/issue.yaml          generate missing art, then build
    python comic.py generate comics/my-comic-01/issue.yaml          only paint missing panels
    python comic.py generate issue.yaml --only p02_1 p05_3         paint one NEW take of these
    python comic.py build    comics/my-comic-01/issue.yaml          letter and lay out (no ComfyUI)
    python comic.py check    comics/my-comic-01/issue.yaml          validate and print every prompt

Every take of a panel is kept (panels/<id>/take-01.png, take-02.png, ...). The newest take is
used unless the panel says pick: <n>. out/takes.png shows them all, numbered.

Hand edits from the comic studio (comics/studio, "Edit comic.bat") live in <issue>/edits.json:
take picks, art framing (focus, zoom), moved or resized balloons, captions and sound effects,
re-aimed tails, changed words, hidden or extra balloons, and extra direction for new takes.
Every build applies them, so they survive rebuilds and new takes. Every build also writes
out/layout.json (where everything landed) for the studio.

Usually run from the queue: drop {"cmd": "pipeline", "config": "comics/my-comic-01/issue.yaml"}
into the queue folder (Make comic.bat does this), and the ComfyUI add-on runs it.
"""
import argparse, copy, glob, hashlib, io, json, math, os, random, re, sys, time, uuid

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 2063, 3131                      # US comic page, 300 dpi, with bleed
NIGHT = '#0B0A0C'; BONE = '#F2ECE0'; FIRE = '#FF9A2E'; GREEN = '#3BFF6A'; BLOOD = '#8E1B1B'; YELLOW = '#FFD23F'
M, G, BORDER, FOOT = 90, 30, 7, 140     # margin, gutter, panel border, footer band

# panel boxes as fractions of the live area: (x0, y0, x1, y1), in reading order
LAYOUTS = {
    'splash':          [(0, 0, 1, 1)],
    'stack-2':         [(0, 0, 1, .5), (0, .5, 1, 1)],
    'stack-3':         [(0, 0, 1, .33), (0, .33, 1, .67), (0, .67, 1, 1)],
    'wide-2':          [(0, 0, 1, .45), (0, .45, .5, 1), (.5, .45, 1, 1)],
    '2-wide':          [(0, 0, .5, .55), (.5, 0, 1, .55), (0, .55, 1, 1)],
    'grid':            [(0, 0, .5, .55), (.5, 0, 1, .55), (0, .55, .5, 1), (.5, .55, 1, 1)],
    'wide-2-wide':     [(0, 0, 1, .37), (0, .37, .5, .67), (.5, .37, 1, .67), (0, .67, 1, 1)],
    'wide-tall-right': [(0, 0, 1, .34), (0, .34, .5, .67), (.5, .34, 1, 1), (0, .67, .5, 1)],
    'wide-wide-2':     [(0, 0, 1, .31), (0, .31, 1, .62), (0, .62, .5, 1), (.5, .62, 1, 1)],
    'wide-2-2':        [(0, 0, 1, .34), (0, .34, .5, .67), (.5, .34, 1, .67), (0, .67, .5, 1), (.5, .67, 1, 1)],
    'wide-3-wide':     [(0, 0, 1, .3), (0, .3, .333, .65), (.333, .3, .667, .65), (.667, .3, 1, .65), (0, .65, 1, 1)],
    'grid-6':          [(0, 0, .5, .333), (.5, 0, 1, .333), (0, .333, .5, .667), (.5, .333, 1, .667), (0, .667, .5, 1), (.5, .667, 1, 1)],
}
DEFAULT_LAYOUT = {1: 'splash', 2: 'stack-2', 3: 'wide-2', 4: 'wide-2-wide', 5: 'wide-2-2', 6: 'grid-6'}
SHAPES = {  # generation size and the framing words the model gets
    'tall':   ((1024, 1536), 'tall vertical composition'),
    'square': ((1152, 1152), 'square panel'),
    'wide':   ((1536, 1024), 'wide landscape panel'),
    'banner': ((1920, 640), 'very wide letterbox panel'),
}
COVER_FRAMING = ('iconic 1990s comic book cover illustration, tall vertical composition, '
                 'the top fifth left as empty dark sky for the masthead')
LETTERING_HINT = 'Leave a calm, uncluttered area along the top of the panel for lettering'


# ======================================================================== issue file
def load_issue(path):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    if path.lower().endswith('.json'):
        data = json.loads(text)
    else:
        import yaml
        data = yaml.safe_load(text)
    data['_path'] = os.path.abspath(path)
    data['_dir'] = os.path.dirname(os.path.abspath(path))
    if isinstance(data, dict) and 'pages' in data:
        apply_series(data)
    return data


# Series canon. A project's project.yaml (next to its issue folders) can hold what every issue of the
# series shares: the look, the negative words, who looks like what, the places, how panels are painted.
# Each issue starts from it, so issue 7 is painted from the same descriptions as issue 1 and nothing
# has to be copied between issue files. An issue can still set any of these; for `characters`,
# `places` and `sheet_ids` it adds or replaces single entries (and `check` points out replacements).
SERIES_KEYS = ('style', 'negative', 'negative_extra', 'engine', 'takes', 'headroom', 'workflow', 'seed',
               'smart_balloons', 'text_size')
SERIES_MAPS = ('characters', 'places', 'sheet_ids', 'cast_avoid')


def series_file(issue_dir):
    """The project.yaml of the series an issue folder belongs to, or None."""
    f = os.path.join(os.path.dirname(os.path.abspath(issue_dir)), 'project.yaml')
    return f if os.path.isfile(f) else None


def apply_series(data):
    data.setdefault('_overrides', [])
    f = series_file(data['_dir'])
    if not f:
        return data
    import yaml
    try:
        s = yaml.safe_load(open(f, encoding='utf-8')) or {}
    except Exception as e:
        print(f'! {f}: {e}; series canon not used')
        return data
    if not isinstance(s, dict):
        return data
    used = []
    for k in SERIES_KEYS:
        if k in s and k not in data:
            used.append(k)
            v = s[k]
            if k == 'workflow' and v and not os.path.isabs(str(v)):
                v = os.path.normpath(os.path.join(os.path.dirname(f), str(v)))
            data[k] = v
    for k in SERIES_MAPS:
        base = s.get(k) or {}
        if not isinstance(base, dict) or not base:
            continue
        used.append(k)
        up = (lambda x: str(x).upper()) if k in ('characters', 'cast_avoid') else (lambda x: str(x))
        merged = {up(n): v for n, v in base.items()}
        for n, v in (data.get(k) or {}).items():
            n2 = up(n)
            if n2 in merged and ' '.join(str(merged[n2]).split()) != ' '.join(str(v).split()):
                data['_overrides'].append((k, n2))
            merged[n2] = v
        data[k] = merged
    names = [str(n) for n in (s.get('names') or [])] + [str(n) for n in (data.get('names') or [])]
    if names:
        data['names'] = list(dict.fromkeys(names))
    if s.get('names'):
        used.append('names')
    if used:
        data['_series'], data['_series_keys'] = f, used
    return data


def is_comic_config(path):
    """True for an issue file (pipeline.py hands these to comic.py)."""
    try:
        d = load_issue(path)
        return isinstance(d, dict) and 'pages' in d
    except Exception:
        return False


def as_list(v):
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


LINE = re.compile(r'^\s*([^:@]+?)\s*(?:@\s*([0-9.]+))?\s*:\s*(.+)$', re.S)


def parse_line(s):
    """'DANA@.25: text' -> (who, at, kind, text). Kinds: radio, shout (WHO!), thought (WHO~), talk."""
    if isinstance(s, dict):
        who, at, text = s.get('who', ''), s.get('at'), s.get('text', '')
    else:
        m = LINE.match(str(s))
        if not m:
            raise ValueError(f'balloon line needs "WHO: text": {s!r}')
        who, at, text = m.group(1), m.group(2), m.group(3)
    who = who.strip()
    kind = 'talk'
    if who.endswith('!'):
        kind, who = 'shout', who[:-1].strip()
    elif who.endswith('~'):
        kind, who = 'thought', who[:-1].strip()
    if who.upper() == 'RADIO' or who.upper().endswith('(RADIO)'):
        kind = 'radio'
    return who.upper(), (float(at) if at not in (None, '') else None), kind, ' '.join(str(text).split())


class Issue:
    def __init__(self, path):
        self.d = d = load_issue(path)
        self.dir = d['_dir']
        self.series = str(d.get('series', 'COMIC')).upper()
        self.number = d.get('number', 1)
        self.title = str(d.get('title', '')).upper()
        self.slug = re.sub(r'[^a-z0-9]+', '-', f"{self.series}-{self.number}".lower()).strip('-')
        self.characters = {k.upper(): v for k, v in (d.get('characters') or {}).items()}
        self.places = d.get('places') or {}
        self.panels_dir = self.path(d.get('panels_dir', 'panels'))
        self.out_dir = self.path(d.get('out_dir', 'out'))
        self.pages = []          # [(layout name or boxes, [panel dicts])]
        self.panels = {}         # id -> panel dict (with _box, _bleed, _page)
        for n, page in enumerate(d.get('pages') or [], 1):
            panels = page.get('panels') or []
            for k, p in enumerate(panels, 1):
                p.setdefault('id', f'p{n:02d}_{k}')
                p['_page'] = n
                if p['id'] in self.panels:
                    raise SystemExit(f"duplicate panel id {p['id']}")
                self.panels[p['id']] = p
            boxes, bleed = page_boxes(page, len(panels), [p.get('shape') for p in panels])
            for p, b, bl in zip(panels, boxes, bleed):
                p['_box'], p['_bleed'] = b, bl
            self.pages.append((page, panels))
        ef = os.path.join(self.dir, 'edits.json')
        try:
            self.edits = json.load(open(ef, encoding='utf-8')) if os.path.exists(ef) else {}
        except ValueError:
            print('! edits.json is not valid JSON; ignoring it'); self.edits = {}
        self.edits.setdefault('panels', {}); self.edits.setdefault('items', {}); self.edits.setdefault('extra', {})
        self.cover = d.get('cover') or {}
        if self.cover:
            self.cover.setdefault('id', 'cover')
            self.cover['_box'], self.cover['_bleed'] = (0, 0, W, H), True

    def path(self, p, base=None):
        if not p:
            return None
        p = os.path.expanduser(str(p))
        if os.path.isabs(p):
            return p
        for root in (base or self.dir, HERE, os.path.join(HERE, 'comics')):
            full = os.path.join(root, p)
            if os.path.exists(full):
                return full
        shared = os.path.join(HERE, 'comics', os.path.basename(p))   # a series folder using the shared workflow
        if os.path.isfile(shared):
            return shared
        return os.path.join(base or self.dir, p)

    def pedit(self, pid):
        """The studio's settings for one panel: pick, focus, zoom, direction, avoid."""
        return self.edits['panels'].get(pid) or {}

    def all_art(self):
        return ([self.cover] if self.cover else []) + list(self.panels.values())

    # -------------------------------------------------------------- prompts
    def shape(self, p):
        if p is self.cover:
            return 'tall'
        if p.get('shape'):
            return p['shape']
        x0, y0, x1, y1 = p['_box']
        r = (x1 - x0) / max(1, (y1 - y0))
        return 'tall' if r < .8 else 'square' if r < 1.25 else 'wide' if r < 2.2 else 'banner'

    def prompt(self, p):
        own = ' '.join(str(self.pedit(p['id']).get('prompt') or '').split())
        if own:                      # rewritten by hand in the studio: used as it is
            return self.direct(p, own)
        if p.get('prompt'):          # imported from a script that already wrote the whole prompt
            t = ' '.join(str(p['prompt']).split())
            if self.d.get('headroom') and p is not self.cover and (p.get('caption') or p.get('say')):
                t += ' ' + HEADROOM
            return self.direct(p, t)
        shape = self.shape(p)
        framing = COVER_FRAMING if p is self.cover else SHAPES[shape][1]
        parts = [f"{framing}, {str(p.get('art', '')).strip().rstrip('.')}"]
        for who in as_list(p.get('cast')):
            desc = self.characters.get(str(who).upper())
            if desc is None:
                raise SystemExit(f"{p['id']}: cast member {who!r} is not in characters")
            parts.append(str(desc).strip().rstrip('.'))
        if p.get('place'):
            place = self.places.get(p['place'], p['place'])
            parts.append('Setting: ' + str(place).strip().rstrip('.'))
        if p.get('mood'):
            parts.append('Mood and light: ' + str(p['mood']).strip().rstrip('.'))
        if p.get('notes'):
            parts.append(str(p['notes']).strip().rstrip('.'))
        if p is not self.cover and (p.get('caption') or p.get('say')):
            parts.append(LETTERING_HINT)
        style = str(self.d.get('style', '')).strip()
        if str(self.d.get('style_extra', '')).strip():
            style = (style.rstrip(' ,.') + ', ' if style else '') + str(self.d['style_extra']).strip()
        return self.direct(p, '. '.join(parts) + ('. ' + style if style else ''))

    def direct(self, p, t):
        """Extra direction typed in the studio for this panel's next takes, put before the style words."""
        extra = ' '.join(str(self.pedit(p['id']).get('direction') or '').split()).rstrip('.')
        if not extra:
            return t
        k = t.find('comic book panel art')
        return (t[:k] + extra + '. ' + t[k:]) if k > 0 else (t + ' ' + extra + '.')

    def negative(self, p):
        base = p.get('negative') or self.d.get('negative', '')
        own = self.cast_avoid(p)
        extra = [str(self.d.get('negative_extra', '')).strip(), str(p.get('avoid', '')).strip(),
                 str(self.pedit(p['id']).get('avoid') or '').strip()] + [x for x in own if x]
        return ', '.join(x for x in [str(base).strip()] + extra if x)

    def cast_avoid(self, p):
        """The `cast_avoid` words of everyone in the panel, minus any word the panel itself needs: its
        art, mood, notes, place or style, or another cast member's description (Ozymar's "silver" stays
        out of a panel with Orun's silver crown in it)."""
        avoid = self.d.get('cast_avoid') or {}
        cast = [str(w).upper() for w in as_list(p.get('cast'))]
        place = self.places.get(p.get('place'), p.get('place')) if p.get('place') else ''
        scene = [str(p.get(k, '')) for k in ('art', 'mood', 'notes')] + [str(place or ''),
                 str(self.d.get('style', '')), str(self.d.get('style_extra', ''))]
        out = []
        for w in cast:
            terms = [t.strip() for t in str(avoid.get(w, '')).split(',') if t.strip()]
            if not terms:
                continue
            need = ' '.join(scene + [str(self.characters.get(o, '')) for o in cast if o != w]).lower()
            keep = [t for t in terms if not any(re.search(r'\b' + x + r'\b', need)
                                                for x in re.findall(r'[a-z]{4,}', t.lower()))]
            if keep:
                out.append(', '.join(keep))
        return out

    def size(self, p):
        return SHAPES[self.shape(p)][0]

    def seed(self, pid, take):
        h = hashlib.sha1(f"{self.slug}|{pid}|{take}|{self.d.get('seed', 0)}".encode()).hexdigest()
        return int(h[:8], 16)

    # -------------------------------------------------------------- takes
    def takes(self, pid):
        return sorted(glob.glob(os.path.join(self.panels_dir, pid, 'take-*.png')))

    def sources(self):
        """takes-source.json: {panel id: {take number: label}} for takes brought in by import_takes.py
        (older runs, other tools). They show in the studio but don't count toward `takes:`."""
        f = os.path.join(self.dir, 'takes-source.json')
        return json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}

    def take_numbers(self, pid):
        return [int(re.search(r'take-(\d+)', os.path.basename(f)).group(1)) for f in self.takes(pid)]

    def art_path(self, p):
        t = self.takes(p['id'])
        if not t:
            return None
        pick = self.pedit(p['id']).get('pick') or p.get('pick')   # the studio's pick wins
        if not pick:      # picks.json: written by faces.py (best likeness) or by hand
            f = os.path.join(self.dir, 'picks.json')
            if os.path.exists(f):
                pick = json.load(open(f, encoding='utf-8')).get(p['id'])
        if pick:
            n = int(pick)
            hit = os.path.join(self.panels_dir, p['id'], f'take-{n:02d}.png')
            if os.path.exists(hit):
                return hit
            print(f"! {p['id']}: pick {n} doesn't exist, using the newest take")
        imported = {int(k) for k in self.sources().get(p['id'], {})}
        own = [f for f in t if int(re.search(r'take-(\d+)', os.path.basename(f)).group(1)) not in imported]
        return (own or t)[-1]      # newest painted take; an imported one only if nothing is painted yet


ASPECT = {'tall': 2 / 3, 'square': 1.0, 'wide': 1.5, 'banner': 3.0}


def auto_layout(shapes):
    """Tile panels of known shapes onto the page with the least cropping.

    Tries every way of grouping the panels, in order, into full-width rows, side-by-side pairs
    and 'one panel left, two stacked right' blocks, and keeps the one whose panel boxes are
    closest to the art's own shapes."""
    live = (H - M - FOOT - M) / (W - 2 * M)          # page height in page widths
    a = [ASPECT.get(s, 1.0) for s in shapes]
    best = [None]

    def blocks(i):
        if i == len(a):
            yield []
            return
        opts = [('full', 1)]
        if i + 1 < len(a):
            opts.append(('pair', 2))
        if i + 2 < len(a):
            opts.append(('stack', 3))
        for kind, k in opts:
            for rest in blocks(i + k):
                yield [(kind, i)] + rest

    def shape_of(kind, i):
        """(natural height in page widths, slots as (x0, x1, y0, y1) inside the block)."""
        if kind == 'full':
            return 1 / a[i], [(0, 1, 0, 1)]
        if kind == 'pair':
            return (.5 / a[i] + .5 / a[i + 1]) / 2, [(0, .5, 0, 1), (.5, 1, 0, 1)]
        hb, hc = .5 / a[i + 1], .5 / a[i + 2]
        split = hb / (hb + hc)
        return ((.5 / a[i]) + hb + hc) / 2, [(0, .5, 0, 1), (.5, 1, 0, split), (.5, 1, split, 1)]

    for plan in blocks(0):
        shaped = [(kind, i) + shape_of(kind, i) for kind, i in plan]
        scale = live / sum(h for _, _, h, _ in shaped)
        cost, boxes, y = 0.0, [], 0.0
        for kind, i, h, slots in shaped:
            bh = h * scale
            for k, (x0, x1, y0, y1) in enumerate(slots):
                got = (x1 - x0) / ((y1 - y0) * bh)
                cost += abs(math.log(got / a[i + k]))
                boxes.append((x0, (y + y0 * bh) / live, x1, (y + y1 * bh) / live))
            y += bh
        cost += .15 * len(plan)                          # fewer, bigger tiers read better
        if best[0] is None or cost < best[0][0]:
            best[0] = (cost, boxes)
    return best[0][1]


def page_boxes(page, n, shapes=None):
    """Pixel boxes for a page's panels, and whether each bleeds off the page."""
    lay = page.get('layout') or ('auto' if shapes and all(shapes) else DEFAULT_LAYOUT.get(n, 'grid-6'))
    if lay == 'auto':
        if n == 1:
            return [(0, 0, W, H)], [True]
        lay = auto_layout(shapes)
    if lay == 'splash-inset':
        ix0, iy0, ix1, iy1 = page.get('inset') or (.08, .14, .92, .46)
        inset = (int(W * ix0), int(H * iy0), int(W * ix1), int(H * iy1))
        return [(0, 0, W, H), inset][:n], [True, False][:n]
    if lay == 'splash':
        return [(0, 0, W, H)], [True]
    fr = lay if isinstance(lay, list) else LAYOUTS.get(lay)
    if fr is None:
        raise SystemExit(f"unknown layout {lay!r}; use auto, splash-inset, {', '.join(LAYOUTS)} or a list of boxes")
    if len(fr) != n:
        raise SystemExit(f"layout {lay!r} has {len(fr)} panels but the page has {n}")
    lx, ly, lw, lh = M, M, W - 2 * M, H - M - FOOT
    out = []
    for fx0, fy0, fx1, fy1 in fr:
        e = 1e-6
        out.append((int(lx + fx0 * lw + (G / 2 if fx0 > e else 0)), int(ly + fy0 * lh + (G / 2 if fy0 > e else 0)),
                    int(lx + fx1 * lw - (G / 2 if fx1 < 1 - e else 0)), int(ly + fy1 * lh - (G / 2 if fy1 < 1 - e else 0))))
    return out, [False] * n


# ======================================================================== generate
def keep_awake(on):
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
        except Exception:
            pass


def plan_generation(iss, only=None, extra=1):
    """(panel, take number) pairs to paint: missing panels, or new takes of `only`."""
    want = []
    src = iss.sources()
    for p in iss.all_art():
        used = set(iss.take_numbers(p['id']))
        have = len(used - {int(k) for k in src.get(p['id'], {})})   # imported takes don't count
        def free(k):            # the k-th unused take number, so imported take-11.. are never overwritten
            n = 0
            while k:
                n += 1
                if n not in used:
                    k -= 1
            return n
        if only:
            if p['id'] in only:       # an id listed twice gets two new takes
                want += [(p, free(i + 1)) for i in range(extra * list(only).count(p['id']))]
        else:
            need = int(p.get('takes', iss.d.get('takes', 1))) - have
            want += [(p, free(i + 1)) for i in range(max(0, need))]
    if only:
        unknown = set(only) - {p['id'] for p in iss.all_art()}
        if unknown:
            raise SystemExit(f"no such panel id(s): {', '.join(sorted(unknown))}")
    return want


def generate(iss, url=None, only=None, extra=1, limit=None, timeout_each=600):
    want = plan_generation(iss, only, extra)
    if limit:
        want = want[:limit]
    if not want:
        print('All panels have art. Nothing to paint.')
        return True
    sys.path.insert(0, HERE)
    import comfy
    wf_path = iss.path(iss.d.get('workflow', 'moss-comic_api.json'))
    if not wf_path or not os.path.exists(wf_path):
        raise SystemExit(f'workflow not found: {wf_path}')
    workflow = json.load(open(wf_path, encoding='utf-8'))
    rows = []
    for p, take in want:
        (w, h) = iss.size(p)
        rows.append({'name': p['id'], 'prompt': iss.prompt(p), 'negative': iss.negative(p), 'width': w, 'height': h})
    bible = {'game': iss.slug, 'batch': 1, 'seeds': [0, 1]}
    m, jobs = comfy.build_jobs(bible, iss.d['_path'], workflow, rows)
    seed_key = 'seed' if 'seed' in workflow[m['seed']]['inputs'] else 'noise_seed'
    c = comfy.find_server(url)
    client = uuid.uuid4().hex
    keep_awake(True)
    log_path = os.path.join(iss.panels_dir, 'takes.json')
    os.makedirs(iss.panels_dir, exist_ok=True)
    log = json.load(open(log_path, encoding='utf-8')) if os.path.exists(log_path) else {}
    ok = True
    try:
        for j, (p, take) in zip(jobs, want):
            j['seed'] = iss.seed(p['id'], take)
            j['workflow'][m['seed']]['inputs'][seed_key] = j['seed']
            j['take'] = take
            j['prompt_id'] = c.post_json('/prompt', {'prompt': j['workflow'], 'client_id': client})['prompt_id']
        print(f'Queued {len(jobs)} image(s): ' + ', '.join(f"{j['name']} take {j['take']}" for j in jobs), flush=True)
        started = time.time()
        pending = list(jobs)
        deadline = time.time() + timeout_each * len(jobs)
        while pending and time.time() < deadline:
            for j in list(pending):
                try:
                    entry = c.get_json(f"/history/{j['prompt_id']}").get(j['prompt_id'])
                except Exception as e:   # ComfyUI busy or a network blip: try again shortly
                    print(f"(ComfyUI didn't answer: {e}; retrying)", flush=True)
                    time.sleep(10)
                    break
                if not entry:
                    continue
                pending.remove(j)
                imgs = [img for out in (entry.get('outputs') or {}).values() for img in out.get('images', [])
                        if img.get('type') == 'output']
                if not imgs:
                    ok = False
                    print(f"! {j['name']} failed: {json.dumps((entry.get('status') or {}).get('messages', []))[:400]}", flush=True)
                    continue
                dest = os.path.join(iss.panels_dir, j['name'], f"take-{j['take']:02d}.png")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                for attempt in range(5):
                    try:
                        c.download(imgs[0]['filename'], imgs[0].get('subfolder', ''), imgs[0]['type'], dest)
                        break
                    except Exception as e:
                        print(f"(download of {j['name']} failed: {e}; retrying)", flush=True)
                        time.sleep(10)
                log.setdefault(j['name'], {})[str(j['take'])] = {'seed': j['seed'], 'prompt': j['prompt'],
                                                                 'made': time.strftime('%Y-%m-%d %H:%M')}
                json.dump(log, open(log_path, 'w', encoding='utf-8'), indent=1)
                done = len(jobs) - len(pending)
                eta = (time.time() - started) / done * len(pending)
                print(f"Done {j['name']} take {j['take']} ({done}/{len(jobs)}, about {eta / 60:.0f} min left)", flush=True)
            if pending:
                time.sleep(2)
        if pending:
            ok = False
            print('Timed out waiting for: ' + ', '.join(j['name'] for j in pending))
    finally:
        keep_awake(False)
    return ok


HEADROOM = ("Compose the shot so the top fifth of the frame is plain background (sky, wall, ceiling or darkness) "
            "with no faces, heads or hands in it, leaving room for speech balloons; keep every face below that band.")


def sheet_text(iss, cast, ids):
    return '; '.join(f"Picture {n + 1} is the reference sheet of {cast.get(r, r.replace('_', ' '))}" for n, r in enumerate(ids))


def generate_qwen(iss, url=None, only=None, extra=1, limit=None):
    """Paint panels with Qwen-Image-Edit-2511, attaching the sheets of who (and where) is in each
    panel (refs / refs.json), so faces, costumes and props stay the same from panel to panel."""
    sys.path.insert(0, HERE)
    import comfy
    import pipeline
    import types
    want = plan_generation(iss, only, extra)
    if limit:
        want = want[:limit]
    if not want:
        print('All panels have art. Nothing to paint.')
        return True
    cast = {}
    cf = iss.path(iss.d.get('cast_file', '../_cast/cast.json'))
    if cf and os.path.exists(cf):
        cast = json.load(open(cf, encoding='utf-8'))
    c = comfy.find_server(url)
    run = types.SimpleNamespace(cfg={'edit_model': 'qwen', 'palette_lock_references': False, 'game': iss.slug,
                                     'job_timeout': 900}, out=os.path.join(iss.panels_dir, '_work'), server=c,
                                log=lambda m: print(time.strftime('%H:%M:%S'), m, flush=True))
    log_path = os.path.join(iss.panels_dir, 'takes.json')
    os.makedirs(iss.panels_dir, exist_ok=True)
    log = json.load(open(log_path, encoding='utf-8')) if os.path.exists(log_path) else {}
    keep_awake(True)
    started, ok = time.time(), True
    try:
        for n, (p, take) in enumerate(want, 1):
            refs = auto_refs(iss, p)
            people = [r for r in refs if not str(r).startswith('place_') and sheet_path(iss, r)]
            places = [r for r in refs if str(r).startswith('place_') and sheet_path(iss, r)] \
                if iss.d.get('sheet_places', False) else []
            ids = (people + places)[:3]
            text = ''
            if ids:
                text = (sheet_text(iss, cast, ids) + '. Draw one single comic book panel, a scene, not a reference sheet: '
                        'each person in it must look exactly like their reference sheet (same face, hair, scars, build, '
                        'clothes and props); if a picture shows a place, use it for the setting. ')
            text += iss.prompt(p)
            if p.get('say') or p.get('caption'):
                text += ' ' + HEADROOM
            text += ' No text, no letters, no speech balloons, no captions, no panel borders, one panel only.'
            w, h = iss.size(p)
            k = max(1, (w * h / 1.15e6) ** .5)
            w, h = int(w / k) // 16 * 16, int(h / k) // 16 * 16
            seed = iss.seed(p['id'], take)
            dest = os.path.join(iss.panels_dir, p['id'], f'take-{take:02d}.png')
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            t0 = time.time()
            try:
                wf = pipeline.edit_prompt_qwen(run, text, [sheet_path(iss, r) for r in ids], w, h, seed, f"{p['id']}_t{take}")
                pid = c.post_json('/prompt', {'prompt': wf, 'client_id': uuid.uuid4().hex})['prompt_id']
                pipeline.wait_image(run, pid, dest)
            except Exception as e:
                ok = False
                print(f"! {p['id']} take {take} failed: {e}", flush=True)
                continue
            log.setdefault(p['id'], {})[str(take)] = {'seed': seed, 'prompt': text, 'sheets': ids,
                                                     'model': 'qwen-image-edit-2511', 'made': time.strftime('%Y-%m-%d %H:%M')}
            json.dump(log, open(log_path, 'w', encoding='utf-8'), indent=1)
            eta = (time.time() - started) / n * (len(want) - n)
            print(f"Done {p['id']} take {take} with {', '.join(ids) or 'no sheets'} in {time.time() - t0:.0f} s "
                  f"({n}/{len(want)}, about {eta / 60:.0f} min left)", flush=True)
    finally:
        keep_awake(False)
    return ok


# ======================================================================== lettering
def tail_shapes(cx, cy, rx, ry, tx, ty, half=22):
    """A balloon tail from an ellipse (centre cx, cy; radii rx, ry) to a tip anywhere: the tail polygon,
    and a white patch that hides the balloon's outline where the tail joins. ([], []) if the tip is inside."""
    a = math.atan2(ty - cy, tx - cx)
    ca, sa = math.cos(a), math.sin(a)
    r = 1 / math.sqrt((ca / rx) ** 2 + (sa / ry) ** 2)       # centre to edge, towards the tip
    dist = math.hypot(tx - cx, ty - cy)
    if dist < r + 8:
        return [], []
    nx, ny = -sa, ca
    bx, by = cx + ca * r * .75, cy + sa * r * .75
    tail = [(bx + nx * half, by + ny * half), (bx - nx * half, by - ny * half), (tx, ty)]
    at_edge = half * (1 - (r * .25) / max(1.0, dist - r * .75))   # half-width of the tail where it crosses the edge
    we, wi = max(3.0, at_edge - 5), half - 6
    c0x, c0y, c1x, c1y = cx + ca * r * .55, cy + sa * r * .55, cx + ca * (r + 3), cy + sa * (r + 3)
    cover = [(c0x + nx * wi, c0y + ny * wi), (c0x - nx * wi, c0y - ny * wi), (c1x - nx * we, c1y - ny * we), (c1x + nx * we, c1y + ny * we)]
    return tail, cover


class Book:
    def __init__(self, iss):
        self.iss, self.d = iss, iss.d
        fonts = iss.d.get('fonts') or {}
        self.f_text = iss.path(fonts.get('text', 'fonts/ComicNeue-Bold.ttf'))
        self.f_sfx = iss.path(fonts.get('display', 'fonts/Bangers-Regular.ttf'))
        self.warnings = []
        self.link = None
        self.cur_page = None     # the page record being filled for out/layout.json
        lp = iss.path(iss.d.get('logo')) if iss.d.get('logo') else None
        self.logo = Image.open(lp).convert('RGBA') if lp and os.path.exists(lp) else None

    def font(self, size, display=False):
        return ImageFont.truetype(self.f_sfx if display else self.f_text, int(size))

    def art(self, p):
        path = self.iss.art_path(p)
        if not path:
            self.warnings.append(f"{p['id']}: no art yet (grey placeholder used)")
            im = Image.new('RGB', (1024, 1024), '#555')
            ImageDraw.Draw(im).text((40, 40), p['id'], font=self.font(90, True), fill='white')
            return im
        return Image.open(path).convert('RGB')

    @staticmethod
    def wrap(text, ft, width):
        lines, line = [], ''
        for w_ in text.upper().split():
            n = (line + ' ' + w_).strip()
            if ft.getlength(n) > width and line:
                lines.append(line); line = w_
            else:
                line = n
        return lines + ([line] if line else [])

    def caption_box(self, d, lines, ft, x, y, pad, lh):
        tw = max(ft.getlength(l) for l in lines) + 2 * pad
        bh = len(lines) * lh + int(pad * 1.2)
        d.rectangle((x, y, x + tw, y + bh), fill=BONE, outline='black', width=4)
        ty = y + int(pad * .6)
        for l in lines:
            d.text((x + pad, ty), l, font=ft, fill='black'); ty += lh
        return bh

    @staticmethod
    def importance(im, box, step=8):
        """A coarse map of what lettering must not cover: faces (skin tones, weighted most) and busy
        detail (edges). Returns (map, step) with map[y][x] in 0..1 for step-pixel cells of the box."""
        import numpy as np
        x0, y0, x1, y1 = box
        a = np.asarray(im.crop(box).convert('RGB').resize((max(1, (x1 - x0) // step), max(1, (y1 - y0) // step)),
                                                           Image.BILINEAR)).astype('float32') / 255
        r, g, b = a[..., 0], a[..., 1], a[..., 2]
        mx, mn = a.max(-1), a.min(-1)
        sat = (mx - mn) / (mx + 1e-6)
        skin = ((r > g) & (g > b) & (r - b > .08) & (sat > .18) & (sat < .68) & (mx > .3) & (mx < .97)
                & (r - g < .32)).astype('float32')        # warm, mid-saturation, not fire-bright
        lum = .3 * r + .59 * g + .11 * b
        gy, gx = np.abs(np.diff(lum, axis=0, prepend=lum[:1])), np.abs(np.diff(lum, axis=1, prepend=lum[:, :1]))
        edge = np.clip((gx + gy) * 4, 0, 1)
        # blur a little so a balloon edge near a face still counts
        k = np.ones((3, 3), 'float32') / 9
        pad = np.pad(skin, 1, mode='edge')
        skin = sum(pad[i:i + skin.shape[0], j:j + skin.shape[1]] * k[i, j] for i in range(3) for j in range(3))
        m = np.clip(skin * .5 + edge * .3, 0, 1)
        faces = Book.faces(im.crop(box))
        for fx, fy, fw, fh in faces:     # each face, grown to take in hair, hat and chin
            gx0, gy0 = int((fx - fw * .45) / step), int((fy - fh * .6) / step)
            gx1, gy1 = int((fx + fw * 1.45) / step) + 1, int((fy + fh * 1.35) / step) + 1
            m[max(0, gy0):gy1, max(0, gx0):gx1] = np.maximum(m[max(0, gy0):gy1, max(0, gx0):gx1], 1.0)
        return m, step

    _face_net = None

    @staticmethod
    def faces(art):
        """Face boxes (x, y, w, h) in the art, from OpenCV's YuNet if OpenCV and the model
        (comics/_models/face_detection_yunet.onnx) are there; else none."""
        try:
            import cv2
            import numpy as np
        except ImportError:
            return []
        model = os.path.join(HERE, 'comics', '_models', 'face_detection_yunet.onnx')
        if not os.path.exists(model):
            return []
        a = cv2.cvtColor(np.asarray(art.convert('RGB')), cv2.COLOR_RGB2BGR)
        h, w = a.shape[:2]
        k = 960 / max(w, h)
        small = cv2.resize(a, (int(w * k), int(h * k)))
        try:
            det = cv2.FaceDetectorYN.create(model, '', (small.shape[1], small.shape[0]), 0.55, 0.3, 50)
            _, found = det.detect(small)
        except Exception:
            return []
        return [] if found is None else [tuple(float(v) / k for v in f[:4]) for f in found]

    def clear_spot(self, imp, box, row, y, rh, pad):
        """Shift a row of balloons (down and/or sideways, keeping its order) to the spot that covers
        the least face and detail, preferring to stay near where it was asked for."""
        import numpy as np
        m, step = imp
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        best = None
        for dy in [0, .04, .08, .12, .17, .23, .30, .38, .46]:
            for dx in [0, -.06, .06, -.12, .12, -.2, .2, -.3, .3, -.4, .4]:
                ox, oy = dx * w, dy * h
                if y + oy + rh > y0 + h * .9:
                    continue
                lo = row[0][2] + ox
                hi = row[-1][2] + row[-1][3] + ox
                if lo < x0 + pad * .5 or hi > x1 - pad * .5:
                    continue
                cost = 0.0
                for kind, wl, bx, bw, bh, cx in row:
                    by = y + oy + (rh - bh) / 2
                    cx0, cy0 = int((bx + ox - x0) / step), int((by - y0) / step)
                    cx1, cy1 = int((bx + ox + bw - x0) / step), int((by + bh - y0) / step)
                    cell = m[max(0, cy0):max(1, cy1), max(0, cx0):max(1, cx1)]
                    if cell.size:
                        cost += float(cell.mean()) * bw * bh / (w * h)
                cost += .004 * abs(dx) + .006 * dy         # stay close to the scripted spot
                if best is None or cost < best[0]:
                    best = (cost, ox, oy)
        return (best[1], best[2]) if best else (0, 0)

    def balloon_size(self, kind, text, ft, lh, pad, maxw):
        if kind == 'radio':
            wl = self.wrap(text, ft, maxw - 2 * pad)
            return wl, max(ft.getlength(l) for l in wl) + 2.4 * pad, len(wl) * lh + 1.6 * pad
        wl = self.wrap(text, ft, maxw * .72)
        bw, bh = max(ft.getlength(l) for l in wl) / .72 + pad, len(wl) * lh / .70 + pad
        if kind == 'shout':
            bw, bh = bw * 1.12, bh * 1.15
        return wl, bw, bh

    def letter(self, im, p, box):
        """Captions, balloons and sound effects. Each one has an id (cap, b<row>_<n>, sfx, or an extra's
        own id) that edits.json can move, resize, re-aim, re-word or hide; everything else is placed
        automatically. Where each one lands is recorded for out/layout.json."""
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        pid = p['id']
        ed = lambda k: self.iss.edits['items'].get(f'{pid}/{k}') or {}
        at_px = lambda e: (x0 + float(e['x']) * w, y0 + float(e['y']) * h)
        rec = (self.cur_panel or {}).setdefault('items', []) if getattr(self, 'cur_panel', None) is not None else []
        imp = self.importance(im, box) if self.iss.d.get('smart_balloons', True) else None
        if imp is not None and getattr(self, 'cur_panel', None) is not None:
            self.cur_panel['faces'] = [[round(x0 + fx), round(y0 + fy), round(fw), round(fh)]
                                       for fx, fy, fw, fh in self.faces(im.crop(box))]
        d = ImageDraw.Draw(im)
        ft = self.font(self.d.get('text_size', 40))
        lh, pad = int(ft.size * 1.14), 26
        y = y0 + pad
        # ---- captions: one box
        caps = [str(c) for c in as_list(p.get('caption'))]
        ce = ed('cap')
        if 'text' in ce:
            caps = [c for c in str(ce['text']).split('\n') if c.strip()]
        cw = float(ce['wrap']) * w if ce.get('wrap') else int(w * (.62 if w > 1200 else .86))
        cap_lines = [l for c in caps for l in self.wrap(c, ft, cw - 2 * pad)]
        if cap_lines:
            tw = max(ft.getlength(l) for l in cap_lines) + 2 * pad
            bh = len(cap_lines) * lh + int(pad * 1.2)
            if 'x' in ce:
                cx_, cy_ = at_px(ce)
            elif p.get('caption_at', 'top') == 'bottom':
                cx_, cy_ = x0 + pad, y1 - pad - bh
            else:
                cx_, cy_ = x0 + pad, y
                if not ce.get('hide'):
                    y += bh + int(pad * .8)
            if not ce.get('hide'):
                self.caption_box(d, cap_lines, ft, cx_, cy_, pad, lh)
            rec.append({'id': 'cap', 'type': 'caption', 'text': '\n'.join(caps), 'lines': cap_lines,
                        'x': cx_, 'y': cy_, 'w': tw, 'h': bh, 'wrap': cw, 'hide': bool(ce.get('hide')), 'edited': bool(ce)})
        # ---- balloons, row by row
        for r, row in enumerate(as_list(p.get('say'))):
            lines = [parse_line(s) for s in (row if isinstance(row, list) else [row])]
            n = len(lines)
            slot = (w - (n + 1) * pad) / n
            placed = []
            for i, (who, at, kind, text) in enumerate(lines):
                e = ed(f'b{r}_{i}')
                text = ' '.join(str(e.get('text', text)).split()) or text
                kind = e.get('kind', kind)
                maxw = float(e['wrap']) * w if e.get('wrap') else min(slot, w * .62)
                wl, bw, bh = self.balloon_size(kind, text, ft, lh, pad, maxw)
                cx = x0 + w * (at if at is not None else (i + .5) / n)
                if at is None and n > 1:
                    bx = x0 + pad + i * (slot + pad) + (slot - bw) / 2
                else:
                    bx = cx - bw / 2
                bx = max(x0 + pad, min(x1 - pad - bw, bx))
                autos = [q for q in placed if not q[7]]
                if autos and 'x' not in e:  # never overlap the balloon before it in the row (reading order)
                    bx = max(bx, autos[-1][2] + autos[-1][3] + pad * .5)
                placed.append([kind, wl, bx, bw, bh, cx, (f'b{r}_{i}', who, text, maxw, e), 'x' in e])
            autos = [q for q in placed if not q[7]]
            if autos:
                over = autos[-1][2] + autos[-1][3] - (x1 - pad)
                if over > 0:  # pushed off the right edge: slide the row back left
                    shift = min(over, autos[0][2] - (x0 + pad))
                    for q in autos:
                        q[2] -= shift
            rh = max(q[4] for q in placed)
            ox, oy = (self.clear_spot(imp, box, [q[:6] for q in autos], y, max(q[4] for q in autos), pad)
                      if imp is not None and autos else (0, 0))
            y += oy
            for kind, wl, bx, bw, bh, cx, (iid, who, text, maxw, e), moved in placed:
                bx, by = at_px(e) if moved else (bx + ox, y + (rh - bh) / 2)
                tip = (x0 + float(e['tip'][0]) * w, y0 + float(e['tip'][1]) * h) if e.get('tip') else None
                tip_y = min(y1 - pad, (by + bh if moved else y + rh) + h * .10)
                tip = self.balloon(d, kind, wl, ft, lh, pad, bx, by, bw, bh, cx, tip_y, x0, x1,
                                   tip=tip, draw=not e.get('hide'))
                rec.append({'id': iid, 'type': 'balloon', 'kind': kind, 'who': who, 'text': text, 'lines': wl,
                            'x': bx, 'y': by, 'w': bw, 'h': bh, 'tip': list(tip), 'tip_set': bool(e.get('tip')), 'cx': cx,
                            'wrap': maxw, 'hide': bool(e.get('hide')), 'edited': bool(e)})
            if autos:
                y += rh + pad * .8
        # ---- balloons added in the studio
        for e in self.iss.edits['extra'].get(pid) or []:
            kind, text = e.get('kind', 'talk'), ' '.join(str(e.get('text', '')).split())
            if not text:
                continue
            maxw = float(e.get('wrap') or .4) * w
            wl, bw, bh = self.balloon_size(kind, text, ft, lh, pad, maxw)
            bx, by = at_px(e)
            tip = (x0 + float(e['tip'][0]) * w, y0 + float(e['tip'][1]) * h) if e.get('tip') else None
            tip = self.balloon(d, kind, wl, ft, lh, pad, bx, by, bw, bh, bx + bw / 2, by + bh + h * .1, x0, x1,
                               tip=tip, draw=not e.get('hide'))
            rec.append({'id': e.get('id', 'x'), 'type': 'balloon', 'kind': kind, 'who': '', 'text': text, 'lines': wl,
                        'x': bx, 'y': by, 'w': bw, 'h': bh, 'tip': list(tip), 'tip_set': bool(e.get('tip')), 'cx': bx + bw / 2,
                        'wrap': maxw, 'hide': bool(e.get('hide')), 'edited': True, 'extra': True})
        if y - y0 > h * .6:
            self.warnings.append(f"{pid}: lettering covers {100 * (y - y0) / h:.0f}% of the panel; cut words or give it a bigger panel")
        if p.get('sfx') or ed('sfx').get('text'):
            se = ed('sfx')
            r_ = self.sfx(im, str(se.get('text', p.get('sfx') or '')), box, p.get('sfx_at', 'br'),
                          se.get('color', p.get('sfx_color', FIRE)), se)
            rec.append(dict(r_, id='sfx', type='sfx', hide=bool(se.get('hide')), edited=bool(se)))

    def balloon(self, d, kind, lines, ft, lh, pad, bx, by, bw, bh, cx, tip_y, x0, x1, tip=None, draw=True):
        """Draw one balloon; returns where its tail points. tip=(x, y) aims the tail there instead."""
        bcx = bx + bw / 2
        tipx = max(x0 + pad, min(x1 - pad, cx, bx + bw * .7), bx + bw * .3)  # aim at the speaker, never far off the balloon
        if tip:
            tipx, tip_y = tip
        if kind == 'radio' and not tip:
            tipx, tip_y = bx + bw * .75 + 4, by + bh + 62
        if not draw:
            return tipx, tip_y
        if kind == 'radio' and tip:     # a radio balloon re-aimed in the studio: a zigzag towards the tip
            mx, my = bx + bw / 2, by + bh / 2
            ang = math.atan2(tip_y - my, tipx - mx)
            nx, ny = -math.sin(ang), math.cos(ang)
            pts = []
            for k in range(6):
                t_ = k / 5
                px, py = mx + (tipx - mx) * t_, my + (tip_y - my) * t_
                s = (14 if k % 2 else -14) * (1 - t_ * .6)
                pts.append((px + nx * s, py + ny * s))
            d.line(pts, fill='black', width=13, joint='curve'); d.line(pts, fill='white', width=6, joint='curve')
            d.rectangle((bx, by, bx + bw, by + bh), fill='white', outline='black', width=4)
            ty = by + .8 * pad
            for l in lines:
                d.text((bx + 1.2 * pad, ty), l, font=ft, fill='black'); ty += lh
            return tipx, tip_y
        if kind == 'radio':
            tx = bx + bw * .75
            zig = [(tx - 14, by + bh - 4), (tx + 14, by + bh - 4), (tx + 2, by + bh + 26), (tx + 24, by + bh + 22),
                   (tx + 4, by + bh + 62), (tx - 6, by + bh + 30), (tx - 24, by + bh + 34)]
            d.polygon(zig, fill='white', outline='black', width=4)
            d.rectangle((bx, by, bx + bw, by + bh), fill='white', outline='black', width=4)
            d.rectangle((tx - 12, by + bh - 6, tx + 12, by + bh - 1), fill='white')
            ty = by + .8 * pad
            for l in lines:
                d.text((bx + 1.2 * pad, ty), l, font=ft, fill='black'); ty += lh
            return tipx, tip_y
        if kind == 'thought':
            for k, r in enumerate((22, 15, 10)):
                t = (k + 1) / 4
                px, py = bcx + (tipx - bcx) * t, by + bh + (tip_y - by - bh) * t
                d.ellipse((px - r, py - r, px + r, py + r), fill='white', outline='black', width=4)
            for k in range(14):  # scalloped edge
                a = 2 * math.pi * k / 14
                ex, ey = bcx + bw / 2 * .92 * math.cos(a), by + bh / 2 + bh / 2 * .88 * math.sin(a)
                r = bh * .22
                d.ellipse((ex - r, ey - r, ex + r, ey + r), fill='white', outline='black', width=4)
            d.ellipse((bx + 10, by + 10, bx + bw - 10, by + bh - 10), fill='white')
        elif tip:   # re-aimed in the studio: the tail leaves the balloon on the side facing the tip
            tail, cover = tail_shapes(bcx, by + bh / 2, bw / 2, bh / 2, tipx, tip_y)
            if tail:
                d.polygon(tail, fill='white', outline='black', width=4)
            self.body(d, kind, bx, by, bw, bh, bcx)
            if cover:
                d.polygon(cover, fill='white')
        else:
            tail = [(bcx - 22, by + bh - 14), (bcx + 22, by + bh - 14), (tipx, tip_y)]
            d.polygon(tail, fill='white', outline='black', width=4)
            if kind == 'shout':
                pts = []
                for k in range(36):
                    a = 2 * math.pi * k / 36
                    r = 1.0 if k % 2 == 0 else .86
                    pts.append((bcx + bw / 2 * r * math.cos(a), by + bh / 2 + bh / 2 * r * math.sin(a)))
                d.polygon(pts, fill='white', outline='black', width=4)
            else:
                d.ellipse((bx, by, bx + bw, by + bh), fill='white', outline='black', width=4)
            d.polygon([(bcx - 18, by + bh - 18), (bcx + 18, by + bh - 18), (bcx, by + bh - 2)], fill='white')
        ty = by + (bh - len(lines) * lh) / 2 - 2
        for l in lines:
            d.text((bcx - ft.getlength(l) / 2, ty), l, font=ft, fill='black'); ty += lh
        return tipx, tip_y

    @staticmethod
    def body(d, kind, bx, by, bw, bh, bcx):
        if kind == 'shout':
            pts = []
            for k in range(36):
                a = 2 * math.pi * k / 36
                r = 1.0 if k % 2 == 0 else .86
                pts.append((bcx + bw / 2 * r * math.cos(a), by + bh / 2 + bh / 2 * r * math.sin(a)))
            d.polygon(pts, fill='white', outline='black', width=4)
        else:
            d.ellipse((bx, by, bx + bw, by + bh), fill='white', outline='black', width=4)

    def sfx(self, im, s, box, at, color, e=None):
        """A sound effect; e (from edits.json) can set its centre x, y (fractions of the panel), size, angle."""
        e = e or {}
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        if e.get('size'):
            sf = self.font(float(e['size']), True)
        else:
            sf = self.font(min(170, h * .16), True)
            while sf.getlength(s) > w * .7 and sf.size > 40:
                sf = self.font(sf.size - 6, True)
        angle = float(e['angle']) if 'angle' in e else (8 if 'r' in at else -8)
        layer = Image.new('RGBA', (int(sf.getlength(s) + 60), sf.size + 60), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((30, 20), s, font=sf, fill=color, stroke_width=7, stroke_fill='black')
        layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
        if 'x' in e:
            px, py = x0 + float(e['x']) * w - layer.width / 2, y0 + float(e['y']) * h - layer.height / 2
        else:
            px = x1 - layer.width - 20 if 'r' in at else x0 + 20 if 'l' in at else (x0 + x1 - layer.width) // 2
            py = y1 - layer.height - 10 if 'b' in at else y0 + 20 if 't' in at else (y0 + y1 - layer.height) // 2
        if not e.get('hide'):
            im.paste(layer, (int(px), int(py)), layer)
        return {'text': s, 'x': px, 'y': py, 'w': layer.width, 'h': layer.height, 'size': sf.size, 'angle': angle, 'color': color}

    @staticmethod
    def fit(art, size, focus, zoom=1.0):
        """Like ImageOps.fit (crop to the box's shape, centred on focus), plus zoom >= 1 to crop tighter."""
        tw, th = size
        aw, ah = art.size
        s = max(tw / aw, th / ah) * max(1.0, float(zoom))
        cw, ch = tw / s, th / s
        cx0, cy0 = (aw - cw) * min(1, max(0, focus[0])), (ah - ch) * min(1, max(0, focus[1]))
        return art.resize((tw, th), Image.LANCZOS, box=(cx0, cy0, cx0 + cw, cy0 + ch))

    def panel(self, im, p, box, border=True):
        x0, y0, x1, y1 = map(int, box)
        pe = self.iss.pedit(p['id'])
        fx, fy = (pe.get('focus') or p.get('focus') or (.5, .42))[:2]
        zoom = float(pe.get('zoom') or p.get('zoom') or 1)
        art = self.art(p)
        im.paste(self.fit(art, (x1 - x0, y1 - y0), (fx, fy), zoom), (x0, y0))
        self.cur_panel = None
        if self.cur_page is not None:
            rel = lambda f: os.path.relpath(f, self.iss.dir).replace(os.sep, '/') if f else None
            use = self.iss.art_path(p)
            self.cur_panel = {'id': p['id'], 'box': [x0, y0, x1, y1], 'bleed': bool(p['_bleed']), 'border': border,
                              'art': rel(use), 'art_size': list(art.size), 'focus': [fx, fy], 'zoom': zoom,
                              'takes': [rel(f) for f in self.iss.takes(p['id'])],
                              'pick': int(re.search(r'take-(\d+)', use).group(1)) if use else None,
                              'shape': self.iss.shape(p), 'prompt': self.iss.prompt(p),
                              'direction': pe.get('direction', ''), 'avoid': pe.get('avoid', ''),
                              'prompt_edited': bool(pe.get('prompt')), 'refs': auto_refs(self.iss, p), 'items': []}
            self.cur_page['panels'].append(self.cur_panel)
        self.letter(im, p, (x0, y0, x1, y1))
        self.cur_panel = None
        if border:
            ImageDraw.Draw(im).rectangle((x0, y0, x1 - 1, y1 - 1), outline='black', width=BORDER)

    # ==================================================================== pages
    def page(self, n, page, panels):
        im = Image.new('RGB', (W, H), 'white')
        for p in panels:
            if p['_bleed']:
                self.panel(im, p, p['_box'], border=False)
            else:
                if any(q['_bleed'] for q in panels):   # an inset over a splash gets a white frame
                    x0, y0, x1, y1 = p['_box']
                    ImageDraw.Draw(im).rectangle((x0 - 14, y0 - 14, x1 + 14, y1 + 14), fill='white')
                self.panel(im, p, p['_box'])
        if not any(q['_bleed'] for q in panels):
            ft = self.font(30)
            s = f"{self.iss.series} #{self.iss.number}  /  {self.iss.title}  /  {n}"
            ImageDraw.Draw(im).text(((W - ft.getlength(s)) / 2, H - 112), s, font=ft, fill=NIGHT)
        return im

    # ==================================================================== covers
    def burst(self, d, cx, cy, r, fill=YELLOW, spikes=16):
        rnd = random.Random(7)
        pts = []
        for i in range(spikes * 2):
            a = math.pi * i / spikes - math.pi / 2
            rr = r if i % 2 == 0 else r * (.68 + .06 * rnd.random())
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=fill, outline='black', width=8)

    def burst_text(self, d, lines, cx, cy, r, color):
        lines = as_list(lines)
        size = r * .36
        f = self.font(size, True)
        while max(f.getlength(t) for t in lines) > r * 1.3 and f.size > 30:
            f = self.font(f.size - 4, True)
        step = f.size * .95
        top = cy - step * len(lines) / 2 - f.size * .08
        for i, t in enumerate(lines):
            d.text((cx - f.getlength(t) / 2, top + i * step), t, font=f, fill=color,
                   stroke_width=3 if color != 'black' else 0, stroke_fill='black')

    def masthead(self, im, x0, x1, y):
        if self.logo is not None:
            lw = min(self.d.get('logo_width', 1500), x1 - x0)
            lh = int(self.logo.height * lw / self.logo.width)
            logo = self.logo.resize((lw, lh), Image.NEAREST if self.d.get('logo_pixel_art', True) else Image.LANCZOS)
            lx = x0 + (x1 - x0 - lw) // 2
            shadow = Image.new('RGBA', logo.size, (0, 0, 0, 200)); shadow.putalpha(logo.getchannel('A'))
            im.paste(shadow, (lx + 16, y + 16), shadow)
            im.paste(logo, (lx, y), logo)
            return y + lh
        f = self.font(330, True)
        while f.getlength(self.iss.series) > x1 - x0 and f.size > 80:
            f = self.font(f.size - 10, True)
        d = ImageDraw.Draw(im)
        tx = x0 + (x1 - x0 - f.getlength(self.iss.series)) / 2
        d.text((tx + 14, y + 14), self.iss.series, font=f, fill='black')
        d.text((tx, y), self.iss.series, font=f, fill=BONE, stroke_width=10, stroke_fill='black')
        return y + f.size

    # ------------------------------------------------------------- corner box
    def corner_who(self, cv):
        """Whose head goes in the corner box: cover `corner` or issue `corner` (a cast key), else
        whoever with a face card appears in the most panels."""
        want = cv.get('corner') or self.d.get('corner')
        keys = [want] if want else []
        if not want:
            count = {}
            for p in self.iss.panels.values():
                for w in as_list(p.get('cast')):
                    count[str(w)] = count.get(str(w), 0) + 1
            keys = sorted(count, key=lambda k: -count[k])
        for k in keys:
            card = self.card_path(k)
            if card:
                return card
        return None

    def card_path(self, who):
        sid = sheet_id_for(self.iss, who)
        sd = self.iss.path(self.d.get('sheets_dir', '../_cast/sheets')) if sid else None
        if not sd:
            return None
        p = os.path.join(os.path.dirname(sd), 'cards', sid + '.png')
        return p if os.path.exists(p) else None

    @staticmethod
    def cut_backdrop(im, tol=34):
        """A face card's plain backdrop made transparent: flood from the edges over pixels close
        to the corner colour, so the portrait sits on the corner box's own backdrop."""
        im = im.convert('RGB')
        w, h = im.size
        im = im.crop((0, 0, w, int(h * .93)))          # the card's bottom edge can catch the next view
        w, h = im.size
        key = (255, 0, 255)
        flood = im.copy()
        for x, y in [(0, 0), (w - 1, 0), (0, h // 2), (w - 1, h // 2), (w // 2, 0), (0, h - 1), (w - 1, h - 1)]:
            if flood.getpixel((x, y)) != key:
                ImageDraw.floodfill(flood, (x, y), key, thresh=tol)
        mask = Image.eval(ImageChops.difference(flood, Image.new('RGB', (w, h), key)).convert('L'),
                          lambda v: 0 if v < 8 else 255).filter(ImageFilter.MinFilter(3))
        # keep only the figure joined to the face: neighbouring views on the sheet can poke into the card
        seed = next(((x, y) for r in range(0, w // 3, 4) for x, y in [(w // 2 + r, int(h * .4)), (w // 2 - r, int(h * .4))]
                     if 0 <= x < w and mask.getpixel((x, y)) == 255), None)
        if seed:
            ImageDraw.floodfill(mask, seed, 128, thresh=0)
            mask = Image.eval(mask, lambda v: 255 if v == 128 else 0)
        mask = mask.filter(ImageFilter.GaussianBlur(1.2))
        out = im.convert('RGBA')
        out.putalpha(mask)
        return out

    @staticmethod
    def halftone(size, color, step=16):
        """A light tint of the colour with a dot screen that grows toward the bottom."""
        w, h = size
        c = ImageColor.getrgb(color)
        bg = Image.new('RGB', (w, h), tuple(int(v * .35 + 255 * .65) for v in c))
        d = ImageDraw.Draw(bg)
        dot = tuple(int(v * .75 + 255 * .25) for v in c)
        for j, y in enumerate(range(0, h + step, step)):
            r = 1.5 + 4.5 * y / max(1, h)
            for x in range((j % 2) * step // 2, w + step, step):
                d.ellipse((x - r, y - r, x + r, y + r), fill=dot)
        return bg

    def corner_box(self, im, cv):
        """The 1990s corner box: publisher bar with an emblem, the lead character's head on a
        halftone backdrop, then the issue number, month and price. Returns its right edge."""
        color = cv.get('corner_color', BLOOD)
        bx0, by0, bw = 70, 70, 360
        bar, pic, strip = 78, 330, 150
        bx1 = bx0 + bw
        d = ImageDraw.Draw(im)
        card = None if cv.get('corner_face') else self.corner_who(cv)
        has_pic = bool(card or (cv.get('corner_face') in self.iss.panels))
        pic = pic if has_pic else 0
        by1 = by0 + bar + pic + strip
        # hard drop shadow, as printed boxes had
        sh = Image.new('L', im.size, 0)
        ImageDraw.Draw(sh).rectangle((bx0 + 14, by0 + 14, bx1 + 14, by1 + 14), fill=150)
        im.paste(Image.new('RGB', im.size, 'black'), (0, 0), sh)
        d = ImageDraw.Draw(im)
        # the picture
        py0 = by0 + bar
        if has_pic:
            im.paste(self.halftone((bw, pic), color), (bx0, py0))
            if card:
                head = self.cut_backdrop(Image.open(card))
                hw = int(bw * .98)
                hh = int(head.height * hw / head.width)
                head = head.resize((hw, hh), Image.LANCZOS)
                top = py0 + pic - hh
                if top > py0:                       # short card: keep the head near the top
                    top = py0 + 6
                crop = head.crop((0, max(0, py0 - top), hw, max(0, py0 - top) + pic))
                im.paste(crop, (bx0 + (bw - hw) // 2, max(py0, top)), crop)
            else:
                head = ImageOps.fit(self.art(self.iss.panels[cv['corner_face']]), (bw, pic), Image.LANCZOS,
                                    centering=tuple((cv.get('corner_focus') or (.5, .3))[:2]))
                im.paste(head, (bx0, py0))
            d = ImageDraw.Draw(im)
        # publisher bar: emblem + name
        d.rectangle((bx0, by0, bx1, by0 + bar), fill=color)
        pub = str(self.d.get('publisher', 'COMICS')).upper()
        initials = str(cv.get('corner_initials') or ''.join(w[0] for w in pub.split()[:3]))
        er = bar // 2 - 9
        ex, ey = bx0 + 12 + er, by0 + bar // 2
        d.ellipse((ex - er, ey - er, ex + er, ey + er), fill='black', outline=BONE, width=4)
        ef = self.font(er * 1.05, True)
        while ef.getlength(initials) > er * 1.6 and ef.size > 12:
            ef = self.font(ef.size - 2, True)
        d.text((ex, ey + 1), initials, font=ef, fill=YELLOW, anchor='mm')
        nx0 = ex + er + 10
        pf = self.font(48, True)
        words = pub.split()
        lines = [pub]
        if pf.getlength(pub) > bx1 - nx0 - 10 and len(words) > 1:     # two tight lines beat tiny type
            pf = self.font(34, True)
            cut = min(range(1, len(words)), key=lambda c: max(pf.getlength(' '.join(words[:c])),
                                                                pf.getlength(' '.join(words[c:]))))
            lines = [' '.join(words[:cut]), ' '.join(words[cut:])]
            pf = self.font(34, True)
        while max(pf.getlength(t) for t in lines) > bx1 - nx0 - 10 and pf.size > 14:
            pf = self.font(pf.size - 2, True)
        lh = pf.size * .92
        ty = by0 + (bar - lh * len(lines)) / 2 - 2
        for t in lines:
            d.text((nx0, ty), t, font=pf, fill='white', stroke_width=2, stroke_fill='black')
            ty += lh
        # number, month, price
        sy0 = by0 + bar + pic
        d.rectangle((bx0, sy0, bx1, by1), fill='white')
        d.line((bx0, sy0, bx1, sy0), fill='black', width=6)
        num = str(self.iss.number)
        nf = self.font(132, True)
        while nf.getlength(num) > bw * .52 and nf.size > 40:
            nf = self.font(nf.size - 6, True)
        hf = self.font(36, True)
        d.text((bx0 + 16, sy0 + 12), 'NO.', font=hf, fill=color)
        d.text((bx0 + 22 + hf.getlength('NO.'), by1 - 14), num, font=nf, fill='black', anchor='ls')
        divx = bx0 + int(bw * .6)
        d.line((divx, sy0 + 18, divx, by1 - 18), fill='black', width=4)
        month = str(self.d.get('month', '')).upper()
        prices = [str(x).upper() for x in as_list(self.d.get('price'))][:2]
        cx = (divx + bx1) / 2
        rows = [(month, 'black', 58)] + [(t, color, 40 if len(prices) == 1 else 32) for t in prices]
        rows = [r for r in rows if r[0]]
        gap = (strip - 16) / max(1, len(rows))
        for i, (t, col, size) in enumerate(rows):
            f2 = self.font(size, True)
            while f2.getlength(t) > bx1 - divx - 14 and f2.size > 14:
                f2 = self.font(f2.size - 2, True)
            d.text((cx, sy0 + 8 + gap * (i + .5)), t, font=f2, fill=col, anchor='mm')
        d.rectangle((bx0, by0, bx1, by1), outline='black', width=7)
        d.line((bx0, by0 + bar, bx1, by0 + bar), fill='black', width=5)
        return bx1 + 10

    def cover(self):
        cv = self.iss.cover
        fx, fy = (cv.get('focus') or (.5, .55))[:2]
        im = ImageOps.fit(self.art(cv), (W, H), Image.LANCZOS, centering=(fx, fy))
        shade = Image.new('L', (W, H), 0)
        sd = ImageDraw.Draw(shade)
        for yy in range(720):
            sd.line([(0, yy), (W, yy)], fill=int(150 * (1 - yy / 720)))
        im = Image.composite(Image.new('RGB', (W, H), NIGHT), im, shade)
        d = ImageDraw.Draw(im)
        bx1 = self.corner_box(im, cv)
        d = ImageDraw.Draw(im)
        # masthead and title
        bottom = self.masthead(im, bx1, W - 80, 100)
        d = ImageDraw.Draw(im)
        tf = self.font(150, True)
        title = self.iss.title
        while tf.getlength(title) > W - bx1 - 200:
            tf = self.font(tf.size - 6, True)
        tx = W - 110 - tf.getlength(title)
        ty = max(450, bottom - 20)
        d.rectangle((tx - 30, ty + 98, W - 80, ty + 118), fill=BLOOD)
        d.text((tx, ty), title, font=tf, fill=BONE, stroke_width=7, stroke_fill='black')
        # starburst
        if cv.get('burst'):
            bcx, bcy = cv.get('burst_at') or (W - 330, 1000)
            r = cv.get('burst_size', 250)
            self.burst(d, bcx, bcy, r, cv.get('burst_color', YELLOW))
            self.burst_text(d, cv['burst'], bcx, bcy, r, cv.get('burst_text_color', BLOOD))
        # blurb
        blurb = [str(x).upper() for x in as_list(cv.get('blurb'))]
        bf = self.font(150, True)
        while blurb and max(bf.getlength(t) for t in blurb) > W - 300:
            bf = self.font(bf.size - 6, True)
        yy = H - 360 - 160 * len(blurb) - 100
        for t in blurb:
            layer = Image.new('RGBA', (int(bf.getlength(t)) + 40, bf.size + 40), (0, 0, 0, 0))
            ImageDraw.Draw(layer).text((20, 10), t, font=bf, fill=BONE, stroke_width=8, stroke_fill='black')
            layer = layer.rotate(4, expand=True, resample=Image.BICUBIC)
            im.paste(layer, (120, int(yy)), layer)
            yy += 160
        # barcode box
        ux0, uy0, ux1, uy1 = 90, H - 300, 560, H - 80
        d.rectangle((ux0, uy0, ux1, uy1), fill='white', outline='black', width=5)
        rnd = random.Random(int(self.iss.number) if str(self.iss.number).isdigit() else 1)
        x = ux0 + 30
        while x < ux1 - 30:
            bw_ = rnd.choice([3, 3, 5, 8])
            d.rectangle((x, uy0 + 26, x + bw_, uy1 - 70), fill='black')
            x += bw_ + rnd.choice([3, 5, 7])
        code = cv.get('barcode', f"DIRECT EDITION  0 74470 {int(self.iss.number) if str(self.iss.number).isdigit() else 1:03d}01 1")
        d.text((ux0 + 30, uy1 - 58), code, font=self.font(30), fill='black')
        if cv.get('tagline'):
            t = str(cv['tagline']).upper()
            pf2 = self.font(38)
            d.text((W - 110 - pf2.getlength(t), H - 140), t, font=pf2, fill=BONE, stroke_width=3, stroke_fill='black')
        return im

    def back(self):
        bk = self.d.get('back') or {}
        self.link = None
        if bk.get('type', 'ad') == 'preview':
            return self.back_preview(bk)
        im = Image.new('RGB', (W, H), bk.get('color', '#3A0B0B'))
        d = ImageDraw.Draw(im)
        dot = bk.get('dots', '#1A0505')
        for yy in range(0, H, 34):
            for xx in range((yy // 34 % 2) * 17, W, 34):
                r = 2 + 11 * (yy / H)
                d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=dot)
        head = [str(x).upper() for x in as_list(bk.get('headline'))][:2]
        hf = self.font(230, True)
        while head and max(hf.getlength(t) for t in head) > W - 200:
            hf = self.font(hf.size - 8, True)
        for i, t in enumerate(head):
            layer = Image.new('RGBA', (int(hf.getlength(t)) + 60, hf.size + 60), (0, 0, 0, 0))
            ImageDraw.Draw(layer).text((30, 20), t, font=hf, fill=FIRE if i else BONE, stroke_width=10, stroke_fill='black')
            layer = layer.rotate(-3, expand=True, resample=Image.BICUBIC)
            im.paste(layer, ((W - layer.width) // 2, 90 + i * 230), layer)
        # CRT television
        tv = (230, 700, W - 230, 1640)
        d.rounded_rectangle(tv, radius=60, fill='#2B2A2E', outline='black', width=10)
        sx0, sy0, sx1, sy1 = tv[0] + 70, tv[1] + 60, tv[2] - 70, tv[3] - 140
        if bk.get('screen') and os.path.exists(self.iss.path(bk['screen'])):
            src = Image.open(self.iss.path(bk['screen'])).convert('RGB')
            screen = src.resize((sx1 - sx0, sy1 - sy0), Image.NEAREST if bk.get('screen_pixel_art', True) else Image.LANCZOS)
        else:
            pid = bk.get('screen_panel') or next(iter(self.iss.panels))
            screen = ImageOps.fit(self.art(self.iss.panels[pid]), (sx1 - sx0, sy1 - sy0), Image.LANCZOS)
        sl = ImageDraw.Draw(screen)
        for yy in range(0, screen.height, 6):
            sl.line([(0, yy), (screen.width, yy)], fill=(0, 0, 0), width=2)
        im.paste(screen, (sx0, sy0))
        d.rounded_rectangle((sx0 - 6, sy0 - 6, sx1 + 6, sy1 + 6), radius=26, outline='black', width=10)
        if bk.get('screen_logo', True) and self.logo is not None:
            lw = (sx1 - sx0) // 2
            logo = self.logo.resize((lw, int(self.logo.height * lw / self.logo.width)), Image.NEAREST)
            im.paste(logo, ((sx0 + sx1 - logo.width) // 2, sy0 + 40), logo)
        for k in range(2):
            kx = tv[2] - 160 - k * 110
            d.ellipse((kx, tv[3] - 110, kx + 70, tv[3] - 40), fill='#555', outline='black', width=5)
        d.rectangle((tv[0] + 70, tv[3] - 95, tv[0] + 420, tv[3] - 55), fill='#1A1A1D', outline='black', width=4)
        if bk.get('burst'):
            self.burst(d, W - 310, 760, 250, fill=bk.get('burst_color', GREEN))
            self.burst_text(d, bk['burst'], W - 310, 760, 250, 'black')
        ff = self.font(84, True)
        bullets = [str(x).upper() for x in as_list(bk.get('bullets'))][:5]
        while bullets and max(ff.getlength(t) for t in bullets) > W - 400:
            ff = self.font(ff.size - 4, True)
        yy = 1720
        for t in bullets:
            d.polygon([(150, yy + 14), (196, yy + 38), (150, yy + 62)], fill=FIRE, outline='black', width=4)
            d.text((225, yy), t, font=ff, fill=BONE, stroke_width=4, stroke_fill='black')
            yy += 128
        if bk.get('tag'):
            tag = str(bk['tag']).upper()
            tf_ = self.font(84, True)
            d.rectangle((W - 230 - tf_.getlength(tag) - 60, yy + 10, W - 230, yy + 120), fill=FIRE, outline='black', width=6)
            d.text((W - 230 - tf_.getlength(tag) - 30, yy + 20), tag, font=tf_, fill='black')
        cy = H - 560
        d.rectangle((0, cy, W, cy + 300), fill=NIGHT)
        cta = str(bk.get('cta', '')).upper()
        cf = self.font(150, True)
        while cf.getlength(cta) > W - 160:
            cf = self.font(cf.size - 6, True)
        d.text(((W - cf.getlength(cta)) / 2, cy + 20), cta, font=cf, fill=GREEN, stroke_width=6, stroke_fill='black')
        if bk.get('url'):
            t = f"{bk.get('url_label', 'IN YOUR BROWSER:')}  {bk['url']}"
            uf = self.font(64)
            while uf.getlength(t) > W - 160:
                uf = self.font(uf.size - 2)
            d.text(((W - uf.getlength(t)) / 2, cy + 200), t, font=uf, fill=BONE)
            self.link = ('https://' + bk['url'].split('://')[-1], (0, cy, W, cy + 300))
        if bk.get('footer'):
            t = str(bk['footer']).upper()
            sf = self.font(36)
            d.text(((W - sf.getlength(t)) / 2, H - 180), t, font=sf, fill=BONE)
        return im

    def back_preview(self, bk):
        pid = bk.get('panel') or list(self.iss.panels)[-1]
        im = ImageOps.fit(self.art(self.iss.panels[pid]), (W, H), Image.LANCZOS, centering=(.5, .45))
        d = ImageDraw.Draw(im)
        d.rectangle((0, H - 900, W, H), fill=NIGHT)
        f = self.font(200, True)
        d.text((120, H - 860), str(bk.get('headline', 'NEXT ISSUE!')).upper(), font=f, fill=FIRE, stroke_width=8, stroke_fill='black')
        tf = self.font(70, True)
        yy = H - 600
        for t in as_list(bk.get('bullets')):
            d.text((130, yy), str(t).upper(), font=tf, fill=BONE); yy += 100
        return im

    # ==================================================================== output
    def build(self, quick=False):
        iss = self.iss
        out = iss.out_dir
        os.makedirs(os.path.join(out, 'pages'), exist_ok=True)
        images, names = [], []
        if iss.cover:
            images.append(self.cover()); names.append('cover.png')
        layout = {'series': iss.series, 'number': iss.number, 'title': iss.title, 'size': [W, H], 'border': BORDER,
                  'text_size': int(self.d.get('text_size', 40)), 'pad': 26, 'font_text': os.path.basename(self.f_text),
                  'font_sfx': os.path.basename(self.f_sfx), 'pages': [], 'built': time.strftime('%Y-%m-%d %H:%M:%S'),
                  'style': str(self.d.get('style', '')).strip(), 'negative': iss.negative({'id': '_'}),
                  'engine': str(self.d.get('engine', 'moss')), 'takes': int(self.d.get('takes', 1))}
        if iss.cover:
            rel = lambda f: os.path.relpath(f, iss.dir).replace(os.sep, '/')
            use = iss.art_path(iss.cover)
            layout['cover'] = {'id': 'cover', 'file': 'pages/cover.png', 'takes': [rel(f) for f in iss.takes('cover')],
                               'art': rel(use) if use else None,
                               'pick': int(re.search(r'take-(\d+)', use).group(1)) if use else None,
                               'prompt': iss.prompt(iss.cover), 'refs': auto_refs(iss, iss.cover),
                               'prompt_edited': bool(iss.pedit('cover').get('prompt')),
                               'direction': iss.pedit('cover').get('direction', ''),
                               'avoid': iss.pedit('cover').get('avoid', '')}
        for n, (page, panels) in enumerate(iss.pages, 1):
            self.cur_page = {'n': n, 'file': f'pages/page-{n:02d}.png', 'panels': [],
                             'footer': not any(q['_bleed'] for q in panels)}
            images.append(self.page(n, page, panels)); names.append(f'page-{n:02d}.png')
            layout['pages'].append(self.cur_page)
            self.cur_page = None
        images.append(self.back()); names.append('back-cover.png')
        for im, nm in zip(images, names):
            im.save(os.path.join(out, 'pages', nm), dpi=(300, 300))
        cols = 5
        tw, th = 412, 625
        rows = math.ceil(len(images) / cols)
        sheet = Image.new('RGB', (cols * (tw + 12) + 12, rows * (th + 12) + 12), (30, 30, 30))
        for i, im in enumerate(images):
            sheet.paste(im.resize((tw, th), Image.LANCZOS), (12 + (i % cols) * (tw + 12), 12 + (i // cols) * (th + 12)))
        sheet.save(os.path.join(out, 'overview.png'))
        self.proof(os.path.join(out, 'takes.png'))
        base = f"{iss.series.title()} {iss.number} {iss.title.title()}".strip()
        base = re.sub(r'[^\w .-]+', '', base)
        made = []
        if not quick:
            for label, size, q in [('print', (W, H), int(self.d.get('print_quality', 88))), ('reader', (1032, 1566), 82)]:
                path = os.path.join(out, f'{base} ({label}).pdf')
                self.pdf(path, images, size, q)
                made.append(path)
        self.warnings = list(dict.fromkeys(self.warnings))
        sf = os.path.join(iss.dir, 'faces-scores.json')
        if os.path.exists(sf):
            layout['scores'] = json.load(open(sf, encoding='utf-8'))
        layout['sources'] = iss.sources()
        layout['warnings'] = self.warnings
        def tidy(v):
            if isinstance(v, dict):
                return {k: tidy(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [tidy(x) for x in v]
            return round(float(v), 4 if abs(float(v)) < 2 else 1) if isinstance(v, float) else v
        json.dump(tidy(layout), open(os.path.join(out, 'layout.json'), 'w', encoding='utf-8'), indent=1)
        report = [f"{base}: {len(images)} pages", *made, '', 'Warnings:' if self.warnings else 'No warnings.', *self.warnings]
        open(os.path.join(out, 'report.txt'), 'w', encoding='utf-8').write('\n'.join(report) + '\n')
        print('\n'.join(report))
        return made

    def pdf(self, path, images, size, q):
        try:
            from reportlab.pdfgen import canvas
            from reportlab.lib.utils import ImageReader
        except ImportError:
            imgs = [im.resize(size, Image.LANCZOS).convert('RGB') for im in images]
            imgs[0].save(path, save_all=True, append_images=imgs[1:], resolution=size[0] / (W / 300), quality=q)
            if self.link and 'link' not in ' '.join(self.warnings):
                self.warnings.append('PDF made with Pillow, so the back-cover link is not clickable (pip install reportlab adds it)')
            return
        pw, ph = W * 72 / 300, H * 72 / 300
        c = canvas.Canvas(path, pagesize=(pw, ph))
        c.setTitle(f"{self.iss.series} #{self.iss.number}: {self.iss.title}")
        if self.d.get('author'):
            c.setAuthor(str(self.d['author']))
        for i, im in enumerate(images):
            buf = io.BytesIO()
            im.resize(size, Image.LANCZOS).save(buf, format='JPEG', quality=q, subsampling=0); buf.seek(0)
            c.drawImage(ImageReader(buf), 0, 0, width=pw, height=ph)
            if i == len(images) - 1 and self.link:
                url, (x0, y0, x1, y1) = self.link
                c.linkURL(url, (x0 * 72 / 300, (H - y1) * 72 / 300, x1 * 72 / 300, (H - y0) * 72 / 300), relative=0)
            c.showPage()
        c.save()

    def proof(self, path):
        """Every take of every panel, numbered; the one in use framed green."""
        items = self.iss.all_art()
        most = max([len(self.iss.takes(p['id'])) for p in items] + [1])
        th, lab = 260, 300
        sheet = Image.new('RGB', (lab + most * 410 + 20, len(items) * (th + 20) + 20), (24, 24, 24))
        d = ImageDraw.Draw(sheet)
        f, fs = self.font(44, True), self.font(26)
        for r, p in enumerate(items):
            y = 20 + r * (th + 20)
            d.text((20, y + 20), p['id'], font=f, fill='white')
            d.text((20, y + 80), f"page {p.get('_page', 'cover')}  {self.iss.shape(p)}", font=fs, fill='#aaa')
            use = self.iss.art_path(p)
            for k, t in enumerate(self.iss.takes(p['id'])):
                im = Image.open(t).convert('RGB')
                im.thumbnail((390, th))
                x = lab + k * 410
                sheet.paste(im, (x, y))
                if t == use:
                    d.rectangle((x - 5, y - 5, x + im.width + 4, y + im.height + 4), outline=GREEN, width=6)
                d.rectangle((x, y, x + 60, y + 44), fill='black')
                d.text((x + 10, y + 4), str(k + 1), font=fs, fill='white')
        sheet.save(path)


# ======================================================================== import a repo script
# Names the image model would paint as text. Captions and balloons keep the real names.
SCRUB = [('WALLROT', 'the quarantine wall'), ('Wallrot', 'the quarantine wall'), ('The Warden (Marsh, infected)', 'the infected colonel'), ('the Warden', 'the infected colonel'),
         ('The Warden', 'The infected colonel'), ('Colonel Marsh', 'the colonel'), ("Marsh's", "the colonel's"),
         ('Marsh', 'the colonel'), ('Brann, raider boss', 'the raider boss'), ("Brann's", "the raider boss's"),
         ('Brann', 'the raider boss'), ('St. Agnes Hospital', 'the hospital'), ('St. Agnes', 'the hospital'),
         ('Main Street', 'the high street'), ('the Rotline', 'the quarantine wall'), ('Rotline', 'quarantine wall'),
         ('the Foundry', 'the old power plant'), ('Foundry', 'power plant'), ('the Underline', 'the flooded subway'),
         ('Underline', 'flooded subway'), ('the Bloom', 'the fungus-swallowed streets'), ('The Bloom', 'The fungus-swallowed streets'),
         ('Hive Heart', 'fungal heart'), ('Evac Control', 'a radio voice'), ('police patrol car', 'patrol car'),
         ('police car', 'patrol car'), ('Police', ''), ('police', '')]
NO_WRITING = 'writing on clothing, name tags, lettering on uniforms, words on vehicles, signs with words'
SHAPE_OF_AT = [('3:1', 'banner'), ('3:2', 'wide'), ('1:1', 'square'), ('2:3', 'tall')]
RADIO_VOICES = {'RADIO', 'LOUDSPEAKER', 'EVAC CONTROL', 'VOICE', 'TANNOY'}


def scrub(text):
    for a, b in SCRUB:
        text = text.replace(a, b)
    return re.sub(r'\s+', ' ', text).replace(' ,', ',').strip()


def import_repo(out, repo, number, like=None):
    """Write an issue file from a game repo's comic script (Rotline: promo/manifest.json)."""
    m = json.load(open(os.path.join(repo, 'promo', 'manifest.json'), encoding='utf-8'))
    meta = next((i for i in m.get('issues', []) if int(i.get('n', 0)) == int(number)), {})
    pre = f'i{int(number):02d}_p'
    jobs = [j for j in m['jobs'] if j['id'].startswith(pre) and j.get('kind') == 'generate']
    cover = next((j for j in m['jobs'] if j['id'] == f'cover_{int(number):02d}'), None)
    if not jobs:
        raise SystemExit(f'no panels for issue {number} in {repo}/promo/manifest.json')
    old = load_issue(like) if like else {}
    q = lambda v: json.dumps(v, ensure_ascii=False)
    shape = lambda j: next((sh for k, sh in SHAPE_OF_AT if str(j.get('at', '')).startswith(k)), 'square')
    neg = jobs[0].get('negative', '')
    L = [f"# {str(old.get('series', 'ROTLINE')).upper()} #{number}: {str(meta.get('title', '')).upper()}. Imported from the repo's comic script",
         f"# ({repo}, promo/manifest.json) by comic.py import. Prompts are the script's own, word for word, except that",
         "# names the model would paint as text are swapped for descriptions. Edit freely; see comics/README.txt.", '',
         f"series: {q(old.get('series', 'ROTLINE'))}", f"number: {int(number)}", f"title: {q(meta.get('title', old.get('title', '')))}",
         f"publisher: {q(old.get('publisher', 'JAT Comics'))}", f"month: {q(old.get('month', ''))}",
         f"price: {q(old.get('price', ['$2.50 US', '$3.25 CAN']))}", f"author: {q(old.get('author', ''))}"]
    for k in ('logo', 'workflow', 'fonts'):
        if old.get(k):
            v = old[k]
            if k != 'fonts' and like and not os.path.isabs(str(v)):
                v = os.path.relpath(os.path.join(os.path.dirname(os.path.abspath(like)), v), os.path.dirname(os.path.abspath(out)))
            L.append(f"{k}: {q(v.replace(os.sep, '/') if isinstance(v, str) else v)}")
    L += [f"takes: {int(old.get('takes', 1))}", f"negative: {q(neg)}", f"negative_extra: {q(NO_WRITING)}", '']
    if cover:
        oc = old.get('cover') or {}
        L += ['cover:', f"  prompt: {q(scrub(cover['prompt']))}"]
        crefs = [os.path.splitext(os.path.basename(r))[0] for r in cover.get('references', [])]
        if crefs:
            L.append(f"  refs: {q(crefs)}")
        for k in ('blurb', 'burst', 'burst_at', 'burst_size', 'tagline', 'avoid'):
            if k in oc:
                L.append(f"  {k}: {q(oc[k])}")
        face = [j['id'][4:] for j in jobs if 'close' in j['prompt'][:80].lower() and 'Morrow' in j['prompt'][:300]]
        if face:
            L.append(f"  corner_face: {face[-1]}")
        L.append('')
    L.append('pages:')
    pages = {}
    for j in jobs:
        pages.setdefault(int(j['id'][len(pre):len(pre) + 2]), []).append(j)
    for n in sorted(pages):
        L += ['  - layout: auto', '    panels:']
        for j in sorted(pages[n], key=lambda j: int(j['id'].split('_')[-1])):
            c = j.get('copy') or {}
            L += [f"      - id: {j['id'][4:]}", f"        shape: {shape(j)}", f"        prompt: {q(scrub(j['prompt']))}"]
            refs = [os.path.splitext(os.path.basename(r))[0] for r in j.get('references', [])]
            if refs:
                L.append(f"        refs: {q(refs)}")
            if j.get('negative') and j['negative'] != neg:
                L.append(f"        negative: {q(j['negative'])}")
            if c.get('caption'):
                L.append(f"        caption: {q(c['caption'])}")
            lines = [f"{'RADIO' if w.upper() in RADIO_VOICES else w.upper()}: {t}" for w, t in c.get('dialogue') or []]
            if lines:
                L.append('        say:')
                for i in range(0, len(lines), 2):
                    row = lines[i:i + 2]
                    L.append('          - ' + q(row[0] if len(row) == 1 else row))
            if c.get('sfx'):
                L.append(f"        sfx: {q(c['sfx'])}")
    if old.get('back'):
        L += ['', 'back:']
        for k, v in old['back'].items():
            if k == 'screen' and like and not os.path.isabs(str(v)):
                v = os.path.relpath(os.path.join(os.path.dirname(os.path.abspath(like)), v), os.path.dirname(os.path.abspath(out))).replace(os.sep, '/')
            L.append(f"  {k}: {q(v)}")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print(f"Wrote {out}: {len(jobs)} panels on {len(pages)} pages{', plus the cover' if cover else ''}.")


# ======================================================================== commands
def check(iss):
    problems = []
    for p in iss.all_art():
        try:
            pr = iss.prompt(p)
        except SystemExit as e:
            problems.append(str(e)); continue
        for row in as_list(p.get('say')):
            for s in (row if isinstance(row, list) else [row]):
                try:
                    parse_line(s)
                except ValueError as e:
                    problems.append(f"{p['id']}: {e}")
        w, h = iss.size(p)
        print(f"\n[{p['id']}] page {p.get('_page', 'cover')}, {iss.shape(p)} {w}x{h}, takes {len(iss.takes(p['id']))}\n{pr}")
    warnings = consistency_warnings(iss)
    if warnings:
        print('\nConsistency warnings:\n' + '\n'.join(warnings))
    print('\n' + ('\n'.join(problems) if problems else 'Issue file looks good.'))
    return not problems


def consistency_warnings(iss):
    """Things that make a series drift: an issue replacing a series description, cast or refs with no
    reference sheet, and names from the series' `names:` list inside a prompt (painted as text)."""
    out = []
    if iss.d.get('_series'):
        print(f"Series canon from {os.path.relpath(iss.d['_series'], iss.dir)}: {', '.join(iss.d['_series_keys'])}")
    for kind, name in iss.d.get('_overrides', []):
        out.append(f"{kind} {name}: this issue replaces the series description (fine on purpose; otherwise "
                   f"change it in project.yaml so every issue gets it)")
    d = iss.path(iss.d.get('sheets_dir', '../_cast/sheets'))
    has_sheets = bool(d and os.path.isdir(d) and glob.glob(os.path.join(d, '*.png')))
    names = [n for n in (iss.d.get('names') or []) if str(n).strip()]
    pats = [(n, re.compile(r'(?<![A-Za-z])' + re.escape(str(n)) + r'(?![A-Za-z])', re.I)) for n in names]
    no_sheet, seen = [], set()
    for p in iss.all_art():
        for r in as_list(p.get('refs')):
            if not sheet_path(iss, str(r)):
                out.append(f"{p['id']}: refs lists {r!r} but there is no sheet {r}.png")
        if has_sheets:
            for who in as_list(p.get('cast')):
                sid = sheet_id_for(iss, who)
                if sid and sid not in seen and not sheet_path(iss, sid):
                    no_sheet.append(f"{who} ({sid})")
                seen.add(sid)
        if pats:
            try:
                pr = iss.prompt(p)
            except SystemExit:
                continue
            hits = [n for n, rx in pats if rx.search(pr)]
            if hits:
                out.append(f"{p['id']}: the prompt names {', '.join(hits)}; the model may paint it as text. "
                           f"Describe it instead (keep names in captions and balloons)")
        out += art_warnings(iss, p)
    if no_sheet:
        out.append('No reference sheet yet for: ' + ', '.join(no_sheet) + ' (face matching skips them)')
    return out


PAGE_WORDS = re.compile(r"\b(panels?|comic page|page layout|split screen)\b", re.I)
BODY_WORDS = re.compile(r"\b(hand|hands|palms?(?!\s*(trees?|groves?|fronds?|leaves))|fingers|fist|face|he|she|his|her|him|"
                        r"himself|herself)\b", re.I)
CROWD_WORDS = re.compile(r"\b(crowd|people|folk|villagers|townsfolk|soldiers|guards|knights|rulers|kings|priests|"
                         r"priestesses|sailors|miners|children|singers|crew|army|families|everyone|others)\b", re.I)
PERSON_WORDS = re.compile(r"\b(man|woman|boy|girl|king|queen|person|child|figure|his|her)\b", re.I)
THING_WORDS = re.compile(r"\b(creature|beast|dragon|wyrm|cat|kitten|dog|horse|bird|moth|bat|slime|wisp|mushroom|"
                         r"lantern|lamp|flame|fire|staff|rod|book|grimoire|ledger|crown|seal|ship|bell|whistle|token|"
                         r"marker|lockpicks|pole|sword|darkness|shadow|night|sky|weather|smoke)\b", re.I)


CREATURE_WORDS = re.compile(r"\b(creature|beast|monster|dragon|wyrm|cat|kitten|dog|horse|bird|moth|bat|slime|wisp|"
                            r"mushroom|ghost|spirit)\b", re.I)


def sheet_kind_of(iss, who):
    sid = sheet_id_for(iss, who)
    sd = iss.path(iss.d.get('sheets_dir', '../_cast/sheets')) if sid else None
    if not sd:
        return None
    try:
        return json.load(open(os.path.join(os.path.dirname(sd), 'sheet-takes', sid, 'takes.json'),
                              encoding='utf-8')).get('kind')
    except (OSError, ValueError):
        return None


def is_creature(iss, who):
    """A cast entry with a face or hands of its own that isn't a person (a creature)."""
    kind = sheet_kind_of(iss, who)
    if kind:
        return kind == 'creature'
    return bool(CREATURE_WORDS.search(str(iss.characters.get(str(who).upper(), '') or '')))


def is_person(iss, who):
    """A cast entry that is a person: its sheet was made as a character, or (no record) its
    description reads like one. Creatures, props, places and the weather are not."""
    kind = sheet_kind_of(iss, who)
    if kind:
        return kind == 'character'
    desc = str(iss.characters.get(str(who).upper(), '') or '')
    if PERSON_WORDS.search(desc):
        return True
    return not THING_WORDS.search(desc)     # unknown: assume a person, so the warning stays quiet


SHOT_PREFIX = re.compile(r"^[^:]{0,60}:\s*")
BARE_PRONOUN = re.compile(r"^(she|he|they|her|his|their|him)\b", re.I)
LOOK_CUES = set("""black white grey gray silver gold golden red dark-red rust-red copper chestnut auburn sandy blonde
    brown teal blue purple magenta pink plum lavender mustard green bronze pale freckled freckles bald beard
    bearded goatee moustache mustache ponytail braid braided bun curly spiky slicked scar scarred cape cloak
    robe robes hood jacket tunic dress apron coat hat helmet armour armor eyepatch""".split())


COLOUR_CUES = set("""black white grey gray silver gold golden red dark-red rust-red copper chestnut auburn sandy
    blonde brown teal blue purple magenta pink plum lavender mustard green bronze pale""".split())


def look_words(desc):
    """The look cues of a cast description (colours, hair, beards, clothes): what makes the model
    paint that person, and paint them again if the art repeats them."""
    return {w for w in re.findall(r"[a-z][a-z-]{2,}", str(desc).lower()) if w in LOOK_CUES}


def art_warnings(iss, p):
    """Ways an art line goes wrong:
    - it says 'panel' (MOSS then draws a whole comic page, often the same face several times);
    - it is about someone's hand or face while the cast names no one (the model paints a stranger);
    - it starts with a bare 'she' or 'he', so the model is never told who (it often paints two);
    - it describes a cast member's looks again on top of the cast description (two of them appear)."""
    art = str(p.get('art') or '')
    out = []
    body = SHOT_PREFIX.sub('', art, count=1) if ':' in art[:62] else art
    m = BARE_PRONOUN.match(body.strip())
    if m and as_list(p.get('cast')):
        out.append(f"{p['id']}: the art starts with {m.group(0)!r} without saying who; the model may paint two "
                   f"people. Name them by role (e.g. 'the priest', 'the hooded herald')")
    arts = set(re.findall(r"[a-z][a-z-]{2,}", art.lower()))
    for who in as_list(p.get('cast')):
        if not is_person(iss, who):
            continue
        shared = sorted(look_words(iss.characters.get(str(who).upper(), '')) & arts)
        if len(shared) >= 2 and set(shared) - COLOUR_CUES:     # colours alone may be the setting
            out.append(f"{p['id']}: the art describes {who}'s looks again ({', '.join(shared[:5])}); with the cast "
                       f"description that often paints two of them. Name them by role and let cast carry the looks")
    m = PAGE_WORDS.search(art)
    if m:
        out.append(f"{p['id']}: the art says {m.group(0)!r}; the model may draw a comic page with several "
                   f"panels. Describe the picture instead (e.g. 'a huge close-up portrait of ...')")
    if p is not iss.cover and BODY_WORDS.search(art) and not CROWD_WORDS.search(art) and \
            not any(is_person(iss, w) or is_creature(iss, w) for w in as_list(p.get('cast'))):
        out.append(f"{p['id']}: the art is about someone ({BODY_WORDS.search(art).group(0)!r}) but the cast names "
                   f"no one, so the model will paint a stranger. Add who it is to cast")
    return out


# ======================================================================== reference sheets
# A panel lists the sheets of who and what is in it (`refs: [morrow_scarred, axe]`, or a refs.json
# next to the issue: {"p01_2": ["morrow_wall"], ...}). `refine` redraws the panel's newest take
# with Qwen-Image-Edit-2511: Picture 1 is the panel (composition, camera, light, style), the
# others are the sheets (faces, costume, props). Up to 2 sheets a pass; more makes more passes.
# The result is a new take, so the original stays and `pick` can go back to it.

def sheet_path(iss, sid):
    d = iss.path(iss.d.get('sheets_dir', '../_cast/sheets'))
    for ext in ('.png', '.jpg'):
        f = os.path.join(d, sid + ext)
        if os.path.exists(f):
            return f
    return None


def sheet_slug(name):
    return re.sub(r'[^a-z0-9]+', '_', str(name).lower()).strip('_')


def sheet_id_for(iss, name, place=False):
    """The sheet id for a cast name or place key: `sheet_ids` in the series or issue file, else the
    name in lower case with anything else turned into _ (ARIN@12 -> arin_12; a place -> place_<key>)."""
    ids = iss.d.get('sheet_ids') or {}
    for k in ((name,) if place else (str(name).upper(), name)):
        if k in ids:
            return str(ids[k])
    return ('place_' if place else '') + sheet_slug(name)


def auto_refs(iss, p):
    """The sheets of who and what is in a panel: its `refs`, else refs.json, else the sheets of its
    cast and place that exist (so face matching and the qwen engine work without a refs list)."""
    refs = as_list(p.get('refs'))
    if refs:
        return [str(r) for r in refs]
    f = os.path.join(iss.dir, 'refs.json')
    if os.path.exists(f):
        try:
            got = json.load(open(f, encoding='utf-8')).get(p['id'])
        except ValueError:
            got = None
        if got:
            return [str(r) for r in got]
    out = []
    for who in as_list(p.get('cast')):
        sid = sheet_id_for(iss, who)
        if sid and sid not in out and sheet_path(iss, sid):
            out.append(sid)
    if p.get('place'):
        sid = sheet_id_for(iss, p['place'], place=True)
        if sid and sheet_path(iss, sid):
            out.append(sid)
    return out


def panel_refs(iss, p):
    return [r for r in auto_refs(iss, p) if not str(r).startswith('place_')]


REFINE_TEXT = ("Picture 1 is a finished comic book panel. Redraw Picture 1 keeping exactly its composition, camera "
               "angle, framing, poses, gestures, background, lighting, colours and inked comic drawing style. Change "
               "only the people and props so they match their reference sheets exactly: {who}. Match each face, "
               "hair, scars and the side they are on, clothing and props to the sheet; keep everyone's pose and "
               "position from Picture 1. Do not add or remove anyone. No text, no letters, no speech balloons.")


def refine(iss, url=None, only=None, sheets_per_pass=2):
    sys.path.insert(0, HERE)
    import comfy
    import pipeline
    import types
    cast = iss.d.get('cast_canon') or {}
    cf = iss.path(iss.d.get('cast_file', '../_cast/cast.json'))
    if not cast and cf and os.path.exists(cf):
        cast = json.load(open(cf, encoding='utf-8'))
    # without --only, panels that already have a refined take are left alone
    todo = [p for p in iss.all_art() if (p['id'] in only if only else len(iss.takes(p['id'])) < 2)]
    c = comfy.find_server(url)
    log_path = os.path.join(iss.panels_dir, 'takes.json')
    log = json.load(open(log_path, encoding='utf-8')) if os.path.exists(log_path) else {}
    work = os.path.join(iss.panels_dir, '_refine')
    run = types.SimpleNamespace(cfg={'edit_model': 'qwen', 'palette_lock_references': False, 'game': iss.slug,
                                     'job_timeout': 900}, out=work, server=c,
                                log=lambda m: print(time.strftime('%H:%M:%S'), m, flush=True))
    keep_awake(True)
    done = 0
    try:
        for p in todo:
            t = iss.takes(p['id'])
            src = t[0] if t and iss.d.get('refine_from', 'first') == 'first' else iss.art_path(p)
            refs = [(r, sheet_path(iss, r)) for r in panel_refs(iss, p)]
            missing = [r for r, f in refs if not f]
            refs = [(r, f) for r, f in refs if f]
            if missing:
                print(f"{p['id']}: no sheet yet for {', '.join(missing)}", flush=True)
            if not src or not refs:
                print(f"{p['id']}: skipped ({'no art' if not src else 'no sheets'})", flush=True)
                continue
            w, h = Image.open(src).size
            k = max(1, (w * h / 1.1e6) ** .5)          # about one megapixel, multiples of 16
            w, h = int(w / k) // 16 * 16, int(h / k) // 16 * 16
            take = len(iss.takes(p['id'])) + 1
            cur = src
            t0 = time.time()
            for i in range(0, len(refs), sheets_per_pass):
                group = refs[i:i + sheets_per_pass]
                who = '; '.join(f"Picture {n + 2} is the reference sheet of {cast.get(r, r.replace('_', ' '))}"
                                for n, (r, _) in enumerate(group))
                dest = os.path.join(iss.panels_dir, p['id'], f'take-{take:02d}.png') if i + sheets_per_pass >= len(refs) \
                    else os.path.join(work, f"{p['id']}_pass{i}.png")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                wf = pipeline.edit_prompt_qwen(run, REFINE_TEXT.format(who=who), [cur] + [f for _, f in group],
                                               w, h, iss.seed(p['id'], take), f"{p['id']}_t{take}_{i}")
                # start from the panel itself (img2img), so the layout can't be replaced by a sheet
                wf['init'] = {'class_type': 'VAEEncode', 'inputs': {'pixels': ['scale0', 0], 'vae': ['vae', 0]}}
                wf['sample']['inputs']['latent_image'] = ['init', 0]
                wf['sample']['inputs']['denoise'] = float(iss.d.get('refine_denoise', 0.6))
                pid = c.post_json('/prompt', {'prompt': wf, 'client_id': uuid.uuid4().hex})['prompt_id']
                pipeline.wait_image(run, pid, dest)
                cur = dest
            log.setdefault(p['id'], {})[str(take)] = {'refined_from': os.path.basename(src),
                                                       'sheets': [r for r, _ in refs], 'model': 'qwen-image-edit-2511',
                                                       'made': time.strftime('%Y-%m-%d %H:%M')}
            json.dump(log, open(log_path, 'w', encoding='utf-8'), indent=1)
            done += 1
            print(f"Refined {p['id']} -> take {take} with {', '.join(r for r, _ in refs)} in {time.time() - t0:.0f} s", flush=True)
    finally:
        keep_awake(False)
    print(f'Refined {done} panel(s).')
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('action', choices=['all', 'generate', 'build', 'check', 'import', 'refine'])
    ap.add_argument('issue', help='issue file (.yaml or .json); for import, the file to write')
    ap.add_argument('--repo', help='import: the game repo (reads promo/manifest.json)')
    ap.add_argument('--number', type=int, help='import: which issue')
    ap.add_argument('--like', help='import: copy cover words, back cover, logo and series details from this issue file')
    ap.add_argument('--url', help='ComfyUI URL (default: find it)')
    ap.add_argument('--only', nargs='+', help='panel ids: paint a NEW take of just these')
    ap.add_argument('--takes', type=int, default=1, help='with --only: how many new takes each')
    ap.add_argument('--limit', type=int, help='paint at most this many images this run')
    ap.add_argument('--quick', action='store_true', help='build pages and sheets but skip the PDFs')
    a = ap.parse_args(argv)
    if a.action == 'import':
        if not (a.repo and a.number):
            raise SystemExit('import needs --repo and --number')
        import_repo(a.issue, a.repo, a.number, a.like)
        return 0
    iss = Issue(a.issue)
    if a.action == 'check':
        return 0 if check(iss) else 1
    ok = True
    if a.action == 'refine':
        return 0 if refine(iss, a.url, a.only) else 1
    if a.action in ('all', 'generate') and str(iss.d.get('engine', 'moss')).lower() == 'qwen':
        ok = generate_qwen(iss, a.url, a.only, a.takes, a.limit)
        if a.action == 'generate':
            return 0 if ok else 1
    elif a.action in ('all', 'generate'):
        ok = generate(iss, a.url, a.only, a.takes, a.limit)
    if a.action in ('all', 'build'):
        Book(Issue(a.issue)).build(quick=a.quick)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
