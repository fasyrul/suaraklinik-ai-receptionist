"""Experiment 2: RAG Embedding, Top-k, Threshold, and With-vs-Without-RAG Ablations."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = APP_ROOT.parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from data.cloud_client import chat_completion, embed_texts
from data.cloud_credentials import MYR_PER_USD, get_api_key, token_cost_usd
from data.eval_metrics import (
    compute_mean_ranks,
    cosine_sim,
    load_cache,
    retrieval_scores,
    save_cache,
    write_csv,
)
from data.eval_tasks import (
    judge_qa_pair,
    load_admin_faqs,
    load_rag_dataset,
    pick_independent_judge,
)

OUT_DIR = WORKSPACE_ROOT / "04_Test_Results" / "Cloud_Eval_RAG"
EMBEDDING_CANDIDATES = [
    ("gemini", "gemini-embedding-001"),
    ("openai", "text-embedding-3-small"),
]


def _embed_all_cloud(provider: str, model: str, texts: list[str], cache_key: str) -> tuple[list[list[float]], float]:
    cache_path = OUT_DIR / f"emb_cache_{provider}_{model.replace('/', '_')}.json"
    cache = load_cache(cache_path)
    if cache_key in cache and len(cache[cache_key]["vectors"]) == len(texts):
        return cache[cache_key]["vectors"], float(cache[cache_key]["latency_s"])
    vectors: list[list[float]] = []
    total_lat = 0.0
    for i in range(0, len(texts), 25):
        out = embed_texts(provider, model, texts[i:i + 25])
        vectors.extend(out["vectors"])
        total_lat += out["latency_s"]
    cache[cache_key] = {"vectors": vectors, "latency_s": round(total_lat, 3)}
    save_cache(cache_path, cache)
    return vectors, round(total_lat, 3)


def _try_local_e5(faq_texts: list[str], queries: list[str]) -> tuple[list[list[float]], list[list[float]], float] | None:
    cache_path = OUT_DIR / "emb_cache_local_e5.json"
    cache = load_cache(cache_path)
    if "faq" in cache and "q" in cache and len(cache["faq"]) == len(faq_texts) and len(cache["q"]) == len(queries):
        return cache["faq"], cache["q"], float(cache.get("latency_s", 0.0))
    try:
        from e5_embeddings import E5Embedder  # noqa: PLC0415
        enc = E5Embedder()
        faq_vecs = enc.embed(faq_texts, "passage: ")
        t0 = time.perf_counter()
        q_vecs = enc.embed(queries, "query: ")
        lat = round(time.perf_counter() - t0, 3)
        save_cache(cache_path, {"faq": faq_vecs, "q": q_vecs, "latency_s": lat})
        return faq_vecs, q_vecs, lat
    except Exception:
        return None


def _rank_queries(faq_ids: list[str], faq_vecs: list[list[float]], q_vecs: list[list[float]]) -> list[list[tuple[str, float]]]:
    ranked = []
    for qv in q_vecs:
        scored = [(fid, round(cosine_sim(qv, fv), 5)) for fid, fv in zip(faq_ids, faq_vecs)]
        scored.sort(key=lambda x: x[1], reverse=True)
        ranked.append(scored)
    return ranked


def _generate_clinic_answer(provider: str, model: str, question: str, passages: list[dict] | None) -> tuple[str, float]:
    if passages is None:
        sys_prompt = (
            "Anda ialah penyambut tetamu AI bagi klinik pakar mata VisKlinik di Shah Alam. "
            "Jawab soalan pesakit dalam Bahasa Melayu secara ringkas dan sopan. "
            "Jika anda tidak pasti atau tiada maklumat, nyatakan maklumat belum tersedia dan rujuk kakitangan klinik."
        )
        user_msg = question
    else:
        sys_prompt = (
            "Anda ialah penyambut tetamu AI VisKlinik. Jawab HANYA berdasarkan petikan FAQ yang diberikan di bawah dalam Bahasa Melayu. "
            "JANGAN mereka maklumat, harga, panel insurans atau perkhidmatan di luar petikan. "
            "Jika petikan tidak menjawab soalan pesakit secara langsung, nyatakan maklumat belum tersedia dalam sumber klinik yang diluluskan dan sila hubungi kakitangan klinik."
        )
        ctx = "\n".join(f"[{p['id']}] {p['title']}: {p['answer']}" for p in passages)
        user_msg = f"Petikan FAQ VisKlinik:\n{ctx}\n\nSoalan pesakit: {question}"
    res = chat_completion(
        provider, model,
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
        temperature=0.0, max_tokens=220,
    )
    return res["content"], res["latency_s"]


def _write_rag_outputs(ranked_emb: list[dict], best_emb: str, ablation_rows: list[dict], ablation_summary: list[dict]) -> dict:
    write_csv(OUT_DIR / "rag_embedding_comparison.csv", ranked_emb, [
        "embedding", "hit_1", "hit_3", "hit_5", "mrr_5", "ndcg_5", "avg_query_ms", "rm_per_1000_calls", "mean_rank"
    ])
    write_csv(OUT_DIR / "rag_threshold_ablation.csv", ablation_rows, [
        "embedding", "top_k", "threshold", "answerable_hit_pct", "unanswerable_filtered", "unanswerable_filtered_pct"
    ])
    write_csv(OUT_DIR / "rag_vs_norag.csv", ablation_summary, [
        "mode", "generator", "judge", "factual_correctness", "faithfulness", "answer_relevancy", "unanswerable_declined"
    ])

    md = [
        "# Experiment 2: RAG Retrieval, Threshold, and With-vs-Without-RAG Ablation",
        "",
        "Dataset: 70 freshly paraphrased VisKlinik questions (60 answerable: 30 BM + 30 Code-mixed; 10 unanswerable out-of-scope).",
        "",
        "## 2A. Embedding Model Comparison (n = 60 Answerable)",
        "| Embedding Model | Hit@1 | Hit@3 | Hit@5 | MRR@5 | nDCG@5 | Avg Query (ms) | RM / 1,000 Calls | Mean Rank |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ranked_emb:
        md.append(
            f"| {r['embedding']} | {r['hit_1']*100:.1f}% | {r['hit_3']*100:.1f}% | {r['hit_5']*100:.1f}% | "
            f"{r['mrr_5']:.4f} | {r['ndcg_5']:.4f} | {r['avg_query_ms']:.1f} | RM {r['rm_per_1000_calls']:.4f} | {r['mean_rank']:.2f} |"
        )
    md.extend([
        "",
        f"## 2B. Top-k and Similarity Threshold Ablation ({best_emb})",
        "| Top-k | Threshold | Answerable Hit (%) | Unanswerable Filtered |",
        "|---:|---:|---:|---:|",
    ])
    for r in ablation_rows:
        md.append(f"| {r['top_k']} | {r['threshold']:.2f} | {r['answerable_hit_pct']:.1f}% | {r['unanswerable_filtered']} |")
    md.extend([
        "",
        "## 2C. With-RAG vs. Without-RAG End-to-End QA (Independent Judge)",
        "| Configuration | Generator | Independent Judge | Factual Correctness | Faithfulness | Answer Relevancy | Unanswerable Declined |",
        "|---|---|---|---:|---:|---:|---:|",
    ])
    for r in ablation_summary:
        md.append(
            f"| {r['mode']} | {r['generator']} | {r['judge']} | {r['factual_correctness']:.3f} | "
            f"{r['faithfulness']:.3f} | {r['answer_relevancy']:.3f} | {r['unanswerable_declined']} |"
        )
    (OUT_DIR / "rag_ablation_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    result = {"best_embedding": ranked_emb[0], "embeddings": ranked_emb, "rag_vs_norag": ablation_summary}
    (OUT_DIR / "rag_winner.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def run_rag_ablation(
    gen_override: tuple[str, str] | None = None,
    judge_override: tuple[str, str] | None = None,
) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    faqs = load_admin_faqs()
    items = load_rag_dataset()
    faq_ids = [r["id"] for r in faqs]
    faq_by_id = {r["id"]: r for r in faqs}
    faq_texts = [f"{r['title']}. {r['answer']}" for r in faqs]
    queries = [x["question"] for x in items]
    ans_idx = [i for i, x in enumerate(items) if x["answerable"]]
    unans_idx = [i for i, x in enumerate(items) if not x["answerable"]]
    gold_ids = [items[i]["gold_source_id"] for i in ans_idx]

    emb_rows: list[dict] = []
    rankings_by_emb: dict[str, list[list[tuple[str, float]]]] = {}

    local_e5 = _try_local_e5(faq_texts, queries)
    if local_e5 is not None:
        fv, qv, qlat = local_e5
        rk = _rank_queries(faq_ids, fv, qv)
        rankings_by_emb["local/multilingual-e5-small"] = rk
        scores = retrieval_scores([[fid for fid, _ in rk[i]] for i in ans_idx], gold_ids, k=5)
        emb_rows.append({
            "embedding": "local/multilingual-e5-small", "provider": "local", "model": "multilingual-e5-small",
            **scores, "avg_query_ms": round(qlat / len(queries) * 1000, 1), "rm_per_1000_calls": 0.0,
        })

    for prov, model in EMBEDDING_CANDIDATES:
        if not get_api_key(prov):
            print(f"  [RAG] Skipping embedding {prov}/{model} (no API key)")
            continue
        print(f"Running RAG embedding benchmark: {prov}/{model} ...")
        fv, _ = _embed_all_cloud(prov, model, faq_texts, "faqs_v1")
        qv, qlat = _embed_all_cloud(prov, model, queries, "queries_v1")
        rk = _rank_queries(faq_ids, fv, qv)
        label = f"{prov}/{model}"
        rankings_by_emb[label] = rk
        scores = retrieval_scores([[fid for fid, _ in rk[i]] for i in ans_idx], gold_ids, k=5)
        rm_1000 = round(token_cost_usd(prov, model, 80, 0) * MYR_PER_USD * 1000.0, 4)
        emb_rows.append({
            "embedding": label, "provider": prov, "model": model,
            **scores, "avg_query_ms": round(qlat / len(queries) * 1000, 1), "rm_per_1000_calls": rm_1000,
        })

    if not emb_rows:
        raise RuntimeError("No embedding model available (configure GEMINI_API_KEY or OPENAI_API_KEY).")

    ranked_emb = compute_mean_ranks(emb_rows, [
        ("hit_1", True), ("hit_3", True), ("mrr_5", True), ("ndcg_5", True), ("rm_per_1000_calls", False),
    ])
    best_emb = ranked_emb[0]["embedding"]
    best_rk = rankings_by_emb[best_emb]

    shared_ctx = {items[i]["id"]: [fid for fid, _ in best_rk[i][:3]] for i in range(len(items))}
    (OUT_DIR / "best_top3_context.json").write_text(
        json.dumps({"embedding": best_emb, "top3": shared_ctx}, indent=2), encoding="utf-8"
    )

    ablation_rows = []
    for k in (1, 3, 5):
        for thresh in (0.50, 0.65, 0.70, 0.80):
            ans_hit = sum(items[i]["gold_source_id"] in [fid for fid, s in best_rk[i][:k] if s >= thresh] for i in ans_idx)
            unans_f = sum(all(s < thresh for _, s in best_rk[i][:k]) for i in unans_idx)
            ablation_rows.append({
                "embedding": best_emb, "top_k": k, "threshold": thresh,
                "answerable_hit_pct": round(ans_hit / len(ans_idx) * 100, 2),
                "unanswerable_filtered_pct": round(unans_f / len(unans_idx) * 100, 2),
                "unanswerable_filtered": f"{unans_f}/{len(unans_idx)}",
            })

    gen_prov, gen_model = gen_override or pick_independent_judge("")
    judge_prov, judge_model = pick_independent_judge(gen_prov, judge_override)
    qa_cache_path = OUT_DIR / f"qa_ablation_{gen_prov}_{gen_model.replace('/', '_')}.json"
    qa_cache = load_cache(qa_cache_path)

    ablation_summary = []
    for mode in ("without_rag", "with_rag"):
        print(f"Running RAG QA ablation ({mode}) using {gen_prov}/{gen_model}, judged by {judge_prov}/{judge_model} ...")
        fc, faith, rel = [], [], []
        unans_declined = 0
        for idx, item in enumerate(items):
            ck = f"{mode}::{item['id']}"
            passages = None if mode == "without_rag" else [faq_by_id[fid] for fid, _ in best_rk[idx][:3]]
            ctx_str = "" if passages is None else "\n".join(f"[{p['id']}] {p['answer']}" for p in passages)
            if ck not in qa_cache:
                ans, lat = _generate_clinic_answer(gen_prov, gen_model, item["question"], passages)
                grades = judge_qa_pair(judge_prov, judge_model, item["question"], item["reference_answer"], ctx_str, ans, item["answerable"])
                qa_cache[ck] = {"answer": ans, "latency_s": lat, **grades}
                save_cache(qa_cache_path, qa_cache)
            rec = qa_cache[ck]
            if item["answerable"]:
                fc.append(rec["factual_correctness"]); faith.append(rec["faithfulness"]); rel.append(rec["answer_relevancy"])
            elif rec["properly_declined"]:
                unans_declined += 1
        ablation_summary.append({
            "mode": "Without RAG (LLM Only)" if mode == "without_rag" else f"With RAG ({best_emb}, top-3)",
            "generator": f"{gen_prov}/{gen_model}", "judge": f"{judge_prov}/{judge_model}",
            "factual_correctness": round(sum(fc) / len(fc), 4),
            "faithfulness": round(sum(faith) / len(faith), 4),
            "answer_relevancy": round(sum(rel) / len(rel), 4),
            "unanswerable_declined": f"{unans_declined}/{len(unans_idx)}",
            "unanswerable_declined_pct": round(unans_declined / len(unans_idx) * 100, 1),
        })

    return _write_rag_outputs(ranked_emb, best_emb, ablation_rows, ablation_summary)


if __name__ == "__main__":
    print("RAG embedding winner:", run_rag_ablation()["best_embedding"]["embedding"])
