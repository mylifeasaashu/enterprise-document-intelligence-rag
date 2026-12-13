import re

STOP = set("""a an the of to in on for and or is are was were be been being it its this that these those what which who
whom how when where why do does did can could should would will shall may might must have has had with by from as at
about into than then there their they them we you i me my our your not no any all each per if but so such""".split())
CITE_RE = re.compile(r"\[(\d+)\]")
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def stem(tok: str) -> str:
    """Very light suffix stripping so 'reporting', 'reported' and 'reports' compare equal. Not a full stemmer."""
    for suf in ("ing", "ed", "s"):
        if tok.endswith(suf) and not tok.endswith("ss") and len(tok) - len(suf) >= 4:
            return tok[: -len(suf)]
    return tok


def content_tokens(text: str) -> list[str]:
    return [stem(t) for t in re.findall(r"\w+", text.lower()) if t not in STOP and len(t) > 1]


def split_sentences(text: str) -> list[str]:
    """Split into sentences; citation markers placed after the period ("... end. [1]") stay with their sentence."""
    out: list[str] = []
    for seg in (s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()):
        m = re.match(r"^((?:\[\d+\]\s*)+)(.*)$", seg, re.S)
        if out and m:  # leading markers belong to the previous sentence
            out[-1] += " " + m.group(1).strip()
            seg = m.group(2).strip()
        if seg:
            out.append(seg)
    return out


def numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM_RE.findall(CITE_RE.sub("", text))}


def coverage(query_tokens: list[str], text: str) -> float:
    q = set(query_tokens)
    return len(q & set(content_tokens(text))) / len(q) if q else 0.0
