import uuid

from shortlist.api.auth import _decode
from shortlist.config import Settings
from shortlist.devtoken import DEV_USER, mint


def test_a_minted_token_is_accepted_by_the_api_check() -> None:
    settings = Settings(_env_file=None, supabase_jwt_secret="s" * 32)
    claims = _decode(mint("s" * 32), settings)
    assert uuid.UUID(claims["sub"]) == DEV_USER
