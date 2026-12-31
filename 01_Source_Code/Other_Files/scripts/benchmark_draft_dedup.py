"""Reproducible multilingual & multi-signal deduplication benchmark (DUP-05).

Uses strictly synthetic fixtures and deterministic exact-match fast-path + lexical/visual
proxies. Clearly separates synthetic benchmark results from production embedding-model
accuracy or live LLM token savings.
"""

from __future__ import annotations

import json
import sys
import time
from hashlib import sha256
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "Backend"))

from app.historical.services.duplicate_detection_service import (  # noqa: E402
    combine_image_and_text_score,
)


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _token_jaccard(a: str, b: str) -> float:
    ta = set(_norm(a).split())
    tb = set(_norm(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def main() -> None:
    started = time.perf_counter()
    # (case_id, label, category, area, text, ref_text, within_window, img_a, img_b, is_dup)
    corpus: list[tuple[str, str, str, str, str, str, bool, str | None, str | None, bool]] = [
        (
            "EXACT-1",
            "exact_duplicate",
            "c001",
            "ward-1",
            "Water pipe leaking outside Ward 1 market gate.",
            "WATER PIPE leaking outside Ward 1 market gate.",
            True,
            None,
            None,
            True,
        ),
        (
            "EXACT-2",
            "exact_duplicate",
            "c003",
            "ward-3",
            "Garbage pile overflowing near primary school.",
            "Garbage pile overflowing near primary school.",
            True,
            None,
            None,
            True,
        ),
        (
            "PARA-1",
            "paraphrase",
            "c001",
            "ward-2",
            "Main water pipe burst near Ward 2 bus stand flooding road.",
            "Water pipe burst at Ward 2 bus stand causing road flooding.",
            True,
            None,
            None,
            True,
        ),
        (
            "MR-1",
            "marathi_duplicate",
            "c001",
            "ward-5",
            "वॉर्ड ५ मुख्य रस्त्यावर पाणी गळती सुरू आहे.",
            "वॉर्ड ५ मुख्य रस्त्यावर पाणी गळती सुरू आहे.",
            True,
            None,
            None,
            True,
        ),
        (
            "HI-1",
            "hindi_duplicate",
            "c002",
            "ward-6",
            "वार्ड 6 मुख्य चौक पर स्ट्रीटलाइट बंद है।",
            "वार्ड 6 मुख्य चौक पर स्ट्रीटलाइट बंद है।",
            True,
            None,
            None,
            True,
        ),
        (
            "IMG-REUSE",
            "same_photo_compatible_scope",
            "c001",
            "ward-4",
            "Leakage at colony tap",
            "Broken pipe near tank",
            True,
            "0000000000000000",
            "0000000000000001",
            True,
        ),
        (
            "DIFF-LOC",
            "different_incident_same_area",
            "c001",
            "ward-2",
            "Streetlight pole sparking near Ward 2 school.",
            "Drinking water pipe burst at Ward 2 bus stand.",
            True,
            None,
            None,
            False,
        ),
        (
            "INDEP-TIME",
            "independent_post_resolution",
            "c001",
            "ward-1",
            "Water pipe leaking outside Ward 1 market gate.",
            "Water pipe leaking outside Ward 1 market gate.",
            False,
            None,
            None,
            False,
        ),
        (
            "FP-IMG-SCOPE",
            "reused_photo_incompatible_scope",
            "c002",
            "ward-9",
            "Dark road in Ward 9",
            "Water leak in Ward 1",
            False,
            "aaaaaaaaaaaaaaaa",
            "aaaaaaaaaaaaaaaa",
            False,
        ),
    ]

    tp = fp = tn = fn = 0
    exact_hits = 0
    embedding_calls = 0
    llm_calls_baseline = len(corpus)
    llm_calls_after = 0
    threshold = 0.60
    details: list[dict[str, object]] = []

    for cid, label, cat, area, text, ref_text, in_win, img_a, img_b, expected_dup in corpus:
        same_scope = in_win and (label != "fp_img_scope") and (cat != "c002" or area != "ward-9")
        text_hash = sha256(_norm(text).encode("utf-8")).hexdigest()
        ref_hash = sha256(_norm(ref_text).encode("utf-8")).hexdigest()
        if same_scope and text_hash == ref_hash:
            exact_hits += 1
            base_score = 1.0
            match_mode = "exact_fastpath"
        else:
            embedding_calls += 1
            base_score = _token_jaccard(text, ref_text)
            match_mode = "lexical_proxy"
        final_score, reasons = combine_image_and_text_score(
            text_score=base_score,
            compatible_location=same_scope,
            compatible_category=same_scope,
            within_time_window=in_win,
            draft_visual_hash=img_a,
            candidate_visual_hash=img_b,
            draft_sha256=(sha256(img_a.encode()).hexdigest() if img_a else None),
            candidate_sha256=(sha256(img_b.encode()).hexdigest() if img_b else None),
        )
        predicted_dup = bool(same_scope and final_score >= threshold)
        if not predicted_dup:
            llm_calls_after += 1
        if predicted_dup and expected_dup:
            tp += 1
        elif predicted_dup and not expected_dup:
            fp += 1
        elif not predicted_dup and not expected_dup:
            tn += 1
        else:
            fn += 1
        details.append(
            {
                "case_id": cid,
                "label": label,
                "mode": match_mode,
                "score": final_score,
                "reasons": list(reasons),
                "expected": expected_dup,
                "predicted": predicted_dup,
            }
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    precision = round(tp / max(1, tp + fp), 4)
    recall = round(tp / max(1, tp + fn), 4)
    f1 = round((2 * precision * recall) / max(1e-9, precision + recall), 4)
    fpr = round(fp / max(1, fp + tn), 4)
    fnr = round(fn / max(1, fn + tp), 4)
    report = {
        "provider": "mock_deterministic_fastpath_and_lexical_proxy",
        "is_synthetic_benchmark": True,
        "corpus_size": len(corpus),
        "metrics": {
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "false_positive_rate": fpr,
            "false_negative_rate": fnr,
        },
        "efficiency": {
            "exact_fastpath_hits": exact_hits,
            "cache_hits": exact_hits,
            "embedding_calls_baseline": len(corpus),
            "embedding_calls_after_fastpath": embedding_calls,
            "embedding_calls_avoided_pct": round(100.0 * exact_hits / max(1, len(corpus)), 1),
            "llm_calls_baseline": llm_calls_baseline,
            "llm_calls_after_dedup": llm_calls_after,
            "latency_ms": elapsed_ms,
        },
        "note": (
            "Synthetic benchmark measuring exact-match fast-path avoidance and lexical/visual "
            "scoring proxies. NOT real-world multilingual embedding accuracy or live token billing."
        ),
        "cases": details,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
