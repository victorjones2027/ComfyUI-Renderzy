# ComfyUI-Renderzy (Cloud MiniMax H3, HappyWan 48kHz Audio & Wan 3.0 Nodes)

[![ComfyUI-Manager Registry](https://img.shields.io/badge/ComfyUI--Manager-Official%20Registry%20%233842-10B981?style=flat-square)](https://github.com/Comfy-Org/ComfyUI-Manager/pull/3842)

![12 GB VRAM Local OOM vs Pay-Per-Clip Cloud Video API (docs/12gb-vram-vs-cloud-api-2026.png)](docs/12gb-vram-vs-cloud-api-2026.png)

Lightweight, zero-bloat custom nodes for **ComfyUI** (officially merged into **ComfyUI-Manager** via [`#3842`](https://github.com/Comfy-Org/ComfyUI-Manager/pull/3842)) that offload **MiniMax H3 (`480P-lite` 3 cr/5s, `768P-lite`, `768P`, `2K`)**, **HappyWan (48 kHz synchronized native audio)**, **Wan 3.0 (US/EU accessible with zero HTTP 451)**, **Qwen Image 2.1/3.0**, and **Seedream 5.5** to the [Renderzy REST API v1](https://renderzy.com/docs/).

Built for 8-16 GB VRAM machines that hit local OOM errors or 20-minute renders on MiniMax H3 / Wan 3.0 — run cloud clips on **one-time non-expiring credits starting at [$3.99 Trial = 11 MiniMax H3 480P-lite clips](https://renderzy.com/pricing/#trial)** (no monthly subscription, **100% automatic refund on failed renders**, **7-day full refund on unused packs**).

## Included Nodes

| Node Name | Category | Description |
| :--- | :--- | :--- |
| **Renderzy Cloud Video (MiniMax H3 / HappyWan / Wan 3.0)** | `Renderzy/Video` | Async T2V and First-Frame Image-to-Video (`IMAGE` tensor input -> automatic `/api/v1/uploads/frame` -> MP4 saved to `output/renderzy/`). |
| **Renderzy Cloud Image (Qwen 2.1 / Seedream 5.5 / H3 Image)** | `Renderzy/Image` | Synchronous cloud image generation outputting a native ComfyUI `IMAGE` tensor ready for chaining into video or upscalers. |
| **Renderzy Account Balance & Pricing** | `Renderzy/Account` | Reads remaining `paid_credits` / `bonus_credits` via `GET /api/v1/me` (or public `GET /api/pricing` when no API key is set). |

## Installation

### Option 1: ComfyUI-Manager (Recommended)
Search **`ComfyUI-Renderzy`** in ComfyUI-Manager -> **Install** -> Restart ComfyUI.

### Option 2: Manual `git clone`
```bash
cd ComfyUI/custom_nodes
git clone https://github.com/victorjones2027/ComfyUI-Renderzy.git
```
Zero extra `pip install` dependencies required beyond standard ComfyUI (`numpy`, `Pillow`, `torch`).

## Quick Setup
1. Create a Bearer API key at [renderzy.com/account/#api-keys](https://renderzy.com/account/#api-keys) (2 free image credits included on signup; video packs start at **$3.99**).
2. Set `RENDERZY_API_KEY="rzy_live_..."` in your environment (or paste it into the node's optional `api_key` input).
3. Drop **Renderzy Cloud Video** into your workflow, optionally wire any ComfyUI `IMAGE` output into `first_frame` for First-Frame I2V, and queue your prompt.

## Tests
```bash
python -m unittest discover -s tests -v
```

## License
MIT

## Ready-to-Import Zero-OOM Workflows (12 GB VRAM Safe)

Drag and drop any JSON file from [`workflows/`](./workflows/) directly into ComfyUI to run cloud AI video with **0 GB local GPU VRAM** (no local Wan/MiniMax weight downloads, no OOM crashes):

| Workflow JSON | Model | Spec & Credits | Best For |
| :--- | :--- | :--- | :--- |
| [`workflows/t2v-minimax-h3.json`](./workflows/t2v-minimax-h3.json) | `minimax-h3` | `768P-lite` · `5s` · `5 cr` (`~$0.43-$0.57`) | Fastest lowest-cost T2V B-roll (`$3.99` Trial = 7 clips) |
| [`workflows/i2v-wan-3-0-audio.json`](./workflows/i2v-wan-3-0-audio.json) | `seedream-5-5` → `wan-3-0` | `480P` · `5s` · Native 48kHz Audio · US/EU | First-Frame I2V with audio & zero HTTP 451 geo-blocks |
| [`workflows/t2v-happywan-audio.json`](./workflows/t2v-happywan-audio.json) | `happywan` | `480P` · `5s-15s` · Native 48kHz Audio · `6 cr` | Single-pass cinema video with synchronized dialogue/foley |

### 12 GB VRAM Zero-OOM Quickstart
1. Create an API key at [renderzy.com/account/#api-keys](https://renderzy.com/account/#api-keys?utm_source=comfyui&utm_campaign=pmf10d) (2 free verified image credits; `$3.99` non-expiring Trial = 35 credits; 100% auto-refund on failed renders).
2. Set `RENDERZY_API_KEY=rzy_live_...` in your ComfyUI environment (or paste it into the node's `api_key` input).
3. Drag any JSON from `workflows/` onto the ComfyUI canvas and click **Queue Prompt**.
