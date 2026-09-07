from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx


@dataclass
class RobotsDecision:
    allowed: bool
    robots_url: str
    status_code: int | None
    warning: str | None = None


class RobotsChecker:
    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: float = 15.0,
    ):
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self._cache: dict[
            str,
            tuple[
                RobotFileParser | None,
                int | None,
                str | None,
            ],
        ] = {}

    def _robots_url(
        self,
        url: str,
    ) -> str:
        parts = urlsplit(
            url
        )

        return urlunsplit(
            (
                parts.scheme,
                parts.netloc,
                "/robots.txt",
                "",
                "",
            )
        )

    def _load(
        self,
        robots_url: str,
    ):
        if robots_url in self._cache:
            return self._cache[
                robots_url
            ]

        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=self.timeout_seconds,
                headers={
                    "User-Agent":
                    self.user_agent,
                },
            ) as client:
                response = client.get(
                    robots_url
                )

            if response.status_code == 404:
                result = (
                    None,
                    404,
                    None,
                )

            elif response.status_code >= 400:
                result = (
                    None,
                    response.status_code,
                    (
                        "robots.txt returned "
                        f"HTTP {response.status_code}; "
                        "crawl allowed but warning recorded."
                    ),
                )

            else:
                parser = RobotFileParser()
                parser.set_url(
                    robots_url
                )
                parser.parse(
                    response.text
                    .splitlines()
                )

                result = (
                    parser,
                    response.status_code,
                    None,
                )

        except Exception as exc:
            result = (
                None,
                None,
                (
                    "robots.txt could not be checked: "
                    f"{exc}"
                ),
            )

        self._cache[
            robots_url
        ] = result

        return result

    def check(
        self,
        url: str,
    ) -> RobotsDecision:
        robots_url = (
            self._robots_url(
                url
            )
        )

        parser, status, warning = (
            self._load(
                robots_url
            )
        )

        allowed = (
            True
            if parser is None
            else parser.can_fetch(
                self.user_agent,
                url,
            )
        )

        return RobotsDecision(
            allowed=allowed,
            robots_url=robots_url,
            status_code=status,
            warning=warning,
        )
