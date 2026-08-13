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