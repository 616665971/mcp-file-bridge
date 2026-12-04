import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { FileAccessError, FileBridge } from "../src/bridge.js";
import { HmacSigner } from "../src/signer.js";
import { rewriteLocalPaths } from "../src/rewrite.js";

function makeBridge() {
  const root = mkdtempSync(join(tmpdir(), "mfb-"));
  mkdirSync(join(root, "s1", "uploads"), { recursive: true });
  writeFileSync(join(root, "s1", "uploads", "data.npz"), "payload");
  writeFileSync(join(root, "secret.txt"), "outside");

  const bridge = new FileBridge({
    rootFor: (sid) => join(root, sid),
    signer: new HmacSigner("secret"),
    baseUrl: "http://platform:8000/",
    ttl: 60,
  });
  return { bridge, root };
}

test("link carries the scope, the expiry and a signature", () => {
  const { bridge } = makeBridge();
  const url = new URL(bridge.link("s1", "uploads/data.npz"));

  assert.equal(url.origin, "http://platform:8000");
  assert.equal(url.pathname, "/mcp-files/uploads/data.npz");
  assert.equal(url.searchParams.get("session"), "s1");
  assert.ok(Number(url.searchParams.get("expires")) > 0);
  assert.match(url.searchParams.get("sig") ?? "", /^[0-9a-f]{64}$/);
});

test("a path that escapes the session root is refused", () => {
  const { bridge } = makeBridge();

  assert.throws(() => bridge.link("s1", "../secret.txt"), FileAccessError);
  assert.throws(() => bridge.link("s1", "../../etc/passwd"), FileAccessError);
});

test("a missing file is refused instead of signed", () => {
  const { bridge } = makeBridge();

  assert.throws(() => bridge.link("s1", "uploads/nope.npz"), FileAccessError);
});

test("rewrite swaps only real session files", () => {
  const { bridge } = makeBridge();
  const { args, changed } = rewriteLocalPaths(
    { input_path: "/files/uploads/data.npz", city: "Xi'an", count: 3 },
    { sessionId: "s1", bridge, isLocalPath: (v) => v.startsWith("/files/"), sessionPrefix: "/files/" },
  );

  assert.deepEqual(changed, ["input_path"]);
  assert.ok(String(args.input_path).startsWith("http://platform:8000/mcp-files/uploads/data.npz?session=s1"));
  assert.equal(args.city, "Xi'an");
  assert.equal(args.count, 3);
});

test("a missing file is left untouched", () => {
  const { bridge } = makeBridge();
  const { args, changed } = rewriteLocalPaths(
    { input_path: "/files/uploads/nope.npz" },
    { sessionId: "s1", bridge, isLocalPath: (v) => v.startsWith("/files/"), sessionPrefix: "/files/" },
  );

  assert.deepEqual(changed, []);
  assert.equal(args.input_path, "/files/uploads/nope.npz");
});
