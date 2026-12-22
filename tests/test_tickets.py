from typing import TypedDict

import pytest

from grp_app.db.connection import validate_database_url


class CheckpointState(TypedDict):
    count: int


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://grp_app:secret@example.com:55435/grp_dev",
        "postgresql://grp_migration:secret@127.0.0.1:55435/grp_dev",
        "postgresql://grp_app:secret@127.0.0.1:5432/grp_dev",
        "postgresql://grp_app:secret@127.0.0.1:55435/grp_dev?host=example.com",
    ],
)
def test_database_target_rejects_unsafe_urls(url):
    with pytest.raises(ValueError):
        validate_database_url(url)


