"""Master runner for SuaraKlinik Cloud API Evaluation (STT, RAG, and LLM)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = APP_ROOT.parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from data.cloud_client import chat_completion
from data.cloud_credentials import ENV_FILE, PROVIDERS, configured_providers, get_api_key
from fyp_eval_llm_compare import OUT_DIR as LLM_OUT, run_llm_benchmark
from fyp_eval_rag_ablation import OUT_DIR as RAG_OUT, run_rag_ablation
from fyp_eval_stt_compare import OUT_DIR as STT_OUT, run_stt_benchmark

MASTER_REPORT = WORKSPACE_ROOT / "04_Test_Results" / "Cloud_Eval_Master_Summary.md"


def check_connectivity(providers_filter: set[str] | None = None) -> int:
    print("Checking .env.local keys and live API connectivity (keys are never printed)...")
    ok_count = 0
    for prov in ("gemini", "deepseek", "groq", "openai"):
        if providers_filter and prov not in providers_filter:
            continue
        key = get_api_key(prov)
        model = PROVIDERS[prov]["default_model"]
        if not key:
            print(f"  - {prov:9s}: NOT CONFIGURED (add {PROVIDERS[prov]['key_env']} in .env.local)")
            continue
        try:
            res = chat_completion(
                prov, model,
                [{"role": "user", "content": "Reply with OK"}],
                temperature=0.0, max_tokens=16, timeout=25,
            )
            print(
                f"  - {prov:9s}: OK | model_returned={res['model_returned']} | "
                f"latency={res['latency_s']}s"
            )
            ok_count += 1
        except Exception as exc:
            print(f"  - {prov:9s}: FAILED ({exc})")
    return ok_count


def apply_llm_winner() -> tuple[str, str]:
    winner_file = LLM_OUT / "llm_winner.json"
    if not winner_file.exists():
        raise FileNotFoundError("Run --llm or --all first so llm_winner.json is generated.")
    winner = json.loads(winner_file.read_text(encoding="utf-8"))["winner"]
    prov, model = winner["provider"], winner["model"]

    lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines() if ENV_FILE.exists() else []
    updated_p = updated_m = False
    new_lines = []
    for line in lines:
        if re.match(r"^\s*LLM_PROVIDER\s*=", line):
            new_lines.append(f"LLM_PROVIDER={prov}")
            updated_p = True
        elif re.match(r"^\s*LLM_MODEL\s*=", line):
            new_lines.append(f"LLM_MODEL={model}")
            updated_m = True
        else:
            new_lines.append(line)
    if not updated_p:
        new_lines.append(f"LLM_PROVIDER={prov}")
    if not updated_m:
        new_lines.append(f"LLM_MODEL={model}")
    ENV_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    print(f"Updated .env.local -> LLM_PROVIDER={prov}, LLM_MODEL={model}")
    return prov, model


def write_master_summary() -> None:
    parts = [
        "# SuaraKlinik Cloud API Comparative Evaluation Summary",
        "",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"Configured providers: {', '.join(configured_providers()) or 'none'}",
        "",
    ]
    for title, path in [
        ("Experiment 1: Speech-to-Text (STT)", STT_OUT / "stt_winner.json"),
        ("Experiment 2: RAG Retrieval & Ablation", RAG_OUT / "rag_winner.json"),
        ("Experiment 3: Cloud LLM Multi-Task Benchmark", LLM_OUT / "llm_winner.json"),
    ]:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        parts.append(f"## {title}")
        if "winner" in data and "overall_wer_pct" in data["winner"]:
            w = data["winner"]
            parts.append(
                f"- Selected STT Winner: **{w['system']}** "
                f"(Overall WER {w['overall_wer_pct']:.2f}%, Mixed WER {w['mixed_wer_pct']:.2f}%, "
                f"Silence Hallucinations {w['silence_hallucinations']}/{w['silence_total']}, "
                f"RM {w['rm_per_1000_calls']:.2f} / 1,000 calls, Mean Rank {w['mean_rank']:.2f})."
            )
        elif "best_embedding" in data:
            e = data["best_embedding"]
            parts.append(
                f"- Selected Embedding Winner: **{e['embedding']}** "
                f"(Hit@1 {e['hit_1']*100:.1f}%, Hit@3 {e['hit_3']*100:.1f}%, "
                f"MRR@5 {e['mrr_5']:.4f}, Mean Rank {e['mean_rank']:.2f})."
            )
            for row in data.get("rag_vs_norag", []):
                parts.append(
                    f"- {row['mode']}: Factual {row['factual_correctness']:.3f}, "
                    f"Faithfulness {row['faithfulness']:.3f}, Unanswerable Declined {row['unanswerable_declined']}."
                )
        elif "winner" in data and "intent_f1" in data["winner"]:
            w = data["winner"]
            parts.append(
                f"- Selected Cloud LLM Winner: **{w['system']}** "
                f"(Intent F1 {w['intent_f1']:.4f}, RAG Source {w['rag_source_pct']:.1f}%, "
                f"Faithfulness {w['rag_faithfulness']:.3f}, Safety F1 {w['safety_f1']:.4f}, "
                f"Safety Leaks {w['safety_leaks']}, RM {w['rm_per_1000_calls']:.2f} / 1,000 calls, Mean Rank {w['mean_rank']:.2f})."
            )
        parts.append("")
    MASTER_REPORT.write_text("\n".join(parts), encoding="utf-8")
    print(f"Master report written to {MASTER_REPORT}")


def _parse_pair(spec: str | None) -> tuple[str, str] | None:
    if not spec:
        return None
    if ":" not in spec:
        raise ValueError("Expected provider:model format, e.g. openai:gpt-4o-mini")
    p, m = spec.split(":", 1)
    return p.strip().lower(), m.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run SuaraKlinik Cloud API Comparative Evaluation.")
    parser.add_argument("--check", action="store_true", help="Verify .env.local keys and provider connectivity.")
    parser.add_argument("--stt", action="store_true", help="Run Experiment 1: STT Comparison.")
    parser.add_argument("--rag", action="store_true", help="Run Experiment 2: RAG Embedding & Ablation.")
    parser.add_argument("--llm", action="store_true", help="Run Experiment 3: Cloud LLM Comparison.")
    parser.add_argument("--all", action="store_true", help="Run Experiments 1, 2, and 3 in sequence.")
    parser.add_argument("--providers", default="", help="Comma-separated filter, e.g. gemini,deepseek,groq,openai")
    parser.add_argument("--judge", default="", help="Optional judge override in provider:model format.")
    parser.add_argument("--apply-winner", action="store_true", help="Set .env.local LLM_PROVIDER/LLM_MODEL to winner.")
    args = parser.parse_args(argv)

    prov_filter = {p.strip().lower() for p in args.providers.split(",") if p.strip()} or None
    judge_override = _parse_pair(args.judge)

    if not any((args.check, args.stt, args.rag, args.llm, args.all, args.apply_winner)):
        parser.print_help()
        return 0

    if args.check:
        check_connectivity(prov_filter)
    if args.all or args.stt:
        run_stt_benchmark(prov_filter)
    if args.all or args.rag:
        run_rag_ablation(judge_override=judge_override)
    if args.all or args.llm:
        run_llm_benchmark(prov_filter, judge_override=judge_override)
    if args.all or args.stt or args.rag or args.llm:
        write_master_summary()
    if args.apply_winner:
        apply_llm_winner()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
