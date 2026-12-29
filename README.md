# ComfyUI-Renderzy (Cloud MiniMax H3, HappyWan 48kHz Audio & Wan 3.0 Nodes)

Lightweight, zero-bloat custom nodes for **ComfyUI** that offload **MiniMax H3**, **HappyWan (48 kHz synchronized native audio)**, **Wan 3.0 (US/EU accessible with zero HTTP 451)**, **Qwen Image 2.1/3.0**, and **Seedream 5.5** to the [Renderzy REST API v1](https://renderzy.com/docs/).

Built for 8-16 GB VRAM machines that hit local OOM errors or 20-minute renders on MiniMax H3 / Wan 3.0 — run cloud clips on **one-time non-expiring credits starting at [$3.99 Trial = 7 MiniMax H3 clips](https://renderzy.com/pricing/#trial)** (no monthly subscription, **100% automatic refund on failed renders**, **7-day full refund on unused packs**).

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
