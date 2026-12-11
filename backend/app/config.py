import os

from dotenv import load_dotenv

load_dotenv()


def _float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


E_MIN = _float("E_MIN", 0.35)
T_LOW = _float("T_LOW", 0.45)
T_HIGH = _float("T_HIGH", 0.70)
W_E = _float("W_E", 0.35)
W_C = _float("W_C", 0.30)
W_S = _float("W_S", 0.20)
W_R = _float("W_R", 0.15)
TRUST_MODE = os.getenv("TRUST_MODE", "geometric")
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")
DATASET_PATH = os.getenv("UNIVERSITY_DATASET", "")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "offline_grounded")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-6.2-sol")

SOURCE_WEIGHTS = {
    "regulation": _float("SOURCE_WEIGHT_REGULATION", 1.0),
    "notice": _float("SOURCE_WEIGHT_NOTICE", 0.85),
    "approved_faq": _float("SOURCE_WEIGHT_APPROVED_FAQ", 0.75),
    "old_faq": _float("SOURCE_WEIGHT_OLD_FAQ", 0.50),
}
