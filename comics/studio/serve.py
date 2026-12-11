#!/usr/bin/env python3
"""Comic Studio server for macOS, Linux and Windows (with Python): the same endpoints as serve.ps1.

    python comics/studio/serve.py                 opens the studio in your browser
    python comics/studio/serve.py --no-browser --port 8790

It serves studio.html and the issues under comics/, saves hand edits to <issue>/edits.json (the
old file is kept as edits.bak.json), and queues rebuilds and new takes as job files in queue/ for
the ComfyUI add-on. It listens on 127.0.0.1 only, and only the page it hands out (which carries a
fresh key each run) can save or queue jobs. Needs Pillow for thumbnails (pip install pillow).
"""
import argparse
import glob
import http.server
import io
import json
import os
import re
import secrets
import sys
import threading
import time
import webbrowser
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
COMICS = os.path.abspath(os.path.join(HERE, '..'))
QUEUE = os.path.abspath(os.path.join(HERE, '..', '..', 'queue'))
TOKEN = secrets.token_hex(16)
ROOT = os.path.abspath(os.path.join(COMICS, '..'))
OKN = re.compile(r'^[A-Za-z0-9_.-]+$')
OKISSUE = re.compile(r'^([A-Za-z0-9_.-]+~)?[A-Za-z0-9_.-]+$')     # issue, or project~issue
OKSHEET = re.compile(r'^[A-Za-z0-9_-]{1,60}$')
NOT_PROJECTS = {'studio', 'fonts'}
OKID = re.compile(r'^(cover|p\d{1,3}_\d{1,2})$')
OKREL = re.compile(r'^[A-Za-z0-9_./ -]+\.(png|jpg|jpeg|json|txt|ttf|otf)$', re.I)
TYPES = {'.html': 'text/html; charset=utf-8', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
         '.json': 'application/json', '.txt': 'text/plain; charset=utf-8', '.ttf': 'font/ttf', '.otf': 'font/otf'}
EMPTY_OK = ('edits.json', 'faces-scores.json', 'takes-source.json')
_thumbs, _lock = {}, threading.Lock()


def under(root, rel):
    """rel inside root, or None: no '..', no absolute paths, only known file types."""
    if not OKREL.match(rel) or '..' in rel.split('/'):
        return None
    root = os.path.realpath(root)
    f = os.path.realpath(os.path.join(root, rel))
    return f if os.path.commonpath([f, root]) == root else None


def thumb(f):
    key = (f, os.path.getmtime(f))
    with _lock:
        if key in _thumbs:
            return _thumbs[key]
    from PIL import Image
    im = Image.open(f).convert('RGB')
    im.thumbnail((420, 420))
    b = io.BytesIO()
    im.save(b, 'JPEG', quality=85)
    with _lock:
        if len(_thumbs) > 3000:
            _thumbs.clear()
        _thumbs[key] = b.getvalue()
    return _thumbs[key]


# ---------------------------------------------------------------- projects
# A project (a comic series) is comics/ itself (id "_") or a folder comics/<id>/ with a project.yaml or
# a _cast/ folder. Each has its own issues, _cast/sheets, cast.json and comic-bible.md. Issues of a
# series folder are named <project>~<issue> in the studio's URLs.
def project_dir(pid):
    if pid == '_':
        return COMICS
    if not OKN.match(pid) or pid.startswith('_') or pid in NOT_PROJECTS:
        return None
    d = os.path.join(COMICS, pid)
    return d if os.path.isdir(d) and is_project(d) else None


def is_project(d):
    return not os.path.exists(os.path.join(d, 'issue.yaml')) and \
        (os.path.exists(os.path.join(d, 'project.yaml')) or os.path.isdir(os.path.join(d, '_cast')))


def issue_dir(iid):
    if not OKISSUE.match(iid or ''):
        return None
    if '~' in iid:
        pid, name = iid.split('~', 1)
        base = project_dir(pid)
    else:
        name, base = iid, COMICS
    d = os.path.join(base, name) if base else None
    return d if d and os.path.exists(os.path.join(d, 'issue.yaml')) else None


def project_name(pid, d):
    n = yaml_line(os.path.join(d, 'project.yaml'), 'name')
    if n:
        return n
    return 'Main' if pid == '_' else pid.replace('-', ' ').title()


def issues_in(pid):
    d = project_dir(pid)
    out = []
    for n in sorted(os.listdir(d)):
        if n.startswith('_') or not os.path.exists(os.path.join(d, n, 'issue.yaml')):
            continue
        lay = os.path.join(d, n, 'out', 'layout.json')
        out.append({'id': n if pid == '_' else f'{pid}~{n}', 'name': n, 'project': pid, 'built': os.path.exists(lay),
                    'panels': len(glob.glob(os.path.join(d, n, 'panels', 'p*'))),
                    'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(lay))) if os.path.exists(lay) else ''})
    return out


def yaml_line(f, key):
    """A top-level `key: value` line of a YAML file, unquoted (enough for name and style)."""
    try:
        for line in open(f, encoding='utf-8', errors='replace'):
            m = re.match(rf'^{key}:\s*(.+?)\s*$', line)
            if m:
                v = m.group(1)
                if v.startswith('"'):
                    try:
                        return json.loads(v)
                    except ValueError:
                        return v.strip('"')
                return v.strip("'")
    except OSError:
        pass
    return ''


def project_style(pid):
    d = project_dir(pid)
    s = yaml_line(os.path.join(d, 'project.yaml'), 'style')
    if s:
        return s
    issues = sorted(glob.glob(os.path.join(d, '*', 'issue.yaml')), key=os.path.getmtime, reverse=True)
    for f in issues:
        s = yaml_line(f, 'style')
        if s:
            return s
    return ''


def slug(name):
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40]


def new_project(name, style, first_issue):
    """comics/<slug>/ with project.yaml, an empty _cast/ and, if asked, issue 1 from the template."""
    name = ' '.join(str(name).split())[:60]
    pid = slug(name)
    if not name or not pid or pid in NOT_PROJECTS or os.path.exists(os.path.join(COMICS, pid)):
        return None
    style = ' '.join(str(style or '').split())[:2000]
    d = os.path.join(COMICS, pid)
    os.makedirs(os.path.join(d, '_cast', 'sheets'))
    with open(os.path.join(d, 'project.yaml'), 'w', encoding='utf-8') as f:
        f.write('# One comic series: its issues are the folders next to this file; its reference sheets,\n'
                '# cast.json and series bible are in _cast/. Made by the comic studio.\n'
                f'name: {json.dumps(name, ensure_ascii=False)}\n')
        if style:
            f.write(f'style: {json.dumps(style, ensure_ascii=False)}\n')
    with open(os.path.join(d, '_cast', 'cast.json'), 'w', encoding='utf-8') as f:
        f.write('{}\n')
    with open(os.path.join(d, '_cast', 'comic-bible.md'), 'w', encoding='utf-8') as f:
        f.write(f'# {name}\n\nThe series bible: what the story is, who is in it, where it happens and how it looks.\n'
                'The studio shows this under Bible.\n\n## The series\n\n## Cast\n\n## Places\n\n## Look\n')
    tpl = os.path.join(COMICS, '_template', 'issue.yaml')
    if first_issue and os.path.exists(tpl):
        t = open(tpl, encoding='utf-8').read()
        t = re.sub(r'(?m)^series: .*$', 'series: ' + json.dumps(name.upper(), ensure_ascii=False), t)
        t = re.sub(r'(?m)^  tagline: .*$', '  tagline: ' + json.dumps(f'A {name} story', ensure_ascii=False), t)
        if style:
            t = re.sub(r'(?m)^style: .*$', lambda m: 'style: ' + json.dumps(style, ensure_ascii=False), t)
        os.makedirs(os.path.join(d, f'{pid}-01'))
        with open(os.path.join(d, f'{pid}-01', 'issue.yaml'), 'w', encoding='utf-8') as f:
            f.write(t)
    return pid


def projects():
    ids = ['_'] + [n for n in sorted(os.listdir(COMICS)) if project_dir(n)]
    out = []
    for pid in ids:
        d = project_dir(pid)
        iss = issues_in(pid)
        sheets = glob.glob(os.path.join(d, '_cast', 'sheets', '*.*'))
        if pid == '_' and not iss and not sheets and len(ids) > 1:
            continue                       # an empty comics/ folder next to series folders
        out.append({'id': pid, 'name': project_name(pid, d), 'issues': iss, 'sheets': len(sheets), 'style': project_style(pid)})
    return out


def issues():
    return [i for p in projects() for i in p['issues']]


def status(prefix):
    fs = [f for f in glob.glob(os.path.join(QUEUE, glob.escape(prefix) + '*')) if re.search(r'\.(job\.json|running|done|failed)$', f)]
    fs.sort(key=os.path.getmtime, reverse=True)
    out = []
    for f in fs[:8]:
        name = re.sub(r'\.(job\.json|running|done|failed)$', '', os.path.basename(f))
        state = ('waiting' if f.endswith('.job.json') else 'running' if f.endswith('.running')
                 else 'done' if f.endswith('.done') else 'failed')
        log = os.path.join(QUEUE, name + '.log')
        tail = open(log, encoding='utf-8', errors='replace').read().splitlines()[-4:] if os.path.exists(log) else []
        out.append({'name': name, 'state': state, 'when': time.strftime('%H:%M:%S', time.localtime(os.path.getmtime(f))), 'log': tail})
    return out


# ---------------------------------------------------------------- reference sheets
def cast_of(pid):
    d = os.path.join(project_dir(pid), '_cast')
    cj, sd = os.path.join(d, 'cast.json'), os.path.join(d, 'sheets')
    cast = json.load(open(cj, encoding='utf-8')) if os.path.exists(cj) else {}
    files = sorted(f for f in os.listdir(sd) if f.lower().endswith(('.png', '.jpg', '.jpeg'))) if os.path.isdir(sd) else []
    info = {}
    for sid in sorted(set(cast) | {os.path.splitext(f)[0] for f in files}):
        log = sheet_log(pid, sid)
        f = next((x for x in files if os.path.splitext(x)[0] == sid), None)
        info[sid] = {'file': f, 'stamp': int(os.path.getmtime(os.path.join(sd, f))) if f else 0,
                     'kind': log.get('kind') or ('place' if sid.startswith('place_') else 'character'),
                     'takes': len(glob.glob(os.path.join(d, 'sheet-takes', sid, 'take-*.png')))}
    return {'cast': cast, 'sheets': files, 'info': info}


def sheet_log(pid, sid):
    f = os.path.join(project_dir(pid), '_cast', 'sheet-takes', sid, 'takes.json')
    try:
        return json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}
    except ValueError:
        return {}


def sheet_detail(pid, sid):
    c = cast_of(pid)
    td = os.path.join(project_dir(pid), '_cast', 'sheet-takes', sid)
    log = sheet_log(pid, sid)
    fs = sorted(glob.glob(os.path.join(td, 'take-*.png')), key=lambda f: int(re.search(r'take-(\d+)', f).group(1)))
    takes = []
    for f in fs:
        n = int(re.search(r'take-(\d+)', f).group(1))
        takes.append({'n': n, 'file': f'sheet-takes/{sid}/' + os.path.basename(f), 'stamp': int(os.path.getmtime(f)),
                      **{k: v for k, v in (log.get('takes', {}).get(str(n)) or {}).items() if k in ('how', 'change', 'made', 'name')}})
    i = c['info'].get(sid) or {'file': None, 'stamp': 0, 'kind': 'place' if sid.startswith('place_') else 'character'}
    return {'id': sid, 'desc': c['cast'].get(sid, ''), 'kind': log.get('kind') or i['kind'],
            'file': ('sheets/' + i['file']) if i.get('file') else None, 'stamp': i.get('stamp', 0),
            'takes': takes, 'used': log.get('used')}


def write_log(pid, sid, log):
    td = os.path.join(project_dir(pid), '_cast', 'sheet-takes', sid)
    os.makedirs(td, exist_ok=True)
    with open(os.path.join(td, 'takes.json'), 'w', encoding='utf-8') as f:
        json.dump(log, f, indent=1)


def use_take(pid, sid, n):
    d = os.path.join(project_dir(pid), '_cast')
    src = os.path.join(d, 'sheet-takes', sid, f'take-{int(n):02d}.png')
    if not os.path.exists(src):
        return False
    os.makedirs(os.path.join(d, 'sheets'), exist_ok=True)
    for ext in ('.png', '.jpg', '.jpeg'):
        old = os.path.join(d, 'sheets', sid + ext)
        if os.path.exists(old):
            os.makedirs(os.path.join(d, 'sheets-old'), exist_ok=True)
            os.replace(old, os.path.join(d, 'sheets-old', f"{sid}-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}{ext}"))
    import shutil
    shutil.copyfile(src, os.path.join(d, 'sheets', sid + '.png'))
    log = sheet_log(pid, sid)
    log['used'] = int(n)
    write_log(pid, sid, log)
    return True


def next_take(pid, sid):
    td = os.path.join(project_dir(pid), '_cast', 'sheet-takes', sid)
    used = {int(re.search(r'take-(\d+)', f).group(1)) for f in glob.glob(os.path.join(td, 'take-*.png'))}
    n = 1
    while n in used:
        n += 1
    return n


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body=b'', typ='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', typ)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def json(self, obj, code=200):
        self.send(code, json.dumps(obj).encode())

    def file(self, f, query=''):
        if 'thumb' in query and f.lower().endswith(('.png', '.jpg', '.jpeg')):
            return self.send(200, thumb(f), 'image/jpeg')
        self.send(200, open(f, 'rb').read(), TYPES.get(os.path.splitext(f)[1].lower(), 'application/octet-stream'))

    def authorised(self):
        return secrets.compare_digest(self.headers.get('X-Studio-Token', ''), TOKEN)

    def body(self, limit=40 * 1024 * 1024):
        n = int(self.headers.get('Content-Length', 0))
        if n > limit:
            raise ValueError('too big')
        return self.rfile.read(n)

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        parts = path.strip('/').split('/')
        try:
            if path in ('/', '/studio.html'):
                html = open(os.path.join(HERE, 'studio.html'), encoding='utf-8').read().replace('__STUDIO_TOKEN__', TOKEN)
                return self.send(200, html.encode(), TYPES['.html'])
            if path == '/projects.json':
                return self.json(projects())
            if path == '/issues.json':
                return self.json(issues())
            if parts[0] == 'p' and len(parts) >= 3 and project_dir(parts[1]):
                pid, what, cast = parts[1], parts[2], os.path.join(project_dir(parts[1]), '_cast')
                if what == 'cast.json' and len(parts) == 3:
                    return self.json(cast_of(pid))
                if what == 'bible.md' and len(parts) == 3:
                    bf = os.path.join(cast, 'comic-bible.md')
                    return self.send(200, open(bf, 'rb').read() if os.path.exists(bf) else b'', 'text/plain; charset=utf-8')
                if what == 'f' and len(parts) >= 4:
                    f = under(cast, '/'.join(parts[3:]))
                    if f and os.path.isfile(f):
                        return self.file(f, u.query)
                if what == 'sheet' and len(parts) == 4 and OKSHEET.match(parts[3]):
                    return self.json(sheet_detail(pid, parts[3]))
                if what == 'status' and len(parts) == 3:
                    return self.json(status(f'studio-sheet-{pid}-'))
            if parts[0] == 'fonts' and len(parts) == 2:
                f = under(os.path.join(COMICS, 'fonts'), parts[1])
                if f and os.path.isfile(f):
                    return self.file(f)
            if parts[0] == 'c' and len(parts) >= 3 and issue_dir(parts[1]):
                f = under(issue_dir(parts[1]), '/'.join(parts[2:]))
                if f and os.path.isfile(f):
                    return self.file(f, u.query)
                if f and len(parts) == 3 and parts[2] in EMPTY_OK:
                    return self.send(200, b'{}')
            if parts[0] == 'takes' and len(parts) == 3 and issue_dir(parts[1]) and OKID.match(parts[2]):
                fs = sorted(glob.glob(os.path.join(issue_dir(parts[1]), 'panels', parts[2], 'take-*.png')))
                return self.json([f'panels/{parts[2]}/' + os.path.basename(f) for f in fs])
            if parts[0] == 'status' and len(parts) == 2 and OKISSUE.match(parts[1]):
                return self.json(status(f'studio-{parts[1]}-'))
            self.send(404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_PUT(self):
        parts = unquote(urlparse(self.path).path).strip('/').split('/')
        if parts[0] == 'save' and len(parts) == 2 and issue_dir(parts[1]):
            if not self.authorised():
                return self.send(403)
            body = self.body().decode('utf-8')
            try:
                json.loads(body)
            except ValueError:
                return self.send(400)
            d = issue_dir(parts[1])
            dest = os.path.join(d, 'edits.json')
            if os.path.exists(dest):
                os.replace(dest, os.path.join(d, 'edits.bak.json'))
            with open(dest, 'w', encoding='utf-8') as f:
                f.write(body)
            return self.json({'saved': True, 'when': time.strftime('%H:%M:%S')})
        if parts[0] == 'p' and len(parts) == 4 and project_dir(parts[1]) and OKSHEET.match(parts[3]):
            if not self.authorised():
                return self.send(403)
            pid, what, sid = parts[1], parts[2], parts[3]
            cast = os.path.join(project_dir(pid), '_cast')
            if what == 'cast':          # {"desc": "...", "kind": "character"}: the sheet's description and kind
                try:
                    req = json.loads(self.body(1 << 20).decode('utf-8'))
                except ValueError:
                    return self.send(400)
                os.makedirs(cast, exist_ok=True)
                cj = os.path.join(cast, 'cast.json')
                c = json.load(open(cj, encoding='utf-8')) if os.path.exists(cj) else {}
                if 'desc' in req:
                    c[sid] = ' '.join(str(req['desc']).split())
                    if os.path.exists(cj):
                        os.replace(cj, os.path.join(cast, 'cast.bak.json'))
                    with open(cj, 'w', encoding='utf-8') as f:
                        json.dump(c, f, indent=2, ensure_ascii=False)
                if req.get('kind') in ('character', 'creature', 'prop', 'place'):
                    log = sheet_log(pid, sid)
                    log['kind'] = req['kind']
                    write_log(pid, sid, log)
                return self.json(sheet_detail(pid, sid))
            if what == 'upload':        # an image of your own: kept as a new take and made the sheet
                try:
                    from PIL import Image
                    im = Image.open(io.BytesIO(self.body()))
                    im.load()
                except Exception:
                    return self.send(400)
                n = next_take(pid, sid)
                td = os.path.join(cast, 'sheet-takes', sid)
                os.makedirs(td, exist_ok=True)
                im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') else 'RGB').save(os.path.join(td, f'take-{n:02d}.png'))
                log = sheet_log(pid, sid)
                log.setdefault('takes', {})[str(n)] = {'how': 'uploaded', 'name': unquote(self.headers.get('X-File-Name', ''))[:80],
                                                       'made': time.strftime('%Y-%m-%d %H:%M')}
                write_log(pid, sid, log)
                use_take(pid, sid, n)
                return self.json(sheet_detail(pid, sid))
        self.send(404)

    def do_POST(self):
        u = urlparse(self.path)
        parts = unquote(u.path).strip('/').split('/')
        if parts == ['projects']:              # {"name", "style", "issue": true}: a new comic series
            if not self.authorised():
                return self.send(403)
            try:
                req = json.loads(self.body(1 << 20).decode('utf-8'))
            except ValueError:
                return self.send(400)
            pid = new_project(req.get('name', ''), req.get('style', ''), bool(req.get('issue')))
            return self.json({'id': pid}) if pid else self.json({'error': 'That name is empty or already used.'}, 409)
        if parts[0] == 'queue' and len(parts) == 3 and issue_dir(parts[1]):
            if not self.authorised():
                return self.send(403)
            ids = [i for i in parse_qs(u.query).get('ids', [''])[0].split(',') if OKID.match(i)]
            rel = os.path.relpath(os.path.join(issue_dir(parts[1]), 'issue.yaml'), ROOT).replace(os.sep, '/')
            job = {'cmd': 'pipeline', 'config': rel}
            if parts[2] == 'build':
                job['only'] = ['build']
            elif parts[2] == 'take' and ids:
                job['only'] = ids
                job['skip_finalize'] = True
            else:
                return self.send(400)
            return self.json({'queued': add_job(f"studio-{parts[1]}-{parts[2]}", job)})
        if parts[0] == 'p' and len(parts) == 4 and project_dir(parts[1]) and OKSHEET.match(parts[3]):
            if not self.authorised():
                return self.send(403)
            pid, what, sid = parts[1], parts[2], parts[3]
            if what == 'use':
                n = parse_qs(u.query).get('take', [''])[0]
                if not n.isdigit() or not use_take(pid, sid, int(n)):
                    return self.send(400)
                return self.json(sheet_detail(pid, sid))
            if what == 'paint':         # {"mode": "paint"|"edit", "text": "...", "takes": 3, "kind": "...", "from": "current"|n|"sheet:<id>"}
                try:
                    req = json.loads(self.body(1 << 20).decode('utf-8'))
                except ValueError:
                    return self.send(400)
                mode = 'edit' if req.get('mode') == 'edit' else 'paint'
                other = re.match(r'^sheet:([A-Za-z0-9_-]{1,60})$', str(req.get('from', '')))
                if mode == 'edit' and not str(req.get('text', '')).strip() and not other:
                    return self.send(400)
                item = {'id': sid, 'mode': mode, 'text': ' '.join(str(req.get('text', '')).split())[:1500],
                        'takes': max(1, min(int(req.get('takes', 1) or 1), 6))}
                if req.get('kind') in ('character', 'creature', 'prop', 'place'):
                    item['kind'] = req['kind']
                if mode == 'edit' and str(req.get('from', 'current')).isdigit():
                    item['from'] = int(req['from'])
                if mode == 'edit' and other:      # draw this sheet from another one (older, a relative)
                    item['from_sheet'] = other.group(1)
                name = f"studio-sheet-{pid}-{sid}-{mode}-{time.strftime('%Y%m%d-%H%M%S')}"
                jobs = os.path.join(project_dir(pid), '_cast', 'jobs')
                os.makedirs(jobs, exist_ok=True)
                proj_rel = os.path.relpath(project_dir(pid), ROOT).replace(os.sep, '/')
                with open(os.path.join(jobs, name + '.sheets.json'), 'w', encoding='utf-8') as f:
                    json.dump({'project': proj_rel, 'items': [item]}, f, indent=1)
                return self.json({'queued': add_job(name, {'cmd': 'pipeline', 'config': f'{proj_rel}/_cast/jobs/{name}.sheets.json'}, exact=True)})
        self.send(404)


def add_job(name, job, exact=False):
    if not exact:
        name = f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
    os.makedirs(QUEUE, exist_ok=True)
    with open(os.path.join(QUEUE, name + '.job.json'), 'w', encoding='utf-8') as f:
        json.dump(job, f)
    return name


def main():
    global TOKEN
    ap = argparse.ArgumentParser(description='Comic Studio server')
    ap.add_argument('--port', type=int, help='default: the first free port from 8790 to 8799')
    ap.add_argument('--no-browser', action='store_true', help="don't open the browser")
    ap.add_argument('--token', help=argparse.SUPPRESS)       # fixed key, for automated tests
    a = ap.parse_args()
    if a.token:
        TOKEN = a.token
    server = None
    for port in ([a.port] if a.port else range(8790, 8800)):
        try:
            server = http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler)
            break
        except OSError:
            continue
    if not server:
        sys.exit('No free port between 8790 and 8799. Is the studio already open?')
    url = f'http://127.0.0.1:{server.server_address[1]}/'
    print(f'Comic Studio: {url}')
    print(f'  Issues: {COMICS}')
    print('  Edits are saved to each issue\'s edits.json. Rebuilds and new takes go to the ComfyUI queue,')
    print('  so ComfyUI (with the comic_studio_queue add-on) must be open for those. Ctrl+C to stop.')
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')


if __name__ == '__main__':
    main()
