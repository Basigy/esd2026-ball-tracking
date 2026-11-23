"""Retrieve the relevant section of the project's local vision runbook."""

import argparse
from pathlib import Path


RUNBOOK = Path(__file__).resolve().parents[1] / "docs" / "vision-runbook.md"


def cases(text):
    for section in text.split("\n## ")[1:]:
        heading, _, body = section.partition("\n")
        before, marker, after = body.partition("검색어: ")
        if not marker:
            continue
        aliases, _, instructions = after.partition("\n")
        yield heading, [term.strip().casefold() for term in aliases.split("|") if term.strip()], (
            before + instructions
        ).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symptom", nargs="+", help="An error message or a brief symptom")
    args = parser.parse_args()
    query = " ".join(args.symptom).casefold()
    entries = list(cases(RUNBOOK.read_text(encoding="utf-8")))
    matches = [(sum(len(term) for term in words if term in query), title, text)
               for title, words, text in entries]
    matches = sorted((match for match in matches if match[0]), reverse=True)
    if not matches:
        print("일치하는 항목이 없어요. 실제 오류 메시지로 다시 찾거나 아래 해결표를 열어보세요.")
        for title, _, _ in entries:
            print(f"- {title}")
    else:
        for _, title, instructions in matches[:2]:
            print(f"{title}\n\n{instructions}\n")
    print("출처: docs/vision-runbook.md")


if __name__ == "__main__":
    main()
