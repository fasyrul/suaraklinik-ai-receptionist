"""Shared evaluation metrics, ranking, caching, and CSV utilities."""

from __future__ import annotations

import csv
import json
import math
import re
import unicodedata
from pathlib import Path


def normalize_asr(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "").casefold()
    s = s.replace("-", " ")
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def edit_ops(ref: list[str], hyp: list[str]) -> tuple[int, int, int, int]:
    """Return (substitutions, deletions, insertions, ref_len) via Levenshtein DP."""
    n, m = len(ref), len(hyp)
    dp = [[(0, 0, 0, 0)] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = (i, 0, i, 0)
    for j in range(1, m + 1):
        dp[0][j] = (j, 0, 0, j)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if ref[i - 1] == hyp[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
            else:
                sub = dp[i - 1][j - 1]
                dele = dp[i - 1][j]
                ins = dp[i][j - 1]
                c_sub = (sub[0] + 1, sub[1] + 1, sub[2], sub[3])
                c_del = (dele[0] + 1, dele[1], dele[2] + 1, dele[3])
                c_ins = (ins[0] + 1, ins[1], ins[2], ins[3] + 1)
                dp[i][j] = min(c_sub, c_del, c_ins, key=lambda x: x[0])
    _, s, d, ins = dp[n][m]
    return s, d, ins, n


def wer_counts(ref_text: str, hyp_text: str) -> tuple[int, int, int, int]:
    return edit_ops(normalize_asr(ref_text).split(), normalize_asr(hyp_text).split())


def cer_counts(ref_text: str, hyp_text: str) -> tuple[int, int, int, int]:
    r = normalize_asr(ref_text).replace(" ", "")
    h = normalize_asr(hyp_text).replace(" ", "")
    return edit_ops(list(r), list(h))


def macro_f1(y_true: list[str], y_pred: list[str], labels: list[str]) -> tuple[float, float, dict]:
    total = len(y_true)
    acc = sum(t == p for t, p in zip(y_true, y_pred)) / total if total else 0.0
    per_class: dict[str, dict[str, float]] = {}
    f1s: list[float] = []
    for lbl in labels:
        tp = sum(t == lbl and p == lbl for t, p in zip(y_true, y_pred))
        fp = sum(t != lbl and p == lbl for t, p in zip(y_true, y_pred))
        fn = sum(t == lbl and p != lbl for t, p in zip(y_true, y_pred))
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        per_class[lbl] = {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)}
        f1s.append(f1)
    return round(acc, 4), round(sum(f1s) / len(f1s) if f1s else 0.0, 4), per_class


def cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def retrieval_scores(ranked_lists: list[list[str]], gold_ids: list[str], k: int = 5) -> dict[str, float]:
    n = len(gold_ids)
    if not n:
        return {"hit_1": 0.0, "hit_3": 0.0, "hit_5": 0.0, "mrr_5": 0.0, "ndcg_5": 0.0}
    h1 = h3 = h5 = 0
    mrr = ndcg = 0.0
    for ranked, gold in zip(ranked_lists, gold_ids):
        top = ranked[:k]
        if top and top[0] == gold:
            h1 += 1
        if gold in top[:3]:
            h3 += 1
        if gold in top:
            h5 += 1
            pos = top.index(gold) + 1
            mrr += 1.0 / pos
            ndcg += 1.0 / math.log2(pos + 1)
    return {
        "hit_1": round(h1 / n, 4),
        "hit_3": round(h3 / n, 4),
        "hit_5": round(h5 / n, 4),
        "mrr_5": round(mrr / n, 4),
        "ndcg_5": round(ndcg / n, 4),
    }


def median(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    mid = len(s) // 2
    return round((s[mid - 1] + s[mid]) / 2.0, 3) if len(s) % 2 == 0 else round(s[mid], 3)


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(math.ceil(pct * len(s))) - 1))
    return round(s[idx], 3)


def compute_mean_ranks(rows: list[dict], specs: list[tuple[str, bool]]) -> list[dict]:
    """Add `mean_rank` across (metric_key, higher_is_better) specs using tie-averaged ranks."""
    if not rows:
        return rows
    rank_sums = [0.0] * len(rows)
    for key, higher_better in specs:
        indexed = sorted(
            enumerate(rows),
            key=lambda x: float(x[1][key]),
            reverse=higher_better,
        )
        i = 0
        while i < len(indexed):
            j = i
            val = float(indexed[i][1][key])
            while j + 1 < len(indexed) and abs(float(indexed[j + 1][1][key]) - val) < 1e-9:
                j += 1
            avg_rank = (i + 1 + j + 1) / 2.0
            for idx_pos in range(i, j + 1):
                rank_sums[indexed[idx_pos][0]] += avg_rank
            i = j + 1
    out = []
    for idx, row in enumerate(rows):
        copy = dict(row)
        copy["mean_rank"] = round(rank_sums[idx] / len(specs), 2)
        out.append(copy)
    out.sort(key=lambda r: (r["mean_rank"], r.get("rm_per_1000_calls", 0.0)))
    return out


def parse_json_object(raw: str) -> dict | None:
    text = (raw or "").strip()
    if "<think>" in text and "</think>" in text:
        text = text.split("</think>", 1)[1].strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None


def load_cache(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_cache(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
