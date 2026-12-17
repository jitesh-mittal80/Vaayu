from pathlib import Path
import re
from typing import Dict, List

DEFAULT_POLICY_PATH = Path(__file__).resolve().parent / "policies.md"


def load_policy_chunks(path: Path = DEFAULT_POLICY_PATH) -> List[Dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    sections = re.split(r"\n##\s+", text.strip())
    chunks: List[Dict[str, str]] = []

    for sec in sections:
        if not sec.strip():
            continue
        lines = sec.strip().splitlines()
        title = lines[0].lstrip("#").strip()
        body = "\n".join(lines[1:]).strip()
        if body:
            chunks.append({"title": title, "content": body})
    return chunks


def retrieve_policy_chunks(query: str, flags: List[str], top_k: int = 3) -> List[Dict[str, str]]:
    chunks = load_policy_chunks()
    query_terms = set(re.findall(r"[a-z0-9]+", (query or "").lower()))
    flag_terms = " ".join(flags).lower()

    scored = []
    for ch in chunks:
        haystack = f"{ch['title']} {ch['content']}".lower()
        score = sum(1 for t in query_terms if len(t) > 2 and t in haystack)
        if "FOG_SAFETY_RISK" in flags and "fog" in haystack:
            score += 4
        if "HIGH_STAGNATION" in flags and ("stagnation" in haystack or "humidity" in haystack):
            score += 4
        if ("aqi" in query_terms or "poor" in query_terms) and "aqi" in haystack:
            score += 2
        if "grap" in flag_terms and "grap" in haystack:
            score += 3
        scored.append((score, ch))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [ch for _, ch in scored[:top_k]]

