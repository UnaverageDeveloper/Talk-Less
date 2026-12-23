/*
 * Talk-Less App & Routing Tests
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React from 'react';
import { render, screen, within } from '@testing-library/react';
import { vi } from 'vitest';
import App from './App';
import { fetchApi, formatDate } from './api';

describe('App', () => {
  beforeEach(() => {
    window.history.pushState({}, '', '/');
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ summaries: [], total: 0 }),
      })
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  test('renders Talk-Less navigation and empty state on home route', async () => {
    render(<App />);

    expect(screen.getAllByText('Talk-Less').length).toBeGreaterThan(0);
    const nav = screen.getByRole('navigation');
    expect(within(nav).getByRole('link', { name: 'Sources' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: 'Transparency' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: 'About' })).toBeInTheDocument();
    expect(await screen.findByText('No Summaries Available')).toBeInTheDocument();
  });

  test('renders About route', () => {
    window.history.pushState({}, '', '/about');
    render(<App />);

    expect(screen.getByRole('heading', { name: 'About Talk-Less' })).toBeInTheDocument();
  });

  test('renders NotFound page for unknown routes', () => {
    window.history.pushState({}, '', '/does-not-exist');
    render(<App />);

    expect(screen.getByText('404')).toBeInTheDocument();
    expect(screen.getByText('Page Not Found')).toBeInTheDocument();
  });
});

describe('api helpers', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  test('fetchApi attaches HTTP status on error responses', async () => {
    global.fetch = vi.fn(() => Promise.resolve({ ok: false, status: 404 }));

    await expect(fetchApi('summaries/missing')).rejects.toMatchObject({
      message: 'HTTP error! status: 404',
      status: 404,
    });
    expect(global.fetch).toHaveBeenCalledWith(expect.stringMatching(/\/summaries\/missing$/));
  });

  test('formatDate handles empty and invalid dates', () => {
    expect(formatDate('')).toBe('Unknown date');
    expect(formatDate('not-a-date')).toBe('Unknown date');
    expect(formatDate('2026-01-15T12:30:00Z')).toContain('2026');
  });
});
