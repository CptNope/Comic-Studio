#!/usr/bin/env python3
"""Talk to a local ComfyUI server for sprite generation.

Subcommands:
  status    server, version, GPU, VRAM, queue
  check     required nodes and models present / missing
  generate  queue one batch per requests.csv row using an API-format workflow,
            wait, download images, write a manifest

Standard library only. Run from the game repo root.
"""
import argparse
import copy
import csv
import json
import mimetypes
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

CANDIDATE_URLS = ["http://127.0.0.1:8188", "http://127.0.0.1:8000"]

REQUIRED_NODES = {
    "core": ["SaveImage", "LoadImage", "CLIPTextEncode", "LoraLoaderModelOnly"],
    "ComfyUI-PixelArt-Detector": ["PixelArtDetectorToImage", "PixelArtDetectorConverter"],
}
OPTIONAL_NODES = {
    "background removal (ComfyUI-RMBG or core)": ["RMBG", "BiRefNetRMBG", "RemoveBackground", "BiRefNetRemoveBackground"],
    "ComfyUI-GGUF": ["UnetLoaderGGUF"],
}
EXPECTED_MODELS = {
    "diffusion_models": ["flux-2-klein-4b"],
    "text_encoders": ["qwen_3_4b"],
    "vae": ["flux2-vae"],
}


# ---------------------------------------------------------------- HTTP helpers
class Comfy:
    def __init__(self, url):
        self.url = url.rstrip("/")

    def _req(self, path, data=None, headers=None, timeout=30):
        req = urllib.request.Request(self.url + path, data=data, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def get_json(self, path, timeout=30):
        return json.loads(self._req(path, timeout=timeout))

    def post_json(self, path, payload):
        body = json.dumps(payload).encode()
        try:
            return json.loads(self._req(path, body, {"Content-Type": "application/json"}))
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            raise SystemExit(f"ComfyUI rejected the request ({e.code}):\n{detail}")

    def upload_image(self, path):
        boundary = uuid.uuid4().hex
        name = os.path.basename(path)
        ctype = mimetypes.guess_type(name)[0] or "image/png"
        with open(path, "rb") as f:
            content = f.read()
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n".encode(),
            (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
             f"Content-Type: {ctype}\r\n\r\n").encode() + content + b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
        data = b"".join(parts)
        res = json.loads(self._req("/upload/image", data,
                                   {"Content-Type": f"multipart/form-data; boundary={boundary}"}))
        sub = res.get("subfolder") or ""
        return f"{sub}/{res['name']}" if sub else res["name"]

    def download(self, filename, subfolder, ftype, dest):
        q = urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": ftype})
        data = self._req(f"/view?{q}", timeout=120)
        with open(dest, "wb") as f:
            f.write(data)


def find_server(explicit=None):
    urls = [explicit] if explicit else ([os.environ["COMFY_URL"]] if os.environ.get("COMFY_URL") else []) + CANDIDATE_URLS
    for url in urls:
        try:
            c = Comfy(url)
            c.get_json("/system_stats", timeout=5)
            return c
        except Exception:
            continue
    raise SystemExit(
        "Could not reach ComfyUI at " + ", ".join(urls) +
        ".\nStart ComfyUI (or pass --url / set COMFY_URL). This script must run on the same computer as ComfyUI.")


# ---------------------------------------------------------------- status/check
def cmd_status(args):
    c = find_server(args.url)
    s = c.get_json("/system_stats")
    sysinfo = s.get("system", {})
    print(f"ComfyUI: {c.url}")
    print(f"Version: {sysinfo.get('comfyui_version', 'unknown')}  Python: {sysinfo.get('python_version', '?').split()[0]}  OS: {sysinfo.get('os', '?')}")
    for d in s.get("devices", []):
        gb = lambda b: f"{(b or 0) / 1024**3:.1f} GB"
        print(f"GPU: {d.get('name')}  VRAM total {gb(d.get('vram_total'))}, free {gb(d.get('vram_free'))}")
    try:
        q = c.get_json("/queue")
        print(f"Queue: {len(q.get('queue_running', []))} running, {len(q.get('queue_pending', []))} pending")
    except Exception:
        pass


def list_models(c, folder):
    try:
        return c.get_json(f"/models/{folder}")
    except Exception:
        return None


def cmd_check(args):
    c = find_server(args.url)
    nodes = c.get_json("/object_info", timeout=120)
    ok = True
    print("Nodes")
    for pack, classes in REQUIRED_NODES.items():
        missing = [n for n in classes if n not in nodes]
        print(f"  [{'ok' if not missing else 'MISSING'}] {pack}" + (f": {', '.join(missing)}" if missing else ""))
        ok &= not missing
    for pack, classes in OPTIONAL_NODES.items():
        found = [n for n in classes if n in nodes]
        print(f"  [{'ok' if found else 'optional, not found'}] {pack}")
    print("Models")
    for folder, wants in EXPECTED_MODELS.items():
        files = list_models(c, folder)
        if files is None:
            print(f"  [?] {folder}: this ComfyUI version doesn't list models over the API")
            continue
        for w in wants:
            hit = [f for f in files if w.lower() in f.lower()]
            print(f"  [{'ok' if hit else 'MISSING'}] {folder}: {hit[0] if hit else w + '*'}")
            ok &= bool(hit)
    loras = list_models(c, "loras")
    if loras is not None:
        print(f"  LoRAs installed ({len(loras)}): " + (", ".join(loras[:25]) or "none"))
    if args.bible:
        bible = load_bible(args.bible)
        lf = (bible.get("lora") or {}).get("file")
        if lf and loras is not None and lf not in loras:
            print(f"  [MISSING] art bible LoRA {lf} is not in models/loras")
            ok = False
    print("\nAll required pieces present." if ok else "\nSome required pieces are missing; see references/pipeline.md.")


# ---------------------------------------------------------------- art bible
def load_bible(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.endswith(".json"):
        return json.loads(text)
    try:
        import yaml
    except ImportError:
        raise SystemExit("Reading a YAML art bible needs PyYAML: pip install pyyaml (or use a .json bible)")
    return yaml.safe_load(text) or {}


def resolve(path, bible_path):
    """Resolve a bible-relative path: try cwd, then the repo root above art/."""
    if not path or os.path.isabs(path) or os.path.exists(path):
        return path
    root = os.path.dirname(os.path.dirname(os.path.abspath(bible_path)))
    alt = os.path.join(root, path)
    return alt if os.path.exists(alt) else path


# ---------------------------------------------------------------- workflow patching
def is_link(v):
    return isinstance(v, list) and len(v) == 2 and isinstance(v[1], int)


def by_title(wf, title):
    return [nid for nid, n in wf.items() if (n.get("_meta") or {}).get("title") == title]


def pick(wf, title, classes=None, has_input=None, required=True, what=""):
    ids = by_title(wf, title)
    if not ids:
        ids = [nid for nid, n in wf.items()
               if (classes is None or n.get("class_type") in classes)
               and (has_input is None or any(k in n.get("inputs", {}) and not is_link(n["inputs"][k]) for k in has_input))]
    if len(ids) == 1:
        return ids[0]
    if not ids and not required:
        return None
    reason = "none found" if not ids else f"{len(ids)} candidates ({', '.join(ids)})"
    if required:
        raise SystemExit(f"Can't tell which node is the {what}: {reason}. Title it {title} in ComfyUI and re-export (API).")
    return None


def set_input(wf, nid, key, value):
    inputs = wf[nid]["inputs"]
    if key in inputs and is_link(inputs[key]):
        raise SystemExit(f"Node {nid} ({wf[nid]['class_type']}) gets '{key}' from another node; set it on that node or title the source node.")
    inputs[key] = value


def build_jobs(bible, bible_path, workflow, rows, batch_override=None, ref_name=None):
    w = copy.deepcopy(workflow)
    if "nodes" in w and "links" in w:
        raise SystemExit("This is a UI-format workflow. In ComfyUI use Workflow -> Export (API) and pass that file.")
    m = {}
    m["prompt"] = pick(w, "SPRITE_PROMPT", classes={"CLIPTextEncode", "TextEncodeQwenImageEditPlus", "TextEncodeQwenImageEdit"}, what="positive prompt")
    m["seed"] = pick(w, "SPRITE_SEED", has_input=["seed", "noise_seed"], what="seed / sampler")
    m["save"] = pick(w, "SPRITE_SAVE", classes={"SaveImage"}, what="SaveImage")
    m["latent"] = pick(w, "SPRITE_LATENT", has_input=["batch_size"], required=False)
    m["lora"] = pick(w, "SPRITE_LORA", classes={"LoraLoaderModelOnly", "LoraLoader"}, required=False)
    m["ref"] = by_title(w, "SPRITE_REF")[0] if by_title(w, "SPRITE_REF") else None
    m["negative"] = by_title(w, "SPRITE_NEGATIVE")[0] if by_title(w, "SPRITE_NEGATIVE") else None
    prompt_key = "prompt" if "prompt" in w[m["prompt"]]["inputs"] and "text" not in w[m["prompt"]]["inputs"] else "text"
    seed_key = "seed" if "seed" in w[m["seed"]]["inputs"] else "noise_seed"

    lo, hi = (bible.get("seeds") or [0, 2**31 - 1])[:2]
    batch = batch_override or bible.get("batch") or 8
    gw, gh = (bible.get("generate_at") or [1024, 1024])[:2]
    lora = bible.get("lora") or {}
    game = bible.get("game", "game").strip().lower().replace(" ", "-")

    jobs = []
    for row in rows:
        wf = copy.deepcopy(w)
        if (row.get("prompt") or "").strip():
            text = row["prompt"].strip()          # a game that ships ready-made prompts
        else:
            parts = [row.get("subject", "").strip(), row.get("pose", "").strip(), row.get("direction", "").strip()]
            body = ", ".join(p for p in parts if p)
            text = f"{bible.get('prompt_prefix', '')}{body}{bible.get('prompt_suffix', '')}"
            extras = ["outline", "light"] + ([] if row.get("direction", "").strip() else ["view"])
            for word in extras:
                if bible.get(word) and str(bible[word]).lower() not in text.lower():
                    text += f", {bible[word]}"
        seed = random.randint(int(lo), int(hi))
        set_input(wf, m["prompt"], prompt_key, text)
        set_input(wf, m["seed"], seed_key, seed)
        set_input(wf, m["save"], "filename_prefix", f"{game}/{row['name']}")
        if m["latent"]:
            ins = wf[m["latent"]]["inputs"]
            set_input(wf, m["latent"], "batch_size", int(batch))
            if "width" in ins and not is_link(ins["width"]):
                # per-row size (e.g. wide animation strips), multiples of 16
                rw = int(row.get("width") or gw) // 16 * 16
                rh = int(row.get("height") or gh) // 16 * 16
                ins["width"], ins["height"] = rw, rh
        if m["lora"]:
            if lora.get("file"):
                set_input(wf, m["lora"], "lora_name", lora["file"])
                set_input(wf, m["lora"], "strength_model", float(lora.get("strength", 0.8)))
            else:
                set_input(wf, m["lora"], "strength_model", 0.0)
        negative = (row.get("negative") or "").strip() or bible.get("negative")
        if m["negative"] and negative is not None:
            set_input(wf, m["negative"], "text", negative)
        if m["ref"] and ref_name:
            set_input(wf, m["ref"], "image", ref_name)
        jobs.append({"name": row["name"], "prompt": text, "seed": seed, "batch": batch,
                     "lora": lora.get("file") or None, "workflow": wf})
    return m, jobs


def cmd_generate(args):
    bible = load_bible(args.bible)
    wf_path = resolve(args.workflow or bible.get("workflow") or "art/workflows/sprite-gen_api.json", args.bible)
    if not os.path.exists(wf_path):
        raise SystemExit(f"No API-format workflow at {wf_path}. See SKILL.md step 3.")
    with open(wf_path, encoding="utf-8") as f:
        workflow = json.load(f)
    with open(resolve(args.requests, args.bible), newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("name")]
    if args.only:
        rows = [r for r in rows if r["name"] in args.only]
    if not rows:
        raise SystemExit("No request rows to run.")

    ref_path = resolve(bible.get("reference_grid"), args.bible)
    has_ref_node = bool(by_title(workflow, "SPRITE_REF"))
    m, jobs = build_jobs(bible, args.bible, workflow, rows, args.batch,
                         ref_name="(uploaded on run)" if has_ref_node else None)

    print("Node mapping: " + ", ".join(f"{k}={v} ({workflow[v]['class_type']})" for k, v in m.items() if v))
    if has_ref_node and not (ref_path and os.path.exists(ref_path)):
        print(f"Warning: workflow has SPRITE_REF but reference grid {ref_path!r} doesn't exist; the node keeps its current image.")
    if args.dry_run:
        for j in jobs:
            print(f"- {j['name']}: seed {j['seed']}, batch {j['batch']}\n  {j['prompt']}")
        if args.dump:
            with open(args.dump, "w", encoding="utf-8") as f:
                json.dump(jobs[0]["workflow"], f, indent=2)
            print(f"First patched workflow written to {args.dump}")
        return

    c = find_server(args.url)
    if has_ref_node and ref_path and os.path.exists(ref_path):
        ref_name = c.upload_image(ref_path)
        for j in jobs:
            j["workflow"][m["ref"]]["inputs"]["image"] = ref_name
        print(f"Uploaded reference grid as {ref_name}")

    client_id = uuid.uuid4().hex
    for j in jobs:
        res = c.post_json("/prompt", {"prompt": j["workflow"], "client_id": client_id})
        j["prompt_id"] = res["prompt_id"]
        print(f"Queued {j['name']} ({j['prompt_id']})")

    os.makedirs(args.out, exist_ok=True)
    manifest_path = os.path.join(args.out, "manifest.json")
    manifest = json.load(open(manifest_path)) if os.path.exists(manifest_path) else []
    deadline = time.time() + args.timeout
    pending = list(jobs)
    while pending and time.time() < deadline:
        for j in list(pending):
            hist = c.get_json(f"/history/{j['prompt_id']}")
            entry = hist.get(j["prompt_id"])
            if not entry:
                continue
            status = (entry.get("status") or {}).get("status_str")
            files = []
            for out in (entry.get("outputs") or {}).values():
                for img in out.get("images", []):
                    if img.get("type") != "output":
                        continue
                    dest_dir = os.path.join(args.out, j["name"])
                    os.makedirs(dest_dir, exist_ok=True)
                    dest = os.path.join(dest_dir, img["filename"])
                    c.download(img["filename"], img.get("subfolder", ""), img["type"], dest)
                    files.append(dest)
            if status == "error" or not files:
                print(f"! {j['name']} failed: {json.dumps((entry.get('status') or {}).get('messages', []))[:500]}")
            else:
                print(f"Done {j['name']}: {len(files)} image(s) -> {os.path.join(args.out, j['name'])}")
            manifest.append({k: j[k] for k in ("name", "prompt", "seed", "batch", "lora", "prompt_id")} | {"files": files})
            pending.remove(j)
        if pending:
            time.sleep(2)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    if pending:
        print(f"Timed out waiting for: {', '.join(j['name'] for j in pending)} (still queued in ComfyUI)")
    print(f"Manifest: {manifest_path}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", help="ComfyUI base URL (default: $COMFY_URL, then :8188, then :8000)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    ck = sub.add_parser("check")
    ck.add_argument("--bible", help="also check the art bible's LoRA is installed")
    ck.set_defaults(fn=cmd_check)
    g = sub.add_parser("generate")
    g.add_argument("--bible", default="art/art-bible.yaml")
    g.add_argument("--requests", default="art/requests.csv")
    g.add_argument("--workflow", help="API-format workflow JSON (default: bible 'workflow')")
    g.add_argument("--out", default="art/raw")
    g.add_argument("--only", nargs="+", help="request names to run")
    g.add_argument("--batch", type=int, help="override images per request")
    g.add_argument("--timeout", type=int, default=1800, help="seconds to wait for results")
    g.add_argument("--dry-run", action="store_true", help="show node mapping and prompts, don't queue")
    g.add_argument("--dump", help="with --dry-run, write the first patched workflow here")
    g.set_defaults(fn=cmd_generate)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
