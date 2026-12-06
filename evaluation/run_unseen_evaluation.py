
import json
from pathlib import Path
from collections import defaultdict

from app.intent_router import classify_intent_detailed


BASE_DIR = Path(__file__).resolve().parent
TEST_FILE = BASE_DIR / "unseen_test_cases.json"
REPORT_FILE = BASE_DIR / "unseen_evaluation_report.json"

INTENTS = ["DATA", "DOCUMENT", "HYBRID", "AMBIGUOUS"]


def run_evaluation():

    with open(TEST_FILE, "r", encoding="utf-8") as file:
        test_cases = json.load(file)

    correct = 0
    failures = []
    confusion = defaultdict(lambda: defaultdict(int))
    methods = defaultdict(lambda: {"total": 0, "correct": 0})

    print("=" * 75)
    print("AI DATA ANALYST — UNSEEN EVALUATION")
    print("=" * 75)

    print(f"\nTotal unseen questions: {len(test_cases)}\n")

    for case in test_cases:

        result = classify_intent_detailed(case["question"])

        expected = case["expected_intent"]
        predicted = result["intent"]
        method = result["method"]

        passed = expected == predicted

        if passed:
            correct += 1

        confusion[expected][predicted] += 1

        methods[method]["total"] += 1

        if passed:
            methods[method]["correct"] += 1

        if not passed:
            failures.append({
                "id": case["id"],
                "question": case["question"],
                "expected": expected,
                "predicted": predicted,
                "method": method,
                "confidence": result["confidence"],
                "reason": result["reason"]
            })

        status = "PASS" if passed else "FAIL"

        print(
            f"[{status}] ID {case['id']} | "
            f"Expected: {expected:10s} | "
            f"Predicted: {predicted:10s} | "
            f"Method: {method}"
        )

    total = len(test_cases)
    accuracy = correct / total * 100 if total else 0

    print("\n" + "=" * 75)
    print("OVERALL RESULTS")
    print("=" * 75)

    print(f"Correct: {correct}/{total}")
    print(f"Incorrect: {total - correct}/{total}")
    print(f"Accuracy: {accuracy:.2f}%")

    print("\nPER-INTENT ACCURACY")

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

    print("\nMETHOD PERFORMANCE")

    for method, stats in methods.items():

        method_accuracy = (
            stats["correct"] / stats["total"] * 100
            if stats["total"] else 0
        )

        print(
            f"{method:12s}: "
            f"{stats['correct']}/{stats['total']} "
            f"({method_accuracy:.2f}%)"
        )

    print("\nFAILED QUESTIONS")

    if not failures:
        print("No failures.")
    else:
        for failure in failures:
            print(json.dumps(failure, indent=2))

    report = {
        "total": total,
        "correct": correct,
        "incorrect": total - correct,
        "accuracy": round(accuracy, 2),
        "failures": failures,
        "method_statistics": dict(methods)
    }

    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print(f"\nReport saved to: {REPORT_FILE}")


if __name__ == "__main__":
    run_evaluation()
