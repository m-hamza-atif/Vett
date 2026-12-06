from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class ModelUsage:
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0
    retries: int = 0
    model: str | None = None
    cache_hit: bool = False
    downstream_error: dict[str, object] | None = None

    def headers(self) -> dict[str, str]:
        return {"X-Vett-Tokens-In": str(self.tokens_in), "X-Vett-Tokens-Out": str(self.tokens_out),
                "X-Vett-Cost-USD": str(self.cost_usd), "X-Vett-Retries": str(self.retries),
                "X-Vett-Model": self.model or ""}


usage: ContextVar[ModelUsage | None] = ContextVar("model_usage", default=None)


def capture(tokens_in: int, tokens_out: int, cost_usd: float = 0, model: str | None = None) -> None:
    observed = usage.get()
    if observed is not None:
        observed.tokens_in += tokens_in
        observed.tokens_out += tokens_out
        observed.cost_usd += cost_usd
        if model:
            observed.model = model
