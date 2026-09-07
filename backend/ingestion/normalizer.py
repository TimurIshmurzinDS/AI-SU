from __future__ import annotations

from .schemas import ParsedPayload


class PayloadNormalizer:

    def normalize(
        self,
        parsed: ParsedPayload,
    ) -> ParsedPayload:

        # Пока normalization минимальный.
        #
        # Позже сюда добавим:
        # - canonical units
        # - timezone normalization
        # - numeric normalization
        # - RU/KK/EN name cleanup
        # - empty value cleanup
        # - sensor aliases
        # - metric aliases

        return parsed
