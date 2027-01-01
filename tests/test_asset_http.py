"""Verify native HTTP conditional and partial asset responses."""
import http.client
import subprocess
from test_e2e import BIN, clean_env, wait_port, API_KEY


def test_static_etag_head_and_range(tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    payload = b"0123456789\x00\xff"
    (static / "blob.bin").write_bytes(payload)
    with subprocess.Popen(
        [str(BIN.resolve()), "serve", "--port", "0", "--host", "127.0.0.1",
         "--db", str(tmp_path / "db.sqlite"), "--static-dir", str(static)],
        cwd=tmp_path, env=clean_env(TRANSFUSION_API_KEY=API_KEY),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as proc:
        try:
            port = wait_port(proc)
            def request(method="GET", **headers):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request(method, "/static/blob.bin", headers=headers)
                    res = conn.getresponse()
                    return res.status, dict(res.getheaders()), res.read()
                finally:
                    conn.close()
            status, headers, data = request()
            assert (status, data) == (200, payload)
            etag = headers["ETag"]
            assert request(**{"If-None-Match": etag})[0] == 304
            status, h, data = request("HEAD")
            assert (status, h["Content-Length"], data) == (200, str(len(payload)), b"")
            status, h, data = request(Range="bytes=2-4")
            assert (status, h["Content-Range"], data) == (206, "bytes 2-4/12", b"234")
            assert request(Range="bytes=-2")[2] == b"\x00\xff"
            assert request(Range="bytes=12-")[0] == 416
            assert request(Range="bytes=1-2", **{"If-Range": '"stale"'})[2] == payload
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def test_collectstatic_fingerprints_without_mutating_source(tmp_path):
    import hashlib
    import json
    source = tmp_path / "src-assets"
    source.mkdir()
    (source / "css").mkdir()
    body = b"body{color:red}"
    (source / "css" / "site.css").write_bytes(body)
    output = tmp_path / "collected"
    args = [str(BIN.resolve()), "collectstatic", "--static-dir", str(source), "--out", str(output)]
    subprocess.run(args, cwd=tmp_path, env=clean_env(), check=True, capture_output=True, timeout=10)
    manifest = json.loads((output / "static-manifest.json").read_text())
    fingerprint = manifest["assets"]["css/site.css"]
    assert fingerprint == f"__tf_hashed/{hashlib.sha256(body).hexdigest()}/css/site.css"
    assert (output / fingerprint).read_bytes() == body
    assert (output / "css/site.css").read_bytes() == body
    assert (source / "css/site.css").read_bytes() == body
    assert subprocess.run(args, cwd=tmp_path, env=clean_env(), capture_output=True).returncode != 0
