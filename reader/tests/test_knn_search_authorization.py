"""The knn-search view requires the SEMANTIC_SEARCH_API_TOKEN Bearer token.

OpenSefer divergence (PNSFR-9): upstream removed this check and delegates
access control to its auth service. This deployment has no such service,
so the fork restores the token check and fails closed when the setting
is unset or empty.
"""

from unittest.mock import patch

import pytest
from django.test import RequestFactory, override_settings


def _post(authorization, token_setting):
    from api.views import KnnSearch

    headers = {"HTTP_AUTHORIZATION": authorization} if authorization is not None else {}
    request = RequestFactory().post(
        "/api/knn-search",
        data={"query": "Sabbath"},
        content_type="application/json",
        **headers,
    )
    with (
        override_settings(
            SEMANTIC_SEARCH_TABLE_VERSION="new",
            SEMANTIC_SEARCH_API_TOKEN=token_setting,
            GEMINI_API_KEY="test-key",
        ),
        patch("semantic_search.search.get_query_embedding", return_value=[0.1] * 1024),
        patch("semantic_search.search.Vector") as vector,
    ):
        vector.return_value.search_by_embedding.return_value = []
        response = KnnSearch.as_view()(request)
    return response, vector


@pytest.mark.parametrize(
    "authorization",
    [None, "Bearer wrong-token", "Basic dXNlcjpwYXNz", "Bearer "],
    ids=["no-header", "wrong-bearer", "non-bearer", "empty-bearer"],
)
def test_knn_search_rejects_bad_authorization(authorization):
    response, vector = _post(authorization, "secret-token")

    assert response.status_code == 401
    vector.return_value.search_by_embedding.assert_not_called()


def test_knn_search_accepts_correct_bearer_token():
    response, vector = _post("Bearer secret-token", "secret-token")

    assert response.status_code == 200
    vector.return_value.search_by_embedding.assert_called_once()


@pytest.mark.parametrize("token_setting", ["", None], ids=["empty-setting", "unset-setting"])
def test_knn_search_fails_closed_without_configured_token(token_setting):
    response, vector = _post("Bearer secret-token", token_setting)

    assert response.status_code == 401
    vector.return_value.search_by_embedding.assert_not_called()
