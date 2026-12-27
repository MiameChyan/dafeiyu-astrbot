import contextlib
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("repair_settings", ROOT / "deploy-windows" / "repair_settings.py")
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)


class RepairSettingsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data, self.config = Path(temp.name) / "data", Path(temp.name) / "config"
        (self.data / "knowledge_base").mkdir(parents=True)
        self.config.mkdir()
        self.main = self.data / "cmd_config.json"
        self.gcp = self.config / "astrbot_plugin_group_chat_plus_config.json"
        self.save(["ollama_bge-m3", "deepseek/deepseek-flash"])
        self.gcp.write_text(json.dumps({"command_prefixes": ["/"], "其他": 1}), encoding="utf-8-sig")
        db = sqlite3.connect(self.data / "knowledge_base" / "kb.db")
        db.execute("CREATE TABLE knowledge_bases(kb_id,kb_name,embedding_provider_id,rerank_provider_id)")
        db.executemany("INSERT INTO knowledge_bases VALUES(?,?,?,?)", [
            ("a", "热梗", "siliconflow_bge-m3", "siliconflow_bge-reranker-v2-m3"),
            ("b", "小抄", "ollama_bge-m3", "siliconflow_bge-reranker-v2-m3"),
            ("c", "别的", "other", "other-rerank")])
        db.commit()
        db.close()

    def save(self, providers):
        self.main.write_text(json.dumps({
            "log_file_enable": False, "密钥": "绝密", "provider": [{"id": p, "enable": True} for p in providers],
            "provider_ltm_settings": {"image_caption": False, "image_caption_provider_id": ""}}), encoding="utf-8-sig")

    def run_it(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            repair.main([str(self.data), str(self.config), *extra])
        return out.getvalue()

    def rows(self):
        db = sqlite3.connect(self.data / "knowledge_base" / "kb.db")
        try:
            return db.execute("SELECT * FROM knowledge_bases ORDER BY kb_id").fetchall()
        finally:
            db.close()

    def files(self):
        return sorted(p.name for root in (self.data, self.config) for p in root.rglob("*") if p.is_file())

    def test_preview_writes_nothing(self):
        before, names = (self.main.read_bytes(), self.gcp.read_bytes(), self.rows()), self.files()
        out = self.run_it()
        self.assertIn("热梗", out)
        self.assertNotIn("绝密", out)
        self.assertEqual(before, (self.main.read_bytes(), self.gcp.read_bytes(), self.rows()))
        self.assertEqual(names, self.files())

    def test_apply_then_rerun_is_a_no_op(self):
        original = self.main.read_bytes()
        self.run_it("--apply")
        data = json.loads(self.main.read_text(encoding="utf-8-sig"))
        self.assertTrue(data["log_file_enable"] and data["provider_ltm_settings"]["image_caption"])
        self.assertEqual(data["密钥"], "绝密")
        gcp = json.loads(self.gcp.read_text(encoding="utf-8-sig"))
        self.assertEqual(gcp, {"command_prefixes": ["/", ".", "。"], "其他": 1})
        self.assertEqual([r[2:] for r in self.rows()],
                         [("ollama_bge-m3", None), ("ollama_bge-m3", None), ("other", "other-rerank")])
        self.assertEqual(next(self.data.glob("cmd_config.json.bak_*")).read_bytes(), original)
        self.assertEqual(len([n for n in self.files() if "bak_before_repair" in n]), 3)
        self.assertIn("都已经改好了", self.run_it("--apply"))

    def test_missing_local_model_stops_before_any_change(self):
        self.save(["deepseek/deepseek-flash"])
        before = self.rows()
        with self.assertRaises(SystemExit):
            self.run_it("--apply")
        self.assertEqual(self.rows(), before)


if __name__ == "__main__":
    unittest.main()
