/*
 * Talk-Less SummaryDetail Tests
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { vi } from 'vitest';
import SummaryDetail from './SummaryDetail';

function renderDetail(id = 'abc-123') {
  return render(
    <MemoryRouter
      initialEntries={[`/summary/${id}`]}
      future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
    >
      <Routes>
        <Route path="/summary/:id" element={<SummaryDetail />} />
        <Route path="/" element={<div>Home</div>} />
      </Routes>
    </MemoryRouter>
  );
}

describe('SummaryDetail', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  test('renders inline citations, source_articles, and bias_indicators', async () => {
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            id: 'abc-123',
            topic: 'Global Trade Tariff Talks',
            summary:
              'Talks resumed on Monday [Source: Reuters].\nAnalysts noted mixed reactions [Sources: AP News, BBC News, Reuters].',
            created_at: '2026-02-10T08:00:00Z',
            confidence: 'medium',
            perspectives: [
              { source: 'Reuters', documented_lean: 'Center', article_count: 1 },
              { source: 'BBC News', documented_lean: 'Center-Left', article_count: 1 },
            ],
            source_articles: [
              {
                id: 'art-1',
                title: 'Tariff Negotiations Restart',
                source: 'Reuters',
                url: 'https://example.com/reuters-1',
                published_at: '2026-02-10T07:30:00Z',
                author: 'Jane Reporter',
              },
              {
                id: 'art-2',
                title: 'Markets Watch Trade Talks',
                source: 'BBC News',
                url: 'https://example.com/bbc-1',
                published_at: '2026-02-10T07:45:00Z',
              },
            ],
            bias_summary: {
              source_diversity_score: 0.75,
              loaded_language_count: 1,
              unsupported_claims_count: 1,
              perspective_balance: { Center: 1, 'Center-Left': 1 },
              flags: ['Check anonymous quote'],
            },
            bias_indicators: [
              {
                type: 'loaded_language',
                description: 'Loaded phrase "skyrocketed"',
                confidence: 'high',
                rationale: 'Emotionally charged verb detected.',
              },
            ],
          }),
      })
    );

    renderDetail('abc-123');

    expect(await screen.findByRole('heading', { name: 'Global Trade Tariff Talks' })).toBeInTheDocument();
    expect(screen.getByText('Inline citations:')).toBeInTheDocument();
    expect(screen.getByText(/Reuters, AP News, BBC News/)).toBeInTheDocument();
    expect(screen.getByText('[1] Tariff Negotiations Restart')).toBeInTheDocument();
    expect(screen.getByText('Author: Jane Reporter')).toBeInTheDocument();
    expect(screen.getAllByText(/Center-Left/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByRole('link', { name: 'View Original Article →' })[0]).toHaveAttribute(
      'href',
      'https://example.com/reuters-1'
    );
    expect(screen.getByText('Detected Indicator Audit Log')).toBeInTheDocument();
    expect(screen.getByText('Loaded phrase "skyrocketed"')).toBeInTheDocument();
    expect(screen.getByText('Emotionally charged verb detected.')).toBeInTheDocument();
  });

  test('renders 404 message when summary does not exist', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    global.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 404 }));

    renderDetail('missing');

    expect(await screen.findByText('Summary not found')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to Home' })).toHaveAttribute('href', '/');
    expect(consoleError).toHaveBeenCalled();
  });
});
