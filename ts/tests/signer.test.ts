import assert from "node:assert/strict";
import { test } from "node:test";

import { HmacSigner, defaultExpiry } from "../src/signer.js";

test("signature matches the Python implementation byte for byte", () => {
  // Vector produced by: hmac.new(b"secret", b"s1:a.txt:1700000000", sha256).hexdigest()
  const signer = new HmacSigner("secret");
  assert.equal(
    signer.sign("s1", "a.txt", 1_700_000_000),
    "36ad93bb0e5307d94465046c8349618f55db74e5416ad47704a25fe9d71e5d0a",
  );
});

test("verify accepts a valid signature and rejects tampering", () => {
  const signer = new HmacSigner("secret");
  const expires = defaultExpiry(60, 1_700_000_000);
  const signature = signer.sign("s1", "a.txt", expires);

  assert.equal(signer.verify("s1", "a.txt", expires, signature, 1_700_000_000), true);
  assert.equal(signer.verify("s2", "a.txt", expires, signature, 1_700_000_000), false);
  assert.equal(signer.verify("s1", "b.txt", expires, signature, 1_700_000_000), false);
  assert.equal(signer.verify("s1", "a.txt", expires, signature + "0", 1_700_000_000), false);
  assert.equal(signer.verify("s1", "a.txt", expires, "not-hex", 1_700_000_000), false);
});

test("expired signatures are rejected", () => {
  const signer = new HmacSigner("secret");
  const expires = defaultExpiry(-1, 1_700_000_000);
  const signature = signer.sign("s1", "a.txt", expires);

  assert.equal(signer.verify("s1", "a.txt", expires, signature, 1_700_000_000), false);
});
