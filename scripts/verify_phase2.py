"""Validate Phase 2 workflows through real HTTP. Uses a new local test account."""

import os
import re
import ssl
from uuid import uuid4

import httpx
from benchmark import require


def run(client):
    def call(method, path, status=200, token=None, body=None, extra=None):
        headers = {"X-Request-ID": uuid4().hex, **(extra or {})}
        if token:
            headers["Authorization"] = "Bearer " + token
        response = client.request(method, path, json=body, headers=headers)
        require(
            response.status_code == status, f"{path}: {response.status_code}, expected {status}"
        )
        echoed = response.headers.get("X-Request-ID", "")
        if os.getenv("CINEMATCH_EDGE_IDS") == "1":
            require(re.fullmatch("[a-f0-9]{32}", echoed), "Missing generated edge request ID")
        else:
            require(echoed == headers["X-Request-ID"], "Lost request ID")
        if status >= 400:
            require(response.json()["requestId"] == echoed, "Error correlation mismatch")
        return response

    credentials = {"email": f"phase2-{uuid4().hex}@example.invalid", "password": uuid4().hex}
    call("POST", "/auth/register", 202, body={**credentials, "displayName": "Phase 2 test"})
    token = call("POST", "/auth/login", body=credentials).json()["accessToken"]
    require(call("GET", "/auth/me", token=token).json()["role"] == "USER", "Incorrect role")
    call("GET", "/movies?language=en&sort=popular&limit=3")
    call("GET", "/movies?after=0&limit=3")
    call("GET", "/movies/0")
    call("POST", "/recommendations/similar", body={"canonicalId": 0, "limit": 6})
    version = "cinematch-08-ecc3331475380f9d"

    def predict(cache):
        result = call("POST", "/recommendations/me", token=token, body={"limit": 6})
        require(result.headers.get("X-Cache") == cache, "Unexpected cache outcome")
        detail = result.json()
        require(detail["version"] == version, "Unexpected model")
        for i, row in enumerate(detail["items"], 1):
            require(row["rank"] == i and row["title"], "Bad enrichment or order")
        return detail["items"]

    require(all(row["strategy"] == "popular" for row in predict("MISS")), "No fallback")
    predict("HIT")
    call("PUT", "/users/me/preferences", token=token, body={"languages": ["en"], "genres": []})
    require(
        all(row["strategy"] == "filtered_popular" for row in predict("MISS")),
        "Wrong preference strategy",
    )
    call("PUT", "/movies/0/rating", 204, token=token, body={"value": 4.5})
    require(all(row["canonicalId"] != 0 for row in predict("MISS")), "Rated seed returned")
    for i in range(1, 9):
        call("PUT", f"/movies/{i}/rating", 204, token=token, body={"value": 4})
    require(all(row["canonicalId"] >= 9 for row in predict("MISS")), "Consumed movie returned")
    call(
        "PUT",
        "/movies/1/review",
        204,
        token=token,
        body={"content": "Temporary verification review."},
    )
    call("POST", "/users/me/watchlists", 201, token=token, body={"name": "Smoke"})
    call("PUT", "/users/me/favorites/1", 204, token=token)
    csrf = {"X-CineMatch": "1", "Origin": os.getenv("UI_ORIGIN", "http://localhost:5173")}
    call("POST", "/auth/refresh", 403)
    rotated = call("POST", "/auth/refresh", extra=csrf).json()["accessToken"]
    call("POST", "/auth/logout", 204, token=rotated)
    call("GET", "/auth/me", 401, token=rotated)
    token = call("POST", "/auth/login", body=credentials).json()["accessToken"]
    call("DELETE", "/users/me", 204, token=token)
    print(
        "Registration, ownership, catalogue, ratings, empty/sparse/full history, cache, refresh and logout passed"
    )


if __name__ == "__main__":
    ca = os.getenv("CINEMATCH_CA")
    verify = ssl.create_default_context(cafile=ca) if ca else True
    with httpx.Client(
        base_url=os.environ["VITE_API_BASE_URL"], timeout=15, trust_env=False, verify=verify
    ) as api:
        run(api)
