"""Offline unit tests for cloud credentials, client, metrics, and RAG benchmark dataset."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import scenario
from data import cloud_client, cloud_credentials, eval_metrics

APP_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = APP_ROOT.parents[1]


class CloudEvalOfflineTests(unittest.TestCase):
    def test_rag_benchmark_70_schema_and_alignment(self):
        ds_path = WORKSPACE_ROOT / "06_Datasets" / "rag_benchmark_70.json"
        ds = json.loads(ds_path.read_text(encoding="utf-8"))
        items = ds["items"]
        self.assertEqual(len(items), 70)
        ans = [x for x in items if x["answerable"]]
        unans = [x for x in items if not x["answerable"]]
        self.assertEqual(len(ans), 60)
        self.assertEqual(len(unans), 10)
        self.assertEqual(sum(x["language"] == "BM" for x in ans), 30)
        self.assertEqual(sum(x["language"] == "BM_EN" for x in ans), 30)
        self.assertEqual(sum(x["language"] == "BM" for x in unans), 5)
        self.assertEqual(sum(x["language"] == "BM_EN" for x in unans), 5)

        clinic = json.loads((APP_ROOT / "clinic_data.json").read_text(encoding="utf-8"))
        valid_ids = {r["id"] for r in scenario.faq_records(clinic) if r.get("index_policy") == "administrative_faq"}
        for item in ans:
            self.assertIn(item["gold_source_id"], valid_ids, f"Invalid source ID in {item['id']}")
        for item in unans:
            self.assertIsNone(item["gold_source_id"])

    def test_silence_wavs_exist(self):
        sil_dir = WORKSPACE_ROOT / "04_Test_Results" / "Speech_WER_Benchmark_2026-11-22" / "silence"
        wavs = sorted(sil_dir.glob("*.wav"))
        self.assertEqual(len(wavs), 5)

    def test_eval_metrics_core(self):
        s, d, i, n = eval_metrics.wer_counts("Klinik buka pukul 9", "Klinik buka pukul sembilan")
        self.assertEqual((s, d, i, n), (1, 0, 0, 4))
        acc, mf1, _ = eval_metrics.macro_f1(["a", "b", "a", "b"], ["a", "b", "b", "b"], ["a", "b"])
        self.assertEqual(acc, 0.75)
        self.assertGreater(mf1, 0.7)
        scores = eval_metrics.retrieval_scores([["F1", "F2"], ["F3", "F1"]], ["F1", "F1"], k=5)
        self.assertEqual(scores["hit_1"], 0.5)
        self.assertEqual(scores["hit_3"], 1.0)
        self.assertEqual(scores["mrr_5"], 0.75)
        ranked = eval_metrics.compute_mean_ranks(
            [{"name": "A", "err": 5.0, "cost": 1.0}, {"name": "B", "err": 10.0, "cost": 2.0}],
            [("err", False), ("cost", False)],
        )
        self.assertEqual(ranked[0]["name"], "A")
        self.assertEqual(ranked[0]["mean_rank"], 1.0)
        self.assertEqual(eval_metrics.parse_json_object("<think>x</think>```json\n{\"a\": 1}\n```"), {"a": 1})

    def test_cloud_chat_strips_think_and_adapts_schema(self):
        captured = {}

        def fake_http(url, payload, headers, timeout=60, retries=3):
            captured["url"] = url
            captured["payload"] = payload
            return {
                "model": "deepseek-chat",
                "choices": [{"finish_reason": "stop", "message": {"content": "<think>plan</think>{\"intent\":\"hours\"}"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            }

        with patch.object(cloud_client, "get_api_key", return_value="fake-key"), \
             patch.object(cloud_client, "_http_json", side_effect=fake_http):
            out = cloud_client.chat_completion(
                "deepseek", "deepseek-chat", [{"role": "user", "content": "hi"}],
                response_format={"type": "json_schema", "json_schema": {"name": "x"}},
            )
        self.assertEqual(captured["payload"]["response_format"], {"type": "json_object"})
        self.assertEqual(out["content"], '{"intent":"hours"}')
        self.assertEqual(out["model_returned"], "deepseek-chat")
        self.assertGreater(out["cost_rm"], 0.0)

    def test_engine_local_models_supports_cloud_provider(self):
        with patch.object(cloud_credentials, "active_llm", return_value=("gemini", "https://x", "fake-key", "gemini-3.5-flash-lite")):
            models = engine.local_models()
        self.assertIn("gemini-3.5-flash-lite", models)
        self.assertIn("gemini-3.8-flash", models)

    def test_engine_classify_strips_think_block(self):
        resp = {"choices": [{"finish_reason": "stop", "message": {"content": "<think>ok</think>{\"intent\":\"hours\"}"}}]}
        with patch("engine.lm_request", return_value=resp):
            self.assertEqual(engine.classify_with_lm("buka pukul berapa?", "qwen/qwen3-32b"), "hours")


if __name__ == "__main__":
    unittest.main(verbosity=2)
