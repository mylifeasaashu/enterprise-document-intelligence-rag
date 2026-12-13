def precision_at_k(relevant_flags: list[bool], k: int) -> float:
    top = relevant_flags[:k]
    return sum(top) / k if k else 0.0


def recall_at_k(relevant_flags: list[bool], total_relevant: int, k: int) -> float:
    return sum(relevant_flags[:k]) / total_relevant if total_relevant else 0.0


def reciprocal_rank(relevant_flags: list[bool]) -> float:
    return next((1 / (i + 1) for i, f in enumerate(relevant_flags) if f), 0.0)


def hit_at_k(relevant_flags: list[bool], k: int) -> float:
    return float(any(relevant_flags[:k]))


def mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 4) if xs else None
