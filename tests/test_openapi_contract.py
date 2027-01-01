"""The offline contract describes responses for every exported operation."""
import json
import re
import subprocess
from test_e2e import BIN, clean_env


def test_openapi_operations_have_responses_and_schema_refs():
    doc = json.loads(subprocess.check_output([str(BIN.resolve()), "schema", "openapi"], env=clean_env()))
    assert doc["info"]["version"] == "0.3.0-alpha"
    for path, methods in doc["paths"].items():
        for method, operation in methods.items():
            if method not in {"get", "post", "patch", "delete", "head", "put"}:
                continue
            responses = operation["responses"]
            assert any(code.startswith("2") for code in responses), (method, path)
            assert all(response["description"] for response in responses.values())
            for param in re.findall(r"\{([^}]+)\}", path):
                assert any(p["name"] == param and p["in"] == "path" and p["required"]
                           for p in operation["parameters"])
            for response in responses.values():
                for media in response.get("content", {}).values():
                    assert "schema" in media
    for name in ("Project", "Item", "Error", "GraphQLResponse", "McpResponse"):
        assert name in doc["components"]["schemas"]
    for reference in re.findall(r'"\$ref":\s*"#/components/schemas/([^"]+)"', json.dumps(doc)):
        assert reference in doc["components"]["schemas"]
