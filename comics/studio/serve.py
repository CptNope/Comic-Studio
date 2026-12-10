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
OKN = re.compile(r'^[A-Za-z0-9_.-]+$')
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


def issues():
    out = []
    for d in sorted(os.listdir(COMICS)):
        if d.startswith('_') or not os.path.exists(os.path.join(COMICS, d, 'issue.yaml')):
            continue
        lay = os.path.join(COMICS, d, 'out', 'layout.json')
        out.append({'id': d, 'built': os.path.exists(lay),
                    'panels': len(glob.glob(os.path.join(COMICS, d, 'panels', 'p*'))),
                    'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(lay))) if os.path.exists(lay) else ''})
    return out


def status(iss):
    fs = [f for f in glob.glob(os.path.join(QUEUE, f'studio-{iss}-*')) if re.search(r'\.(job\.json|running|done|failed)$', f)]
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

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        parts = path.strip('/').split('/')
        try:
            if path in ('/', '/studio.html'):
                html = open(os.path.join(HERE, 'studio.html'), encoding='utf-8').read().replace('__STUDIO_TOKEN__', TOKEN)
                return self.send(200, html.encode(), TYPES['.html'])
            if path == '/issues.json':
                return self.json(issues())
            if path == '/cast.json':
                cj, sd = os.path.join(COMICS, '_cast', 'cast.json'), os.path.join(COMICS, '_cast', 'sheets')
                cast = json.load(open(cj, encoding='utf-8')) if os.path.exists(cj) else {}
                sheets = sorted(f for f in os.listdir(sd) if f.lower().endswith(('.png', '.jpg', '.jpeg'))) if os.path.isdir(sd) else []
                return self.json({'cast': cast, 'sheets': sheets})
            if path == '/bible.md':
                bf = os.path.join(COMICS, '_cast', 'comic-bible.md')
                return self.send(200, open(bf, 'rb').read() if os.path.exists(bf) else b'', 'text/plain; charset=utf-8')
            if parts[0] == 'cast' and len(parts) == 2:
                f = under(os.path.join(COMICS, '_cast', 'sheets'), parts[1])
                if f and os.path.isfile(f):
                    return self.file(f, u.query)
            if parts[0] == 'fonts' and len(parts) == 2:
                f = under(os.path.join(COMICS, 'fonts'), parts[1])
                if f and os.path.isfile(f):
                    return self.file(f)
            if parts[0] == 'c' and len(parts) >= 3 and OKN.match(parts[1]):
                f = under(os.path.join(COMICS, parts[1]), '/'.join(parts[2:]))
                if f and os.path.isfile(f):
                    return self.file(f, u.query)
                if f and len(parts) == 3 and parts[2] in EMPTY_OK:
                    return self.send(200, b'{}')
            if parts[0] == 'takes' and len(parts) == 3 and OKN.match(parts[1]) and OKID.match(parts[2]):
                fs = sorted(glob.glob(os.path.join(COMICS, parts[1], 'panels', parts[2], 'take-*.png')))
                return self.json([f'panels/{parts[2]}/' + os.path.basename(f) for f in fs])
            if parts[0] == 'status' and len(parts) == 2 and OKN.match(parts[1]):
                return self.json(status(parts[1]))
            self.send(404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_PUT(self):
        parts = unquote(urlparse(self.path).path).strip('/').split('/')
        if parts[0] == 'save' and len(parts) == 2 and OKN.match(parts[1]) \
                and os.path.exists(os.path.join(COMICS, parts[1], 'issue.yaml')):
            if not self.authorised():
                return self.send(403)
            body = self.rfile.read(int(self.headers.get('Content-Length', 0))).decode('utf-8')
            try:
                json.loads(body)
            except ValueError:
                return self.send(400)
            dest = os.path.join(COMICS, parts[1], 'edits.json')
            if os.path.exists(dest):
                os.replace(dest, os.path.join(COMICS, parts[1], 'edits.bak.json'))
            with open(dest, 'w', encoding='utf-8') as f:
                f.write(body)
            return self.json({'saved': True, 'when': time.strftime('%H:%M:%S')})
        self.send(404)

    def do_POST(self):
        u = urlparse(self.path)
        parts = unquote(u.path).strip('/').split('/')
        if parts[0] == 'queue' and len(parts) == 3 and OKN.match(parts[1]) \
                and os.path.exists(os.path.join(COMICS, parts[1], 'issue.yaml')):
            if not self.authorised():
                return self.send(403)
            ids = [i for i in parse_qs(u.query).get('ids', [''])[0].split(',') if OKID.match(i)]
            job = {'cmd': 'pipeline', 'config': f'comics/{parts[1]}/issue.yaml'}
            if parts[2] == 'build':
                job['only'] = ['build']
            elif parts[2] == 'take' and ids:
                job['only'] = ids
                job['skip_finalize'] = True
            else:
                return self.send(400)
            name = f"studio-{parts[1]}-{parts[2]}-{time.strftime('%Y%m%d-%H%M%S')}"
            os.makedirs(QUEUE, exist_ok=True)
            with open(os.path.join(QUEUE, name + '.job.json'), 'w', encoding='utf-8') as f:
                json.dump(job, f)
            return self.json({'queued': name})
        self.send(404)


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
