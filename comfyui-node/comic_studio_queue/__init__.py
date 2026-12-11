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

While a job runs the computer is kept awake (Windows: SetThreadExecutionState; macOS: caffeinate),
so a long run isn't cut off by sleep; set COMIC_STUDIO_ALLOW_SLEEP=1 to turn that off. A job still
marked .running when ComfyUI starts was cut off by a crash or restart: it goes back in the queue
(painting skips takes that already exist, so it carries on), up to twice; after that it is marked
.failed so a job that keeps crashing ComfyUI can't loop.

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


MAX_RESUMES = 2


def _resume_stale(queue):
    """Jobs left as .running by a crash or restart (only one watcher runs per queue, so at startup
    nothing is really running): back to .job.json, or .failed after MAX_RESUMES tries."""
    for entry in sorted(os.listdir(queue)):
        if not entry.endswith(".running"):
            continue
        running = os.path.join(queue, entry)
        base = running[: -len(".running")]
        try:
            with open(running, encoding="utf-8") as f:
                job = json.load(f)
            tries = int(job.get("_resumed", 0)) + 1
            with open(base + ".log", "a", encoding="utf-8") as log:
                log.write(f"\n[comic_studio_queue] cut off by a restart; {'resuming' if tries <= MAX_RESUMES else 'giving up'}"
                          f" (try {tries})\n")
            if tries > MAX_RESUMES:
                with open(base + ".result.json", "w", encoding="utf-8") as f:
                    json.dump({"job": os.path.basename(base), "ok": False,
                               "error": f"cut off by a restart {tries} times"}, f, indent=1)
                os.replace(running, base + ".failed")
                continue
            job["_resumed"] = tries
            with open(running, "w", encoding="utf-8") as f:
                json.dump(job, f, indent=1)
            os.replace(running, base + ".job.json")
            print(f"[comic_studio_queue] resuming {os.path.basename(base)} (cut off by a restart)")
        except Exception as e:
            print(f"[comic_studio_queue] could not resume {entry}: {e}")


class _Awake:
    """Keep the computer from sleeping while a job runs. Windows ties the request to the calling
    thread, so set() is only ever called from the watcher loop's thread."""
    def __init__(self):
        self.on = False
        self.proc = None
        self.allowed = not os.environ.get("COMIC_STUDIO_ALLOW_SLEEP")

    def set(self, on):
        if not self.allowed or on == self.on:
            return
        self.on = on
        try:
            if sys.platform == "win32":
                import ctypes
                ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
            elif sys.platform == "darwin":
                if on:
                    self.proc = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
                elif self.proc:
                    self.proc.terminate()
                    self.proc = None
        except Exception as e:
            print(f"[comic_studio_queue] keep-awake: {e}")


def _loop():
    tools = _tools_dir()
    queue = os.environ.get("COMIC_STUDIO_QUEUE_DIR") or os.path.join(tools, "queue")
    os.makedirs(queue, exist_ok=True)
    time.sleep(5)  # let the server finish starting
    url = _server_url()
    _resume_stale(queue)
    awake = _Awake()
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
            awake.set(worker is not None)
        except Exception as e:
            print(f"[comic_studio_queue] {e}")
        time.sleep(POLL_SECONDS)


if not os.environ.get("COMIC_STUDIO_QUEUE_DISABLE"):
    threading.Thread(target=_loop, name="comic_studio_queue", daemon=True).start()
