/**
 * Session-scoped file resolution plus link minting.
 *
 * A bridge only knows how to turn a session id into a directory; where files
 * really live (a volume, S3, a database blob store) stays the caller's problem.
 */
import { statSync } from "node:fs";
import { isAbsolute, relative, resolve } from "node:path";

import { DEFAULT_TTL_SECONDS, HmacSigner, defaultExpiry } from "./signer.js";

export class FileAccessError extends Error {}

export interface FileBridgeOptions {
  rootFor: (sessionId: string) => string;
  signer: HmacSigner;
  baseUrl: string;
  ttl?: number;
  routePrefix?: string;
}

/** RFC 3986 percent-encoding, matching Python's `urllib.parse.quote(s, safe="/")`. */
function quotePath(value: string): string {
  return encodeURIComponent(value).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);
}

export class FileBridge {
  private readonly rootFor: (sessionId: string) => string;
  private readonly signer: HmacSigner;
  private readonly baseUrl: string;
  private readonly ttl: number;
  readonly routePrefix: string;

  constructor(options: FileBridgeOptions) {
    this.rootFor = options.rootFor;
    this.signer = options.signer;
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    this.ttl = options.ttl ?? DEFAULT_TTL_SECONDS;
    this.routePrefix = `/${(options.routePrefix ?? "mcp-files").replace(/^\/+|\/+$/g, "")}`;
  }

  /** Resolve `relPath` inside the session root, refusing to escape it. */
  resolve(sessionId: string, relPath: string): string {
    const root = resolve(this.rootFor(sessionId));
    const candidate = resolve(root, relPath);
    const rel = relative(root, candidate);
    if (rel === "" || rel.startsWith("..") || isAbsolute(rel)) {
      throw new FileAccessError(`path escapes session scope: ${relPath}`);
    }
    let stat;
    try {
      stat = statSync(candidate);
    } catch {
      throw new FileAccessError(`not a file: ${relPath}`);
    }
    if (!stat.isFile()) {
      throw new FileAccessError(`not a file: ${relPath}`);
    }
    return candidate;
  }

  /** Return an expiring URL for `relPath` (validated before signing). */
  link(sessionId: string, relPath: string, ttl?: number): string {
    this.resolve(sessionId, relPath);
    const expires = defaultExpiry(ttl ?? this.ttl);
    const signature = this.signer.sign(sessionId, relPath, expires);
    return (
      `${this.baseUrl}${this.routePrefix}/${quotePath(relPath).replace(/%2F/g, "/")}` +
      `?session=${encodeURIComponent(sessionId)}&expires=${expires}&sig=${signature}`
    );
  }
}
