"""
ComfyUI-Renderzy: Pay-Per-Clip Cloud AI Video & Image Nodes for ComfyUI.

Offloads MiniMax H3, HappyWan (48 kHz native audio), Wan 3.0 (US/EU accessible),
Qwen Image 2.1/3.0, Seedream 5.5, and MiniMax H3 Image to Renderzy REST API v1
so 8-16 GB VRAM machines avoid local OOM crashes and 20-minute renders.

API Keys : https://renderzy.com/account/#api-keys
Pricing  : https://renderzy.com/pricing/#trial ($3.99 Trial = 35 non-expiring credits)
Docs     : https://renderzy.com/docs/
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple

DEFAULT_BASE_URL = "https://renderzy.com"
OFFICIAL_BASE_URLS = frozenset({"https://renderzy.com", "https://www.renderzy.com"})
PRICING_URL = "https://renderzy.com/pricing/#trial"
API_KEYS_URL = "https://renderzy.com/account/#api-keys"

_SAFE_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SAFE_SUBFOLDER_PART_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _normalize_origin(raw_url: str, *, allow_http: bool = False) -> str:
    """Parse and validate a clean origin URL (scheme + host[:port], no userinfo/path/query/fragment)."""
    candidate = (raw_url or "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(candidate)
    allowed_schemes = ("https", "http") if allow_http else ("https",)
    if parsed.scheme.lower() not in allowed_schemes:
        raise ValueError(f"Unsupported URL scheme in Renderzy base URL: {parsed.scheme!r}")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("Renderzy base URL must specify a host with no embedded credentials.")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("Renderzy base URL must be a bare origin without path, query, or fragment.")
    host = parsed.hostname.lower()
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    return f"{parsed.scheme.lower()}://{netloc}"


def _resolve_base_url(base_url: Optional[str] = None) -> str:
    """
    Resolve the Renderzy API base URL strictly to the official host or an explicit
    server-operator override via RENDERZY_BASE_URL. Untrusted workflow values cannot
    redirect API keys or requests to arbitrary hosts.
    """
    operator_env = os.environ.get("RENDERZY_BASE_URL", "").strip()
    allowed = set(OFFICIAL_BASE_URLS)
    default_origin = DEFAULT_BASE_URL
    if operator_env:
        operator_origin = _normalize_origin(operator_env, allow_http=True)
        allowed.add(operator_origin)
        default_origin = operator_origin

    if not base_url or not base_url.strip():
        return default_origin

    normalized = _normalize_origin(base_url, allow_http=bool(operator_env))
    if normalized not in allowed:
        raise ValueError(
            f"Disallowed Renderzy base_url {base_url!r}. Only official host {DEFAULT_BASE_URL} "
            f"(or operator-configured RENDERZY_BASE_URL) is permitted."
        )
    return normalized


def _validate_same_origin_url(url: str, allowed_base: str) -> str:
    """Ensure a download/redirect URL strictly matches the validated Renderzy API origin."""
    base_parsed = urllib.parse.urlsplit(allowed_base)
    target_parsed = urllib.parse.urlsplit((url or "").strip())
    if (
        target_parsed.scheme.lower() != base_parsed.scheme.lower()
        or target_parsed.netloc.lower() != base_parsed.netloc.lower()
        or target_parsed.username is not None
        or target_parsed.password is not None
    ):
        raise ValueError(
            f"Refusing cross-origin URL {url!r}; must match validated Renderzy origin {allowed_base}."
        )
    return url.strip()


class _SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent HTTP 30x redirects from leaking Authorization headers to third-party hosts."""

    def __init__(self, allowed_base: str) -> None:
        super().__init__()
        self._allowed_base = allowed_base

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_same_origin_url(resolved, self._allowed_base)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _resolve_api_key(api_key: str) -> str:
    key = (api_key or os.environ.get("RENDERZY_API_KEY", "")).strip()
    if not key:
        raise RuntimeError(
            f"Missing Renderzy API key. Set RENDERZY_API_KEY env var or paste your key in the node "
            f"(create one at {API_KEYS_URL}; one-time non-expiring packs start at $3.99 = 7 MiniMax H3 clips)."
        )
    return key


def _get_comfy_output_root() -> str:
    """Return the resolved realpath of ComfyUI's output directory."""
    try:
        import folder_paths  # type: ignore

        root = folder_paths.get_output_directory()
    except Exception:
        root = os.path.join(os.getcwd(), "output")
    os.makedirs(root, exist_ok=True)
    return os.path.realpath(root)


def _sanitize_job_id(job_id: str) -> str:
    """Reduce job_id to a plain, traversal-free file stem."""
    raw = (job_id or "").strip()
    if not raw or "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw:
        raise ValueError(f"Unsafe or invalid job_id: {job_id!r}")
    plain = os.path.basename(raw)
    if plain != raw or not _SAFE_JOB_ID_RE.match(plain):
        raise ValueError(f"Invalid job_id format for output filename: {job_id!r}")
    return plain


def _resolve_safe_output_path(output_subfolder: str, job_id: str, extension: str) -> str:
    """
    Build a strictly confined output path inside ComfyUI's output directory.
    Rejects absolute paths, parent traversal, symlinks escaping the output root,
    and unsafe job_id filenames.
    """
    ext = extension.lstrip(".").lower()
    if ext not in ("mp4", "png"):
        raise ValueError(f"Unsupported output extension: {extension!r}")

    safe_job_id = _sanitize_job_id(job_id)
    output_root = _get_comfy_output_root()

    raw_sub = (output_subfolder or "renderzy").strip()
    if not raw_sub:
        raw_sub = "renderzy"
    if "\x00" in raw_sub or ":" in raw_sub or os.path.isabs(raw_sub) or raw_sub.startswith(("/", "\\")):
        raise ValueError(f"output_subfolder must be a relative path inside ComfyUI output: {output_subfolder!r}")

    parts = [p for p in re.split(r"[/\\]+", raw_sub) if p]
    if not parts:
        parts = ["renderzy"]
    for part in parts:
        if part in (".", "..") or ".." in part or not _SAFE_SUBFOLDER_PART_RE.match(part):
            raise ValueError(f"Unsafe segment {part!r} in output_subfolder: {output_subfolder!r}")

    target_dir_candidate = os.path.join(output_root, *parts)
    target_dir_real = os.path.realpath(target_dir_candidate)
    if os.path.commonpath([output_root, target_dir_real]) != output_root:
        raise ValueError(f"Resolved output directory escapes ComfyUI output root: {output_subfolder!r}")

    os.makedirs(target_dir_real, exist_ok=True)
    # Re-verify after directory creation to guard against pre-existing symlinks.
    target_dir_real = os.path.realpath(target_dir_real)
    if os.path.commonpath([output_root, target_dir_real]) != output_root:
        raise ValueError("Output directory resolved outside ComfyUI output root.")

    target_file_real = os.path.realpath(os.path.join(target_dir_real, f"{safe_job_id}.{ext}"))
    if (
        os.path.commonpath([output_root, target_file_real]) != output_root
        or os.path.dirname(target_file_real) != target_dir_real
    ):
        raise ValueError(f"Resolved output file escapes ComfyUI output root for job_id {job_id!r}.")

    return target_file_real


def _http_json(
    url: str,
    *,
    allowed_base: str,
    method: str = "GET",
    api_key: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    safe_url = _validate_same_origin_url(url, allowed_base)
    headers = {"User-Agent": "ComfyUI-Renderzy/1.0.1"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(safe_url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(_SameOriginRedirectHandler(allowed_base))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {}
        if exc.code == 402:
            raise RuntimeError(
                f"Insufficient Renderzy credits (HTTP 402). Top up one-time non-expiring credits from $3.99 at {PRICING_URL}."
            ) from exc
        msg = parsed.get("error") or parsed.get("message") or f"Renderzy API HTTP {exc.code}"
        raise RuntimeError(f"Renderzy API error ({exc.code}): {msg}") from exc


def _http_bytes(url: str, *, allowed_base: str, api_key: str, timeout: int = 60) -> bytes:
    safe_url = _validate_same_origin_url(url, allowed_base)
    req = urllib.request.Request(
        safe_url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "ComfyUI-Renderzy/1.0.1",
        },
    )
    opener = urllib.request.build_opener(_SameOriginRedirectHandler(allowed_base))
    with opener.open(req, timeout=timeout) as resp:
        return resp.read()


def _comfy_image_to_png_b64(image_tensor: Any) -> str:
    """Convert a ComfyUI IMAGE tensor [B, H, W, C] float32 (0..1) or raw bytes into base64 PNG."""
    if isinstance(image_tensor, (bytes, bytearray)):
        return base64.b64encode(bytes(image_tensor)).decode("ascii")

    import numpy as np  # type: ignore
    from PIL import Image  # type: ignore

    arr = image_tensor
    if hasattr(arr, "detach"):
        arr = arr.detach().cpu().numpy()
    arr = np.asarray(arr)
    if arr.ndim == 4:
        arr = arr[0]
    if arr.dtype != np.uint8:
        arr = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _bytes_to_comfy_image(img_bytes: bytes) -> Any:
    """Decode PNG/JPEG/WebP bytes to ComfyUI IMAGE tensor [1, H, W, 3] float32 (0..1)."""
    import numpy as np  # type: ignore
    from PIL import Image  # type: ignore

    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    arr = (np.asarray(img, dtype=np.float32) / 255.0)[None, ...]
    try:
        import torch  # type: ignore

        return torch.from_numpy(arr)
    except Exception:
        return arr


class RenderzyVideoNode:
    """Generate AI videos (MiniMax H3, HappyWan 48kHz audio, Wan 3.0 US/EU) with optional First-Frame I2V."""

    CATEGORY = "Renderzy/Video"
    FUNCTION = "generate_video"
    RETURN_TYPES = ("STRING", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("video_path", "download_url", "job_id", "metadata_json")

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": "Slow cinematic orbit around a ceramic coffee dripper in morning sunlight"}),
                "model_slug": (["minimax-h3", "happywan", "wan-3-0"], {"default": "minimax-h3"}),
                "resolution": (["480P-lite", "768P-lite", "768P", "2K", "480P", "720P", "1080P"], {"default": "768P-lite"}),
                "duration": ([5, 8, 10, 15], {"default": 5}),
                "ratio": (["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"], {"default": "16:9"}),
                "audio": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "first_frame": ("IMAGE",),
                "api_key": ("STRING", {"default": "", "multiline": False}),
                "output_subfolder": ("STRING", {"default": "renderzy", "multiline": False}),
                "poll_interval_sec": ("FLOAT", {"default": 10.0, "min": 0.05, "max": 60.0}),
                "max_polls": ("INT", {"default": 30, "min": 1, "max": 120}),
            },
        }

    def generate_video(
        self,
        prompt: str,
        model_slug: str = "minimax-h3",
        resolution: str = "768P-lite",
        duration: int = 5,
        ratio: str = "16:9",
        audio: bool = True,
        first_frame: Any = None,
        api_key: str = "",
        output_subfolder: str = "renderzy",
        poll_interval_sec: float = 10.0,
        max_polls: int = 30,
        base_url: Optional[str] = None,
    ) -> Tuple[str, str, str, str]:
        base = _resolve_base_url(base_url)
        key = _resolve_api_key(api_key)

        params: Dict[str, Any] = {
            "resolution": resolution,
            "duration": int(duration),
            "ratio": ratio,
        }
        if model_slug in ("happywan", "wan-3-0"):
            params["audio"] = bool(audio)

        if first_frame is not None:
            png_b64 = _comfy_image_to_png_b64(first_frame)
            up = _http_json(
                f"{base}/api/v1/uploads/frame",
                allowed_base=base,
                method="POST",
                api_key=key,
                payload={"mimeType": "image/png", "dataBase64": png_b64},
            )
            frame_url = up.get("firstFrameUrl") or up.get("url")
            if not frame_url:
                raise RuntimeError("Renderzy frame upload did not return firstFrameUrl.")
            params["firstFrameUrl"] = frame_url

        sub = _http_json(
            f"{base}/api/v1/generate",
            allowed_base=base,
            method="POST",
            api_key=key,
            payload={"modelSlug": model_slug, "prompt": prompt.strip(), "params": params},
        )
        job = sub.get("job") or {}
        job_id = _sanitize_job_id(str(job.get("id") or ""))

        latest = job
        for attempt in range(1, int(max_polls) + 1):
            status = latest.get("status")
            if status in ("succeeded", "failed"):
                break
            if attempt > 1 or status in ("queued", "running"):
                time.sleep(float(poll_interval_sec))
            polled = _http_json(
                f"{base}/api/v1/jobs/{urllib.parse.quote(job_id, safe='')}",
                allowed_base=base,
                method="GET",
                api_key=key,
            )
            latest = polled.get("job") or latest

        if latest.get("status") != "succeeded":
            refunded = bool(latest.get("refunded", False))
            err = latest.get("errorMessage") or "Render did not succeed within poll limit."
            raise RuntimeError(f"Renderzy video job {job_id} failed (auto_refunded={refunded}): {err}")

        dl_base = latest.get("downloadUrl") or f"{base}/api/v1/media/{urllib.parse.quote(job_id, safe='')}"
        dl_url = f"{dl_base}&download=1" if "?" in dl_base else f"{dl_base}?download=1"
        dl_url = _validate_same_origin_url(dl_url, base)
        mp4_bytes = _http_bytes(dl_url, allowed_base=base, api_key=key)

        out_path = _resolve_safe_output_path(output_subfolder, job_id, "mp4")
        with open(out_path, "wb") as fh:
            fh.write(mp4_bytes)

        meta = json.dumps(
            {
                "jobId": job_id,
                "modelSlug": model_slug,
                "status": "succeeded",
                "costCredits": latest.get("costCredits") or job.get("costCredits"),
                "bytes": len(mp4_bytes),
                "downloadUrl": dl_url,
                "videoPath": out_path,
            }
        )
        return (out_path, dl_url, job_id, meta)


class RenderzyImageNode:
    """Generate AI images (Qwen Image 2.1/3.0, Seedream 5.5, MiniMax H3 Image) as standard ComfyUI IMAGE tensors."""

    CATEGORY = "Renderzy/Image"
    FUNCTION = "generate_image"
    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "image_path", "download_url")

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": "Editorial studio product photo of a matte ceramic coffee dripper, soft daylight"}),
                "model_slug": (["seedream-5-5", "qwen-image-2-1", "minimax-h3-image"], {"default": "seedream-5-5"}),
                "size": (["1024x1024", "1280x720", "720x1280", "2048x2048", "21-1280*720", "21-1024*1024"], {"default": "1024x1024"}),
            },
            "optional": {
                "api_key": ("STRING", {"default": "", "multiline": False}),
                "output_subfolder": ("STRING", {"default": "renderzy", "multiline": False}),
            },
        }

    def generate_image(
        self,
        prompt: str,
        model_slug: str = "seedream-5-5",
        size: str = "1024x1024",
        api_key: str = "",
        output_subfolder: str = "renderzy",
        base_url: Optional[str] = None,
    ) -> Tuple[Any, str, str]:
        base = _resolve_base_url(base_url)
        key = _resolve_api_key(api_key)

        params: Dict[str, Any] = {}
        if model_slug == "minimax-h3-image":
            params = {"aspectRatio": "16:9", "area": "2K"}
        else:
            params = {"size": size}

        res = _http_json(
            f"{base}/api/v1/generate",
            allowed_base=base,
            method="POST",
            api_key=key,
            payload={"modelSlug": model_slug, "prompt": prompt.strip(), "params": params},
        )
        job = res.get("job") or {}
        job_id = _sanitize_job_id(str(job.get("id") or "renderzy_img"))
        dl_base = job.get("downloadUrl") or f"{base}/api/v1/media/{urllib.parse.quote(job_id, safe='')}"
        dl_url = f"{dl_base}&download=1" if "?" in dl_base else f"{dl_base}?download=1"
        dl_url = _validate_same_origin_url(dl_url, base)
        img_bytes = _http_bytes(dl_url, allowed_base=base, api_key=key)

        out_path = _resolve_safe_output_path(output_subfolder, job_id, "png")
        with open(out_path, "wb") as fh:
            fh.write(img_bytes)

        tensor = _bytes_to_comfy_image(img_bytes)
        return (tensor, out_path, dl_url)


class RenderzyBalanceNode:
    """Check Renderzy account credits (or live public pricing when no key is provided)."""

    CATEGORY = "Renderzy/Account"
    FUNCTION = "check_balance"
    RETURN_TYPES = ("INT", "INT", "STRING")
    RETURN_NAMES = ("paid_credits", "bonus_credits", "summary")

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "optional": {
                "api_key": ("STRING", {"default": "", "multiline": False}),
            }
        }

    def check_balance(
        self,
        api_key: str = "",
        base_url: Optional[str] = None,
    ) -> Tuple[int, int, str]:
        base = _resolve_base_url(base_url)
        key = (api_key or os.environ.get("RENDERZY_API_KEY", "")).strip()
        if not key:
            pricing = _http_json(f"{base}/api/pricing", allowed_base=base, method="GET")
            packs = pricing.get("packs") or []
            return (
                0,
                0,
                f"No API key configured. Public pricing loaded ({len(packs)} packs, starting at $3.99). "
                f"Create a key at {API_KEYS_URL}.",
            )
        me = _http_json(f"{base}/api/v1/me", allowed_base=base, method="GET", api_key=key)
        paid = int(me.get("paidCredits", 0))
        bonus = int(me.get("bonusCredits", 0))
        summary = f"paid_credits={paid}, bonus_credits={bonus}, total={paid + bonus}"
        return (paid, bonus, summary)


NODE_CLASS_MAPPINGS = {
    "RenderzyVideoNode": RenderzyVideoNode,
    "RenderzyImageNode": RenderzyImageNode,
    "RenderzyBalanceNode": RenderzyBalanceNode,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "RenderzyVideoNode": "Renderzy Cloud Video (MiniMax H3 / HappyWan / Wan 3.0)",
    "RenderzyImageNode": "Renderzy Cloud Image (Qwen 2.1 / Seedream 5.5 / H3 Image)",
    "RenderzyBalanceNode": "Renderzy Account Balance & Pricing",
}
