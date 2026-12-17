/**
 * Law7 MCP Server - HTTP/SSE application
 *
 * Builds the Express application behind the HTTP entry point
 * (`src/http-server.ts`) without listening, so tests can drive it on an
 * ephemeral port.
 *
 * Safe by default: it binds to 127.0.0.1, checks the Host header of every
 * request (a DNS-rebinding page can otherwise reach a local server), and does
 * not offer `fetch-and-ingest`. Any other address must be asked for with HOST
 * and then needs ALLOWED_HOSTS and HTTP_AUTH_TOKEN too.
 */

import { createHash, timingSafeEqual } from 'node:crypto';
import type { Express, NextFunction, Request, RequestHandler, Response } from 'express';
import { createServer } from './server.js';
import { SSEServerTransport } from '@modelcontextprotocol/sdk/server/sse.js';
import { createMcpExpressApp } from '@modelcontextprotocol/sdk/server/express.js';
import { config } from './config.js';

/** Address the listener binds to when HOST is not set. */
export const DEFAULT_HOST = '127.0.0.1';

/** Port the listener uses when PORT is not set. */
export const DEFAULT_PORT = 3000;

/** HOST values that are reachable only from this machine. */
const LOOPBACK_BIND_HOSTS = ['127.0.0.1', 'localhost', '::1'];

/**
 * Host header names accepted on a loopback bind when ALLOWED_HOSTS is not set:
 * the same list as the SDK's `localhostHostValidation()`.
 */
const LOOPBACK_HOST_NAMES = ['localhost', '127.0.0.1', '[::1]'];

/** Resolved settings of the HTTP transport. */
export interface HttpConfig {
  /** Address the listener binds to. */
  host: string;
  /** TCP port; 0 picks a free one. */
  port: number;
  /**
   * Host header names (without port, IPv6 in brackets) a request may carry;
   * any other Host is answered 403.
   */
  allowedHosts: string[];
  /** When set, every request except `GET /health` needs `Authorization: Bearer <token>`. */
  authToken?: string;
  /** Register `fetch-and-ingest` on the HTTP transport. */
  includeIngest: boolean;
}

/** The environment asks for an HTTP transport the server refuses to start. */
export class HttpConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'HttpConfigError';
  }
}

/** True when the bind address is reachable only from this machine. */
export function isLoopbackHost(host: string): boolean {
  return LOOPBACK_BIND_HOSTS.includes(host.toLowerCase());
}

/** A trimmed value, or undefined when the variable is unset or blank. */
function nonBlank(value: string | undefined): string | undefined {
  const trimmed = value?.trim();
  return trimmed ? trimmed : undefined;
}

function parsePort(value: string | undefined): number {
  const raw = nonBlank(value);
  if (raw === undefined) {
    return DEFAULT_PORT;
  }
  const port = /^\d+$/.test(raw) ? Number(raw) : NaN;
  if (!Number.isInteger(port) || port > 65535) {
    throw new HttpConfigError(`PORT must be a whole number from 0 to 65535, got "${raw}".`);
  }
  return port;
}

/**
 * Parse ALLOWED_HOSTS: comma-separated Host header names. The SDK compares the
 * Host header's hostname (port ignored, lower case, IPv6 in brackets), so an
 * entry with a port or a path could never match and is refused here.
 */
function parseAllowedHosts(value: string | undefined): string[] | undefined {
  const entries = (value ?? '')
    .split(',')
    .map((entry) => entry.trim().toLowerCase())
    .filter((entry) => entry.length > 0);
  if (entries.length === 0) {
    return undefined;
  }
  for (const entry of entries) {
    let hostname: string | undefined;
    try {
      hostname = new URL(`http://${entry}`).hostname;
    } catch {
      hostname = undefined;
    }
    if (hostname !== entry) {
      throw new HttpConfigError(
        `ALLOWED_HOSTS entry "${entry}" is not a bare host name. List host names ` +
          'without a port or path, IPv6 addresses in brackets, for example "law7.example.org,[::1]".'
      );
    }
  }
  return entries;
}

/**
 * Read the HTTP transport settings from the environment.
 *
 * HOST defaults to 127.0.0.1. A HOST that is not loopback makes the server
 * reachable from other machines, so it is accepted only together with
 * ALLOWED_HOSTS and HTTP_AUTH_TOKEN. A name in ALLOWED_HOSTS other than
 * localhost, 127.0.0.1 or [::1] also requires HTTP_AUTH_TOKEN, whatever HOST
 * is. HTTP_AUTH_TOKEN is trimmed and must not contain whitespace. Any
 * violation throws HttpConfigError.
 */
export function resolveHttpConfig(env: NodeJS.ProcessEnv = process.env): HttpConfig {
  const host = nonBlank(env.HOST) ?? DEFAULT_HOST;
  const port = parsePort(env.PORT);
  const allowedHosts = parseAllowedHosts(env.ALLOWED_HOSTS);
  const authToken = nonBlank(env.HTTP_AUTH_TOKEN);
  const includeIngest = env.HTTP_ENABLE_INGEST === '1';

  // A token with whitespace inside could never match `Bearer <token>`, so
  // every request would get 401; refuse it instead of starting a dead server.
  if (authToken && /\s/.test(authToken)) {
    throw new HttpConfigError(
      'HTTP_AUTH_TOKEN contains whitespace, so no Authorization header could ever match it. ' +
        'Use a token without spaces, tabs or line breaks, for example the output of `openssl rand -hex 32`.'
    );
  }

  if (!isLoopbackHost(host)) {
    const missing: string[] = [];
    if (!allowedHosts) {
      missing.push('ALLOWED_HOSTS');
    }
    if (!authToken) {
      missing.push('HTTP_AUTH_TOKEN');
    }
    if (missing.length > 0) {
      throw new HttpConfigError(
        `HOST=${host} is not a loopback address, so the server would be reachable from other ` +
          `machines. Set ${missing.join(' and ')} as well, or unset HOST to bind to ${DEFAULT_HOST}. ` +
          'See docs/SETUP.md, "HTTP transport (optional)".'
      );
    }
  }

  // A public name in ALLOWED_HOSTS means requests arrive from other machines
  // (typically through a reverse proxy on this machine), even when HOST is
  // loopback, so the token is required there too.
  const publicNames = (allowedHosts ?? []).filter((name) => !LOOPBACK_HOST_NAMES.includes(name));
  if (publicNames.length > 0 && !authToken) {
    throw new HttpConfigError(
      `ALLOWED_HOSTS lists ${publicNames.join(', ')}, which is not a loopback name, so requests ` +
        'can come from other machines (for example through a reverse proxy). Set HTTP_AUTH_TOKEN ' +
        'as well, or list only localhost, 127.0.0.1 and [::1]. ' +
        'See docs/SETUP.md, "HTTP transport (optional)".'
    );
  }

  return {
    host,
    port,
    allowedHosts: allowedHosts ?? [...LOOPBACK_HOST_NAMES],
    authToken,
    includeIngest,
  };
}

/**
 * Require `Authorization: Bearer <token>` on every request except `GET /health`.
 *
 * Both sides are hashed with SHA-256 before `timingSafeEqual`, so the buffers
 * always have equal length and neither the content nor the length of the token
 * leaks through timing. A failure is a bare 401 with no detail.
 */
export function bearerAuth(token: string): RequestHandler {
  const expected = createHash('sha256').update(token, 'utf8').digest();
  return (req: Request, res: Response, next: NextFunction) => {
    if (req.method === 'GET' && req.path === '/health') {
      next();
      return;
    }
    const header = req.headers.authorization;
    const match = typeof header === 'string' ? /^Bearer +(\S+) *$/i.exec(header) : null;
    const given = createHash('sha256').update(match ? match[1] : '', 'utf8').digest();
    if (match && timingSafeEqual(given, expected)) {
      next();
      return;
    }
    res.status(401).set('WWW-Authenticate', 'Bearer').end();
  };
}

/** The Express app plus what its owner needs to shut it down. */
export interface HttpApp {
  app: Express;
  /** Active SSE transports by session ID. */
  transports: Map<string, SSEServerTransport>;
  /** Close every active SSE transport. */
  closeAllTransports: () => Promise<void>;
}

/**
 * Build the Express app for the MCP HTTP/SSE transport. It does not listen.
 */
export function createHttpApp(httpConfig: HttpConfig): HttpApp {
  // An explicit allowedHosts list makes the SDK check the Host header of every
  // request, whatever the bind address (without it, host '0.0.0.0' only warns).
  const app = createMcpExpressApp({
    host: httpConfig.host,
    allowedHosts: httpConfig.allowedHosts,
  });

  if (httpConfig.authToken) {
    app.use(bearerAuth(httpConfig.authToken));
  }

  // Store active transports by session ID
  const transports = new Map<string, SSEServerTransport>();

  // MCP SSE endpoint - GET for establishing SSE stream
  app.get('/sse', async (req: Request, res: Response) => {
    console.error('[HTTP] Received SSE connection request');

    const streamHost = req.headers.host;
    if (!streamHost) {
      // Unreachable: the Host validation above already refused it.
      res.status(403).end();
      return;
    }

    let sessionId: string | undefined;
    try {
      // Create SSE transport with POST endpoint. Its own DNS-rebinding check
      // pins the session to the exact Host the stream was opened with, so a
      // POST to this session under any other Host is refused with 403.
      const transport = new SSEServerTransport('/messages', res, {
        enableDnsRebindingProtection: true,
        allowedHosts: [streamHost],
      });
      const id = transport.sessionId;
      sessionId = id;

      // Store transport for later message handling
      transports.set(id, transport);

      // Clean up transport on close
      transport.onclose = () => {
        console.error(`[HTTP] SSE transport closed for session ${id}`);
        transports.delete(id);
      };

      // Create and connect MCP server to this transport
      const server = createServer({ includeIngest: httpConfig.includeIngest });
      await server.connect(transport);

      console.error(`[HTTP] SSE stream established for session ${id}`);
    } catch (error) {
      console.error('[HTTP] Error establishing SSE stream:', error);
      // If connect() failed before the transport started, its close handler
      // never fires, so drop the session here or the map keeps it forever.
      if (sessionId !== undefined) {
        transports.delete(sessionId);
      }
      if (!res.headersSent) {
        res.statusCode = 500;
        res.end('Error establishing SSE stream');
      }
    }
  });

  // MCP messages endpoint - POST for client messages
  app.post('/messages', async (req: Request, res: Response) => {
    const sessionId = req.query.sessionId as string;

    if (!sessionId) {
      console.error('[HTTP] No session ID provided');
      res.statusCode = 400;
      res.json({ error: 'Missing sessionId parameter' });
      return;
    }

    const transport = transports.get(sessionId);
    if (!transport) {
      console.error(`[HTTP] No active transport for session ${sessionId}`);
      res.statusCode = 404;
      res.json({ error: 'Session not found' });
      return;
    }

    try {
      await transport.handlePostMessage(req, res, req.body);
    } catch (error) {
      console.error('[HTTP] Error handling message:', error);
      if (!res.headersSent) {
        res.statusCode = 500;
        res.json({ error: 'Error handling message' });
      }
    }
  });

  // Health check endpoint
  app.get('/health', (_req: Request, res: Response) => {
    res.json({
      name: config.server.name,
      version: config.server.version,
      status: 'healthy',
      activeSessions: transports.size,
    });
  });

  async function closeAllTransports(): Promise<void> {
    for (const [sessionId, transport] of transports.entries()) {
      try {
        console.error(`[HTTP] Closing transport for session ${sessionId}`);
        await transport.close();
      } catch (error) {
        console.error(`[HTTP] Error closing transport for session ${sessionId}:`, error);
      }
    }
    transports.clear();
  }

  return { app, transports, closeAllTransports };
}
