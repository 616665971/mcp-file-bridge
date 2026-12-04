/**
 * Signed, expiring links to files that live behind a session scope.
 *
 * The algorithm is byte-for-byte identical to the Python package: HMAC-SHA256
 * over `${session}:${relPath}:${expires}`, hex encoded. A link minted by one
 * language verifies in the other.
 */
import { createHmac, timingSafeEqual } from "node:crypto";

export const DEFAULT_TTL_SECONDS = 1800;

export class HmacSigner {
  constructor(private readonly secret: string) {}

  sign(sessionId: string, relPath: string, expires: number): string {
    return createHmac("sha256", this.secret)
      .update(`${sessionId}:${relPath}:${expires}`)
      .digest("hex");
  }

  verify(
    sessionId: string,
    relPath: string,
    expires: number,
    signature: string,
    now: number = Math.floor(Date.now() / 1000),
  ): boolean {
    if (expires < now) {
      return false;
    }
    const expected = Buffer.from(this.sign(sessionId, relPath, expires), "hex");
    // Validate the hex shape first: Buffer.from ignores trailing nibbles, so
    // "abc…f0" (65 chars) would decode to the same 32 bytes as "abc…f".
    if (!/^[0-9a-f]{64}$/i.test(signature)) {
      return false;
    }
    const actual = Buffer.from(signature, "hex");
    return timingSafeEqual(expected, actual);
  }
}

export function defaultExpiry(
  ttl: number = DEFAULT_TTL_SECONDS,
  now: number = Math.floor(Date.now() / 1000),
): number {
  return now + ttl;
}
