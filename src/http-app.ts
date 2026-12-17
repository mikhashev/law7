/**
 * Law7 MCP Server - HTTP/SSE application
 *
 * Builds the Express application behind the HTTP entry point
 * (`src/http-server.ts`) without listening, so tests can drive it on an
 * ephemeral port.
 */

import type { Express, Request, Response } from 'express';
import { createServer } from './server.js';
import { SSEServerTransport } from '@modelcontextprotocol/sdk/server/sse.js';
import { createMcpExpressApp } from '@modelcontextprotocol/sdk/server/express.js';
import { config } from './config.js';

/** Resolved settings of the HTTP transport. */
export interface HttpConfig {
  /** Address the listener binds to. */
  host: string;
  /** TCP port; 0 picks a free one. */
  port: number;
  /** Register `fetch-and-ingest` on the HTTP transport. */
  includeIngest: boolean;
}

/**
 * Read the HTTP transport settings from the environment.
 */
export function resolveHttpConfig(env: NodeJS.ProcessEnv = process.env): HttpConfig {
  return {
    host: '0.0.0.0',
    port: parseInt(env.PORT || '3000', 10),
    includeIngest: true,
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
  const app = createMcpExpressApp({
    host: httpConfig.host,
  });

  // Store active transports by session ID
  const transports = new Map<string, SSEServerTransport>();

  // MCP SSE endpoint - GET for establishing SSE stream
  app.get('/sse', async (_req: Request, res: Response) => {
    console.error('[HTTP] Received SSE connection request');

    try {
      // Create SSE transport with POST endpoint
      const transport = new SSEServerTransport('/messages', res);
      const sessionId = transport.sessionId;

      // Store transport for later message handling
      transports.set(sessionId, transport);

      // Clean up transport on close
      transport.onclose = () => {
        console.error(`[HTTP] SSE transport closed for session ${sessionId}`);
        transports.delete(sessionId);
      };

      // Create and connect MCP server to this transport
      const server = createServer();
      await server.connect(transport);

      console.error(`[HTTP] SSE stream established for session ${sessionId}`);
    } catch (error) {
      console.error('[HTTP] Error establishing SSE stream:', error);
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
