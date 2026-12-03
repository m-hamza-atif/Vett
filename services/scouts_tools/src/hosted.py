import os
from typing import Literal

from pydantic import BaseModel, Field

from schemas.scoring import ScoreDraft

from .outbound import Outbound

MODEL = "openai/gpt-oss-20b"


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=40000)


class HostedRequest(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=5)


def completion(request: HostedRequest, outbound: Outbound) -> dict[str, str | int | float]:
    configured = os.getenv("GROQ_MODEL") or MODEL
    if configured != MODEL:
        raise ValueError("Use the Vett Groq project's allowed model")
    token = os.environ["GROQ_API_KEY"]
    if not token:
        raise ValueError("GROQ_API_KEY is missing")
    if sum(len(item.content.encode("utf-8")) for item in request.messages) > 6000:
        raise ValueError("Hosted prompt exceeds byte budget")
    schema = {**ScoreDraft.model_json_schema(), "additionalProperties": False}
    body = outbound.groq_completion(token, {
        "model": MODEL, "messages": [message.model_dump() for message in request.messages],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "rubric_score", "strict": True, "schema": schema,
        }}, "max_completion_tokens": 512,
        "reasoning_effort": "low", "temperature": 0,
    })
    details = body["usage"]
    tokens_in = int(details["prompt_tokens"])
    tokens_out = int(details["completion_tokens"])
    input_rate = float(os.getenv("GROQ_INPUT_USD_PER_MILLION") or "0.17")
    output_rate = float(os.getenv("GROQ_OUTPUT_USD_PER_MILLION") or "0.36")
    return {"content": body["choices"][0]["message"]["content"], "tokens_in": tokens_in,
            "tokens_out": tokens_out, "cost_usd": (tokens_in * input_rate + tokens_out * output_rate) / 1e6}
