#!/usr/bin/env python3
"""Check that everything Comic Studio needs is in place.

    python setup/check.py                          Python packages, ComfyUI, nodes and models
    python setup/check.py --workflow comics/moss-comic_api.json --url http://127.0.0.1:8188

Run it from the comic-studio folder with the Python that runs your scripts (ComfyUI's Python if you
paint from the command line). ComfyUI should be open; without it only the local checks run.
"""
import argparse
import importlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
MODEL_KEYS = {'unet_name': 'diffusion_models', 'clip_name': 'text_encoders', 'vae_name': 'vae',
              'ckpt_name': 'checkpoints', 'lora_name': 'loras'}


def line(ok, text):
    print(f"  [{'ok' if ok is True else 'MISSING' if ok is False else ok}] {text}")
    return ok is not False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--workflow', default=os.path.join(ROOT, 'comics', 'moss-comic_api.json'))
    ap.add_argument('--url', help='ComfyUI URL (default: find it)')
    a = ap.parse_args()
    good = True

    print('Python packages')
    for mod, pip, need in [('PIL', 'pillow', True), ('yaml', 'pyyaml', True),
                           ('cv2', 'opencv-python', False), ('numpy', 'numpy', False)]:
        try:
            importlib.import_module(mod)
            line(True, pip)
        except ImportError:
            good &= line(False if need else 'optional', f"{pip}  (pip install {pip})" + ('' if need else ': only for faces.py'))

    print('Files')
    for rel, need in [('comics/fonts/Bangers-Regular.ttf', True), ('comics/fonts/ComicNeue-Bold.ttf', True),
                      ('comics/studio/studio.html', True),
                      ('comics/_models/face_detection_yunet.onnx', False), ('comics/_models/face_recognition_sface.onnx', False)]:
        ok = os.path.exists(os.path.join(ROOT, rel))
        good &= line(True if ok else (False if need else 'optional'), rel)

    print('ComfyUI')
    try:
        import comfy
        c = comfy.find_server(a.url)
        line(True, f"running at {getattr(c, 'url', getattr(c, 'base', ''))}")
    except BaseException as e:   # find_server exits when nothing answers
        line('not found', f'ComfyUI is not answering. Open it and run this again for the node and model checks.')
        return 0 if good else 1
    wf = json.load(open(a.workflow, encoding='utf-8'))
    nodes = c.get_json('/object_info', timeout=120)
    for cls in sorted({n['class_type'] for n in wf.values()}):
        good &= line(cls in nodes, f'node {cls}')
    for n in wf.values():
        for key, folder in MODEL_KEYS.items():
            name = n.get('inputs', {}).get(key)
            if isinstance(name, str):
                files = comfy.list_models(c, folder)
                if files is None:
                    line('?', f"{folder}/{name}: this ComfyUI doesn't list models over the API")
                else:
                    good &= line(name in files, f'{folder}/{name}' + ('' if name in files else '  (see setup/moss.models.json)'))
    queue = os.environ.get('COMIC_STUDIO_QUEUE_DIR') or os.path.join(ROOT, 'queue')
    print('Queue')
    line('info', f'jobs go to {queue}; ComfyUI\'s console should say "[comic_studio_queue] watching" that folder')
    print('\nAll set.' if good else '\nSomething is missing; see above.')
    return 0 if good else 1


if __name__ == '__main__':
    sys.exit(main())
