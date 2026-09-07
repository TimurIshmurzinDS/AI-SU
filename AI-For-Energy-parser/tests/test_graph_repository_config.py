from src.graph.config import (
    GraphDBConfig,
)
from src.graph.repository import (
    repository_config_ttl,
)


def test_repository_config_is_deterministic():
    config = GraphDBConfig(
        repository_id="hydro-kg"
    )

    ttl = repository_config_ttl(
        config
    )

    assert (
        'rep:repositoryID "hydro-kg"'
        in ttl
    )

    assert (
        'graphdb:ruleset "empty"'
        in ttl
    )

    assert (
        'graphdb:enable-context-index "true"'
        in ttl
    )
