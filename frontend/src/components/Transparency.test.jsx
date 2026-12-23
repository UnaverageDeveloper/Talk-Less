/*
 * Talk-Less Transparency Tests
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import Transparency from './Transparency';

function renderWithRouter(ui) {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      {ui}
    </MemoryRouter>
  );
}

describe('Transparency', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  test('renders live pipeline audit stats when backend responds', async () => {
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            pipeline_stats: {
              last_run: '2026-02-15T09:00:00Z',
              last_status: 'success',
              summaries_generated: 4,
              articles_fetched: 80,
              bias_indicators_detected: 12,
            },
            totals: {
              summaries: 25,
              source_articles: 400,
              bias_indicators: 63,
            },
            configuration: {
              configured_sources: 8,
              summarization_model: 'extractive',
              similarity_threshold: 0.35,
              loaded_word_rules: 30,
              attribution_rules: 10,
            },
          }),
      })
    );

    renderWithRouter(<Transparency />);

    expect(await screen.findByRole('heading', { name: 'Live Pipeline Audit' })).toBeInTheDocument();
    expect(screen.getByText(/\(success\)/)).toBeInTheDocument();
    expect(screen.getByText('25 total (4 last run)')).toBeInTheDocument();
    expect(screen.getByText('400 indexed (80 last run)')).toBeInTheDocument();
    expect(screen.getByText('63 total (12 last run)')).toBeInTheDocument();
    expect(screen.getByText(/8 configured source\(s\)/)).toBeInTheDocument();
    expect(screen.getByText('extractive')).toBeInTheDocument();
  });

  test('falls back cleanly to static documentation when backend is offline', async () => {
    global.fetch = vi.fn(() => Promise.reject(new Error('Offline')));

    renderWithRouter(<Transparency />);

    expect(screen.getByRole('heading', { name: 'Transparency Report' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Technical Architecture' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Bias Detection Methodology' })).toBeInTheDocument();
    await waitFor(() => {
      expect(global.fetch).toHaveBeenCalled();
    });
    expect(screen.queryByRole('heading', { name: 'Live Pipeline Audit' })).not.toBeInTheDocument();
  });
});
