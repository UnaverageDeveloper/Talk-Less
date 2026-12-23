/*
 * Talk-Less BiasIndicators Tests
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React from 'react';
import { render, screen } from '@testing-library/react';
import BiasIndicators from './BiasIndicators';

describe('BiasIndicators', () => {
  test('renders nothing when indicators and records are empty', () => {
    const { container } = render(<BiasIndicators indicators={null} records={[]} />);
    expect(container.firstChild).toBeNull();
  });

  test('renders compact mode with diversity score, loaded count, and overflow flags', () => {
    render(
      <BiasIndicators
        compact={true}
        indicators={{
          source_diversity_score: 0.72,
          loaded_language_count: 2,
          flags: ['Flag one', 'Flag two', 'Flag three'],
        }}
      />
    );

    expect(screen.getByText('Source Diversity:')).toBeInTheDocument();
    expect(screen.getByText('72%')).toBeInTheDocument();
    expect(screen.getByText('Loaded Language:')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getByText('+1')).toBeInTheDocument();
  });

  test('renders full audit log when given records array alongside summary object', () => {
    render(
      <BiasIndicators
        indicators={{
          source_diversity_score: 0.5,
          loaded_language_count: 1,
          unsupported_claims_count: 2,
          perspective_balance: { Left: 2, Right: 2 },
          flags: ['Imbalanced headline framing'],
        }}
        records={[
          {
            description: 'Anonymous source reference',
            confidence: 'medium',
            rationale: 'Uses "sources say" without naming officials.',
          },
        ]}
      />
    );

    expect(screen.getByText('50%')).toBeInTheDocument();
    expect(screen.getByText('Perspective Balance')).toBeInTheDocument();
    expect(screen.getByText('Transparency Flags')).toBeInTheDocument();
    expect(screen.getByText('Imbalanced headline framing')).toBeInTheDocument();
    expect(screen.getByText('Detected Indicator Audit Log')).toBeInTheDocument();
    expect(screen.getByText('Anonymous source reference')).toBeInTheDocument();
    expect(screen.getByText(/medium confidence/)).toBeInTheDocument();
    expect(screen.getByText('Uses "sources say" without naming officials.')).toBeInTheDocument();
  });

  test('normalizes raw indicator arrays in full mode', () => {
    render(
      <BiasIndicators
        indicators={[
          { type: 'loaded_language', description: 'Loaded term', confidence: 'high' },
          { type: 'attribution_issue', description: 'Unattributed stat', confidence: 'medium' },
          { type: 'omission_flag', description: 'Missing baseline', confidence: 'low' },
        ]}
      />
    );

    expect(screen.getAllByText('Loaded term')).toHaveLength(2);
    expect(screen.getAllByText('Unattributed stat')).toHaveLength(2);
    expect(screen.getAllByText('Missing baseline')).toHaveLength(2);
  });
});
