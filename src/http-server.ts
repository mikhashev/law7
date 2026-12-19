/**
 * Law7 MCP Server - HTTP/SSE Entry Point
 * Model Context Protocol server with HTTP/SSE transport for remote access.
 *
 * This file only starts the listener; the app is built in `http-app.ts`.
 * By default it listens on 127.0.0.1 only. See docs/SETUP.md,
 * "HTTP transport (optional)", for HOST, ALLOWED_HOSTS, HTTP_AUTH_TOKEN and
 * HTTP_ENABLE_INGEST.
 */

import { config } from './config.js';
import { createHttpApp, HttpConfigError, isLoopbackHost, resolveHttpConfig } from './http-app.js';
import type { HttpConfig } from './http-app.js';

/** Read the settings, or exit with code 1 and the reason. */
function loadConfig(): HttpConfig {
  try {
    return resolveHttpConfig(process.env);
  } catch (error) {
    if (error instanceof HttpConfigError) {
      console.error(`[HTTP] Refusing to start: ${error.message}`);
      process.exit(1);
    }
    throw error;
  }
}

/**
 * Start HTTP server
 */
async function main() {
  const httpConfig = loadConfig();
  const { app, closeAllTransports } = createHttpApp(httpConfig);
  const { host, port } = httpConfig;

  const server = app.listen(port, host, (error?: Error) => {
    if (error) {
      console.error(`[HTTP] Cannot listen on ${host}:${port}: ${error.message}`);
      process.exit(1);
    }
    const urlHost = host.includes(':') ? `[${host}]` : host;
    console.error(`${config.server.name} v${config.server.version} HTTP server listening on ${urlHost}:${port}`);
    console.error(`[HTTP] Allowed Host names: ${httpConfig.allowedHosts.join(', ')}`);
    console.error(`[HTTP] Bearer token: ${httpConfig.authToken ? 'required' : 'not required'}`);
    if (!isLoopbackHost(host)) {
      console.error('[HTTP] WARNING: not a loopback address; the server is reachable from other machines.');
    }
    if (httpConfig.includeIngest) {
      console.error(
        '[HTTP] WARNING: fetch-and-ingest is enabled (HTTP_ENABLE_INGEST=1): a client can run the ' +
          'ingestion pipeline, which fetches kremlin.ru; it stores no document without a ' +
          'publication.pravo.gov.ru eoNumber.'
      );
    }
    console.error(`[HTTP] SSE endpoint: http://${urlHost}:${port}/sse`);
    console.error(`[HTTP] Health check: http://${urlHost}:${port}/health`);
  });

  // Handle graceful shutdown
  const shutdown = async () => {
    console.error('[HTTP] Shutting down server...');
    await closeAllTransports();
    server.close();
    console.error('[HTTP] Server shutdown complete');
    process.exit(0);
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}

main().catch((error) => {
  console.error('Fatal error:', error);
  process.exit(1);
});
