import re

WORD = re.compile(r"[a-z][a-z0-9]+")
COMMON = set("about across after also and are before build can could for from have into local make more project report that the their them these this tool two use using was were what when which while will with would".split())


def terms(text: str) -> set[str]:
    return {word for word in WORD.findall(text.casefold()) if len(word) > 2 and word not in COMMON}


def relevant_passage(quote: str, topic: str, limit: int) -> str:
    """Keep one literal substring, favoring relevant sentences over a fixed prefix."""
    if len(quote) <= limit:
        return quote
    subject = terms(topic)
    starts = [0, *(match.end() for match in re.finditer(r"[.!?]\s+|\n+", quote))]
    starts.extend(match.start() for match in re.finditer(r"\S+", quote)
                  if match.start() and match.start() % limit < 25)
    best = ""
    best_rank = (-1, False)
    for start in sorted(set(starts)):
        end = min(start + limit, len(quote))
        excerpt = quote[start:end]
        if end < len(quote) and not quote[end].isspace():
            excerpt = excerpt.rsplit(maxsplit=1)[0]
        excerpt = excerpt.strip()
        rank = (len(subject & terms(excerpt)), start == 0 or quote[:start].rstrip().endswith((".", "!", "?")))
        if rank > best_rank:
            best, best_rank = excerpt, rank
    return best
