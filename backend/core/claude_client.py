import json
import re

from anthropic import Anthropic

from backend.core.config import settings


class ClaudeClient:
    def __init__(self):
        if not settings.anthropic_api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not configured"
            )

        self.client = Anthropic(
            api_key=settings.anthropic_api_key
        )

        self.model = settings.claude_model

    def parse_text(
        self,
        *,
        system: str,
        prompt: str,
        output_format,
    ):
        """
        Strict structured output through Anthropic messages.parse().

        Keep this method for relatively small Pydantic schemas.
        Large nested schemas may exceed Anthropic grammar limits.
        """

        response = self.client.messages.parse(
            model=self.model,
            max_tokens=8000,
            system=system,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            output_format=output_format,
        )

        if response.parsed_output is None:
            raise RuntimeError(
                "Claude returned no parsed output"
            )

        return response.parsed_output

    def generate_text(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int = 8000,
        temperature: float = 0.0,
    ) -> str:
        """
        Standard Claude text generation.

        Useful when strict structured output is unnecessary
        or when the schema is too large for messages.parse().
        """

        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

        text_parts = []

        for block in response.content:
            if getattr(block, "type", None) == "text":
                text_parts.append(block.text)

        text = "\n".join(text_parts).strip()

        if not text:
            raise RuntimeError(
                "Claude returned empty response"
            )

        return text

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int = 8000,
        temperature: float = 0.0,
    ) -> dict:
        """
        Ask Claude for JSON using normal messages.create(),
        then parse and validate it locally.

        This avoids the compiled-grammar size limitation
        of messages.parse() for large nested schemas.
        """

        text = self.generate_text(
            system=system,
            prompt=prompt,
            max_tokens=max_tokens,
            temperature=temperature,
        )

        # ----------------------------------------------------
        # Remove Markdown fences if Claude returns them
        # despite instructions.
        # ----------------------------------------------------

        cleaned = text.strip()

        cleaned = re.sub(
            r"^\s*```(?:json)?\s*",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )

        cleaned = re.sub(
            r"\s*```\s*$",
            "",
            cleaned,
        )

        cleaned = cleaned.strip()

        # ----------------------------------------------------
        # First attempt: response is already pure JSON.
        # ----------------------------------------------------

        try:
            result = json.loads(cleaned)

        except json.JSONDecodeError:
            # ------------------------------------------------
            # Fallback:
            # Claude occasionally adds a short sentence before
            # or after JSON. Extract the outermost JSON object.
            # ------------------------------------------------

            start = cleaned.find("{")
            end = cleaned.rfind("}")

            if start == -1 or end == -1 or end <= start:
                raise RuntimeError(
                    "Claude returned invalid JSON.\n\n"
                    f"Response:\n{text}"
                )

            candidate = cleaned[start:end + 1]

            try:
                result = json.loads(candidate)

            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    "Claude returned invalid JSON.\n\n"
                    f"Response:\n{text}"
                ) from exc

        if not isinstance(result, dict):
            raise RuntimeError(
                "Claude JSON response must be an object, "
                f"got {type(result).__name__}"
            )

        return result
