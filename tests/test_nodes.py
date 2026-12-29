import base64
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import sys
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from renderzy_nodes import (  # noqa: E402
    NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS,
    RenderzyBalanceNode,
    RenderzyImageNode,
    RenderzyVideoNode,
)

# Minimal valid 1x1 RGB PNG bytes
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
)


class MockComfyRenderzyHandler(BaseHTTPRequestHandler):
    polls = {}
    uploaded_frames = 0

    def log_message(self, *args):
        pass

    def _json(self, code, payload):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def do_GET(self):
        if self.path == "/api/pricing":
            self._json(200, {"currency": "USD", "packs": [{"id": "trial", "priceUsd": 3.99, "credits": 35}]})
            return
        if self.headers.get("Authorization") != "Bearer rzy_comfy_test":
            self._json(401, {"error": "Unauthorized"})
            return
        if self.path == "/api/v1/me":
            self._json(200, {"paidCredits": 35, "bonusCredits": 2})
            return
        if self.path.startswith("/api/v1/jobs/"):
            job_id = self.path[len("/api/v1/jobs/") :]
            cnt = self.polls.get(job_id, 0) + 1
            self.polls[job_id] = cnt
            if cnt == 1:
                self._json(200, {"ok": True, "job": {"id": job_id, "status": "running", "refunded": False}})
            elif job_id == "job_comfy_fail":
                self._json(
                    200,
                    {"ok": True, "job": {"id": job_id, "status": "failed", "refunded": True, "errorMessage": "Upstream err"}},
                )
            else:
                base = f"http://127.0.0.1:{self.server.server_port}"
                self._json(
                    200,
                    {
                        "ok": True,
                        "job": {
                            "id": job_id,
                            "status": "succeeded",
                            "costCredits": 5,
                            "refunded": False,
                            "downloadUrl": f"{base}/api/v1/media/{job_id}",
                        },
                    },
                )
            return
        if self.path.startswith("/api/v1/media/job_comfy_img"):
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.end_headers()
            self.wfile.write(TINY_PNG)
            return
        if self.path.startswith("/api/v1/media/job_comfy_vid"):
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.end_headers()
            self.wfile.write(b"\x00\x00\x00\x18ftypmp42COMFY_MOCK")
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.headers.get("Authorization") != "Bearer rzy_comfy_test":
            self._json(401, {"error": "Unauthorized"})
            return
        ln = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(ln).decode("utf-8"))
        if self.path == "/api/v1/uploads/frame":
            MockComfyRenderzyHandler.uploaded_frames += 1
            self._json(200, {"ok": True, "firstFrameUrl": "https://renderzy.com/api/ref/frm_mock"})
            return
        if self.path == "/api/v1/generate":
            if "FAIL_UPSTREAM" in body["prompt"]:
                self.polls["job_comfy_fail"] = 0
                self._json(202, {"ok": True, "job": {"id": "job_comfy_fail", "status": "queued", "costCredits": 5}})
                return
            if "NO_CREDITS" in body["prompt"]:
                self._json(402, {"error": "Insufficient credits"})
                return
            if body["modelSlug"] in ("seedream-5-5", "qwen-image-2-1", "minimax-h3-image"):
                base = f"http://127.0.0.1:{self.server.server_port}"
                self._json(
                    200,
                    {
                        "ok": True,
                        "job": {
                            "id": "job_comfy_img_1",
                            "status": "succeeded",
                            "downloadUrl": f"{base}/api/v1/media/job_comfy_img_1",
                        },
                    },
                )
                return
            self.polls["job_comfy_vid_1"] = 0
            self._json(202, {"ok": True, "job": {"id": "job_comfy_vid_1", "status": "queued", "costCredits": 5}})
            return
        self.send_response(404)
        self.end_headers()


class TestComfyUIRenderzyNodes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        MockComfyRenderzyHandler.polls = {}
        MockComfyRenderzyHandler.uploaded_frames = 0
        cls.server = HTTPServer(("127.0.0.1", 0), MockComfyRenderzyHandler)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.tmp_dir = tempfile.mkdtemp(prefix="comfy_rz_")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_node_mappings_present(self):
        self.assertEqual(set(NODE_CLASS_MAPPINGS.keys()), {"RenderzyVideoNode", "RenderzyImageNode", "RenderzyBalanceNode"})
        self.assertEqual(set(NODE_DISPLAY_NAME_MAPPINGS.keys()), set(NODE_CLASS_MAPPINGS.keys()))

    def test_balance_node_anon_and_auth(self):
        node = RenderzyBalanceNode()
        paid0, bonus0, msg0 = node.check_balance(api_key="", base_url=self.base_url)
        self.assertEqual((paid0, bonus0), (0, 0))
        self.assertIn("$3.99", msg0)
        paid, bonus, msg = node.check_balance(api_key="rzy_comfy_test", base_url=self.base_url)
        self.assertEqual((paid, bonus), (35, 2))
        self.assertIn("total=37", msg)

    def test_video_node_i2v_and_refund_error(self):
        node = RenderzyVideoNode()
        vpath, dl_url, job_id, meta_json = node.generate_video(
            prompt="Animate ceramic dripper",
            model_slug="minimax-h3",
            resolution="768P-lite",
            duration=5,
            ratio="16:9",
            first_frame=TINY_PNG,
            api_key="rzy_comfy_test",
            output_dir=self.tmp_dir,
            base_url=self.base_url,
            poll_interval_sec=0.05,
            max_polls=5,
        )
        self.assertEqual(job_id, "job_comfy_vid_1")
        self.assertTrue(os.path.isfile(vpath))
        self.assertEqual(MockComfyRenderzyHandler.uploaded_frames, 1)
        self.assertIn("download=1", dl_url)
        self.assertEqual(json.loads(meta_json)["costCredits"], 5)

        with self.assertRaises(RuntimeError) as ctx_f:
            node.generate_video(
                prompt="FAIL_UPSTREAM test",
                api_key="rzy_comfy_test",
                output_dir=self.tmp_dir,
                base_url=self.base_url,
                poll_interval_sec=0.05,
                max_polls=5,
            )
        self.assertIn("auto_refunded=True", str(ctx_f.exception))

        with self.assertRaises(RuntimeError) as ctx_402:
            node.generate_video(
                prompt="NO_CREDITS test",
                api_key="rzy_comfy_test",
                output_dir=self.tmp_dir,
                base_url=self.base_url,
            )
        self.assertIn("pricing/#trial", str(ctx_402.exception))

    def test_image_node_returns_tensor_and_saves_png(self):
        try:
            import numpy  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError:
            self.skipTest("numpy/PIL not installed in this Python env")
        node = RenderzyImageNode()
        tensor, img_path, dl_url = node.generate_image(
            prompt="Minimalist ceramic mug",
            model_slug="seedream-5-5",
            api_key="rzy_comfy_test",
            output_dir=self.tmp_dir,
            base_url=self.base_url,
        )
        self.assertTrue(os.path.isfile(img_path))
        self.assertEqual(tuple(tensor.shape), (1, 1, 1, 3))
        self.assertIn("download=1", dl_url)


if __name__ == "__main__":
    unittest.main()
