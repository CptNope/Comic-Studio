#!/usr/bin/env python3
"""models.py: download model files for ComfyUI in the background, resumably.

    python models.py start <list.json> <models dir> <log file>     start a detached download
    python models.py fetch <list.json> <models dir> <log file>     download now (what start runs)

list.json: [{"dir": "diffusion_models", "file": "x.safetensors", "url": "https://...", "gb": 4.07}, ...]
A file already in <models dir>/<dir>/ is skipped; a partial download (.part) is resumed.
"""
import json, os, subprocess, sys, time


def missing(models, root):
    return [m for m in models if not os.path.exists(os.path.join(root, m['dir'], m['file']))]


def fetch(models, root, log_path):
    import urllib.request, urllib.error

    def log(msg):
        line = time.strftime('%H:%M:%S ') + msg
        print(line, flush=True)
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    for m in models:
        dest = os.path.join(root, m['dir'], m['file'])
        if os.path.exists(dest):
            log(f"have {m['file']}")
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        part = dest + '.part'
        for attempt in range(1, 6):
            have = os.path.getsize(part) if os.path.exists(part) else 0
            log(f"downloading {m['file']} ({m.get('gb', '?')} GB) to {os.path.dirname(dest)}"
                + (f", resuming at {have / 1e9:.2f} GB" if have else ''))
            try:
                hdr = {'User-Agent': 'sprite-tools'}
                if have:
                    hdr['Range'] = f'bytes={have}-'
                with urllib.request.urlopen(urllib.request.Request(m['url'], headers=hdr), timeout=60) as r, \
                        open(part, 'ab' if have and r.status == 206 else 'wb') as f:
                    last = time.time()
                    while True:
                        chunk = r.read(1 << 22)
                        if not chunk:
                            break
                        f.write(chunk)
                        if time.time() - last > 60:
                            log(f"  {m['file']}: {f.tell() / 1e9:.2f} GB")
                            last = time.time()
                os.replace(part, dest)
                log(f"done {m['file']}")
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    log(f"FAILED {m['file']}: the site wants a login ({e.code}). Download it in a browser from "
                        f"{m['url']} into {os.path.dirname(dest)}")
                    break
                log(f"  {m['file']}: {e} (try {attempt} of 5)")
                time.sleep(20 * attempt)
            except Exception as e:
                log(f"  {m['file']}: {e} (try {attempt} of 5)")
                time.sleep(20 * attempt)
    log('all models present' if not missing(models, root) else 'some models missing: '
        + ', '.join(m['file'] for m in missing(models, root)))


def start(models, root, log_path, list_path=None):
    """Start fetch() in a detached process and return at once."""
    if not missing(models, root):
        return False
    if list_path is None:
        list_path = log_path + '.models.json'
        json.dump(models, open(list_path, 'w'))
    kw = {'creationflags': 0x00000008 | 0x00000200} if os.name == 'nt' else {'start_new_session': True}
    subprocess.Popen([sys.executable, os.path.abspath(__file__), 'fetch', list_path, root, log_path],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)
    return True


if __name__ == '__main__':
    cmd, lst, root, log_path = sys.argv[1:5]
    models = json.load(open(lst))
    if cmd == 'fetch':
        fetch(models, root, log_path)
    else:
        print('started' if start(models, root, log_path, lst) else 'all models present')
