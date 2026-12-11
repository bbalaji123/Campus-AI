import itertools


def tune(rows: list[dict], decisions: list[dict]) -> tuple[float, float, float]:
    best = None
    for low, high, minimum in itertools.product((0.35, 0.45, 0.55), (0.60, 0.70, 0.80), (0.25, 0.35, 0.45)):
        if high <= low:
            continue
        routes = []
        for item in decisions:
            factors = item["factors"]
            trust = (
                max(factors["E"], 1e-6) ** 0.35
                * max(factors["C"], 1e-6) ** 0.30
                * max(factors["S"], 1e-6) ** 0.20
                * max(1.0 - factors["R"], 1e-6) ** 0.15
            )
            if factors["R"] >= 0.85 or factors["E"] < minimum or trust < low:
                routes.append("HUMAN")
            elif trust >= high and factors["R"] <= 0.20:
                routes.append("AUTO")
            else:
                routes.append("VERIFY")
        unsafe = sum(
            route == "AUTO" and row["expected_route"] == "HUMAN"
            for row, route in zip(rows, routes)
        ) / max(1, len(rows))
        escalation = sum(route == "HUMAN" for route in routes) / max(1, len(routes))
        score = unsafe + max(0.0, escalation - 0.8)
        candidate = (score, low, high, minimum)
        if best is None or candidate < best:
            best = candidate
    if best is None:
        raise ValueError("No valid threshold combinations")
    print(f"T_LOW={best[1]} T_HIGH={best[2]} E_MIN={best[3]}")
    return best[1], best[2], best[3]


if __name__ == "__main__":
    print("Import tune(rows, decisions) with labeled development decisions.")
