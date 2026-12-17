/**
 * Tests for the HTTP/SSE transport (`src/http-app.ts`).
 *
 * The app is started on an ephemeral port on 127.0.0.1 and driven over real
 * HTTP. Nothing here touches a database or spawns a process: the database
 * modules and `child_process.spawn` are mocked.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { SSEClientTransport } from '@modelcontextprotocol/sdk/client/sse.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';

vi.mock('../db/postgres.js', () => ({
  query: vi.fn().mockResolvedValue([]),
  getDocumentByEoNumber: vi.fn(),
  getDocumentCount: vi.fn().mockResolvedValue(0),
  getCountryIdFromCode: vi.fn().mockResolvedValue(null),
  searchDocuments: vi.fn().mockResolvedValue([]),
}));

vi.mock('../db/qdrant.js', () => ({
  getPointCount: vi.fn().mockResolvedValue(0),
}));

vi.mock('../db/consolidation_queries.js', () => ({
  getCurrentArticleVersion: vi.fn(),
  getArticleVersionOnDate: vi.fn(),
  getAmendmentChain: vi.fn(),
  getAmendmentApplications: vi.fn(),
  getAmendmentApplicationCount: vi.fn().mockResolvedValue(0),
  getAppliedArticleActNumbers: vi.fn().mockResolvedValue(new Set()),
  getCodeStructure: vi.fn(),
  listConsolidatedCodes: vi.fn().mockResolvedValue([]),
}));

// fetch-and-ingest spawns `uv run python ...`; a test must never do that. The
// fake process fails at once, so a call that does reach it ends quickly.
vi.mock('child_process', async (importOriginal) => {
  const { EventEmitter } = await import('node:events');
  const actual = await importOriginal<typeof import('child_process')>();
  const spawn = vi.fn(() => {
    const proc = Object.assign(new EventEmitter(), {
      stdout: new EventEmitter(),
      stderr: new EventEmitter(),
      kill: vi.fn(),
    });
    setImmediate(() => proc.emit('close', 1));
    return proc;
  });
  return { ...actual, spawn, default: { ...actual, spawn } };
});

import { spawn } from 'child_process';
import { createHttpApp, resolveHttpConfig } from '../http-app.js';
import type { HttpConfig } from '../http-app.js';
import { createServer } from '../server.js';

const TOKEN = 'test-token-0123456789abcdef';

interface Running {
  server: http.Server;
  closeAllTransports: () => Promise<void>;
}

const running: Running[] = [];
const clients: Client[] = [];

/** Start the app on an ephemeral port on 127.0.0.1 and return the port. */
async function start(httpConfig: HttpConfig): Promise<number> {
  return (await startApp(httpConfig)).port;
}

/** Like `start`, but also return the app's map of active SSE sessions. */
async function startApp(
  httpConfig: HttpConfig
): Promise<{ port: number; transports: Map<string, unknown> }> {
  const { app, closeAllTransports, transports } = createHttpApp(httpConfig);
  const server = await new Promise<http.Server>((resolve, reject) => {
    const s = app.listen(0, '127.0.0.1', () => resolve(s));
    s.on('error', reject);
  });
  running.push({ server, closeAllTransports });
  return { port: (server.address() as AddressInfo).port, transports };
}

afterEach(async () => {
  vi.restoreAllMocks();
  for (const client of clients.splice(0)) {
    await client.close().catch(() => undefined);
  }
  for (const { server, closeAllTransports } of running.splice(0)) {
    await closeAllTransports();
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

interface RawResponse {
  status: number;
  headers: http.IncomingHttpHeaders;
  body: string;
}

/**
 * Send one raw HTTP request, so the Host header can be set freely. An SSE
 * response is not read to the end: its status and first chunk are returned
 * and the connection is closed.
 */
function rawRequest(
  port: number,
  options: { method?: string; path: string; headers?: Record<string, string>; body?: string }
): Promise<RawResponse> {
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        host: '127.0.0.1',
        port,
        method: options.method ?? 'GET',
        path: options.path,
        headers: options.headers,
      },
      (res) => {
        const isStream = String(res.headers['content-type'] ?? '').startsWith('text/event-stream');
        let body = '';
        res.setEncoding('utf8');
        res.on('data', (chunk: string) => {
          body += chunk;
          if (isStream) {
            res.destroy();
            resolve({ status: res.statusCode ?? 0, headers: res.headers, body });
          }
        });
        res.on('end', () => resolve({ status: res.statusCode ?? 0, headers: res.headers, body }));
        res.on('error', reject);
      }
    );
    req.on('error', reject);
    if (options.body !== undefined) {
      req.write(options.body);
    }
    req.end();
  });
}

/**
 * Open an SSE stream and keep it open; return the session's message path and
 * a function that closes the stream.
 */
function openSse(
  port: number,
  headers: Record<string, string>
): Promise<{ status: number; messagesPath: string; close: () => void }> {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, path: '/sse', headers }, (res) => {
      let buffer = '';
      res.setEncoding('utf8');
      res.on('data', (chunk: string) => {
        buffer += chunk;
        const match = /data: (\/messages\?sessionId=[^\n]+)\n/.exec(buffer);
        if (match) {
          resolve({ status: res.statusCode ?? 0, messagesPath: match[1], close: () => res.destroy() });
        }
      });
      res.on('end', () => reject(new Error(`SSE stream ended (status ${res.statusCode}): ${buffer}`)));
    });
    req.on('error', reject);
    req.end();
  });
}

/** Connect an MCP client over SSE, optionally with a bearer token. */
async function sseClient(port: number, token?: string): Promise<Client> {
  const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  const transport = new SSEClientTransport(new URL(`http://127.0.0.1:${port}/sse`), {
    requestInit: { headers },
  });
  const client = new Client({ name: 'http-test-client', version: '0.0.0' }, { capabilities: {} });
  await client.connect(transport);
  clients.push(client);
  return client;
}

function textOf(result: any): string {
  return (result.content ?? [])
    .filter((block: any) => block.type === 'text')
    .map((block: any) => block.text)
    .join('\n');
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('HTTP config resolution', () => {
  it('binds to 127.0.0.1 when HOST is unset', () => {
    const resolved = resolveHttpConfig({});
    expect(resolved.host).toBe('127.0.0.1');
    expect(resolved.port).toBe(3000);
    expect(resolved.authToken).toBeUndefined();
    expect(resolved.includeIngest).toBe(false);
  });

  it('treats an empty HOST as unset', () => {
    expect(resolveHttpConfig({ HOST: '' }).host).toBe('127.0.0.1');
  });

  it.each(['127.0.0.1', 'localhost', '::1'])('accepts loopback HOST=%s without a token', (host) => {
    expect(resolveHttpConfig({ HOST: host }).host).toBe(host);
  });

  it('refuses a non-loopback HOST without ALLOWED_HOSTS', () => {
    expect(() => resolveHttpConfig({ HOST: '0.0.0.0', HTTP_AUTH_TOKEN: TOKEN })).toThrow(/ALLOWED_HOSTS/);
  });

  it('refuses a non-loopback HOST without HTTP_AUTH_TOKEN', () => {
    expect(() => resolveHttpConfig({ HOST: '0.0.0.0', ALLOWED_HOSTS: 'law7.example' })).toThrow(
      /HTTP_AUTH_TOKEN/
    );
  });

  it('refuses a non-loopback HOST with neither', () => {
    expect(() => resolveHttpConfig({ HOST: '192.168.1.10' })).toThrow(/ALLOWED_HOSTS.*HTTP_AUTH_TOKEN/s);
  });

  it.each([
    ['HOST=127.0.0.1', { HOST: '127.0.0.1', ALLOWED_HOSTS: 'law7.example.org' }],
    ['HOST unset', { ALLOWED_HOSTS: 'localhost,law7.example.org' }],
  ])('refuses a public ALLOWED_HOSTS name without HTTP_AUTH_TOKEN (%s)', (_label, env) => {
    expect(() => resolveHttpConfig(env)).toThrow(/HTTP_AUTH_TOKEN/);
  });

  it('accepts a public ALLOWED_HOSTS name on a loopback HOST with HTTP_AUTH_TOKEN', () => {
    const resolved = resolveHttpConfig({
      HOST: '127.0.0.1',
      ALLOWED_HOSTS: 'law7.example.org',
      HTTP_AUTH_TOKEN: TOKEN,
    });
    expect(resolved.allowedHosts).toEqual(['law7.example.org']);
    expect(resolved.authToken).toBe(TOKEN);
  });

  it.each(['localhost', '127.0.0.1,[::1]'])(
    'starts without a token when ALLOWED_HOSTS=%s lists only loopback names',
    (allowed) => {
      const resolved = resolveHttpConfig({ HOST: '127.0.0.1', ALLOWED_HOSTS: allowed });
      expect(resolved.authToken).toBeUndefined();
    }
  );

  it.each([
    ['a space', 'abc def'],
    ['a tab', 'abc\tdef'],
    ['a newline', 'abc\ndef'],
  ])('refuses an HTTP_AUTH_TOKEN with %s inside', (_label, token) => {
    expect(() => resolveHttpConfig({ HTTP_AUTH_TOKEN: token })).toThrow(/HTTP_AUTH_TOKEN/);
  });

  it('trims spaces around HTTP_AUTH_TOKEN', () => {
    expect(resolveHttpConfig({ HTTP_AUTH_TOKEN: ` ${TOKEN} ` }).authToken).toBe(TOKEN);
  });

  it('refuses a non-loopback HOST whose token is only whitespace', () => {
    expect(() =>
      resolveHttpConfig({ HOST: '0.0.0.0', ALLOWED_HOSTS: 'law7.example', HTTP_AUTH_TOKEN: '   ' })
    ).toThrow(/HTTP_AUTH_TOKEN/);
  });

  it('accepts a non-loopback HOST with ALLOWED_HOSTS and HTTP_AUTH_TOKEN', () => {
    const resolved = resolveHttpConfig({
      HOST: '0.0.0.0',
      ALLOWED_HOSTS: ' Law7.example , 10.0.0.5 ,',
      HTTP_AUTH_TOKEN: TOKEN,
    });
    expect(resolved.host).toBe('0.0.0.0');
    expect(resolved.allowedHosts).toEqual(['law7.example', '10.0.0.5']);
    expect(resolved.authToken).toBe(TOKEN);
  });

  it('refuses an ALLOWED_HOSTS entry with a port', () => {
    expect(() =>
      resolveHttpConfig({ HOST: '0.0.0.0', ALLOWED_HOSTS: 'law7.example:3000', HTTP_AUTH_TOKEN: TOKEN })
    ).toThrow(/ALLOWED_HOSTS/);
  });

  it('refuses a PORT that is not a port number', () => {
    expect(() => resolveHttpConfig({ PORT: '3000abc' })).toThrow(/PORT/);
    expect(() => resolveHttpConfig({ PORT: '70000' })).toThrow(/PORT/);
  });

  it('enables ingestion only for HTTP_ENABLE_INGEST=1', () => {
    expect(resolveHttpConfig({ HTTP_ENABLE_INGEST: '1' }).includeIngest).toBe(true);
    expect(resolveHttpConfig({ HTTP_ENABLE_INGEST: 'true' }).includeIngest).toBe(false);
    expect(resolveHttpConfig({ HTTP_ENABLE_INGEST: '0' }).includeIngest).toBe(false);
  });
});

describe('HTTP Host header validation', () => {
  it('rejects GET /sse with a foreign Host', async () => {
    const port = await start(resolveHttpConfig({}));
    const res = await rawRequest(port, { path: '/sse', headers: { Host: 'attacker.example' } });
    expect(res.status).toBe(403);
  });

  it('rejects a Host that only starts with a loopback name', async () => {
    const port = await start(resolveHttpConfig({}));
    const res = await rawRequest(port, {
      path: '/sse',
      headers: { Host: `localhost.attacker.example:${port}` },
    });
    expect(res.status).toBe(403);
  });

  it('rejects GET /health with a foreign Host', async () => {
    const port = await start(resolveHttpConfig({}));
    const res = await rawRequest(port, { path: '/health', headers: { Host: 'attacker.example' } });
    expect(res.status).toBe(403);
  });

  it.each(['127.0.0.1', 'localhost'])('accepts GET /sse with Host %s:<port>', async (name) => {
    const port = await start(resolveHttpConfig({}));
    const res = await rawRequest(port, { path: '/sse', headers: { Host: `${name}:${port}` } });
    expect(res.status).toBe(200);
    expect(res.body).toContain('event: endpoint');
  });

  it('uses ALLOWED_HOSTS instead of the loopback names when it is set', async () => {
    const port = await start({ ...resolveHttpConfig({}), allowedHosts: ['law7.example'] });
    const allowed = await rawRequest(port, { path: '/sse', headers: { Host: 'law7.example' } });
    const loopback = await rawRequest(port, { path: '/sse', headers: { Host: `127.0.0.1:${port}` } });
    expect(allowed.status).toBe(200);
    expect(loopback.status).toBe(403);
  });

  it('rejects a POST to a session under a different Host than the stream', async () => {
    const port = await start(resolveHttpConfig({}));
    const stream = await openSse(port, { Host: `127.0.0.1:${port}` });
    try {
      const res = await rawRequest(port, {
        method: 'POST',
        path: stream.messagesPath,
        headers: { Host: `localhost:${port}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'ping' }),
      });
      expect(res.status).toBe(403);
    } finally {
      stream.close();
    }
  });
});

describe('HTTP bearer token', () => {
  async function startWithToken(): Promise<number> {
    return start({ ...resolveHttpConfig({}), authToken: TOKEN });
  }

  it('answers 401 without an Authorization header', async () => {
    const port = await startWithToken();
    const res = await rawRequest(port, { path: '/sse', headers: { Host: `127.0.0.1:${port}` } });
    expect(res.status).toBe(401);
    expect(res.body).toBe('');
  });

  it.each([
    ['a wrong token', `Bearer wrong-${TOKEN}`],
    ['the token with an extra character', `Bearer ${TOKEN}x`],
    ['a prefix of the token', `Bearer ${TOKEN.slice(0, -1)}`],
    ['the token under another scheme', `Basic ${TOKEN}`],
    ['an empty bearer', 'Bearer '],
  ])('answers 401 to %s', async (_label, authorization) => {
    const port = await startWithToken();
    const res = await rawRequest(port, {
      path: '/sse',
      headers: { Host: `127.0.0.1:${port}`, Authorization: authorization },
    });
    expect(res.status).toBe(401);
    expect(res.body).toBe('');
  });

  it('answers 401 to POST /messages without a token', async () => {
    const port = await startWithToken();
    const res = await rawRequest(port, {
      method: 'POST',
      path: '/messages?sessionId=x',
      headers: { Host: `127.0.0.1:${port}`, 'Content-Type': 'application/json' },
      body: '{}',
    });
    expect(res.status).toBe(401);
  });

  it('accepts the right token', async () => {
    const port = await startWithToken();
    const res = await rawRequest(port, {
      path: '/sse',
      headers: { Host: `127.0.0.1:${port}`, Authorization: `Bearer ${TOKEN}` },
    });
    expect(res.status).toBe(200);
  });

  it('accepts the right token when HTTP_AUTH_TOKEN had spaces around it', async () => {
    const port = await start(resolveHttpConfig({ HTTP_AUTH_TOKEN: `  ${TOKEN} ` }));
    const res = await rawRequest(port, {
      path: '/sse',
      headers: { Host: `127.0.0.1:${port}`, Authorization: `Bearer ${TOKEN}` },
    });
    expect(res.status).toBe(200);
  });

  it('accepts the right token with a lower-case scheme', async () => {
    const port = await startWithToken();
    const res = await rawRequest(port, {
      path: '/sse',
      headers: { Host: `127.0.0.1:${port}`, Authorization: `bearer ${TOKEN}` },
    });
    expect(res.status).toBe(200);
  });

  it('serves GET /health without a token', async () => {
    const port = await startWithToken();
    const res = await rawRequest(port, { path: '/health', headers: { Host: `127.0.0.1:${port}` } });
    expect(res.status).toBe(200);
    expect(JSON.parse(res.body).status).toBe('healthy');
  });

  it('carries a full MCP session with the right token', async () => {
    const port = await startWithToken();
    const client = await sseClient(port, TOKEN);
    const { tools } = await client.listTools();
    expect(tools.map((tool) => tool.name)).toContain('get-law');
  });
});

describe('HTTP SSE session bookkeeping', () => {
  it('removes the session when connecting the MCP server fails', async () => {
    const { port, transports } = await startApp(resolveHttpConfig({}));
    vi.spyOn(Server.prototype, 'connect').mockRejectedValueOnce(new Error('connect failed'));

    const res = await rawRequest(port, { path: '/sse', headers: { Host: `127.0.0.1:${port}` } });

    expect(res.status).toBe(500);
    expect(transports.size).toBe(0);
    const health = await rawRequest(port, { path: '/health', headers: { Host: `127.0.0.1:${port}` } });
    expect(JSON.parse(health.body).activeSessions).toBe(0);
  });

  it('keeps a session whose MCP server connected', async () => {
    const { port, transports } = await startApp(resolveHttpConfig({}));
    const stream = await openSse(port, { Host: `127.0.0.1:${port}` });
    try {
      expect(transports.size).toBe(1);
    } finally {
      stream.close();
    }
  });

  it('serves a session after a failed one', async () => {
    const port = await start(resolveHttpConfig({}));
    vi.spyOn(Server.prototype, 'connect').mockRejectedValueOnce(new Error('connect failed'));
    const failed = await rawRequest(port, { path: '/sse', headers: { Host: `127.0.0.1:${port}` } });
    const next = await rawRequest(port, { path: '/sse', headers: { Host: `127.0.0.1:${port}` } });
    expect(failed.status).toBe(500);
    expect(next.status).toBe(200);
  });
});

describe('Tool registration per transport', () => {
  it('stdio (createServer with no options) lists all 13 tools, fetch-and-ingest included', async () => {
    const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
    const client = new Client({ name: 'stdio-test-client', version: '0.0.0' }, { capabilities: {} });
    await Promise.all([createServer().connect(serverTransport), client.connect(clientTransport)]);
    clients.push(client);

    const { tools } = await client.listTools();
    expect(tools).toHaveLength(13);
    expect(tools.map((tool) => tool.name)).toContain('fetch-and-ingest');
  });

  it('HTTP tools/list leaves out fetch-and-ingest by default', async () => {
    const port = await start(resolveHttpConfig({}));
    const client = await sseClient(port);
    const names = (await client.listTools()).tools.map((tool) => tool.name);
    expect(names).not.toContain('fetch-and-ingest');
    expect(names).toHaveLength(12);
  });

  it('HTTP tools/list includes fetch-and-ingest with HTTP_ENABLE_INGEST=1', async () => {
    const port = await start(resolveHttpConfig({ HTTP_ENABLE_INGEST: '1' }));
    const client = await sseClient(port);
    const names = (await client.listTools()).tools.map((tool) => tool.name);
    expect(names).toContain('fetch-and-ingest');
    expect(names).toHaveLength(13);
  });

  it('HTTP tools/call of fetch-and-ingest fails without the flag and spawns nothing', async () => {
    const port = await start(resolveHttpConfig({}));
    const client = await sseClient(port);
    const result = await client.callTool({
      name: 'fetch-and-ingest',
      arguments: { query: 'test', persist: false },
    });
    expect(result.isError).toBe(true);
    expect(textOf(result)).toContain('Unknown tool: fetch-and-ingest');
    expect(spawn).not.toHaveBeenCalled();
  });
});
