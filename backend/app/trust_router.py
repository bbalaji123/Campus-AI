from dataclasses import dataclass
import re
from typing import Any

from . import config


RISK_TIERS = {
    "critical": re.compile(r"\b(ragging|suicide|self[- ]harm|assault|emergency|police)\b", re.I),
    "high": re.compile(r"\b(disciplinary|discipline|complaint|harassment|refund|legal|fraud)\b", re.I),
    "medium": re.compile(r"\b(admission|scholarship|eligibility|deadline|fee|fees|placement)\b", re.I),
}
RISK_VALUES = {"critical": 1.0, "high": 0.85, "medium": 0.55, "low": 0.20}


@dataclass
class RoutingDecision:
    route: str
    trust: float
    factors: dict[str, float]


def query_risk(query: str, category: str = "") -> tuple[str, float]:
    for tier, pattern in RISK_TIERS.items():
        if pattern.search(query):
            return tier, RISK_VALUES[tier]
    if category.lower() in {"governance", "accreditation"}:
        return "high", RISK_VALUES["high"]
    return "low", RISK_VALUES["low"]


def source_reliability(source_type: str) -> float:
    return config.SOURCE_WEIGHTS.get(source_type.lower(), 0.5)


def assess(evidence: float, confidence: float, risk: float, source: float) -> RoutingDecision:
    factors = {"E": max(0.0, min(1.0, evidence)), "C": max(0.0, min(1.0, confidence)), "R": risk, "S": source}
    if config.TRUST_MODE == "weighted_average":
        trust = (
            config.W_E * factors["E"]
            + config.W_C * factors["C"]
            + config.W_S * factors["S"]
            + config.W_R * (1.0 - factors["R"])
        )
    elif config.TRUST_MODE == "threshold_only":
        trust = factors["E"] if factors["E"] >= config.E_MIN else 0.0
    else:
        trust = (
            max(factors["E"], 1e-6) ** config.W_E
            * max(factors["C"], 1e-6) ** config.W_C
            * max(factors["S"], 1e-6) ** config.W_S
            * max(1.0 - factors["R"], 1e-6) ** config.W_R
        )
    if (
        factors["R"] >= RISK_VALUES["high"]
        or factors["E"] < config.E_MIN
        or trust < config.T_LOW
    ):
        route = "HUMAN"
    elif trust >= config.T_HIGH and factors["R"] <= RISK_VALUES["low"]:
        route = "AUTO"
    else:
        route = "VERIFY"
    return RoutingDecision(route=route, trust=round(trust, 4), factors=factors)


def handle_query(query: str, result: dict[str, Any] | None, answer: str, confidence: float) -> RoutingDecision:
    evidence = float(result.get("score", 0.0)) if result else 0.0
    source = source_reliability(str(result.get("source_type", ""))) if result else 0.0
    category = str(result.get("category", "")) if result else ""
    _, risk = query_risk(query, category)
    if answer == "NOT_FOUND":
        evidence = 0.0
    return assess(evidence, confidence, risk, source)
