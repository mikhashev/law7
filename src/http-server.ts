/**
 * Law7 MCP Server - HTTP/SSE Entry Point
 * Model Context Protocol server with HTTP/SSE transport for remote access.
 *
 * This file only starts the listener; the app is built in `http-app.ts`.
 */

import { config } from './config.js';
import { createHttpApp, resolveHttpConfig } from './http-app.js';

/**
 * Start HTTP server
 */
async function main() {
  const httpConfig = resolveHttpConfig(process.env);
  const { app, closeAllTransports } = createHttpApp(httpConfig);
  const { host, port } = httpConfig;

  app.listen(port, host, () => {
    console.error(`${config.server.name} v${config.server.version} HTTP server listening on ${host}:${port}`);
    console.error(`[HTTP] SSE endpoint: http://localhost:${port}/sse`);
    console.error(`[HTTP] Health check: http://localhost:${port}/health`);
  });

  // Handle graceful shutdown
  process.on('SIGINT', async () => {
    console.error('[HTTP] Shutting down server...');
    await closeAllTransports();
    console.error('[HTTP] Server shutdown complete');
    process.exit(0);
  });
}

main().catch((error) => {
  console.error('Fatal error:', error);
  process.exit(1);
});
