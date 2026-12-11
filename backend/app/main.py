import json
import os
import re
from difflib import get_close_matches
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional
import time
import uuid

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .model import get_embedding_model
from . import config, llm
from .search import FALLBACK_REPLY, SemanticSearchEngine
from .trust_router import handle_query
from .sentiment import get_sentiment_service
from .speech import get_speech_service
from .translation import get_translation_service


BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_PATH = BASE_DIR / "data" / "university_data.txt"
CONFIDENCE_THRESHOLD = float(os.getenv("RAG_CONFIDENCE_THRESHOLD", "0.45"))


class ChatTurn(BaseModel):
    sender: Literal["user", "bot"]
    text: str = Field(..., min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    language: Optional[Literal["en", "hi", "te"]] = "en"
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


class ChatResponse(BaseModel):
    reply: str
    sentiment: Literal["positive", "neutral", "negative"]
    confidence: float
    route: str = "AUTO"
    trust: float = 0.0
    factors: dict[str, float] = Field(default_factory=dict)
    source: str = ""
    ticket: Optional[str] = None


class SuggestResponse(BaseModel):
    suggestions: list[str]


class SpeechRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    language: Optional[Literal["en", "hi", "te"]] = "en"


class ResolveRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=4000)


app = FastAPI(title="University AI Chatbot Service", version="1.0.0")

TICKETS_PATH = BASE_DIR / "data" / "tickets.json"
DECISIONS_LOG_PATH = BASE_DIR / "logs" / "decisions.jsonl"


def _read_tickets() -> list[dict]:
    if not TICKETS_PATH.exists():
        return []
    try:
        return json.loads(TICKETS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def create_ticket(query: str, draft_answer: str, decision) -> str:
    ticket_id = uuid.uuid4().hex[:12]
    tickets = _read_tickets()
    tickets.append(
        {
            "id": ticket_id,
            "query": query,
            "draft_answer": draft_answer,
            "factors": decision.factors,
            "route": decision.route,
            "status": "open",
            "answer": None,
        }
    )
    TICKETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    TICKETS_PATH.write_text(json.dumps(tickets, indent=2), encoding="utf-8")
    return ticket_id


def log_decision(query: str, corrected_query: str, decision, topic: str, latency: float) -> None:
    DECISIONS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "query": query,
        "corrected_query": corrected_query,
        "route": decision.route,
        "factors": decision.factors,
        "trust": decision.trust,
        "top_block_topic": topic,
        "latency": round(latency, 6),
    }
    with DECISIONS_LOG_PATH.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(record) + "\n")


def _require_admin(request: Request) -> None:
    expected = config.ADMIN_API_KEY
    supplied = request.headers.get("X-API-Key", "")
    if not expected or supplied != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing admin API key")

default_origins = ",".join(
    [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
)

cors_origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", default_origins).split(",") if origin.strip()]
cors_origin_regex = os.getenv(
    "CORS_ORIGIN_REGEX",
    r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+)(:\d+)?$",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatEngine:
    SUGGESTION_STOPWORDS = {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "of",
        "on",
        "or",
        "please",
        "tell",
        "the",
        "to",
        "want",
        "what",
        "when",
        "where",
        "with",
        "you",
        "about",
        "know",
        "details",
        "information",
    }

    SHORT_PREFIX_PRIORITY = {
        "v": ("vignan university", "vignan"),
        "vi": ("vignan university", "vignan"),
        "f": ("fees", "fee structure", "hostel fee", "tuition fee", "admission fee"),
        "fe": ("fees", "fee structure", "hostel fee", "tuition fee", "admission fee"),
        "s": ("scholarship", "scholarship eligibility", "how to apply scholarship"),
        "sc": ("scholarship", "scholarship eligibility", "how to apply scholarship"),
        "c": ("credits", "course credits", "courses", "course registration"),
        "cr": ("credits", "course credits", "add on credits"),
        "a": ("admission process", "admission", "admission eligibility"),
        "ad": ("admission process", "admission", "admission eligibility"),
        "h": ("hostel fee", "hostel facilities", "hostel"),
        "ho": ("hostel fee", "hostel facilities", "hostel"),
        "p": ("placement training", "placements", "placement"),
        "pl": ("placement training", "placements", "placement"),
        "t": ("transport routes", "transport", "transport fee"),
        "tr": ("transport routes", "transport", "transport fee"),
    }

    IMPORTANT_SUGGESTION_TOKENS = {
        "vignan",
        "university",
        "admission",
        "admissions",
        "fee",
        "fees",
        "tuition",
        "hostel",
        "scholarship",
        "scholarships",
        "eligibility",
        "credits",
        "credit",
        "course",
        "courses",
        "registration",
        "placement",
        "placements",
        "package",
        "internship",
        "internships",
        "transport",
        "routes",
        "library",
        "timings",
        "campus",
        "facilities",
        "dual",
        "degree",
        "cse",
        "ece",
        "eee",
        "mba",
        "mca",
        "btech",
        "mtech",
        "phd",
    }

    DOMAIN_MODIFIER_TOKENS = {
        "process",
        "eligibility",
        "apply",
        "application",
        "deadline",
        "fee",
        "fees",
        "timings",
        "routes",
        "training",
        "package",
        "registration",
        "facilities",
        "rules",
        "details",
        "structure",
    }

    GREETING_PHRASES = {
        "hi",
        "hello",
        "hey",
        "good morning",
        "good afternoon",
        "good evening",
        "how are you",
        "what's up",
        "whats up",
        "yo",
    }

    NON_GREETING_INTENT_WORDS = {
        "admission",
        "academic",
        "fee",
        "fees",
        "hostel",
        "scholarship",
        "placement",
        "transport",
        "library",
        "course",
        "result",
        "exam",
        "help",
        "support",
        "policy",
        "deadline",
        "when",
        "where",
        "how",
        "why",
        "what",
    }

    YES_NO_STARTERS = {
        "can",
        "could",
        "is",
        "are",
        "do",
        "does",
        "did",
        "will",
        "would",
        "should",
        "has",
        "have",
        "had",
        "may",
        "might",
        "am",
        "was",
        "were",
    }

    AFFIRMATIVE_SIGNALS = {
        "can",
        "allowed",
        "available",
        "provided",
        "offers",
        "offer",
        "supports",
        "eligible",
        "yes",
    }

    NEGATIVE_SIGNALS = {
        "cannot",
        "can't",
        "not",
        "no",
        "unavailable",
        "not allowed",
        "not available",
        "ineligible",
    }

    SCHOLARSHIP_TERMS = {
        "scholarship",
        "scholarships",
        "scholar ship",
        "स्कॉलरशिप",
        "स्कालरशिप",
        "छात्रवृत्ति",
    }

    APPLY_TERMS = {
        "apply",
        "application",
        "eligibility",
        "how to",
        "process",
        "कैसे",
        "अप्लाई",
        "आवेदन",
        "దరఖాస్తు",
        "ఎలా",
    }

    ABUSIVE_TERMS = {
        "abuse",
        "bastard",
        "bitch",
        "bloody fool",
        "damn",
        "dumb",
        "fool",
        "fuck",
        "idiot",
        "loser",
        "moron",
        "nonsense",
        "shit",
        "stupid",
        "useless",
        "shut up",
        "shutup",
        "waste of time",
        "waste fellow",
        "bad ",
        "worst",
    }

    ABUSIVE_REGEX = re.compile(r"\b(?:" + "|".join(re.escape(term) for term in ABUSIVE_TERMS) + r")\b", re.IGNORECASE)

    DIRECT_TOKEN_CORRECTIONS = {
        "fir": "for",
        "fr": "for",
        "foor": "for",
        "feee": "fee",
        "feeses": "fees",
        "strcture": "structure",
        "strucure": "structure",
        "strcuture": "structure",
        "stucture": "structure",
        "sturcture": "structure",
        "admision": "admission",
        "admssion": "admission",
        "scholarhsip": "scholarship",
        "scholorship": "scholarship",
        "schlarship": "scholarship",
        "hosel": "hostel",
        "hostle": "hostel",
        "libary": "library",
        "tranport": "transport",
        "trasport": "transport",
        "plcement": "placement",
        "dint": "didnt",
    }

    KNOWN_QUERY_TERMS = {
        "a",
        "an",
        "and",
        "apply",
        "application",
        "are",
        "available",
        "branch",
        "campus",
        "can",
        "cse",
        "ece",
        "eee",
        "civil",
        "computer",
        "course",
        "date",
        "dates",
        "deadline",
        "details",
        "didnt",
        "eligibility",
        "exam",
        "fee",
        "fees",
        "for",
        "from",
        "hostel",
        "how",
        "i",
        "is",
        "it",
        "library",
        "mechanical",
        "need",
        "of",
        "payment",
        "placement",
        "policy",
        "process",
        "scholarship",
        "science",
        "semester",
        "structure",
        "support",
        "timings",
        "to",
        "transport",
        "tuition",
        "what",
        "when",
        "where",
        "year",
    }

    LOW_SIGNAL_TOKENS = {
        "a",
        "an",
        "and",
        "cse",
        "ece",
        "eee",
        "hi",
        "hello",
        "hey",
        "hmm",
        "k",
        "kk",
        "ok",
        "okay",
        "pls",
        "plz",
        "please",
        "test",
        "the",
        "yo",
    }

    SHORT_QUERY_EXPANSIONS = {
        "fees": "what is the fee structure",
        "fee": "what is the fee structure",
        "hostel": "what are the hostel facilities and hostel fee",
        "admission": "what is the admission process",
        "scholarship": "what scholarships are available",
        "placements": "what is the placement support process",
        "placement": "what is the placement support process",
        "library": "what are the library timings and rules",
        "transport": "what are the transport routes and fees",
    }

    SHORT_QUERY_CLARIFICATIONS = {
        "fees": "Do you mean hostel fee, tuition fee, or total yearly fee?",
        "fee": "Do you mean hostel fee, tuition fee, or total yearly fee?",
        "hostel": "Do you need hostel fee details, room facilities, or hostel rules?",
        "admission": "Do you need eligibility, required documents, or the admission timeline?",
        "scholarship": "Do you need scholarship eligibility, application steps, or deadline details?",
        "transport": "Do you need bus routes, transport timings, or transport fee details?",
        "placement": "Do you need placement training, eligibility, or recent placement statistics?",
        "placements": "Do you need placement training, eligibility, or recent placement statistics?",
    }

    INTENT_KEYWORDS = {
        "fee": {"fee", "fees", "tuition"},
        "scholarship": {"scholarship", "scholarships"},
        "credit": {"credit", "credits"},
        "course": {"course", "courses"},
        "admission": {"admission", "admissions"},
        "hostel": {"hostel", "hostels", "accommodation"},
        "placement": {"placement", "placements"},
        "transport": {"transport", "bus", "buses"},
    }

    INTENT_SPECIFIER_TOKENS = {
        "fee": {"hostel", "tuition", "admission", "registration", "semester", "annual", "yearly", "total"},
        "scholarship": {"eligibility", "apply", "application", "deadline", "documents", "criteria"},
        "credit": {"required", "earned", "total", "course", "degree", "lab", "lecture", "add", "honors", "minor"},
        "course": {"registration", "process", "credits", "deadline", "semester", "subjects", "list"},
        "admission": {"eligibility", "documents", "timeline", "dates", "entrance", "exam", "process"},
        "hostel": {"fee", "ac", "non", "rules", "facilities", "mess", "registration", "rooms"},
        "placement": {"training", "eligibility", "average", "highest", "package", "internship", "companies"},
        "transport": {"routes", "timings", "fee", "town", "city", "schedule"},
    }

    INTENT_CLARIFICATIONS = {
        "fee": "Do you mean hostel fee, tuition fee, admission fee, or total yearly fee?",
        "scholarship": "Do you want scholarship eligibility, how to apply, or deadline details?",
        "credit": "Do you want to know course credits, total credits required, or add-on credits?",
        "course": "Do you want course list details, course registration process, or course-credit rules?",
        "admission": "Do you need admission eligibility, required documents, or admission timeline details?",
        "hostel": "Do you need hostel fee details, room facilities, or hostel rules?",
        "placement": "Do you need placement training details, eligibility, or package statistics?",
        "transport": "Do you need bus routes, timings, or transport fee details?",
    }

    CLARIFICATION_FILLER_TOKENS = {
        "what",
        "about",
        "details",
        "detail",
        "info",
        "information",
        "tell",
        "me",
        "please",
        "need",
        "want",
        "know",
    }

    DISSATISFACTION_PHRASES = {
        "not helpful",
        "didn't help",
        "didnt help",
        "this is wrong",
        "wrong answer",
        "not correct",
        "you are wrong",
        "confusing",
        "does not make sense",
        "doesnt make sense",
    }

    SLANG_TOKEN_MAP = {
        "clg": "college",
        "uni": "university",
        "bro": "",
        "pls": "please",
        "plz": "please",
        "u": "you",
        "ur": "your",
        "wht": "what",
        "abt": "about",
        "msg": "message",
    }

    MIXED_LANGUAGE_REPLACEMENTS = {
        "kya hai": "what is",
        "kya": "what",
        "kaise": "how",
        "kitna": "how much",
        "kab": "when",
        "entha": "how much",
        "enti": "what",
        "ela": "how",
        "eppudu": "when",
        "enti bro": "what",
    }

    CONTEXTUAL_STARTERS = {
        "and",
        "also",
        "then",
        "what about",
        "how about",
        "that",
        "it",
        "its",
        "those",
        "these",
    }

    QUERY_WRAPPER_PHRASES = (
        "can you tell me about",
        "i want to know about",
        "please tell me about",
        "i need information about",
        "give me information about",
        "i want to know",
        "tell me about",
        "give me details on",
        "give me details about",
        "i need info on",
        "i need info about",
        "i need details about",
    )

    def __init__(self) -> None:
        lightweight_mode = os.getenv("AI_LIGHTWEIGHT_MODE", "0").lower() in {"1", "true", "yes", "on"}
        self.lightweight_mode = lightweight_mode
        dataset_path = config.DATASET_PATH or str(DATASET_PATH)
        admin_answers_path = BASE_DIR / "data" / "admin_answers.txt"
        if admin_answers_path.exists():
            active_path = BASE_DIR / "data" / ".active_university.txt"
            active_path.write_text(
                Path(dataset_path).read_text(encoding="utf-8")
                + "\n"
                + admin_answers_path.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            dataset_path = str(active_path)
        self.search = SemanticSearchEngine(
            dataset_path=dataset_path,
            embedding_model=None if lightweight_mode else get_embedding_model(),
            confidence_threshold=CONFIDENCE_THRESHOLD,
            lightweight=lightweight_mode,
            
        )
        self.dataset_path = Path(dataset_path)
        self._dataset_mtime = self.dataset_path.stat().st_mtime_ns
        self.known_query_terms = set(self.KNOWN_QUERY_TERMS)
        if not self.lightweight_mode:
            self.known_query_terms.update(self._build_dataset_vocabulary())
            self.suggestion_phrases = self._build_suggestion_phrases()
        else:
            self.suggestion_phrases = [
                "vignan university",
                "fees",
                "hostel fee",
                "tuition fee",
                "admission fee",
                "scholarship",
                "scholarship eligibility",
                "how to apply scholarship",
                "credits",
                "course credits",
                "add on credits",
                "admission process",
                "hostel facilities",
                "placement training",
                "transport routes",
                "library timings",
            ]
        self.translation = get_translation_service()
        self.sentiment = get_sentiment_service()
        self.speech = get_speech_service(os.getenv("VOSK_MODEL_PATH"))

    def reload(self) -> None:
        self.__init__()
    def check_dataset_updates(self) -> None:
        current_mtime = self.dataset_path.stat().st_mtime_ns

        if current_mtime != self._dataset_mtime:
            print("Dataset changed. Reloading chatbot knowledge...")
            self.reload()
            self._dataset_mtime = current_mtime

    def _build_dataset_vocabulary(self) -> set[str]:
        vocabulary: set[str] = set()
        for document_text in self.search.document_texts:
            for token in re.findall(r"[a-z0-9']+", document_text.lower()):
                if len(token) >= 2:
                    vocabulary.add(token)
        return vocabulary

    def _strip_query_wrappers(self, text: str) -> str:
        normalized = re.sub(r"\s+", " ", text.strip().lower())
        for phrase in self.QUERY_WRAPPER_PHRASES:
            prefix = f"{phrase} "
            if normalized.startswith(prefix):
                return normalized[len(prefix) :].strip()
        return normalized

    def _build_suggestion_phrases(self) -> list[str]:
        seed_suggestions: set[str] = {
            "vignan university",
            "fees",
            "hostel fee",
            "tuition fee",
            "admission fee",
            "scholarship",
            "scholarship eligibility",
            "how to apply scholarship",
            "credits",
            "course credits",
            "add on credits",
            "admission process",
            "hostel facilities",
            "placement training",
            "transport routes",
            "library timings",
        }
        suggestions: set[str] = set(seed_suggestions)

        token_frequency: dict[str, int] = {}
        for document_text in self.search.document_texts:
            for token in re.findall(r"[a-z0-9']+", document_text.lower()):
                token_frequency[token] = token_frequency.get(token, 0) + 1

        for document_text in self.search.document_texts:
            chunks = re.split(r"[\n\.!?;:]+", document_text.lower())
            for chunk in chunks:
                tokens = [token for token in re.findall(r"[a-z0-9']+", chunk) if token]
                if not tokens:
                    continue

                for token in tokens:
                    if len(token) < 2:
                        continue
                    if token in self.SUGGESTION_STOPWORDS:
                        continue
                    if token in self.IMPORTANT_SUGGESTION_TOKENS:
                        suggestions.add(token)

                upper_bound = min(3, len(tokens))
                for size in range(2, upper_bound + 1):
                    for start in range(len(tokens) - size + 1):
                        phrase_tokens = tokens[start : start + size]
                        if all(token in self.SUGGESTION_STOPWORDS for token in phrase_tokens):
                            continue

                        if not any(token in self.IMPORTANT_SUGGESTION_TOKENS for token in phrase_tokens):
                            continue

                        if phrase_tokens[0] in self.SUGGESTION_STOPWORDS:
                            continue

                        if phrase_tokens[0] not in self.IMPORTANT_SUGGESTION_TOKENS:
                            continue

                        important_count = sum(token in self.IMPORTANT_SUGGESTION_TOKENS for token in phrase_tokens)
                        modifier_count = sum(token in self.DOMAIN_MODIFIER_TOKENS for token in phrase_tokens)
                        if important_count < 2 and modifier_count == 0:
                            continue

                        phrase = " ".join(phrase_tokens).strip()
                        if 3 <= len(phrase) <= 40:
                            suggestions.add(phrase)

        filtered = {
            phrase
            for phrase in suggestions
            if any(token in self.IMPORTANT_SUGGESTION_TOKENS for token in re.findall(r"[a-z0-9']+", phrase))
            and (
                phrase in seed_suggestions
                or re.findall(r"[a-z0-9']+", phrase)[0] in self.IMPORTANT_SUGGESTION_TOKENS
            )
        }

        return sorted(filtered)

    def suggest(self, query: str, limit: int = 6) -> list[str]:
        normalized_query = re.sub(r"\s+", " ", query.lower()).strip()
        if not normalized_query:
            return []

        core_query = self._strip_query_wrappers(normalized_query)
        normalized_core = self._normalize_question_for_search(core_query)
        if not normalized_core:
            return []

        last_token = normalized_core.split()[-1]
        short_prefix = normalized_core if " " not in normalized_core and len(normalized_core) <= 2 else None
        priority_candidates = set(self.SHORT_PREFIX_PRIORITY.get(short_prefix, ())) if short_prefix else set()
        ranked: list[tuple[int, str]] = []

        for phrase in self.suggestion_phrases:
            score = -1
            if phrase.startswith(normalized_core):
                score = 300 - len(phrase)
            elif phrase.startswith(last_token):
                score = 220 - len(phrase)
            elif f" {last_token}" in phrase:
                score = 120 - len(phrase)

            if score < 0:
                continue

            if phrase in {"vignan university", "fees", "scholarship", "credits", "admission process"}:
                score += 20

            if priority_candidates and phrase in priority_candidates:
                score += 500

            ranked.append((score, phrase))

        ranked.sort(key=lambda item: (-item[0], item[1]))

        results: list[str] = []
        seen: set[str] = set()
        for _, phrase in ranked:
            if phrase in seen:
                continue
            seen.add(phrase)
            results.append(phrase)
            if len(results) >= max(1, min(limit, 10)):
                break

        return results

    @staticmethod
    def _time_based_greeting() -> str:
        hour = datetime.now().hour
        if hour < 12:
            return "Good morning"
        if hour < 17:
            return "Good afternoon"
        return "Good evening"

    def _is_greeting_only(self, text: str) -> bool:
        normalized = re.sub(r"[^a-z\s']", " ", text.lower()).strip()
        if not normalized:
            return False

        token_set = set(normalized.split())
        if token_set & self.NON_GREETING_INTENT_WORDS:
            return False

        if normalized in self.GREETING_PHRASES:
            return True

        for phrase in self.GREETING_PHRASES:
            if normalized.startswith(f"{phrase} ") and len(normalized.split()) <= 6:
                return True

        return False

    def _build_greeting_reply(self) -> str:
        salutation = self._time_based_greeting()
        return f"{salutation}! Hey there, I am your AI university assistant. How can I help you today?"

    def _is_yes_no_question(self, text: str) -> bool:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        if not normalized:
            return False

        words = normalized.split()
        if not words:
            return False

        first_word = words[0]
        return first_word in self.YES_NO_STARTERS

    def _classify_binary_answer(self, answer: str) -> str:
        normalized = re.sub(r"\s+", " ", answer.lower()).strip()

        if any(signal in normalized for signal in self.NEGATIVE_SIGNALS):
            return "No"

        if any(signal in normalized for signal in self.AFFIRMATIVE_SIGNALS):
            return "Yes"

        return "Yes"

    def _format_binary_reply(self, answer: str) -> str:
        decision = self._classify_binary_answer(answer)
        return f"{decision}. {answer}"

    def _contains_any_term(self, text: str, terms: set[str]) -> bool:
        normalized = text.lower()
        return any(term in normalized for term in terms)

    def _is_scholarship_apply_intent(self, original_question: str, english_question: str) -> bool:
        normalized_original = re.sub(r"\s+", " ", original_question.lower()).strip()
        normalized_english = re.sub(r"\s+", " ", english_question.lower()).strip()

        has_scholarship = self._contains_any_term(normalized_original, self.SCHOLARSHIP_TERMS) or self._contains_any_term(
            normalized_english, self.SCHOLARSHIP_TERMS
        )
        has_apply = self._contains_any_term(normalized_original, self.APPLY_TERMS) or self._contains_any_term(
            normalized_english, self.APPLY_TERMS
        )

        return has_scholarship and has_apply

    def _contains_abusive_language(self, original_question: str, english_question: str) -> bool:
        normalized_original = re.sub(r"\s+", " ", original_question.lower()).strip()
        normalized_english = re.sub(r"\s+", " ", english_question.lower()).strip()
        return bool(self.ABUSIVE_REGEX.search(normalized_original) or self.ABUSIVE_REGEX.search(normalized_english))

    def _build_safety_disclaimer(self, target_language: str) -> str:
        if target_language == "hi":
            return (
                "कृपया सम्मानजनक भाषा का उपयोग करें। "
                "मैं केवल शैक्षणिक और विश्वविद्यालय सहायता से जुड़े प्रश्नों में मदद कर सकता/सकती हूं।"
            )

        if target_language == "te":
            return (
                "దయచేసి మర్యాదపూర్వక భాష ఉపయోగించండి. "
                "నేను విద్యా మరియు విశ్వవిద్యాలయ సహాయానికి సంబంధించిన ప్రశ్నలకే సహాయం చేస్తాను."
            )

        return (
            "Please use respectful language. "
            "I can help with academic and university support questions."
        )

    def _is_low_information_question(self, english_question: str) -> bool:
        normalized = re.sub(r"[^a-z0-9\s]", " ", english_question.lower())
        tokens = [token for token in normalized.split() if token]

        if not tokens:
            return True

        if len(tokens) == 1:
            return True

        if len(tokens) <= 3 and all(token in self.LOW_SIGNAL_TOKENS for token in tokens):
            return True

        alpha_chars = re.sub(r"[^a-z]", "", normalized)
        if alpha_chars and len(set(alpha_chars)) <= 2 and len(alpha_chars) >= 4:
            return True

        return False

    def _build_question_guidance_reply(self, target_language: str) -> str:
        if target_language == "hi":
            return (
                "कृपया एक स्पष्ट और पूरा प्रश्न पूछें। "
                "सिर्फ Vignan University से संबंधित प्रश्न पूछें, जैसे admissions, fees, scholarships, hostel, placements आदि।"
            )

        if target_language == "te":
            return (
                "దయచేసి స్పష్టమైన మరియు పూర్తి ప్రశ్న అడగండి. "
                "Vignan University కి సంబంధించిన ప్రశ్నలనే అడగండి, ఉదా: admissions, fees, scholarships, hostel, placements."
            )

        return (
            "Please ask a clear and complete question. "
            "Ask only Vignan University related questions, such as admissions, fees, scholarships, hostel, and placements."
        )

    def _normalize_question_for_search(self, text: str) -> str:
        cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
        tokens = [token for token in cleaned.split() if token]

        corrected_tokens: list[str] = []
        for token in tokens:
            if token.isdigit():
                corrected_tokens.append(token)
                continue

            if token in self.DIRECT_TOKEN_CORRECTIONS:
                corrected_tokens.append(self.DIRECT_TOKEN_CORRECTIONS[token])
                continue

            if token.endswith("s") and token[:-1] in self.known_query_terms:
                corrected_tokens.append(token[:-1])
                continue

            if len(token) >= 3 and token not in self.known_query_terms:
                close_match = get_close_matches(token, self.known_query_terms, n=1, cutoff=0.78)
                if close_match:
                    corrected_tokens.append(close_match[0])
                    continue

            corrected_tokens.append(token)

        normalized = " ".join(corrected_tokens)
        return re.sub(r"\s+", " ", normalized).strip()

    def _normalize_user_input(self, text: str) -> str:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()

        for phrase, replacement in self.MIXED_LANGUAGE_REPLACEMENTS.items():
            normalized = re.sub(rf"\b{re.escape(phrase)}\b", replacement, normalized)

        tokens = re.findall(r"[a-z0-9']+", normalized)
        rewritten_tokens: list[str] = []
        for token in tokens:
            mapped = self.SLANG_TOKEN_MAP.get(token, token)
            if mapped:
                rewritten_tokens.append(mapped)

        cleaned_query = re.sub(r"\s+", " ", " ".join(rewritten_tokens)).strip()
        return self._strip_query_wrappers(cleaned_query)

    def _expand_short_query(self, english_question: str) -> str:
        tokens = [token for token in english_question.split() if token]
        if not tokens:
            return english_question

        if len(tokens) == 1 and tokens[0] in self.SHORT_QUERY_EXPANSIONS:
            return self.SHORT_QUERY_EXPANSIONS[tokens[0]]

        if len(tokens) == 2:
            compact = " ".join(tokens)
            if compact in self.SHORT_QUERY_EXPANSIONS:
                return self.SHORT_QUERY_EXPANSIONS[compact]

        return english_question

    def _detect_ambiguous_intent(self, english_question: str) -> Optional[str]:
        tokens = [token for token in self._normalize_question_for_search(english_question).split() if token]
        if not tokens:
            return None

        if len(tokens) > 5:
            return None

        matched_intents: list[str] = []
        for intent, keywords in self.INTENT_KEYWORDS.items():
            if any(token in keywords for token in tokens):
                matched_intents.append(intent)

        if len(matched_intents) != 1:
            return None

        intent = matched_intents[0]
        specifiers = self.INTENT_SPECIFIER_TOKENS.get(intent, set())
        if any(token in specifiers for token in tokens):
            return None

        core_tokens = [token for token in tokens if token not in self.CLARIFICATION_FILLER_TOKENS]
        if len(core_tokens) <= 2:
            return intent

        return None

    def _build_clarification_prompt(
        self,
        english_question: str,
        target_language: str,
        history: Optional[list[ChatTurn]] = None,
    ) -> Optional[str]:
        ambiguous_intent = self._detect_ambiguous_intent(english_question)
        if ambiguous_intent:
            clarification = self.INTENT_CLARIFICATIONS.get(ambiguous_intent)
            if clarification:
                return self.translation.from_english(clarification, target_lang=target_language)

        tokens = [token for token in english_question.split() if token]
        if not tokens:
            return self.translation.from_english("Could you share your question with a bit more detail?", target_lang=target_language)

        if len(tokens) == 1:
            key = tokens[0]
            clarification = self.SHORT_QUERY_CLARIFICATIONS.get(key)
            if clarification:
                return self.translation.from_english(clarification, target_lang=target_language)

        return None

    def _extract_last_user_question(self, history: list[ChatTurn]) -> Optional[str]:
        for turn in reversed(history):
            if turn.sender == "user" and turn.text.strip():
                return turn.text.strip()
        return None

    def _requires_contextual_merge(self, english_question: str) -> bool:
        normalized = english_question.strip().lower()
        if not normalized:
            return False

        if normalized in {"it", "that", "those", "these", "this"}:
            return True

        return any(normalized.startswith(starter + " ") for starter in self.CONTEXTUAL_STARTERS)

    def _merge_with_context(self, english_question: str, history: list[ChatTurn]) -> str:
        if not self._requires_contextual_merge(english_question):
            return english_question

        previous_question = self._extract_last_user_question(history)
        if not previous_question:
            return english_question

        previous_english = self.translation.to_english(previous_question, self.translation.detect_language(previous_question))
        previous_normalized = self._normalize_question_for_search(previous_english)
        current_normalized = self._normalize_question_for_search(english_question)

        if not previous_normalized:
            return current_normalized

        if not current_normalized:
            return previous_normalized

        return f"{previous_normalized} {current_normalized}".strip()

    def _is_dissatisfied_message(self, english_question: str) -> bool:
        normalized = re.sub(r"\s+", " ", english_question.lower()).strip()
        return any(phrase in normalized for phrase in self.DISSATISFACTION_PHRASES)

    def _build_retry_response(self, history: list[ChatTurn], target_language: str) -> Optional[ChatResponse]:
        previous_question = self._extract_last_user_question(history)
        if not previous_question:
            apology = "I'm sorry if that didn't help. Could you please provide more details so I can assist better?"
            return ChatResponse(
                reply=self.translation.from_english(apology, target_lang=target_language),
                sentiment="neutral",
                confidence=1.0,
            )

        previous_english = self.translation.to_english(previous_question, self.translation.detect_language(previous_question))
        previous_normalized = self._normalize_question_for_search(previous_english)
        search_results = self.search.search(previous_normalized, top_k=1)
        search_result = search_results[0] if search_results else None

        if not search_result:
            retry_message = (
                "I'm sorry if that didn't help. I still need more detail to answer correctly. "
                "Could you share the exact program, year, or category?"
            )
            return ChatResponse(
                reply=self.translation.from_english(retry_message, target_lang=target_language),
                sentiment="neutral",
                confidence=0.0,
            )

        retry_message = (
            "I'm sorry if that didn't help. Let me try again. "
            f"{search_result['text']} "
            "If you want, I can narrow this down to your specific course or year."
        )

        return ChatResponse(
            reply=self.translation.from_english(retry_message, target_lang=target_language),
            sentiment="neutral",
            confidence=round(float(search_result.get("score", 0.0)), 4),
        )

    def ask(self, question: str, requested_language: Optional[str], history: Optional[list[ChatTurn]] = None) -> ChatResponse:
        self.check_dataset_updates()
        conversation_history = history or []
        target_language = self.translation.resolve_language(requested_language, question)
        normalized_input = self._normalize_user_input(question)
        source_language = self.translation.detect_language(normalized_input or question)
        english_question = self.translation.to_english(normalized_input or question, source_lang=source_language)
        normalized_english_question = self._normalize_question_for_search(english_question)

        clarification_prompt = self._build_clarification_prompt(
            normalized_english_question,
            target_language,
            conversation_history,
        )
        if clarification_prompt:
            return ChatResponse(
                reply=clarification_prompt,
                sentiment="neutral",
                confidence=1.0,
            )

        expanded_english_question = self._expand_short_query(english_question)
        contextual_question = self._merge_with_context(expanded_english_question, conversation_history)
        normalized_english_question = self._normalize_question_for_search(contextual_question)

        if self._is_dissatisfied_message(normalized_english_question):
            retry_response = self._build_retry_response(conversation_history, target_language)
            if retry_response is not None:
                return retry_response

        if self._contains_abusive_language(question, normalized_english_question):
            return ChatResponse(
                reply=self._build_safety_disclaimer(target_language),
                sentiment="neutral",
                confidence=1.0,
            )

        if self._is_greeting_only(normalized_english_question):
            greeting_reply = self._build_greeting_reply()
            localized_greeting = self.translation.from_english(greeting_reply, target_lang=target_language)
            return ChatResponse(
                reply=localized_greeting,
                sentiment="neutral",
                confidence=1.0,
            )

        if self._is_low_information_question(normalized_english_question):
            return ChatResponse(
                reply=self._build_question_guidance_reply(target_language),
                sentiment="neutral",
                confidence=1.0,
            )

        started = time.perf_counter()
        scholarship_apply_intent = self._is_scholarship_apply_intent(question, normalized_english_question)
        retrieval_query = normalized_english_question
        if scholarship_apply_intent:
            retrieval_query += " tuition merit eligibility seats 75% 50% 25% V-SAT CGPA"

        search_results = self.search.search(retrieval_query, top_k=3)
        if scholarship_apply_intent:
            search_results.sort(
                key=lambda result: (
                    "scholarship" in str(result.get("topic", "")).lower(),
                    float(result.get("score", 0.0)),
                ),
                reverse=True,
            )
        top_result = search_results[0] if search_results else None
        english_answer, llm_confidence = llm.generate(normalized_english_question, search_results)
        decision = handle_query(normalized_english_question, top_result, english_answer, llm_confidence)
        sentiment = self.sentiment.analyze(normalized_english_question)

        use_binary_format = (
            english_answer != "NOT_FOUND"
            and self._is_yes_no_question(normalized_english_question)
        )

        if use_binary_format:
            english_reply = self._format_binary_reply(english_answer)
        else:
            english_reply = self.sentiment.apply_empathy(english_answer, sentiment)

        ticket = None
        if decision.route == "HUMAN":
            ticket = create_ticket(
                normalized_english_question,
                english_answer if english_answer != "NOT_FOUND" else FALLBACK_REPLY,
                decision,
            )
            english_reply = (
                "Your question has been forwarded to university administration. "
                "Please contact info@vignan.ac.in or 0863-2344700."
            )
        elif decision.route == "VERIFY":
            english_reply += " Please confirm this information with university administration."

        localized_reply = self.translation.from_english(english_reply, target_lang=target_language)

        if english_answer == "NOT_FOUND":
            localized_reply = self.translation.from_english(FALLBACK_REPLY, target_lang=target_language)

        source = str(top_result.get("source", "")) if top_result else ""
        log_decision(
            question,
            normalized_english_question,
            decision,
            top_result.get("topic", "") if top_result else "",
            time.perf_counter() - started,
        )
        return ChatResponse(
            reply=localized_reply,
            sentiment=sentiment,
            confidence=round(llm_confidence, 4),
            route=decision.route,
            trust=decision.trust,
            factors=decision.factors,
            source=source,
            ticket=ticket,
        )


@app.on_event("startup")
def startup_event() -> None:
    try:
        app.state.engine = ChatEngine()
    except Exception as startup_error:
        raise RuntimeError(f"Failed to initialize chatbot service: {startup_error}") from startup_error


@app.get("/")
def root() -> dict:
    return {
        "status": "ok",
        "service": "university-ai-api",
        "health": "/health",
        "chat": "/chat",
    }


@app.get("/health")
def health() -> dict:
    engine: ChatEngine = app.state.engine
    return {
        "status": "ok",
        "search": engine.search.health(),
    }


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    engine: ChatEngine = app.state.engine
    try:
        return engine.ask(request.question.strip(), request.language, request.history)
    except llm.LLMConfigurationError as configuration_error:
        raise HTTPException(status_code=503, detail=str(configuration_error)) from configuration_error
    except llm.LLMProviderError as provider_error:
        raise HTTPException(status_code=502, detail=str(provider_error)) from provider_error
    except Exception as chat_error:
        raise HTTPException(status_code=500, detail=f"Chat processing failed: {chat_error}") from chat_error


@app.post("/ask", response_model=ChatResponse)
def ask_alias(request: ChatRequest) -> ChatResponse:
    return chat(request)


@app.get("/admin/tickets")
def admin_tickets(request: Request) -> list[dict]:
    _require_admin(request)
    return [ticket for ticket in _read_tickets() if ticket.get("status") == "open"]


@app.post("/admin/tickets/{ticket_id}/resolve")
def resolve_ticket(ticket_id: str, payload: ResolveRequest, request: Request) -> dict:
    _require_admin(request)
    tickets = _read_tickets()
    ticket = next((item for item in tickets if item.get("id") == ticket_id), None)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ticket["answer"] = payload.answer
    ticket["status"] = "resolved"
    TICKETS_PATH.write_text(json.dumps(tickets, indent=2), encoding="utf-8")
    answers_path = BASE_DIR / "data" / "admin_answers.txt"
    with answers_path.open("a", encoding="utf-8") as answer_file:
        answer_file.write(
            "\n-----\nCATEGORY: FAQ\nTOPIC: Resolved question\nSOURCE: admin\nTYPE: approved_faq\n"
            f"UPDATED: {datetime.utcnow().date().isoformat()}\nQ: {ticket['query']}\nA: {payload.answer}\n"
        )
    return ticket


@app.post("/admin/reload")
def admin_reload(request: Request) -> dict:
    _require_admin(request)
    engine: ChatEngine = app.state.engine
    engine.reload()
    return {"status": "reloaded", "documents": len(engine.search.documents)}


@app.get("/suggest", response_model=SuggestResponse)
def suggest(q: str = Query(..., min_length=1, max_length=200), limit: int = Query(default=6, ge=1, le=10)) -> SuggestResponse:
    engine: ChatEngine = app.state.engine
    try:
        suggestions = engine.suggest(q, limit=limit)
        return SuggestResponse(suggestions=suggestions)
    except Exception as suggest_error:
        raise HTTPException(status_code=500, detail=f"Suggestion processing failed: {suggest_error}") from suggest_error


@app.post("/speech/synthesize")
def synthesize_speech(request: SpeechRequest) -> dict:
    engine: ChatEngine = app.state.engine
    try:
        audio_base64, mime_type = engine.speech.synthesize_text(request.text.strip(), request.language)
        return {"audio_base64": audio_base64, "mime_type": mime_type}
    except Exception as speech_error:
        raise HTTPException(status_code=500, detail=f"Speech synthesis failed: {speech_error}") from speech_error


@app.post("/speech/transcribe")
async def transcribe_speech(file: UploadFile = File(...)) -> dict:
    engine: ChatEngine = app.state.engine

    try:
        wav_bytes = await file.read()
        raw_result = engine.speech.transcribe_wav_bytes(wav_bytes)
        parsed = json.loads(raw_result)
        return {"text": parsed.get("text", "").strip()}
    except Exception as transcription_error:
        raise HTTPException(status_code=500, detail=f"Voice transcription failed: {transcription_error}") from transcription_error
