"""S3 presigning: check the signature against AWS's published example, then scope."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from mcp_file_bridge import FileAccessError, S3Bridge, S3FileStore, S3Settings

# https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-query-string-authentication.html
AWS_DOC_URL = (
    "https://examplebucket.s3.amazonaws.com/test.txt"
    "?X-Amz-Algorithm=AWS4-HMAC-SHA256"
    "&X-Amz-Credential=AKIAIOSFODNN7EXAMPLE%2F20130524%2Fus-east-1%2Fs3%2Faws4_request"
    "&X-Amz-Date=20130524T000000Z"
    "&X-Amz-Expires=86400"
    "&X-Amz-SignedHeaders=host"
    "&X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"
)
FROZEN = datetime(2013, 5, 24, tzinfo=timezone.utc)


def _settings(**overrides) -> S3Settings:
    base = {
        "bucket": "examplebucket",
        "access_key": "AKIAIOSFODNN7EXAMPLE",
        "secret_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "region": "us-east-1",
        "endpoint_url": "https://examplebucket.s3.amazonaws.com",
        "addressing": "virtual",
    }
    return S3Settings(**{**base, **overrides})


def test_matches_the_aws_documented_signature():
    store = S3FileStore(_settings())
    assert store.presign("test.txt", ttl=86400, now=FROZEN) == AWS_DOC_URL


def test_virtual_host_uses_region_when_no_endpoint_is_given():
    store = S3FileStore(_settings(endpoint_url="", addressing="virtual"))
    url = store.presign("a/b.txt", ttl=60, now=FROZEN)
    assert url.startswith("https://examplebucket.s3.us-east-1.amazonaws.com/a/b.txt?")
    assert "X-Amz-Expires=60" in url


def test_path_addressing_puts_the_bucket_in_the_uri():
    store = S3FileStore(_settings(endpoint_url="http://127.0.0.1:9000", addressing="path"))
    url = store.presign("uploads/a b.txt", ttl=60, now=FROZEN)
    assert url.startswith("http://127.0.0.1:9000/examplebucket/uploads/a%20b.txt?")


def test_object_key_is_scoped_by_session_prefix():
    store = S3FileStore(_settings(key_prefix="tenants/42"))
    assert store.object_key("s1", "/uploads/a.npz") == "tenants/42/s1/uploads/a.npz"


@pytest.mark.parametrize(
    "session_id, rel_path", [("s1", "../other/a.npz"), ("s1", ""), ("", "a.npz"), ("a/b", "a.npz")]
)
def test_object_key_refuses_escapes(session_id, rel_path):
    store = S3FileStore(_settings())
    with pytest.raises(FileAccessError):
        store.object_key(session_id, rel_path)


@pytest.mark.parametrize("ttl", [0, -1, 604801])
def test_ttl_out_of_s3_range_is_rejected(ttl):
    store = S3FileStore(_settings())
    with pytest.raises(ValueError):
        store.presign("a.txt", ttl=ttl, now=FROZEN)


def test_bridge_signs_the_scoped_key_and_honours_exists():
    store = S3FileStore(_settings())
    bridge = S3Bridge(store=store, ttl=300)
    url = bridge.link("s1", "uploads/a.npz")
    assert "/uploads/a.npz?" in url and "X-Amz-Expires=300" in url

    missing = S3Bridge(store=store, exists=lambda session_id, rel_path: False)
    with pytest.raises(FileAccessError):
        missing.link("s1", "uploads/a.npz")
