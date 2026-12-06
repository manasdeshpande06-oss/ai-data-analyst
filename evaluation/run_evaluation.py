
import json
from pathlib import Path
from collections import defaultdict

from app.intent_router import classify_intent_detailed


# =========================================================
# CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

TEST_FILES = [
    "test_cases.json",
    "additional_test_cases.json",
    "adversarial_test_cases.json"
]

INTENTS = [
    "DATA",
    "DOCUMENT",
    "HYBRID",
    "AMBIGUOUS"
]


# =========================================================
# LOAD TEST CASES
# =========================================================

def load_test_cases():

    test_cases = []

    for filename in TEST_FILES:

        file_path = BASE_DIR / filename

        with open(file_path, "r", encoding="utf-8") as file:
            cases = json.load(file)

        test_cases.extend(cases)

    return test_cases


# =========================================================
# RUN EVALUATION
# =========================================================

def run_evaluation():

    test_cases = load_test_cases()

    total = len(test_cases)
    correct = 0

    confusion = defaultdict(lambda: defaultdict(int))
    method_stats = defaultdict(lambda: {"total": 0, "correct": 0})

    failures = []

    print("=" * 80)
    print("AI DATA ANALYST — INTENT ROUTER EVALUATION")
    print("=" * 80)

    print(f"\nTotal test cases: {total}\n")

    for case in test_cases:

        question = case["question"]
        expected = case["expected_intent"]

        result = classify_intent_detailed(question)

        predicted = result["intent"]
        method = result["method"]
        confidence = result["confidence"]

        is_correct = predicted == expected

        if is_correct:
            correct += 1

        confusion[expected][predicted] += 1

        method_stats[method]["total"] += 1

        if is_correct:
            method_stats[method]["correct"] += 1

        if not is_correct:

            failures.append({
                "id": case["id"],
                "question": question,
                "expected": expected,
                "predicted": predicted,
                "method": method,
                "confidence": confidence,
                "reason": result["reason"]
            })

        status = "PASS" if is_correct else "FAIL"

        print(
            f"[{status}] ID {case['id']:02d} | "
            f"Expected: {expected:10s} | "
            f"Predicted: {predicted:10s} | "
            f"Method: {method}"
        )

    # =====================================================
    # OVERALL ACCURACY
    # =====================================================

    accuracy = (correct / total) * 100 if total else 0

    print("\n" + "=" * 80)
    print("OVERALL RESULTS")
    print("=" * 80)

    print(f"Correct predictions: {correct}/{total}")
    print(f"Incorrect predictions: {total - correct}/{total}")
    print(f"Accuracy: {accuracy:.2f}%")

    # =====================================================
    # PER-INTENT ACCURACY
    # =====================================================

    print("\n" + "=" * 80)
    print("PER-INTENT ACCURACY")
    print("=" * 80)

    for intent in INTENTS:

        intent_total = sum(confusion[intent].values())
        intent_correct = confusion[intent][intent]

        intent_accuracy = (
            intent_correct / intent_total * 100
            if intent_total else 0
        )

        print(
            f"{intent:12s}: "
            f"{intent_correct}/{intent_total} "
            f"({intent_accuracy:.2f}%)"
        )

    # =====================================================
    # CLASSIFICATION METHOD PERFORMANCE
    # =====================================================

    print("\n" + "=" * 80)
    print("CLASSIFICATION METHOD PERFORMANCE")
    print("=" * 80)

    for method, stats in method_stats.items():

        method_accuracy = (
            stats["correct"] / stats["total"] * 100
            if stats["total"] else 0
        )

        print(
            f"{method:12s}: "
            f"{stats['correct']}/{stats['total']} correct "
            f"({method_accuracy:.2f}%)"
        )

    # =====================================================
    # CONFUSION MATRIX
    # =====================================================

    print("\n" + "=" * 80)
    print("CONFUSION MATRIX")
    print("=" * 80)

    print(f"{'Expected / Predicted':20s}", end="")

    for intent in INTENTS:
        print(f"{intent:12s}", end="")

    print()

    for expected in INTENTS:

        print(f"{expected:20s}", end="")

        for predicted in INTENTS:
            print(f"{confusion[expected][predicted]:12d}", end="")

        print()

    # =====================================================
    # FAILED QUESTIONS
    # =====================================================

    print("\n" + "=" * 80)
    print("FAILED TEST CASES")
    print("=" * 80)

    if not failures:

        print("No failures! All test cases passed.")

    else:

        for failure in failures:

            print(f"\nID: {failure['id']}")
            print(f"Question: {failure['question']}")
            print(f"Expected: {failure['expected']}")
            print(f"Predicted: {failure['predicted']}")
            print(f"Method: {failure['method']}")
            print(f"Confidence: {failure['confidence']}")
            print(f"Reason: {failure['reason']}")

    # =====================================================
    # SAVE REPORT
    # =====================================================

    report = {
        "total": total,
        "correct": correct,
        "incorrect": total - correct,
        "accuracy": round(accuracy, 2),
        "method_statistics": dict(method_stats),
        "failures": failures
    }

    report_path = BASE_DIR / "evaluation_report.json"

    with open(report_path, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\nEvaluation report saved to:", report_path)


# =========================================================
# ENTRY POINT
# =========================================================

if __name__ == "__main__":
    run_evaluation()
