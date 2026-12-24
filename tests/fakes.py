"""Fake provider endpoints that replay scripted model answers over HTTP."""

import json
from collections.abc import Callable

import httpx
import httpx2  # the HTTP library of the Anthropic SDK

LIMIT = "subscription_sharing_usage_limit_exceeded"


def call(name: str, **arguments) -> dict:
    return {"name": name, "arguments": arguments}


class FakeOpenAI:
    """Each step is a list of tool calls, a text, an httpx.Response, or a function of the request body."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests: list[dict] = []
        self.headers: list[httpx.Headers] = []

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.openai.com/v1/responses"
        body = json.loads(request.content)
        self.requests.append(body)
        self.headers.append(request.headers)
        step = self.steps.pop(0) if self.steps else "done"
        if isinstance(step, Callable):
            step = step(body)
        return step if isinstance(step, httpx.Response) else stream(self._items(step))

    def _items(self, step) -> list[dict]:
        if isinstance(step, str):
            content = [{"type": "output_text", "text": step, "annotations": []}]
            return [{"type": "message", "id": "m", "role": "assistant", "status": "completed", "content": content}]
        turn = len(self.requests)
        return [
            {"type": "function_call", "id": f"fc_{turn}_{n}", "call_id": f"c_{turn}_{n}", "name": c["name"],
             "arguments": json.dumps(c["arguments"]), "status": "completed"}
            for n, c in enumerate(step)
        ]  # fmt: skip


def _response(items: list[dict], status: str) -> dict:
    return {
        "id": "resp", "object": "response", "created_at": 1, "model": "m", "status": status, "output": items,
        "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
        "usage": {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110,
                  "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}},
    }  # fmt: skip


def stream(items: list[dict], end: str = "completed", error: dict | None = None) -> httpx.Response:
    """end: completed, failed, or cut (the connection closes before the final event)."""
    events = [{"type": "response.created", "response": _response([], "in_progress")}]
    for index, item in enumerate(items):
        if item["type"] == "function_call":
            events += [
                {"type": "response.output_item.added", "output_index": index, "item": {**item, "arguments": ""}},
                {"type": "response.function_call_arguments.delta", "item_id": item["id"], "output_index": index,
                 "delta": item["arguments"]},
                {"type": "response.output_item.done", "output_index": index, "item": item},
            ]  # fmt: skip
        else:
            events.append(
                {"type": "response.output_text.delta", "item_id": item["id"], "output_index": index,
                 "content_index": 0, "delta": item["content"][0]["text"], "logprobs": []}
            )  # fmt: skip
    if end != "cut":
        events.append({"type": f"response.{end}", "response": {**_response(items, end), "error": error}})
    lines = [
        f"event: {e['type']}\ndata: {json.dumps({**e, 'sequence_number': n})}\n\n" for n, e in enumerate(events)
    ]
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content="".join(lines).encode())


def limit_in_stream() -> httpx.Response:
    return stream([], "failed", {"code": LIMIT, "message": "limit"})


def limit_as_429() -> httpx.Response:
    return httpx.Response(429, json={"error": {"code": LIMIT, "message": "limit"}})


class FakeAnthropic:
    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests: list[dict] = []
        self.headers: list[httpx2.Headers] = []

    def client(self) -> httpx2.Client:
        return httpx2.Client(transport=httpx2.MockTransport(self.handle))

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        self.requests.append(json.loads(request.content))
        self.headers.append(request.headers)
        step = self.steps.pop(0) if self.steps else "done"
        if isinstance(step, httpx2.Response):
            return step
        if isinstance(step, str):
            content = [{"type": "text", "text": step}]
        else:
            content = [
                {"type": "tool_use", "id": f"t{len(self.requests)}_{n}", "name": c["name"], "input": c["arguments"]}
                for n, c in enumerate(step)
            ]
        return httpx2.Response(200, json={
            "id": "msg", "type": "message", "role": "assistant", "model": "claude-test", "content": content,
            "stop_reason": "end_turn" if isinstance(step, str) else "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 10},
        })  # fmt: skip
