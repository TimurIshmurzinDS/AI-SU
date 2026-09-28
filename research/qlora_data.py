"""Shared Qwen3 assistant-only tokenization used by audit and training."""
from __future__ import annotations

from typing import Any


def training_sequence(tokenizer: Any, messages: list[dict[str, str]]) -> dict[str, list[int]]:
    if not messages or messages[-1].get("role") != "assistant":
        raise ValueError("TRAINING_EXAMPLE_MUST_END_WITH_ASSISTANT")
    prompt_ids = tokenizer.apply_chat_template(
        messages[:-1], tokenize=True, add_generation_prompt=True,
        enable_thinking=False,
    )
    answer_ids = tokenizer.encode(messages[-1]["content"], add_special_tokens=False)
    answer_ids.append(tokenizer.eos_token_id)
    return {
        "input_ids": [*prompt_ids, *answer_ids],
        "attention_mask": [1] * (len(prompt_ids) + len(answer_ids)),
        "labels": [-100] * len(prompt_ids) + answer_ids,
    }

