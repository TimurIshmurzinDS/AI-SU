from __future__ import annotations

import re

from bs4 import BeautifulSoup


WHITESPACE_RE = re.compile(
    r"\s+"
)


def html_to_normalized_text(
    html: str,
) -> tuple[str | None, str]:
    soup = BeautifulSoup(
        html,
        "lxml",
    )

    title = (
        soup.title.get_text(
            " ",
            strip=True,
        )
        if soup.title
        else None
    )

    for node in soup(
        [
            "script",
            "style",
            "noscript",
        ]
    ):
        node.decompose()

    raw = soup.get_text(
        "\n",
        strip=True,
    )

    lines = []

    for line in raw.splitlines():
        normalized = (
            WHITESPACE_RE
            .sub(
                " ",
                line,
            )
            .strip()
        )

        if normalized:
            lines.append(
                normalized
            )

    return (
        title,
        "\n".join(
            lines
        ),
    )


def flat_text(
    text: str,
) -> str:
    return (
        WHITESPACE_RE
        .sub(
            " ",
            text,
        )
        .strip()
    )
