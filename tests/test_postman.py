from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
COLLECTION_PATH = ROOT / "postman" / "workflow-intake.postman_collection.json"
ENVIRONMENT_PATH = ROOT / "postman" / "workflow-intake.local.postman_environment.json"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def request_map() -> dict[str, dict[str, Any]]:
    collection = load_json(COLLECTION_PATH)
    return {item["name"]: item for item in collection["item"]}


def test_collection_and_environment_are_valid_json_objects() -> None:
    collection = load_json(COLLECTION_PATH)
    environment = load_json(ENVIRONMENT_PATH)

    assert collection["info"]["schema"].endswith("/v2.1.0/collection.json")
    assert collection["item"]
    assert environment["_postman_variable_scope"] == "environment"


def test_environment_contains_only_non_secret_loopback_base_url() -> None:
    environment = load_json(ENVIRONMENT_PATH)

    assert environment["values"] == [
        {
            "key": "baseUrl",
            "value": "http://127.0.0.1:8000",
            "type": "default",
            "enabled": True,
        }
    ]
    serialized = json.dumps(environment).lower()
    for prohibited in ("token", "password", "secret", "api_key", "authorization"):
        assert prohibited not in serialized


def test_required_requests_methods_paths_and_assertions_exist() -> None:
    items = request_map()
    expected = {
        "Health": ("GET", "/health", "status(200)"),
        "Validate valid single record": (
            "POST",
            "/workflow-items/validate",
            "status(200)",
        ),
        "Reject invalid boolean": (
            "POST",
            "/workflow-items/validate",
            "status(422)",
        ),
        "Reject missing required field": (
            "POST",
            "/workflow-items/validate",
            "status(422)",
        ),
        "Reject batch missing duplicate target": (
            "POST",
            "/workflow-items/batch-validate",
            "status(422)",
        ),
        "Reject unknown source once and retain review record": (
            "POST",
            "/workflow-items/validate",
            "status(422)",
        ),
        "Validate forward-reference batch": (
            "POST",
            "/workflow-items/batch-validate",
            "status(200)",
        ),
    }

    assert set(items) == set(expected)
    for name, (method, path, expected_assertion) in expected.items():
        item = items[name]
        request = item["request"]
        assert request["method"] == method
        assert request["url"]["raw"] == f"{{{{baseUrl}}}}{path}"
        scripts = "\n".join(
            line
            for event in item["event"]
            if event["listen"] == "test"
            for line in event["script"]["exec"]
        )
        assert expected_assertion in scripts
        assert "pm.response.json()" in scripts


def test_json_request_bodies_parse_and_cover_required_failures() -> None:
    items = request_map()
    parsed_bodies: dict[str, dict[str, Any]] = {}

    for name, item in items.items():
        request = item["request"]
        if request["method"] == "POST":
            assert request["header"] == [
                {
                    "key": "Content-Type",
                    "value": "application/json",
                    "type": "text",
                }
            ]
            parsed_bodies[name] = json.loads(request["body"]["raw"])

    assert parsed_bodies["Reject invalid boolean"]["missing_info_flag"] == "sometimes"
    assert "description" not in parsed_bodies["Reject missing required field"]
    assert (
        parsed_bodies["Reject batch missing duplicate target"]["items"][0]["duplicate_of"]
        == "WF-999"
    )
    assert parsed_bodies["Reject unknown source once and retain review record"]["source"] == "fax"
    forward_items = parsed_bodies["Validate forward-reference batch"]["items"]
    assert forward_items[0]["duplicate_of"] == forward_items[1]["item_id"]


def test_collection_has_no_auth_or_external_target() -> None:
    collection = load_json(COLLECTION_PATH)
    serialized = json.dumps(collection)

    assert '"auth"' not in serialized
    assert "https://" not in serialized.replace(
        "https://schema.getpostman.com/json/collection/v2.1.0/collection.json", ""
    )
    assert "localhost" not in serialized
    assert "{{baseUrl}}" in serialized
