"""Add TYPE and UPDATED headers to a ----- separated university.txt file."""
from pathlib import Path
import re
import sys


DEFAULT_UPDATED = "2026-10-31"


def block_type(category: str, body: str) -> str:
    category_lower = category.lower()
    if category_lower == "faq":
        return "approved_faq"
    if category_lower in {"news", "events", "notifications"}:
        return "notice"
    if category_lower in {"accreditation", "governance"} or "refund" in body.lower():
        return "regulation"
    return "approved_faq"


def add_metadata(path: Path) -> None:
    raw = path.read_text(encoding="utf-8")
    blocks = []
    review: list[str] = []
    for number, raw_block in enumerate(raw.split("-----"), start=1):
        if not raw_block.strip():
            continue
        lines = raw_block.splitlines()
        category = ""
        for line in lines:
            match = re.match(r"\s*CATEGORY:\s*(.*)", line, re.I)
            if match:
                category = match.group(1).strip()
                break
        body = "\n".join(lines)
        if "TYPE:" in body or "UPDATED:" in body:
            review.append(f"Block {number}: existing metadata; review manually")
            blocks.append(raw_block)
            continue
        metadata = f"TYPE: {block_type(category, body)}\nUPDATED: {DEFAULT_UPDATED}\n"
        blocks.append("\n" + metadata + raw_block.lstrip("\n"))
        review.append(f"Block {number}: {category or 'unknown category'}")
    path.write_text("-----".join(blocks), encoding="utf-8")
    print("Blocks written:")
    print("\n".join(review) or "No blocks found")
    print("\nReview manually:")
    print("\n".join(review))


if __name__ == "__main__":
    add_metadata(Path(sys.argv[1] if len(sys.argv) > 1 else "university.txt"))
