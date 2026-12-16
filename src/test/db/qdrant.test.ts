/**
 * Tests for the Qdrant wrapper's vector search (Query API).
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

const { queryMock } = vi.hoisted(() => ({ queryMock: vi.fn() }));

vi.mock('@qdrant/js-client-rest', () => ({
  QdrantClient: vi.fn(function QdrantClient() {
    return { query: queryMock };
  }),
}));

vi.mock('../../config.js', () => ({
  config: {
    qdrant: { url: 'http://localhost:6333', collectionName: 'law7_test', vectorSize: 3 },
  },
}));

import { search } from '../../db/qdrant.js';

describe('qdrant search', () => {
  beforeEach(() => {
    queryMock.mockReset();
  });

  it('sends the vector, limit, threshold and filter to client.query', async () => {
    queryMock.mockResolvedValue({ points: [] });

    await search([0.1, 0.2, 0.3], {
      limit: 5,
      scoreThreshold: 0.4,
      filter: { country_code: 'RU' },
    });

    expect(queryMock).toHaveBeenCalledWith('law7_test', {
      query: [0.1, 0.2, 0.3],
      limit: 5,
      score_threshold: 0.4,
      filter: { must: [{ key: 'country_code', match: { value: 'RU' } }] },
    });
  });

  it('defaults limit to 10 and omits the filter when none is given', async () => {
    queryMock.mockResolvedValue({ points: [] });

    await search([1, 0, 0]);

    expect(queryMock).toHaveBeenCalledWith('law7_test', {
      query: [1, 0, 0],
      limit: 10,
      score_threshold: undefined,
      filter: undefined,
    });
  });

  it('maps response.points to SearchResult[]', async () => {
    queryMock.mockResolvedValue({
      points: [
        { id: 'a', version: 1, score: 0.9, payload: { eo_number: '123' } },
        { id: 'b', version: 1, score: 0 },
      ],
    });

    const results = await search([1, 0, 0]);

    expect(results).toEqual([
      { id: 'a', score: 0.9, payload: { eo_number: '123' } },
      { id: 'b', score: 0, payload: undefined },
    ]);
  });
});
