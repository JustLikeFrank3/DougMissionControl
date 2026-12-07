#!/usr/bin/env python3
"""Print only aggregate review counts. Run locally with a Markdown file."""
import argparse
from pathlib import Path

from douglas_import import parse_markdown, digest


def preview(text):
    items = parse_markdown(text)
    unique = {digest(" ".join(item["text"].casefold().split())) for item in items}
    return {"candidate_count": len(items), "exact_duplicates": len(items)-len(unique),
            "restricted_candidates": sum(item["restricted"] for item in items),
            "approval_required":len(items), "imported":0}


if __name__ == "__main__":
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document",type=Path)
    print(json.dumps(preview(parser.parse_args().document.read_text(encoding="utf-8")),indent=2))
