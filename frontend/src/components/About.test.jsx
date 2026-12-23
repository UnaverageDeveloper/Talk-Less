/*
 * Talk-Less About Page Tests
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import About from './About';

describe('About', () => {
  test('renders mission, principles, methodology steps, and internal links', () => {
    render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <About />
      </MemoryRouter>
    );

    expect(screen.getByRole('heading', { name: 'About Talk-Less' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Our Mission' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Core Principles' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'How It Works' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Limitations & Disclaimers' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'View Transparency Report' })).toHaveAttribute(
      'href',
      '/transparency'
    );
    expect(screen.getByRole('link', { name: 'Browse Our Sources' })).toHaveAttribute(
      'href',
      '/sources'
    );
  });
});
