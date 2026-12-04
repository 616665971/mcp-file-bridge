/**
 * Rewrite tool arguments before they reach an external MCP server.
 *
 * Only values that look like session files are touched; on stdio servers the
 * file already lives on the same filesystem, so callers pass an identity
 * `isLocalPath` there and skip this entirely.
 */
import { FileBridge } from "./bridge.js";

export interface RewriteOptions {
  sessionId: string;
  bridge: FileBridge;
  isLocalPath: (value: string) => boolean;
  sessionPrefix?: string;
}

export interface RewriteResult {
  args: Record<string, unknown>;
  changed: string[];
}

export function rewriteLocalPaths(
  args: Record<string, unknown>,
  options: RewriteOptions,
): RewriteResult {
  const prefix = options.sessionPrefix ?? "/";
  const changed: string[] = [];
  const result: Record<string, unknown> = { ...args };

  for (const [key, value] of Object.entries(args)) {
    if (typeof value !== "string" || !options.isLocalPath(value)) {
      continue;
    }
    const relPath = value.slice(value.startsWith(prefix) ? prefix.length : 0).replace(/^\/+/, "");
    try {
      result[key] = options.bridge.link(options.sessionId, relPath);
    } catch {
      // A path that does not resolve stays as it is: the tool should report the
      // problem, we must not silently swap in a different file.
      continue;
    }
    changed.push(key);
  }

  return { args: result, changed };
}
