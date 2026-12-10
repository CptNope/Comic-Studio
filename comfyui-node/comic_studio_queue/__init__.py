"""Comic Studio queue: run comic jobs dropped into a folder, so the studio, the launchers or an
assistant with file access (but no terminal) can drive ComfyUI.

Install: copy this folder into the custom_nodes folder ComfyUI actually loads (on Comfy
Desktop that is the install's own .../ComfyUI-Installs/ComfyUI/ComfyUI/custom_nodes, not
Documents/ComfyUI/custom_nodes) and restart ComfyUI. The console then says
"[comic_studio_queue] watching ...".

It watches <comic-studio>/queue/, where <comic-studio> is the folder you cloned this repo to:
set COMIC_STUDIO_DIR to it, or put it next to ComfyUI's output folder as "comic-studio"
(Documents/ComfyUI/comic-studio on Comfy Desktop). COMIC_STUDIO_QUEUE_DIR overrides the queue.

Jobs are *.job.json files like:

    {"cmd": "pipeline", "config": "comics/my-comic-01/issue.yaml"}                     paint + build
    {"cmd": "pipeline", "config": "comics/my-comic-01/issue.yaml", "only": ["p02_1"],
     "skip_finalize": true}                                                            one new take
    {"cmd": "pipeline", "config": "comics/my-comic-01/issue.yaml", "only": ["build"]}  build only
    {"cmd": "pipeline", "config": "comics/my-comic-01/issue.facefix.json"}             face fixes
    {"cmd": "status"}            {"cmd": "check"}

"pipeline" runs pipeline.py, which hands issue files to comic.py; its output goes to
<name>.log in the queue folder while it runs. The job file is renamed to .running, then the
result is written to <name>.result.json (exit code and log) and the job file to .done or .failed.

Safety: only the commands above run, with arguments built from a fixed set of fields; every
path must stay inside the comic-studio folder. Nothing else is executed.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

POLL_SECONDS = 2
ALLOWED = {"generate", "status", "check", "pipeline"}
NAME = "comic-studio"
TOKEN = re.compile(r"^[A-Za-z0-9_:.\-]{1,80}$")


def _tools_dir():
    """COMIC_STUDIO_DIR, else comic-studio/ next to ComfyUI's output folder (Documents/ComfyUI
    on Comfy Desktop), else next to custom_nodes/."""
    if os.environ.get("COMIC_STUDIO_DIR"):
        return os.environ["COMIC_STUDIO_DIR"]
    bases = []
    try:
        import folder_paths
        bases.append(os.path.dirname(folder_paths.get_output_directory()))
    except Exception:
        pass
    bases.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    candidates = [os.path.join(b, n) for b in bases for n in (NAME, "Comic-Studio")]
    for c in candidates:
        if os.path.isdir(c):
            return c
    return candidates[0]


def _server_url():
    try:
        from comfy.cli_args import args
        host = args.listen if args.listen not in (None, "", "0.0.0.0", "::") else "127.0.0.1"
        return f"http://{host.split(',')[0]}:{args.port}"
    except Exception:
        return os.environ.get("COMFY_URL", "http://127.0.0.1:8188")


def _inside(root, rel):
    if rel is None:
        return None
    if not isinstance(rel, str) or rel.startswith(("/", "\\")) or ":" in rel:
        raise ValueError(f"path must be relative to the comic-studio folder: {rel!r}")
    full = os.path.realpath(os.path.join(root, rel))
    if os.path.commonpath([full, os.path.realpath(root)]) != os.path.realpath(root):
        raise ValueError(f"path leaves the comic-studio folder: {rel!r}")
    return full


def _build_command(job, tools, url):
    cmd = job.get("cmd")
    if cmd not in ALLOWED:
        raise ValueError(f"unknown cmd {cmd!r}; allowed: {sorted(ALLOWED)}")
    cwd = _inside(tools, job.get("cwd", "."))
    if cmd == "pipeline":
        script = os.path.join(tools, "pipeline.py")
        if not os.path.exists(script):
            raise ValueError("pipeline.py is missing from the comic-studio folder")
        argv = [sys.executable, script, "--url", url, "--config", _inside(tools, job["config"])]
        if job.get("only"):
            only = [str(x) for x in job["only"]]
            if not all(TOKEN.match(x) for x in only):
                raise ValueError("job names may only use letters, digits and _ : . -")
            argv += ["--only", *only]
        if job.get("limit") is not None:
            argv += ["--limit", str(int(job["limit"]))]
        if job.get("skip_finalize"):
            argv += ["--skip-finalize"]
        return argv, os.path.dirname(script), 1
    script = os.path.join(tools, "comfy.py")
    if not os.path.exists(script):
        raise ValueError("comfy.py is missing from the comic-studio folder")
    argv = [sys.executable, script, "--url", url, cmd]
    if cmd == "check" and job.get("bible"):
        argv += ["--bible", _inside(cwd, job["bible"])]
    if cmd == "generate":
        for key in ("bible", "requests", "workflow", "out"):
            if job.get(key):
                argv += [f"--{key}", _inside(cwd, job[key])]
        if job.get("batch"):
            argv += ["--batch", str(int(job["batch"]))]
        if job.get("only"):
            argv += ["--only", *[str(x) for x in job["only"]]]
        argv += ["--timeout", str(int(job.get("timeout", 3600)))]
    return argv, cwd, max(1, min(int(job.get("repeat", 1)), 20))


def _run(path, tools, url):
    name = os.path.basename(path)[: -len(".job.json")]
    running = path[: -len(".job.json")] + ".running"
    os.replace(path, running)
    started = time.time()
    result = {"job": name, "started": started, "url": url, "runs": []}
    ok = True
    try:
        with open(running, encoding="utf-8") as f:
            job = json.load(f)
        argv, cwd, repeat = _build_command(job, tools, url)
        log_path = running[: -len(".running")] + ".log"
        for _ in range(repeat):
            with open(log_path, "a", encoding="utf-8") as log:
                p = subprocess.run(argv, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                   env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"})
            with open(log_path, encoding="utf-8", errors="replace") as log:
                tail = log.read()[-20000:]
            result["runs"].append({"exit": p.returncode, "log": tail})
            if p.returncode:
                ok = False
                break
    except Exception as e:  # bad job file: report, never crash ComfyUI
        ok = False
        result["error"] = str(e)
    result["seconds"] = round(time.time() - started, 1)
    result["ok"] = ok
    base = running[: -len(".running")]
    with open(base + ".result.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    os.replace(running, base + (".done" if ok else ".failed"))


def _loop():
    tools = _tools_dir()
    queue = os.environ.get("COMIC_STUDIO_QUEUE_DIR") or os.path.join(tools, "queue")
    os.makedirs(queue, exist_ok=True)
    time.sleep(5)  # let the server finish starting
    url = _server_url()
    print(f"[comic_studio_queue] watching {queue} (server {url})")
    worker = None
    current = None
    while True:
        try:
            if worker is not None and not worker.is_alive():
                worker, current = None, None
            with open(os.path.join(queue, "_watcher.json"), "w", encoding="utf-8") as f:
                json.dump({"alive": time.time(), "pid": os.getpid(), "url": url, "busy": current,
                           "queue": queue, "tools": tools}, f)
            if worker is None:  # one job at a time, in the background so the heartbeat continues
                for entry in sorted(os.listdir(queue)):
                    if entry.endswith(".job.json"):
                        current = entry
                        worker = threading.Thread(target=_run, args=(os.path.join(queue, entry), tools, url),
                                                  name="comic_studio_queue_job", daemon=True)
                        worker.start()
                        break
        except Exception as e:
            print(f"[comic_studio_queue] {e}")
        time.sleep(POLL_SECONDS)


if not os.environ.get("COMIC_STUDIO_QUEUE_DISABLE"):
    threading.Thread(target=_loop, name="comic_studio_queue", daemon=True).start()
