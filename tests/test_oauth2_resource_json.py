import json
import time
from unittest import TestCase, mock
from urllib.parse import parse_qs

import requests

from requests_oauthlib import OAuth2Session


class OAuth2ResourceJSONTest(TestCase):
    def setUp(self):
        self.token = {
            "token_type": "Bearer",
            "access_token": "old-access-token",
            "refresh_token": "refresh-token",
            "expires_at": time.time() - 60,
        }
        self.new_token = {
            "token_type": "Bearer",
            "access_token": "new-access-token",
            "expires_in": 3600,
        }

    def make_session(self, **kwargs):
        session = OAuth2Session("client", token=dict(self.token), **kwargs)
        session.trust_env = False
        self.requests = []

        def send(request, **options):
            self.requests.append((request, options))
            response = requests.Response()
            response.status_code = 200
            response.request = request
            response._content = json.dumps(self.new_token).encode("utf-8")
            return response

        session.send = send
        return session

    def test_automatic_refresh_does_not_include_resource_json(self):
        for payload in (
            {"account": {"note": "private resource data"}},
            [1, 2],
            "text",
            False,
            {},
            [],
        ):
            with self.subTest(payload=payload):
                updater = mock.Mock()
                session = self.make_session(
                    auto_refresh_url="https://issuer.example/refresh",
                    auto_refresh_kwargs={"audience": "resource-service"},
                    token_updater=updater,
                )

                session.post("https://resource.example/items", json=payload, timeout=9)

                self.assertEqual(len(self.requests), 2)
                refresh, refresh_options = self.requests[0]
                resource, resource_options = self.requests[1]
                self.assertEqual(refresh.url, "https://issuer.example/refresh")
                self.assertEqual(
                    parse_qs(refresh.body),
                    {
                        "grant_type": ["refresh_token"],
                        "refresh_token": ["refresh-token"],
                        "audience": ["resource-service"],
                    },
                )
                self.assertEqual(refresh_options["timeout"], 9)
                self.assertEqual(resource_options["timeout"], 9)
                self.assertEqual(resource.url, "https://resource.example/items")
                self.assertEqual(json.loads(resource.body), payload)
                self.assertEqual(resource.headers["Content-Type"], "application/json")
                self.assertEqual(
                    resource.headers["Authorization"], "Bearer new-access-token"
                )
                updater.assert_called_once_with(session.token)

    def test_explicit_refresh_parameters_remain_available(self):
        session = self.make_session(
            auto_refresh_url="https://issuer.example/refresh",
            auto_refresh_kwargs={"json": "provider-specific-value"},
            token_updater=mock.Mock(),
        )
        session.post("https://resource.example/items", json={"private": "resource-data"})
        refresh, _ = self.requests[0]
        resource, _ = self.requests[1]
        self.assertEqual(parse_qs(refresh.body)["json"], ["provider-specific-value"])
        self.assertEqual(json.loads(resource.body), {"private": "resource-data"})

    def test_json_without_automatic_refresh(self):
        for withhold_token in (False, True):
            with self.subTest(withhold_token=withhold_token):
                self.token["expires_at"] = time.time() + 3600
                session = self.make_session()
                session.post(
                    "https://resource.example/items",
                    json={"item": "value"},
                    withhold_token=withhold_token,
                )
                self.assertEqual(len(self.requests), 1)
                request, _ = self.requests[0]
                self.assertEqual(json.loads(request.body), {"item": "value"})
                self.assertEqual("Authorization" in request.headers, not withhold_token)
