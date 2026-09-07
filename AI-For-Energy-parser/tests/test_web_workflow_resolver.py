from src.web_assets.policies import get_policy
from src.web_assets.source_adapters.workflow import (
    PublicWorkflowResolver,
)


def test_public_pdf_becomes_downloadable_asset(monkeypatch):
    policy = get_policy(
        "iha-outlook-2025"
    )

    resolver = (
        PublicWorkflowResolver(
            extra_hosts={
                "cdn.prod.website-files.com",
            }
        )
    )

    class FakeResponse:
        url = (
            "https://cdn.prod.website-files.com/report.pdf"
        )

        headers = {
            "content-type":
            "application/pdf"
        }

        def raise_for_status(self):
            return None

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(
            self,
            *args,
        ):
            return None

        def head(
            self,
            url,
        ):
            return FakeResponse()

        def get(
            self,
            url,
        ):
            return FakeResponse()

    monkeypatch.setattr(
        resolver,
        "_client",
        lambda:
        FakeClient(),
    )

    result = (
        resolver.inspect_public_target(
            policy=policy,
            parent_url=(
                "https://www.hydropower.org/publications/2025-world-hydropower-outlook"
            ),
            target_url=(
                "https://cdn.prod.website-files.com/report.pdf"
            ),
            workflow_type=(
                "TEST"
            ),
        )
    )

    assert len(
        result.assets
    ) == 1

    assert (
        result.references
        == []
    )


def test_public_html_viewer_becomes_linked_reference(monkeypatch):
    policy = get_policy(
        "iha-outlook-2025"
    )

    resolver = (
        PublicWorkflowResolver(
            extra_hosts={
                "acrobat.adobe.com",
            }
        )
    )

    class FakeResponse:
        url = (
            "https://acrobat.adobe.com/id/urn:test"
        )

        headers = {
            "content-type":
            "text/html"
        }

        def raise_for_status(self):
            return None

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(
            self,
            *args,
        ):
            return None

        def head(
            self,
            url,
        ):
            return FakeResponse()

        def get(
            self,
            url,
        ):
            return FakeResponse()

    monkeypatch.setattr(
        resolver,
        "_client",
        lambda:
        FakeClient(),
    )

    result = (
        resolver.inspect_public_target(
            policy=policy,
            parent_url=(
                "https://www.hydropower.org/publications/2025-world-hydropower-outlook"
            ),
            target_url=(
                "https://acrobat.adobe.com/id/urn:test"
            ),
            workflow_type=(
                "TEST"
            ),
        )
    )

    assert (
        result.assets
        == []
    )

    assert len(
        result.references
    ) == 1

    assert (
        result.references[0].status
        == "REJECTED"
    )

    assert (
        result.references[0]
        .metadata[
            "reference_status"
        ]
        == "LINKED_EXTERNAL_REFERENCE"
    )

    assert (
        result.references[0]
        .allowed_type
        is False
    )
