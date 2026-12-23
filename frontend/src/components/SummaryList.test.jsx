/*
 * Talk-Less SummaryList Tests
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import SummaryList from './SummaryList';

function renderWithRouter(ui) {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      {ui}
    </MemoryRouter>
  );
}

describe('SummaryList', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  test('renders real topic, summary text, and compact bias_summary', async () => {
    const longBody = 'A'.repeat(320);
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            total: 1,
            summaries: [
              {
                id: 'sum-1',
                topic: 'Clean Energy Grid Expansion',
                summary: longBody,
                created_at: '2026-02-01T10:00:00Z',
                sources_count: 3,
                confidence: 'high',
                bias_summary: {
                  source_diversity_score: 0.85,
                  loaded_language_count: 1,
                  flags: ['Single regional outlier'],
                },
              },
            ],
          }),
      })
    );

    renderWithRouter(<SummaryList />);

    expect(await screen.findByText('Clean Energy Grid Expansion')).toBeInTheDocument();
    expect(screen.getByText(`${'A'.repeat(300)}...`)).toBeInTheDocument();
    expect(screen.getByText(/3 sources/)).toBeInTheDocument();
    expect(screen.getByText('high confidence')).toBeInTheDocument();
    expect(screen.getByText('85%')).toBeInTheDocument();
    expect(screen.getByText('Loaded Language:')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Read Full Summary →' })).toHaveAttribute(
      'href',
      '/summary/sum-1'
    );
    expect(global.fetch).toHaveBeenCalledWith(expect.stringContaining('/summaries?offset=0&limit=10'));
  });

  test('supports offset pagination across pages', async () => {
    global.fetch = vi.fn((url) => {
      if (url.includes('offset=10')) {
        return Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve({
              total: 12,
              summaries: [
                {
                  id: 'sum-11',
                  topic: 'Second Page Story',
                  summary: 'Summary from page two.',
                  created_at: '2026-02-02T10:00:00Z',
                  sources_count: 2,
                },
              ],
            }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve({
            total: 12,
            summaries: [
              {
                id: 'sum-1',
                topic: 'First Page Story',
                summary: 'Summary from page one.',
                created_at: '2026-02-01T10:00:00Z',
                sources_count: 2,
              },
            ],
          }),
      });
    });

    renderWithRouter(<SummaryList />);

    expect(await screen.findByText('First Page Story')).toBeInTheDocument();
    expect(screen.getByText('Page 1 of 2')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Next page' }));

    expect(await screen.findByText('Second Page Story')).toBeInTheDocument();
    expect(screen.getByText('Page 2 of 2')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled();
    expect(global.fetch).toHaveBeenCalledWith(expect.stringContaining('/summaries?offset=10&limit=10'));

    fireEvent.click(screen.getByRole('button', { name: 'Previous page' }));
    await waitFor(() => {
      expect(screen.getByText('First Page Story')).toBeInTheDocument();
    });
  });

  test('renders empty state when no summaries exist', async () => {
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ summaries: [], total: 0 }),
      })
    );

    renderWithRouter(<SummaryList />);

    expect(await screen.findByText('No Summaries Available')).toBeInTheDocument();
  });

  test('renders error state and retries on click', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    global.fetch = vi
      .fn()
      .mockRejectedValueOnce(new Error('Network down'))
      .mockResolvedValueOnce({
        ok: true,
        json: () =>
          Promise.resolve({
            total: 1,
            summaries: [
              {
                id: 'sum-retry',
                topic: 'Recovered Story',
                summary: 'Loaded after retry.',
              },
            ],
          }),
      });

    renderWithRouter(<SummaryList />);

    expect(
      await screen.findByText('Failed to load summaries. Please check if the backend is running.')
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('Recovered Story')).toBeInTheDocument();
    expect(consoleError).toHaveBeenCalled();
  });
});
