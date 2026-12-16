"""Claude 呼叫層。

所有對 Claude 的呼叫都走「結構化輸出」：給 pydantic 模型、拿回驗證過的物件。
另有 `FakeLLM` 供測試與離線模擬使用。
"""
from __future__ import annotations

import copy
import json
import logging
from typing import Any, Protocol, TypeVar

import anthropic
from pydantic import BaseModel

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLM(Protocol):
    async def structured(
        self, *, system: str, prompt: str, schema: type[T], effort: str = "medium"
    ) -> T: ...


class LLMRefusal(RuntimeError):
    pass


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """把 pydantic 產生的 schema 轉成結構化輸出可接受的嚴格格式：
    內嵌 $ref、每個物件都 additionalProperties=false、所有欄位都列為 required。"""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            node = {k: walk(v) for k, v in node.items() if k not in ("default", "title")}
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            return node
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(raw)


class ClaudeLLM:
    def __init__(self, model: str = "claude-opus-5-5", client: anthropic.AsyncAnthropic | None = None):
        self.model = model
        self.client = client or anthropic.AsyncAnthropic()

    async def structured(
        self, *, system: str, prompt: str, schema: type[T], effort: str = "medium"
    ) -> T:
        try:
            response = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                # 自動快取：同一場會議中 system + 前段逐字稿會重複送出
                cache_control={"type": "ephemeral"},
                output_config={
                    "effort": effort,
                    "format": {"type": "json_schema", "schema": strict_json_schema(schema)},
                },
                # 安全分類器誤擋時，由伺服器自動改用備援模型
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.RateLimitError:
            log.warning("Claude rate limited")
            raise
        except anthropic.APIStatusError as e:
            log.error("Claude API error %s: %s", e.status_code, e.message)
            raise
        except anthropic.APIConnectionError:
            log.error("Cannot reach Claude API")
            raise

        if response.stop_reason == "refusal":
            raise LLMRefusal(str(getattr(response, "stop_details", "")))
        text = "".join(b.text for b in response.content if b.type == "text")
        return schema.model_validate(json.loads(text))


class FakeLLM:
    """測試/離線用：依 schema 回傳事先準備的物件，並記錄收到的 prompt。"""

    def __init__(self, responses: dict[type[BaseModel], list[BaseModel]] | None = None):
        self.responses = responses or {}
        self.calls: list[dict[str, Any]] = []

    async def structured(self, *, system: str, prompt: str, schema: type[T], effort: str = "medium") -> T:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema, "effort": effort})
        queue = self.responses.get(schema)
        if queue:
            return queue.pop(0) if len(queue) > 1 else queue[0]  # type: ignore[return-value]
        return schema()  # type: ignore[call-arg]
