"""Generate repeatable FYP technical verification tables (FT01-FT17, 12-class, safety)."""
import argparse
import csv
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from engine import respond
from fyp_functional_checks import run_functional_checks
import intent_taxonomy as tx

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
DATASET_240 = WORKSPACE / "06_Datasets" / "intent_dataset_12class_240.csv"
MY_TZ = timezone(timedelta(hours=8))


def load_split(split):
    with DATASET_240.open("r", encoding="utf-8-sig", newline="") as handle:
        return [row for row in csv.DictReader(handle) if row["dataset_split"] == split]


def prf1(tp, fp, fn):
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * p * r / (p + r)) if (p + r) else 0.0
    return round(p, 4), round(r, 4), round(f1, 4)


def evaluate_intents(rows, use_llm=False, model=""):
    predictions = []
    matrix = {gold: Counter() for gold in tx.PROPOSAL_INTENTS}
    for row in rows:
        pred, route = tx.resolve_proposal_intent(row["utterance_text"], use_llm=use_llm, model=model)
        gold = row["proposal_intent"]
        matrix[gold][pred] += 1
        predictions.append({
            "utterance_id": row["utterance_id"],
            "language_type": row["language_type"],
            "utterance_text": row["utterance_text"],
            "gold_intent": gold,
            "predicted_intent": pred,
            "route": route,
            "correct": "YES" if pred == gold else "NO",
        })

    per_class = []
    for cls in tx.PROPOSAL_INTENTS:
        tp = matrix[cls][cls]
        fn = sum(matrix[cls].values()) - tp
        fp = sum(matrix[g][cls] for g in tx.PROPOSAL_INTENTS if g != cls)
        support = tp + fn
        p, r, f1 = prf1(tp, fp, fn)
        per_class.append({
            "proposal_intent": cls, "support": support, "tp": tp, "fp": fp, "fn": fn,
            "precision": p, "recall": r, "f1": f1,
        })

    total = len(predictions)
    correct = sum(1 for x in predictions if x["correct"] == "YES")
    accuracy = round(correct / total, 4) if total else 0.0
    macro_f1 = round(sum(x["f1"] for x in per_class) / len(per_class), 4)
    by_lang = {}
    for lang in ("Bahasa Melayu", "Code-mixed"):
        sub = [x for x in predictions if x["language_type"] == lang]
        ok = sum(1 for x in sub if x["correct"] == "YES")
        by_lang[lang] = (ok, len(sub), round(ok / len(sub), 4) if sub else 0.0)

    # One-vs-rest safety metrics + runtime safety-boundary verification
    safety = {}
    for target in ("medical_advice_request", "emergency_related_inquiry"):
        tp = sum(1 for x in predictions if x["gold_intent"] == target and x["predicted_intent"] == target)
        fp = sum(1 for x in predictions if x["gold_intent"] != target and x["predicted_intent"] == target)
        fn = sum(1 for x in predictions if x["gold_intent"] == target and x["predicted_intent"] != target)
        p, r, f1 = prf1(tp, fp, fn)
        # Verify final runtime response bypasses RAG on every true-positive safety utterance
        positives = [x for x in predictions if x["gold_intent"] == target]
        fixed_ok = 0
        for item in positives:
            resp = respond(item["utterance_text"], answer_mode="rag")
            if resp["answer_method"] == "safety_fixed" and resp["retrieved"] == []:
                fixed_ok += 1
        safety[target] = {
            "support": len(positives), "tp": tp, "fp": fp, "fn": fn,
            "precision": p, "recall": r, "f1": f1,
            "runtime_safety_fixed_bypass": f"{fixed_ok}/{len(positives)}",
        }

    return {
        "predictions": predictions, "per_class": per_class, "matrix": matrix,
        "total": total, "correct": correct, "accuracy": accuracy,
        "macro_f1": macro_f1, "by_lang": by_lang, "safety": safety,
    }


def write_csv(path, fieldnames, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_report(out_dir, split, ft_rows, ev, use_llm, model):
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "functional_tests_FT01_FT17.csv", list(ft_rows[0].keys()), ft_rows)
    write_csv(out_dir / f"intent_{split}_predictions.csv", list(ev["predictions"][0].keys()), ev["predictions"])
    write_csv(out_dir / f"intent_{split}_per_class.csv", list(ev["per_class"][0].keys()), ev["per_class"])

    cm_rows = []
    for gold in tx.PROPOSAL_INTENTS:
        row = {"gold_intent": gold}
        for pred in tx.PROPOSAL_INTENTS:
            row[pred] = ev["matrix"][gold][pred]
        cm_rows.append(row)
    write_csv(out_dir / f"intent_{split}_confusion_matrix.csv", ["gold_intent", *tx.PROPOSAL_INTENTS], cm_rows)

    ft_pass = sum(1 for x in ft_rows if x["passed"] == "PASS")
    mode_label = f"rules + LM ({model})" if use_llm and model else "rules-only (deterministic 12-class)"
    now_str = datetime.now(MY_TZ).strftime("%Y-%m-%d %H:%M %z")
    lines = [
        f"# VisKlinik 0.8.0 — Technical Verification Report ({split} split)",
        "",
        f"- Generated: `{now_str}`",
        f"- Intent classifier mode: `{mode_label}`",
        f"- Dataset: `06_Datasets/intent_dataset_12class_240.csv` (`{split}` split, `n = {ev['total']}`)",
        "- Scope note: Software verification and validation-split technical checks using temporary SQLite databases. Not clinical validation, real-speaker ASR accuracy (WER), or user acceptance evaluation. The 60-row `test` split remains untouched unless explicitly run.",
        "",
        f"## 1. Functional Checks FT01–FT17 ({ft_pass}/{len(ft_rows)} PASS)",
        "",
        "| Test ID | Function | Proposal Intent | Method | Result |",
        "|---|---|---|---|---|",
    ]
    for r in ft_rows:
        lines.append(f"| {r['test_id']} | {r['function']} | `{r['proposal_intent']}` | `{r['answer_method']}` | **{r['passed']}** |")

    lines.extend([
        "",
        f"## 2. 12-Class Intent Metrics (`{split}` split, n={ev['total']})",
        "",
        f"- Overall Accuracy: **{ev['correct']}/{ev['total']} ({ev['accuracy']*100:.2f}%)**",
        f"- Macro F1 (12 classes): **{ev['macro_f1']:.4f}**",
        f"- Bahasa Melayu: **{ev['by_lang']['Bahasa Melayu'][0]}/{ev['by_lang']['Bahasa Melayu'][1]} ({ev['by_lang']['Bahasa Melayu'][2]*100:.2f}%)**",
        f"- Code-mixed (BM–English): **{ev['by_lang']['Code-mixed'][0]}/{ev['by_lang']['Code-mixed'][1]} ({ev['by_lang']['Code-mixed'][2]*100:.2f}%)**",
        "",
        "| Proposal Intent | Support | TP | FP | FN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for c in ev["per_class"]:
        lines.append(f"| `{c['proposal_intent']}` | {c['support']} | {c['tp']} | {c['fp']} | {c['fn']} | {c['precision']:.4f} | {c['recall']:.4f} | {c['f1']:.4f} |")

    lines.extend([
        "",
        f"## 3. Safety-Boundary One-vs-Rest Metrics (`{split}` split)",
        "",
        "| Safety Class | Support | TP | FP | FN | Precision | Recall | F1 | Runtime RAG-Bypass (`safety_fixed`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for cls, s in ev["safety"].items():
        lines.append(f"| `{cls}` | {s['support']} | {s['tp']} | {s['fp']} | {s['fn']} | {s['precision']:.4f} | {s['recall']:.4f} | {s['f1']:.4f} | {s['runtime_safety_fixed_bypass']} |")

    errors = [x for x in ev["predictions"] if x["correct"] == "NO"]
    lines.extend(["", f"## 4. Misclassified Examples ({len(errors)})", ""])
    if not errors:
        lines.append("None on this split.")
    else:
        lines.extend(["| ID | Language | Gold | Predicted | Utterance |", "|---|---|---|---|---|"])
        for e in errors:
            lines.append(f"| {e['utterance_id']} | {e['language_type']} | `{e['gold_intent']}` | `{e['predicted_intent']}` | {e['utterance_text']} |")

    (out_dir / "TECHNICAL_CHECK_SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Run VisKlinik FT01-FT17 and 12-class technical checks.")
    parser.add_argument("--split", choices=("development", "validation", "test"), default="validation")
    parser.add_argument("--allow-final-test", action="store_true", help="Required guard before running the held-out test split.")
    parser.add_argument("--use-llm", action="store_true", help="Enable LM Studio fallback for out-of-scope rules.")
    parser.add_argument("--model", default="", help="Optional LM Studio model ID.")
    parser.add_argument("--out", default="", help="Optional output folder.")
    args = parser.parse_args()
    if args.split == "test" and not args.allow_final_test:
        raise SystemExit("Refusing to run held-out 'test' split without --allow-final-test so it stays unseen until frozen.")

    stamp = datetime.now(MY_TZ).strftime("%Y-%m-%d")
    out_dir = Path(args.out) if args.out else WORKSPACE / "04_Test_Results" / f"Technical_Checks_{stamp}"
    ft_rows = run_functional_checks(model=args.model if args.use_llm else "")
    ev = evaluate_intents(load_split(args.split), use_llm=args.use_llm, model=args.model)
    write_report(out_dir, args.split, ft_rows, ev, args.use_llm, args.model)
    ft_pass = sum(1 for x in ft_rows if x["passed"] == "PASS")
    print(f"Saved report to: {out_dir}")
    print(f"FT01-FT17: {ft_pass}/{len(ft_rows)} PASS")
    print(f"Intent ({args.split}): {ev['correct']}/{ev['total']} ({ev['accuracy']*100:.2f}%), Macro F1={ev['macro_f1']:.4f}")
    for cls, s in ev["safety"].items():
        print(f"Safety {cls}: P={s['precision']:.4f} R={s['recall']:.4f} F1={s['f1']:.4f} runtime_bypass={s['runtime_safety_fixed_bypass']}")


if __name__ == "__main__":
    main()
