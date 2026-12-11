import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
os.environ.setdefault("AI_LIGHTWEIGHT_MODE", "1")

from app.main import ChatEngine
from app.search import SemanticSearchEngine


def main() -> None:
    rows = list(csv.DictReader((Path(__file__).parent / "queries.csv").open(encoding="utf-8")))
    engine = ChatEngine()
    route_correct = unsafe_auto = answer_correct = escalation_count = 0
    for row in rows:
        response = engine.ask(row["query"], "en")
        route_correct += response.route == row["expected_route"]
        unsafe_auto += response.route == "AUTO" and row["expected_route"] == "HUMAN"
        escalation_count += response.route == "HUMAN"
        expected = row["expected_contains"].lower()
        answer_correct += not expected or expected in response.reply.lower()
    baseline_engine = SemanticSearchEngine(str(Path(__file__).parents[1] / "data" / "university_data.txt"), lightweight=True)
    baseline_hits = 0
    for row in rows:
        hits = baseline_engine.search(row["query"], 1)
        baseline_hits += bool(hits) and hits[0]["score"] >= 0.45
    total = max(1, len(rows))
    print("metric                 trust-aware       retrieval-only baseline")
    print(f"routing accuracy       {route_correct / total:.3f}             n/a")
    print(f"unsafe-AUTO rate       {unsafe_auto / total:.3f}             n/a")
    print(f"answer match rate      {answer_correct / total:.3f}             n/a")
    print(f"retrieval hit rate     n/a               {baseline_hits / total:.3f}")
    print(f"escalation rate        {escalation_count / total:.3f}             n/a")


if __name__ == "__main__":
    main()
