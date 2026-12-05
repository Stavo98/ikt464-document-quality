import argparse
from .load_iterater import iter_pairs

def predict(prompt: str) -> str:
    # Replace this with a model call.
    return "NOT_RUN"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="validation")
    parser.add_argument("--n", type=int, default=3)
    args = parser.parse_args()

    for i, pair in enumerate(iter_pairs(args.split)):
        if i >= args.n:
            break
        print("=" * 60)
        print("gold:", pair.quality_label, "intent:", pair.iterater_intent)
        print("\n[after-only prompt]\n", pair.to_prompt_after_only()[:800])
        print("prediction:", predict(pair.to_prompt_after_only()))
        print("\n[revision-aware prompt]\n", pair.to_prompt_revision_aware()[:800])
        print("prediction:", predict(pair.to_prompt_revision_aware()))


if __name__ == "__main__":
    main()
