# Install Comic Studio on a computer

Everything you need, with a link for every download. The short way is the installer, which does
steps 3 to 6 for you and asks before each one:

```sh
git clone https://github.com/CptNope/Comic-Studio comic-studio
cd comic-studio
python setup/install.py          # Windows: double-click Install.bat · macOS/Linux: ./install.sh
```

The rest of this page is the same thing by hand, and what to copy when you move to another computer.

## 1. Programs

| What | Why | Get it |
| --- | --- | --- |
| **ComfyUI** | Paints the panels and sheets on your GPU | Comfy Desktop (Windows, macOS): [comfy.org/download](https://www.comfy.org/download) · Portable or manual install: [github.com/comfyanonymous/ComfyUI](https://github.com/comfyanonymous/ComfyUI). Needs a recent version (with native MOSS-Image support). |
| **Python 3.10+** | Runs the scripts and the studio on macOS/Linux | [python.org/downloads](https://www.python.org/downloads/) (Windows: tick "Add python.exe to PATH") |
| **Git** (optional) | Gets and updates this repo | [git-scm.com/downloads](https://git-scm.com/downloads). Without Git: [download the ZIP](https://github.com/CptNope/Comic-Studio/archive/refs/heads/main.zip) and unzip it. |

A GPU with 8 GB of VRAM is enough (tested on an RTX 3070 Ti laptop: about 45 s a panel).

## 2. Put the folder in the right place

Put this folder **next to ComfyUI's `output` folder** and name it `comic-studio`:

| ComfyUI | Folder |
| --- | --- |
| Comfy Desktop (Windows) | `Documents\ComfyUI\comic-studio` |
| Comfy Desktop (macOS) | `~/Documents/ComfyUI/comic-studio` |
| Portable / manual | `ComfyUI/comic-studio` (beside `models/`, `output/`, `custom_nodes/`) |

Anywhere else works if you set the environment variable `COMIC_STUDIO_DIR` to the folder before
ComfyUI starts (the installer can do this on Windows).

## 3. Python packages

```sh
pip install -r requirements.txt
```

`pillow` and `pyyaml` are needed; `opencv-python` (4.8+) and `numpy` only for face matching.
ComfyUI's own Python, which runs the painting jobs, already has Pillow and PyYAML.

## 4. The ComfyUI add-on (the queue)

Copy `comfyui-node/comic_studio_queue` into ComfyUI's `custom_nodes` folder and restart ComfyUI. Its
console then says `[comic_studio_queue] watching ...\comic-studio\queue`. On Comfy Desktop, check
ComfyUI's startup log ("Import times for custom nodes") for the `custom_nodes` folder it really
loads: on some installs it is inside the app's own install folder rather than `Documents\ComfyUI`.

No other custom nodes are needed: the workflows only use nodes built into ComfyUI.

## 5. Models

Into ComfyUI's `models` folder (Comfy Desktop: `Documents\ComfyUI\models`). The installer downloads
these with resume; by hand, save each file into the folder shown.

### Needed: MOSS-Image (about 13 GB) — paints panels and new sheets

| File | Folder | Size |
| --- | --- | --- |
| [moss_image_sft_int8_convrot.safetensors](https://huggingface.co/Comfy-Org/MOSS-Image/resolve/main/diffusion_models/moss_image_sft_int8_convrot.safetensors) | `models/diffusion_models` | 5.4 GB |
| [qwen3.5_9b_w4a8_gptq.safetensors](https://huggingface.co/Comfy-Org/MOSS-Image/resolve/main/text_encoders/qwen3.5_9b_w4a8_gptq.safetensors) | `models/text_encoders` | 7.3 GB |
| [flux2-vae_small.safetensors](https://huggingface.co/Comfy-Org/MOSS-Image/resolve/main/vae/flux2-vae_small.safetensors) | `models/vae` | 250 MB |

List for the downloader: `setup/moss.models.json`.

### Optional: Qwen-Image-Edit-2511 (about 31 GB) — redraw a sheet with a change, face fixes, the `qwen` engine

| File | Folder | Size |
| --- | --- | --- |
| [qwen_image_edit_2511_int8_convrot.safetensors](https://huggingface.co/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/qwen_image_edit_2511_int8_convrot.safetensors) | `models/diffusion_models` | 20.5 GB |
| [qwen_2.5_vl_7b_fp8_scaled.safetensors](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors) | `models/text_encoders` | 9.4 GB |
| [qwen_image_vae.safetensors](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/vae/qwen_image_vae.safetensors) | `models/vae` | 254 MB |
| [Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors](https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors) | `models/loras` | 850 MB |

List for the downloader: `setup/qwen.models.json`.

### Optional: face models (40 MB) — pick takes by likeness

Into `comic-studio/comics/_models/` (not ComfyUI's models folder), under these names:

| Save as | Download | Size |
| --- | --- | --- |
| `face_detection_yunet.onnx` | [face_detection_yunet_2023mar.onnx](https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx) | 230 KB |
| `face_recognition_sface.onnx` | [face_recognition_sface_2021dec.onnx](https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx) | 37 MB |

List for the downloader: `setup/faces.models.json`.

Any list can be downloaded on its own:

```sh
python models.py fetch setup/moss.models.json "<ComfyUI>/models" setup/moss.download.log
python models.py fetch setup/faces.models.json comics setup/faces.download.log
```

Each model has its own license; check its page before commercial use (MOSS-Image and
Qwen-Image-Edit are Apache 2.0).

## 6. The ComfyUI workflow

`comics/moss-comic_api.json` is the panel and sheet workflow, in ComfyUI's API format: the scripts
fill in the prompt, size and seed. To look at it or try it by hand, drag it onto ComfyUI's canvas.
An issue can use another API-format workflow with `workflow:` if its nodes are titled the same way
(`SPRITE_PROMPT`, `SPRITE_NEGATIVE`, `SPRITE_LATENT`, `SPRITE_SEED`, `SPRITE_SAVE`). The Qwen edit
workflow is built in code (`pipeline.py`), so it has no file to install.

## 7. Check

With ComfyUI open:

```sh
python setup/check.py
```

It reports missing Python packages, ComfyUI nodes and model files.

## 8. The Claude skill (optional)

If you use Claude, the `comfyui-comics` skill teaches it how Comic Studio works: setting up, writing
issues, painting through the queue, picking takes, sheets and the studio. See
[skill/README.md](../skill/README.md) to add it to Claude Code or to the Claude app.

## Moving to another computer

Install as above on the new computer, then copy your work across: everything you made is in
`comics/` (your series folders, issues, `_cast/` sheets, `edits.json`, all takes). Copy those folders
into the new `comic-studio/comics/`. Models don't need copying if you download them again, but you
can copy ComfyUI's `models` folder to save the download.
