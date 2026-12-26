"""Standalone extractive MVP. No application imports, API keys or database."""
import argparse
import re
from pathlib import Path

import pymupdf


def terms(text):
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text.lower())) - {
        "a", "an", "is", "was", "of", "on", "the", "what", "how", "many", "in", "did"
    }


def answer(pdf, question):
    query = terms(question)
    candidates = []
    with pymupdf.open(pdf) as document:
        for number, page in enumerate(document, 1):
            for block in page.get_text("blocks"):
                text = " ".join(block[4].split())
                score = len(query & terms(text))
                if score:
                    candidates.append((score, number, text))
    if not candidates:
        return "Insufficient evidence."
    _, page, text = max(candidates, key=lambda row: row[0])
    return f"{text} [p.{page}]"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf", type=Path)
    parser.add_argument("question")
    args = parser.parse_args()
    print(answer(args.pdf, args.question))
