/**
 * Law7 MCP Server
 * Model Context Protocol server for querying legal documents
 */

import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
  type Tool,
} from '@modelcontextprotocol/sdk/types.js';
import type { ZodType, z } from 'zod';

// Import tools
import { queryLawsTool, executeQueryLaws, QueryLawsInputSchema } from './tools/query-laws.js';
import { getLawTool, executeGetLaw, GetLawInputSchema } from './tools/get-law.js';
import { listCountriesTool, executeListCountries, ListCountriesInputSchema } from './tools/list-countries.js';
import { getStatisticsTool, executeGetStatistics, GetStatisticsInputSchema } from './tools/get-statistics.js';

// Import consolidation tools
import { getCodeStructureTool, executeGetCodeStructure, GetCodeStructureInputSchema } from './tools/get-code-structure.js';
import { getArticleVersionTool, executeGetArticleVersion, GetArticleVersionInputSchema } from './tools/get-article-version.js';
import { traceAmendmentHistoryTool, executeTraceAmendmentHistory, TraceAmendmentHistoryInputSchema } from './tools/trace-amendment-history.js';

// Import Phase 7C tools
import { searchRegionalLawTool, executeSearchRegionalLaw, SearchRegionalLawInputSchema } from './tools/search-regional-law.js';
import { getRegionalKoapArticleTool, executeGetRegionalKoapArticle, GetRegionalKoapArticleInputSchema } from './tools/get-regional-koap-article.js';
import { searchCourtDecisionsTool, executeSearchCourtDecisions, SearchCourtDecisionsInputSchema } from './tools/search-court-decisions.js';
import { getSupremeCourtResolutionTool, executeGetSupremeCourtResolution, GetSupremeCourtResolutionInputSchema } from './tools/get-supreme-court-resolution.js';
import { searchInterpretationsTool, executeSearchInterpretations, SearchInterpretationsInputSchema } from './tools/search-interpretations.js';

// Import on-demand ingestion tool
import { fetchAndIngestTool, executeFetchAndIngest, FetchAndIngestInputSchema } from './tools/fetch-and-ingest.js';

// Import config
import { config } from './config.js';

/**
 * A tool handler pairs a tool's zod input schema with its execute function.
 *
 * Arguments arriving over the wire are UNTRUSTED and untyped. Running them
 * through the zod schema is what applies the documented defaults (e.g.
 * `include_content: true` for get-law, `limit: 50` for trace-amendment-history)
 * and rejects wrong types - the previous `args as any` cast did neither, so a
 * caller that omitted an optional argument got `undefined` instead of the
 * default the tool description promised.
 */
interface ToolHandler<S extends ZodType> {
  schema: S;
  execute: (input: z.infer<S>) => Promise<string>;
}

/**
 * Schema-erased view of a handler, so handlers for different schemas can live in
 * one registry (`ToolHandler<S>` is invariant in `S` and cannot be widened).
 */
interface AnyToolHandler {
  schema: ZodType;
  execute: (input: any) => Promise<string>;
}

function handler<S extends ZodType>(
  schema: S,
  execute: (input: z.infer<S>) => Promise<string>
): ToolHandler<S> {
  return { schema, execute };
}

/** A tool as the server offers it: what `tools/list` shows and what `tools/call` runs. */
interface RegisteredTool {
  definition: Tool;
  handler: AnyToolHandler;
}

/** Name of the tool that runs the Python kremlin.ru search; it stores nothing without a publication.pravo.gov.ru eoNumber. */
export const INGEST_TOOL_NAME = 'fetch-and-ingest';

/**
 * Registry of every tool, in the order `tools/list` returns them. `tools/list`
 * and `tools/call` are both derived from the same filtered copy of this list
 * (see `createServer`), so a tool that is not listed cannot be called.
 */
const ALL_TOOLS: readonly RegisteredTool[] = [
  { definition: queryLawsTool, handler: handler(QueryLawsInputSchema, executeQueryLaws) },
  { definition: getLawTool, handler: handler(GetLawInputSchema, executeGetLaw) },
  { definition: listCountriesTool, handler: handler(ListCountriesInputSchema, executeListCountries) },
  { definition: getStatisticsTool, handler: handler(GetStatisticsInputSchema, executeGetStatistics) },

  // Consolidation tools
  { definition: getCodeStructureTool, handler: handler(GetCodeStructureInputSchema, executeGetCodeStructure) },
  { definition: getArticleVersionTool, handler: handler(GetArticleVersionInputSchema, executeGetArticleVersion) },
  { definition: traceAmendmentHistoryTool, handler: handler(TraceAmendmentHistoryInputSchema, executeTraceAmendmentHistory) },

  // Phase 7C tools
  { definition: searchRegionalLawTool, handler: handler(SearchRegionalLawInputSchema, executeSearchRegionalLaw) },
  { definition: getRegionalKoapArticleTool, handler: handler(GetRegionalKoapArticleInputSchema, executeGetRegionalKoapArticle) },
  { definition: searchCourtDecisionsTool, handler: handler(SearchCourtDecisionsInputSchema, executeSearchCourtDecisions) },
  { definition: getSupremeCourtResolutionTool, handler: handler(GetSupremeCourtResolutionInputSchema, executeGetSupremeCourtResolution) },
  { definition: searchInterpretationsTool, handler: handler(SearchInterpretationsInputSchema, executeSearchInterpretations) },

  // On-demand ingestion
  { definition: fetchAndIngestTool, handler: handler(FetchAndIngestInputSchema, executeFetchAndIngest) },
];

/** Options for `createServer`. */
export interface CreateServerOptions {
  /**
   * Register `fetch-and-ingest`, which spawns the Python pipeline. It fetches
   * kremlin.ru and stores a document only under a publication.pravo.gov.ru
   * eoNumber; it obtains none, so it stores none.
   * Defaults to `true`, which is what the stdio entry point uses.
   */
  includeIngest?: boolean;
}

/**
 * Render zod issues as one readable line per problem.
 */
function formatZodIssues(issues: readonly { path: PropertyKey[]; message: string }[]): string {
  return issues
    .map((issue) => {
      const path = issue.path.length > 0 ? issue.path.map(String).join('.') : '(root)';
      return `  - ${path}: ${issue.message}`;
    })
    .join('\n');
}

/**
 * Create and configure the MCP server.
 *
 * With no options every tool is registered (the stdio entry point). The HTTP
 * entry point passes `includeIngest: false` unless it is explicitly enabled.
 */
export function createServer(options: CreateServerOptions = {}): Server {
  const includeIngest = options.includeIngest ?? true;
  const tools = ALL_TOOLS.filter(
    (tool) => includeIngest || tool.definition.name !== INGEST_TOOL_NAME
  );
  const handlers = new Map<string, AnyToolHandler>(
    tools.map((tool) => [tool.definition.name, tool.handler])
  );

  const server = new Server(
    {
      name: config.server.name,
      version: config.server.version,
    },
    {
      capabilities: {
        tools: {},
      },
    }
  );

  // List available tools
  server.setRequestHandler(ListToolsRequestSchema, async () => {
    return {
      tools: tools.map((tool) => tool.definition),
    };
  });

  // Handle tool execution
  server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const { name, arguments: args } = request.params;

    const toolHandler = handlers.get(name);

    if (!toolHandler) {
      return {
        content: [
          {
            type: 'text',
            text: `Error: Unknown tool: ${name}`,
          },
        ],
        isError: true,
      };
    }

    // Validate and apply schema defaults before touching the database.
    // `args` may legitimately be absent for tools whose arguments are all
    // optional (list-countries, get-statistics), so parse `{}` in that case and
    // let the schema decide whether that is acceptable.
    const parsed = toolHandler.schema.safeParse(args ?? {});

    if (!parsed.success) {
      return {
        content: [
          {
            type: 'text',
            text:
              `Error: Invalid arguments for tool "${name}":\n` +
              formatZodIssues(parsed.error.issues),
          },
        ],
        isError: true,
      };
    }

    try {
      const result = await toolHandler.execute(parsed.data);

      return {
        content: [
          {
            type: 'text',
            text: result,
          },
        ],
      };
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : String(error);
      return {
        content: [
          {
            type: 'text',
            text: `Error: ${errorMessage}`,
          },
        ],
        isError: true,
      };
    }
  });

  return server;
}
