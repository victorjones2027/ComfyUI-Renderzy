"""Validate all bundled ComfyUI workflow JSON templates against NODE_CLASS_MAPPINGS."""

import json
import os
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from renderzy_nodes import NODE_CLASS_MAPPINGS  # noqa: E402

WORKFLOW_FILES = [
    "workflows/t2v-minimax-h3.json",
    "workflows/i2v-wan-3-0-audio.json",
    "workflows/t2v-happywan-audio.json",
]


class TestComfyUIWorkflows(unittest.TestCase):
    def test_all_workflows_valid_json_and_node_types(self) -> None:
        for rel in WORKFLOW_FILES:
            full = os.path.join(REPO_ROOT, rel)
            self.assertTrue(os.path.isfile(full), f"Missing workflow file: {rel}")
            with open(full, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertIn("nodes", doc)
            self.assertIn("links", doc)
            self.assertGreaterEqual(len(doc["nodes"]), 2)

            renderzy_nodes = [n for n in doc["nodes"] if n["type"].startswith("Renderzy")]
            self.assertGreaterEqual(len(renderzy_nodes), 1, f"No Renderzy node in {rel}")
            for node in renderzy_nodes:
                ntype = node["type"]
                self.assertIn(ntype, NODE_CLASS_MAPPINGS, f"Unknown node type {ntype} in {rel}")
                cls = NODE_CLASS_MAPPINGS[ntype]
                inp = cls.INPUT_TYPES()
                if ntype == "RenderzyVideoNode":
                    w = node["widgets_values"]
                    self.assertIn(w[1], inp["required"]["model_slug"][0])
                    self.assertIn(w[2], inp["required"]["resolution"][0])
                    self.assertIn(w[3], inp["required"]["duration"][0])
                    self.assertIn(w[4], inp["required"]["ratio"][0])
                    self.assertIsInstance(w[5], bool)


if __name__ == "__main__":
    unittest.main()
