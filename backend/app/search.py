from typing import Any, Optional
import os
import re

from .data_loader import embedding_text, load_university_data
from .model import EmbeddingModel


FALLBACK_REPLY = "Please contact university administration."


class SemanticSearchEngine:
    def __init__(
        self,
        dataset_path: str,
        embedding_model: Optional[EmbeddingModel] = None,
        confidence_threshold: float = 0.45,
        lightweight: bool = False,
        top_k: int = 3,
    ) -> None:
        self.embedding_model = embedding_model
        self.confidence_threshold = confidence_threshold
        self.top_k = max(1, top_k)
        self.documents = load_university_data(dataset_path)
        self.lightweight = lightweight or os.getenv("AI_LIGHTWEIGHT_MODE", "0").lower() in {"1", "true", "yes", "on"}
        self.document_texts = [embedding_text(document) for document in self.documents]
        self.document_tokens = [self._tokenize(text) for text in self.document_texts]
        self.index = None
        if not self.lightweight:
            self.index = self._build_index(self.document_texts)

    def _build_index(self, documents: list[str]):
        import faiss

        if self.embedding_model is None:
            raise RuntimeError("Embedding model is required for indexed search.")
        embeddings = self.embedding_model.encode(documents)
        index = faiss.IndexFlatIP(embeddings.shape[1])
        index.add(embeddings)
        return index

    def _tokenize(self, text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9']+", text.lower()))

    def search(self, question: str, top_k: Optional[int] = None) -> list[dict[str, Any]]:
        limit = max(1, top_k or self.top_k)
        if self.lightweight or self.index is None or self.embedding_model is None:
            query_tokens = self._tokenize(question)
            if not query_tokens:
                return []
            scored = []
            for index, document_tokens in enumerate(self.document_tokens):
                overlap = len(query_tokens & document_tokens)
                score = min(1.0, overlap / max(len(query_tokens), 1))
                if score > 0:
                    scored.append((score, index))
            scored.sort(reverse=True)
        else:
            query_embedding = self.embedding_model.encode([question])
            scores, indices = self.index.search(query_embedding, min(limit, len(self.documents)))
            scored = [
                (max(0.0, min(1.0, float(score))), int(index))
                for score, index in zip(scores[0], indices[0])
                if int(index) >= 0
            ]

        results = []
        for score, index in scored[:limit]:
            document = self.documents[index]
            results.append(
                {
                    "text": document["text"],
                    "score": round(float(score), 6),
                    "category": document["category"],
                    "source_type": document["type"],
                    "updated": document["updated"],
                    "source": document["source"],
                    "topic": document["topic"],
                }
            )
        return results

    def health(self) -> dict[str, float]:
        return {
            "documents": float(len(self.documents)),
            "threshold": float(self.confidence_threshold),
        }
