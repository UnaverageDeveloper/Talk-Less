/*
 * Talk-Less SourceList Tests
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import SourceList from './SourceList';

function renderWithRouter(ui) {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      {ui}
    </MemoryRouter>
  );
}

describe('SourceList', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  test('renders documented_lean, rationale, article_count, and criteria', async () => {
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            selection_criteria: ['Independent editorial board', 'Public RSS feed'],
            sources: [
              {
                name: 'Example Wire',
                documented_lean: 'Center',
                url: 'https://example.org/rss',
                rationale: 'International wire service with published corrections policy.',
                fact_check_rating: 'High',
                type: 'rss',
                added_date: '2026-01-01',
                article_count: 42,
                last_fetch: '2026-02-12T11:00:00Z',
              },
            ],
          }),
      })
    );

    renderWithRouter(<SourceList />);

    expect(await screen.findByText('Example Wire')).toBeInTheDocument();
    expect(screen.getByText('Center')).toBeInTheDocument();
    expect(
      screen.getByText('International wire service with published corrections policy.')
    ).toBeInTheDocument();
    expect(screen.getByText(/42/)).toBeInTheDocument();
    expect(screen.getByText('Articles Indexed:')).toBeInTheDocument();
    expect(screen.getByText('Independent editorial board')).toBeInTheDocument();
    expect(screen.getByText('Public RSS feed')).toBeInTheDocument();
    expect(screen.getByText('RSS')).toBeInTheDocument();
  });

  test('renders empty state when no sources are configured', async () => {
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ sources: [], selection_criteria: [] }),
      })
    );

    renderWithRouter(<SourceList />);

    expect(await screen.findByText('No Sources Available')).toBeInTheDocument();
  });

  test('renders error state and retries on click', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    global.fetch = vi
      .fn()
      .mockRejectedValueOnce(new Error('Backend unreachable'))
      .mockResolvedValueOnce({
        ok: true,
        json: () =>
          Promise.resolve({
            sources: [{ name: 'Recovered Source', article_count: 5 }],
          }),
      });

    renderWithRouter(<SourceList />);

    expect(
      await screen.findByText('Failed to load sources. Please check if the backend is running.')
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('Recovered Source')).toBeInTheDocument();
    expect(consoleError).toHaveBeenCalled();
  });
});
