"""Local model requests must stay off the system HTTP proxy."""
import asyncio
from unittest.mock import Mock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.services.recommendation_service import RecommendationService


@pytest.mark.parametrize("host,trust_env", [
    ("localhost", False), ("127.0.0.1", False), ("[::1]", False),
    ("localhost.example.org", True),
])
def test_model_transport(host, trust_env):
    with patch("app.services.recommendation_service.get_redis"):
        service = RecommendationService()
    service.model_url = f"http://{host}:8001"
    request = Mock()
    request.model_dump_json.return_value = "{}"
    with patch("app.services.recommendation_service.httpx.AsyncClient") as client:
        client.return_value.__aenter__.return_value.post.return_value = httpx.Response(503)
        with pytest.raises(HTTPException) as error:
            asyncio.run(service._call_model_service(request))
        assert error.value.status_code == 503
        assert client.call_args.kwargs["trust_env"] is trust_env
