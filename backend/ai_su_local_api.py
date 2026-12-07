"""Isolated optional inference service for the AI-Su v0.3.0 LoRA adapter."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from dotenv import load_dotenv
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

MODEL_REPOSITORY = os.getenv("AI_SU_LOCAL_MODEL", "TimurIshmurzinDS/AI-Su-model-8b")
MODEL_REVISION = "9a6b22ba349a84627fa415be24245bb917f7a6e6"
BASE_MODEL = "Qwen/Qwen3-8B"
BASE_REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
CONTRACT_VERSION = "v0.3.0"

app = FastAPI(title="AI-Su Local Inference", docs_url=None, redoc_url=None)
_lock = threading.Lock()
_model = None
_tokenizer = None


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=250_000)


class GenerateRequest(BaseModel):
    messages: list[Message] = Field(min_length=2, max_length=8)
    # Planner JSON for a compositional multi-intent question can legitimately
    # exceed the old 128-token synthesis-only ceiling.  This changes only the
    # serving budget; model weights and the frozen evaluation contract stay
    # untouched.
    max_new_tokens: int = Field(default=128, ge=1, le=2048)
    do_sample: Literal[False] = False
    enable_thinking: Literal[False] = False
    contract_version: Literal["v0.3.0"] = CONTRACT_VERSION
    # The LoRA is specialized for evidence synthesis.  Semantic planning uses
    # the same local Qwen model with the adapter temporarily disabled, avoiding
    # a second model copy and preventing synthesis-template overfit from
    # corrupting tool plans.
    adapter_mode: Literal["synthesis", "planner"] = "synthesis"


def _authorize(authorization: str | None = Header(default=None)) -> None:
    expected = os.getenv("AI_SU_LOCAL_API_KEY", "").strip()
    if expected and authorization != f"Bearer {expected}":
        raise HTTPException(status_code=401, detail="Invalid local inference credential")


def _load():
    global _model, _tokenizer
    if _model is not None and _tokenizer is not None:
        return _model, _tokenizer
    with _lock:
        if _model is not None and _tokenizer is not None:
            return _model, _tokenizer
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        if not torch.cuda.is_available():
            raise RuntimeError("AI_SU_CUDA_REQUIRED")
        cache_dir = os.getenv("AI_SU_MODEL_CACHE", "research/model-cache")
        token = (
            os.getenv("HF_TOKEN", "").strip()
            or os.getenv("Hugging_face_token", "").strip()
            or None
        )
        local_adapter = Path(os.getenv("AI_SU_LOCAL_ADAPTER_PATH", str(ROOT / "research" / "releases" / "AI-Su-model-8b-v0.3.0")))
        adapter_source = str(local_adapter) if local_adapter.is_dir() else MODEL_REPOSITORY
        base_source = os.getenv("AI_SU_BASE_MODEL_PATH", "").strip() or BASE_MODEL
        local_only = local_adapter.is_dir() or os.getenv(
            "AI_SU_LOCAL_FILES_ONLY", "false"
        ).strip().lower() in {"1", "true", "yes", "on"}
        tokenizer = AutoTokenizer.from_pretrained(
            base_source,
            revision=BASE_REVISION,
            cache_dir=cache_dir,
            token=token,
            local_files_only=local_only,
        )
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token = tokenizer.eos_token
        base = AutoModelForCausalLM.from_pretrained(
            base_source,
            revision=BASE_REVISION,
            cache_dir=cache_dir,
            token=token,
            local_files_only=local_only,
            quantization_config=BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.bfloat16,
            ),
            dtype=torch.bfloat16,
            device_map={"": 0},
            attn_implementation="sdpa",
        )
        model = PeftModel.from_pretrained(
            base,
            adapter_source,
            revision=None if local_adapter.is_dir() else MODEL_REVISION,
            token=token,
            cache_dir=cache_dir,
            is_trainable=False,
            local_files_only=local_only,
        )
        model.eval()
        _model, _tokenizer = model, tokenizer
    return _model, _tokenizer


@app.get("/health")
def health() -> dict:
    from .runtime_version import runtime_build

    return {
        "ready": True,
        "loaded": _model is not None,
        "model": MODEL_REPOSITORY,
        "revision": MODEL_REVISION,
        "contract_version": CONTRACT_VERSION,
        "cuda_required": True,
        **runtime_build(),
    }


@app.post("/v1/generate", dependencies=[Depends(_authorize)])
def generate(payload: GenerateRequest) -> dict:
    import torch

    model, tokenizer = _load()
    messages = [item.model_dump() for item in payload.messages]
    input_ids = tokenizer.apply_chat_template(
        messages,
        tokenize=True,
        add_generation_prompt=True,
        enable_thinking=False,
        return_tensors="pt",
    ).to("cuda")
    if input_ids.shape[1] > 4096:
        raise HTTPException(status_code=422, detail="AI_SU_INPUT_TOKEN_BUDGET_EXCEEDED")
    generation_args = {
        "input_ids": input_ids,
        "attention_mask": torch.ones_like(input_ids),
        "max_new_tokens": payload.max_new_tokens,
        "do_sample": False,
        "pad_token_id": tokenizer.pad_token_id,
        "eos_token_id": tokenizer.eos_token_id,
    }
    with _lock, torch.inference_mode():
        if payload.adapter_mode == "planner":
            with model.disable_adapter():
                output = model.generate(**generation_args)
        else:
            output = model.generate(**generation_args)
    continuation = output[0, input_ids.shape[1]:]
    return {
        "text": tokenizer.decode(continuation, skip_special_tokens=True).strip(),
        "model": MODEL_REPOSITORY,
        "revision": MODEL_REVISION,
        "contract_version": CONTRACT_VERSION,
        "input_tokens": int(input_ids.shape[1]),
        "output_tokens": int(continuation.shape[0]),
        "finish_reason": "length" if int(continuation.shape[0]) >= payload.max_new_tokens else "stop",
        "adapter_mode": payload.adapter_mode,
    }
