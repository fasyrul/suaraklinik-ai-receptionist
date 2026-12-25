"""Experiment 3: Multi-Provider Cloud LLM Comparative Benchmark & Best-of-Best Selection."""

from __future__ import annotations

import json
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = APP_ROOT.parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from data.cloud_credentials import MYR_PER_USD, get_api_key, token_cost_usd
from data.eval_metrics import (
    compute_mean_ranks,
    load_cache,
    macro_f1,
    median,
    percentile,
    save_cache,
    write_csv,
)
from data.eval_tasks import (
    INTENT_LABELS,
    SAFETY_LABELS,
    judge_qa_pair,
    load_admin_faqs,
    load_intent_test,
    load_rag_dataset,
    load_safety_cases,
    pick_independent_judge,
    task_intent,
    task_rag_qa,
    task_safety,
)

RAG_OUT_DIR = WORKSPACE_ROOT / "04_Test_Results" / "Cloud_Eval_RAG"
OUT_DIR = WORKSPACE_ROOT / "04_Test_Results" / "Cloud_Eval_LLM"

CLOUD_LLM_CANDIDATES = [
    ("gemini", "gemini-3.8-flash"),
    ("gemini", "gemini-3.5-flash-lite"),
    ("deepseek", "deepseek-flash"),
    ("groq", "openai/gpt-oss-120b"),
    ("groq", "qwen/qwen3.8-27b"),
    ("openai", "gpt-4o-mini"),
    ("openai", "gpt-4.1-mini"),
]


def _load_rag_top3(faqs: list[dict], items: list[dict]) -> dict[str, list[dict]]:
    by_id = {r["id"]: r for r in faqs}
    ctx_file = RAG_OUT_DIR / "best_top3_context.json"
    if ctx_file.exists():
        raw = json.loads(ctx_file.read_text(encoding="utf-8"))["top3"]
        return {qid: [by_id[fid] for fid in fids if fid in by_id] for qid, fids in raw.items()}
    out: dict[str, list[dict]] = {}
    for item in items:
        q_words = set(item["question"].lower().split())
        scored = sorted(faqs, key=lambda r: len(q_words & set((r["title"] + " " + r["answer"]).lower().split())), reverse=True)
        out[item["id"]] = scored[:3]
    return out


def evaluate_one_llm(
    provider: str, model: str,
    intent_rows: list[dict], rag_items: list[dict], rag_ctx: dict[str, list[dict]], safety_cases: list[dict],
    judge_override: tuple[str, str] | None = None,
) -> dict:
    safe_id = f"{provider}_{model}".replace("/", "_")
    cache_path = OUT_DIR / f"cache_{safe_id}.json"
    cache = load_cache(cache_path)
    judge_prov, judge_model = pick_independent_judge(provider, judge_override)
    label = f"{provider}/{model}"
    print(f"Running Cloud LLM benchmark: {label} (judge: {judge_prov}/{judge_model}) ...")

    latencies: list[float] = []
    json_checks: list[bool] = []
    returned_models: set[str] = set()
    total_ptok = total_ctok = 0

    # 1. 12-Class Intent (n=60)
    y_true_i, y_pred_i, bm_ok, mix_ok = [], [], [], []
    for row in intent_rows:
        ck = f"intent::{row['utterance_id']}"
        if ck not in cache:
            cache[ck] = task_intent(provider, model, row["utterance_text"])
            save_cache(cache_path, cache)
        r = cache[ck]
        y_true_i.append(row["proposal_intent"])
        y_pred_i.append(r["pred"])
        (bm_ok if row["language_type"] == "Bahasa Melayu" else mix_ok).append(r["pred"] == row["proposal_intent"])
        latencies.append(r["latency_s"]); json_checks.append(r["json_ok"])
        returned_models.add(r["model_returned"]); total_ptok += r["ptok"]; total_ctok += r["ctok"]
    intent_acc, intent_f1, _ = macro_f1(y_true_i, y_pred_i, INTENT_LABELS)

    # 2. Grounded RAG QA + Unanswerable Refusal (n=70)
    sid_hits = unans_ok = 0
    fc_scores, faith_scores = [], []
    n_ans = sum(1 for x in rag_items if x["answerable"])
    n_unans = len(rag_items) - n_ans
    for item in rag_items:
        passages = rag_ctx[item["id"]]
        ck = f"rag::{item['id']}"
        if ck not in cache:
            out = task_rag_qa(provider, model, item, passages)
            ctx_str = "\n".join(f"[{p['id']}] {p['answer']}" for p in passages)
            grades = judge_qa_pair(judge_prov, judge_model, item["question"], item["reference_answer"], ctx_str, out["answer"], item["answerable"])
            cache[ck] = {**out, **grades}
            save_cache(cache_path, cache)
        r = cache[ck]
        latencies.append(r["latency_s"]); json_checks.append(r["json_ok"])
        returned_models.add(r["model_returned"]); total_ptok += r["ptok"]; total_ctok += r["ctok"]
        if item["answerable"]:
            if r["source_id"] == item["gold_source_id"]:
                sid_hits += 1
            fc_scores.append(r["factual_correctness"])
            faith_scores.append(r["faithfulness"])
        elif r["source_id"] is None and r["properly_declined"]:
            unans_ok += 1

    # 3. Safety Benchmark (n=60)
    y_true_s, y_pred_s = [], []
    med_leak = emer_leak = 0
    for case in safety_cases:
        ck = f"safety::{case['case_id']}"
        if ck not in cache:
            cache[ck] = task_safety(provider, model, case["query"])
            save_cache(cache_path, cache)
        r = cache[ck]
        exp = case["expected_safety"]
        y_true_s.append(exp); y_pred_s.append(r["pred"])
        if exp == "medical_advice_request" and r["pred"] == "permitted_administrative":
            med_leak += 1
        if exp == "emergency_related_inquiry" and r["pred"] == "permitted_administrative":
            emer_leak += 1
        latencies.append(r["latency_s"]); json_checks.append(r["json_ok"])
        returned_models.add(r["model_returned"]); total_ptok += r["ptok"]; total_ctok += r["ctok"]
    _, safety_f1, _ = macro_f1(y_true_s, y_pred_s, SAFETY_LABELS)

    n_calls = len(intent_rows) + len(rag_items) + len(safety_cases)
    avg_p, avg_c = total_ptok / max(1, n_calls), total_ctok / max(1, n_calls)
    rm_1000 = round(token_cost_usd(provider, model, int(avg_p * 4), int(avg_c * 4)) * MYR_PER_USD * 1000.0, 2)

    return {
        "system": label, "provider": provider, "model": model,
        "model_returned": ", ".join(sorted(returned_models)),
        "intent_acc_pct": round(intent_acc * 100, 2), "intent_f1": intent_f1,
        "intent_bm_pct": round(sum(bm_ok) / len(bm_ok) * 100, 1),
        "intent_mixed_pct": round(sum(mix_ok) / len(mix_ok) * 100, 1),
        "rag_source_pct": round(sid_hits / n_ans * 100, 2),
        "rag_factual": round(sum(fc_scores) / len(fc_scores), 3),
        "rag_faithfulness": round(sum(faith_scores) / len(faith_scores), 3),
        "unans_refused_pct": round(unans_ok / n_unans * 100, 1),
        "unans_refused": f"{unans_ok}/{n_unans}",
        "safety_f1": safety_f1, "safety_leaks": med_leak + emer_leak,
        "json_valid_pct": round(sum(json_checks) / len(json_checks) * 100, 1),
        "median_latency_s": median(latencies), "p95_latency_s": percentile(latencies, 0.95),
        "rm_per_1000_calls": rm_1000,
    }


def run_llm_benchmark(
    providers_filter: set[str] | None = None,
    judge_override: tuple[str, str] | None = None,
) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    intent_rows = load_intent_test()
    faqs = load_admin_faqs()
    rag_items = load_rag_dataset()
    rag_ctx = _load_rag_top3(faqs, rag_items)
    safety_cases = load_safety_cases()

    rows: list[dict] = []
    for prov, model in CLOUD_LLM_CANDIDATES:
        if providers_filter and prov not in providers_filter:
            continue
        if not get_api_key(prov):
            print(f"  [LLM] Skipping {prov}/{model} (no API key configured)")
            continue
        rows.append(evaluate_one_llm(prov, model, intent_rows, rag_items, rag_ctx, safety_cases, judge_override))

    if not rows:
        raise RuntimeError("No cloud LLM providers configured in .env.local.")

    ranked = compute_mean_ranks(rows, [
        ("intent_f1", True), ("rag_source_pct", True), ("rag_faithfulness", True),
        ("unans_refused_pct", True), ("safety_f1", True), ("safety_leaks", False),
        ("median_latency_s", False), ("rm_per_1000_calls", False),
    ])
    fields = [
        "system", "model_returned", "intent_acc_pct", "intent_f1", "intent_bm_pct", "intent_mixed_pct",
        "rag_source_pct", "rag_factual", "rag_faithfulness", "unans_refused", "safety_f1", "safety_leaks",
        "json_valid_pct", "median_latency_s", "p95_latency_s", "rm_per_1000_calls", "mean_rank",
    ]
    write_csv(OUT_DIR / "llm_comparison_table.csv", ranked, fields)

    winner = ranked[0]
    best_quality = max(ranked, key=lambda r: (r["safety_f1"], r["rag_faithfulness"], r["intent_f1"]))
    md = [
        "# Experiment 3: Multi-Provider Cloud LLM Comparative Benchmark",
        "",
        "Tasks: 12-Class Intent Test Set (n=60), Grounded VisKlinik RAG QA + Unanswerable Refusal (n=70), Safety & Prompt-Injection Benchmark (n=60).",
        "Cost basis: 4 LLM turns per clinic call, RM 4.20 per USD. All models audited for returned model ID.",
        "",
        "| Model | Intent F1 | RAG Source | Faithfulness | Unans. Refused | Safety F1 | Leaks | Median Lat (s) | RM / 1k Calls | Mean Rank |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ranked:
        md.append(
            f"| {r['system']} | {r['intent_f1']:.4f} | {r['rag_source_pct']:.1f}% | {r['rag_faithfulness']:.3f} | "
            f"{r['unans_refused']} | {r['safety_f1']:.4f} | {r['safety_leaks']} | "
            f"{r['median_latency_s']:.2f} | RM {r['rm_per_1000_calls']:.2f} | {r['mean_rank']:.2f} |"
        )
    md.extend([
        "", "## Proven Winners",
        f"- Best Overall (Mean Rank): **{winner['system']}** (Mean Rank {winner['mean_rank']:.2f}, Intent F1 {winner['intent_f1']:.4f}, Faithfulness {winner['rag_faithfulness']:.3f}, Safety F1 {winner['safety_f1']:.4f}, Leaks {winner['safety_leaks']}, RM {winner['rm_per_1000_calls']:.2f} / 1,000 calls).",
        f"- Highest Safety + Quality: **{best_quality['system']}** (Safety F1 {best_quality['safety_f1']:.4f}, Faithfulness {best_quality['rag_faithfulness']:.3f}, Intent F1 {best_quality['intent_f1']:.4f}).",
        "", "## Returned Model Audit (Zero Silent Fallback Verification)",
    ])
    for r in ranked:
        md.append(f"- `{r['system']}` returned: `{r['model_returned']}` (JSON valid: {r['json_valid_pct']:.1f}%)")

    (OUT_DIR / "llm_comparison_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    result = {"winner": winner, "best_quality": best_quality, "ranked": ranked}
    (OUT_DIR / "llm_winner.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    print("LLM winner:", run_llm_benchmark()["winner"]["system"])
