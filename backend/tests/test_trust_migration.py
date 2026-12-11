from pathlib import Path

import pytest

from app.data_loader import load_university_data
from app.search import SemanticSearchEngine
from app.trust_router import handle_query


def test_new_block_loader_and_metadata(tmp_path: Path):
    path = tmp_path / "university.txt"
    path.write_text(
        "-----\nCATEGORY: FAQ\nTOPIC: Fees\nSOURCE: admin\nTYPE: approved_faq\nUPDATED: 2026-10-31\nA: 10\n"
        "-----\nCATEGORY: Info Gaps\nTOPIC: Missing\nSOURCE: \nTYPE: approved_faq\nUPDATED: 2026-10-31\nNo data\n",
        encoding="utf-8",
    )
    documents = load_university_data(str(path))
    assert len(documents) == 1
    assert documents[0]["type"] == "approved_faq"


def test_legacy_loader_and_lightweight_search():
    engine = SemanticSearchEngine(
        str(Path(__file__).parents[1] / "data" / "university_data.txt"),
        lightweight=True,
    )
    assert engine.search("hostel fee", top_k=3)


def test_ragging_is_human_even_with_confidence():
    decision = handle_query(
        "ragging complaint",
        {"score": 0.99, "source_type": "regulation", "category": "Governance"},
        "grounded answer",
        0.99,
    )
    assert decision.route == "HUMAN"


def test_scholarship_application_uses_current_dataset(monkeypatch):
    monkeypatch.setenv("AI_LIGHTWEIGHT_MODE", "1")
    from app import config, main as chatbot

    monkeypatch.setattr(config, "LLM_PROVIDER", "offline_grounded")
    monkeypatch.setattr(chatbot, "log_decision", lambda *args: None)
    response = chatbot.ChatEngine().ask("How can I apply for a scholarship?", "en")

    assert response.route == "VERIFY"
    assert response.source == "https://vignan.ac.in/newvignan/admissions.php"
    assert "75%" in response.reply
    assert "160.187.169.12" not in response.reply


def test_openai_provider_uses_retrieved_context_without_storing_response(monkeypatch):
    from app import config, llm

    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(config, "LLM_MODEL", "gpt-6.2-sol")
    monkeypatch.setenv("OPENAI_API_KEY", "test-api-key")
    captured_request = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "output": [
                    {"type": "reasoning", "summary": []},
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Scholarships cover up to 75% of tuition.",
                            }
                        ],
                    },
                ]
            }

    def fake_post(url, **kwargs):
        captured_request["url"] = url
        captured_request.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(llm.requests, "post", fake_post)
    answer, confidence = llm.generate(
        "What scholarship is available?",
        [
            {
                "topic": "Scholarship",
                "source": "university-data",
                "text": "Scholarships cover up to 75% of tuition.",
            }
        ],
    )

    assert answer == "Scholarships cover up to 75% of tuition."
    assert confidence == 1.0
    assert captured_request["json"]["store"] is False
    assert "university-data" in captured_request["json"]["input"]


def test_openai_provider_requires_api_key(monkeypatch):
    from app import config, llm

    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(llm.LLMConfigurationError, match="OPENAI_API_KEY"):
        llm.generate("What is the policy?", [{"text": "Policy evidence."}])


@pytest.mark.parametrize(
    ("error_type", "status_code"),
    [("configuration", 503), ("provider", 502)],
)
def test_chat_endpoint_surfaces_llm_errors(monkeypatch, error_type, status_code):
    from fastapi import HTTPException

    from app import llm, main

    error_class = (
        llm.LLMConfigurationError if error_type == "configuration" else llm.LLMProviderError
    )

    class FailingEngine:
        def ask(self, *args):
            raise error_class("LLM unavailable")

    monkeypatch.setattr(main.app.state, "engine", FailingEngine(), raising=False)

    with pytest.raises(HTTPException) as raised:
        main.chat(main.ChatRequest(question="What is the policy?"))

    assert raised.value.status_code == status_code
