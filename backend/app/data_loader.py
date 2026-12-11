from pathlib import Path
from typing import Any


INFO_GAPS_TEXT = ""


def _legacy_documents(lines: list[str]) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    current: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if line:
            current.append(line)
        elif current:
            text = "\n".join(current)
            documents.append(
                {
                    "category": "Legacy",
                    "topic": "",
                    "source": "",
                    "type": "approved_faq",
                    "updated": "",
                    "text": text,
                }
            )
            current = []
    if current:
        documents.append(
            {
                "category": "Legacy",
                "topic": "",
                "source": "",
                "type": "approved_faq",
                "updated": "",
                "text": "\n".join(current),
            }
        )
    return documents


def _header_value(header: str, name: str) -> str:
    prefix = f"{name}:"
    if not header.startswith(prefix):
        return ""
    return header[len(prefix) :].strip()


def load_university_data(file_path: str) -> list[dict[str, Any]]:
    """Load new metadata blocks, while retaining support for the legacy file."""
    global INFO_GAPS_TEXT
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {file_path}")

    raw = path.read_text(encoding="utf-8")
    if "-----" not in raw:
        documents = _legacy_documents(raw.splitlines())
    else:
        documents = []
        for raw_block in raw.split("-----"):
            lines = [line.rstrip() for line in raw_block.strip().splitlines()]
            if not lines:
                continue
            headers: dict[str, str] = {}
            body_start = 0
            for index, line in enumerate(lines):
                if ":" not in line:
                    body_start = index
                    break
                key, value = line.split(":", 1)
                if key.strip().upper() not in {
                    "CATEGORY",
                    "TOPIC",
                    "SOURCE",
                    "TYPE",
                    "UPDATED",
                }:
                    body_start = index
                    break
                headers[key.strip().lower()] = value.strip()
                body_start = index + 1
            document = {
                "category": headers.get("category", ""),
                "topic": headers.get("topic", ""),
                "source": headers.get("source", ""),
                "type": headers.get("type", "approved_faq"),
                "updated": headers.get("updated", ""),
                "text": "\n".join(lines[body_start:]).strip(),
            }
            if document["category"].lower() == "info gaps":
                INFO_GAPS_TEXT = document["text"]
            else:
                documents.append(document)

    if not documents:
        raise ValueError("Dataset is empty. Add content to the university dataset.")
    return documents


def embedding_text(document: dict[str, Any]) -> str:
    topic = str(document.get("topic", "")).strip()
    text = str(document.get("text", "")).strip()
    return f"{topic}\n{text}".strip()
