from src.normalization.strings import normalize_text


class BasicNormalizer:
    """Only primitive format-neutral normalization for now."""

    def normalize_scalar(self, value):
        if isinstance(value, str):
            return normalize_text(value)
        return value
