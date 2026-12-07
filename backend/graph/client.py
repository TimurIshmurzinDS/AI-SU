from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import requests


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal", "graphdb"}


class GraphDBError(RuntimeError):
    pass


class GraphDBClient:
    def __init__(
        self,
        base_url: str = "http://localhost:7201",
        repository: str = "hydro-kg",
        timeout: int = 60,
    ):
        self.base_url = base_url.rstrip("/")
        self.repository = repository
        self.timeout = timeout
        self._session = requests.Session()
        hostname = (urlparse(self.base_url).hostname or "").lower()
        if hostname in _LOCAL_HOSTS:
            self._session.trust_env = False

        self.query_endpoint = (
            f"{self.base_url}/repositories/"
            f"{self.repository}"
        )

        self.update_endpoint = (
            f"{self.base_url}/repositories/"
            f"{self.repository}/statements"
        )

    def query(
        self,
        sparql: str,
    ) -> list[dict[str, Any]]:
        response = self._session.post(
            self.query_endpoint,
            data={"query": sparql},
            headers={
                "Accept": "application/sparql-results+json",
            },
            timeout=self.timeout,
        )

        if not response.ok:
            raise GraphDBError(
                f"GraphDB query failed: "
                f"{response.status_code}\n"
                f"{response.text}"
            )

        payload = response.json()

        return payload.get(
            "results",
            {},
        ).get(
            "bindings",
            [],
        )

    def ask(
        self,
        sparql: str,
    ) -> bool:
        response = self._session.post(
            self.query_endpoint,
            data={"query": sparql},
            headers={
                "Accept": "application/sparql-results+json",
            },
            timeout=self.timeout,
        )

        if not response.ok:
            raise GraphDBError(
                f"GraphDB ASK failed: "
                f"{response.status_code}\n"
                f"{response.text}"
            )

        return bool(
            response.json().get(
                "boolean",
                False,
            )
        )

    def update(
        self,
        sparql: str,
    ) -> None:
        response = self._session.post(
            self.update_endpoint,
            data={
                "update": sparql,
            },
            timeout=self.timeout,
        )

        if not response.ok:
            raise GraphDBError(
                f"GraphDB update failed: "
                f"{response.status_code}\n"
                f"{response.text}"
            )
