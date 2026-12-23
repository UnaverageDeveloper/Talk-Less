/*
 * Talk-Less Summary Detail Component
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React, { useState, useEffect, useCallback } from 'react';
import { useParams, Link } from 'react-router-dom';
import BiasIndicators from './BiasIndicators';
import { fetchApi, formatDate } from '../api';
import './SummaryDetail.css';

function SummaryDetail() {
  const { id } = useParams();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchSummaryDetail = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const data = await fetchApi(`/summaries/${id}`);
      setSummary(data);
    } catch (err) {
      console.error('Error fetching summary:', err);
      setError(
        err.status === 404
          ? 'Summary not found'
          : err.message || 'Failed to load summary'
      );
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    fetchSummaryDetail();
  }, [fetchSummaryDetail]);

  const extractCitedSources = (text) => {
    if (!text) return [];
    const matches = [...text.matchAll(/\[Sources?:\s*([^\]]+)\]/gi)];
    const cited = new Set();
    for (const match of matches) {
      match[1].split(',').forEach((name) => {
        const trimmed = name.trim();
        if (trimmed) cited.add(trimmed);
      });
    }
    return [...cited];
  };

  if (loading) {
    return <div className="loading">Loading summary details</div>;
  }

  if (error) {
    return (
      <div className="error">
        <div className="error-title">Error</div>
        <p>{error}</p>
        <Link to="/" className="button">Back to Home</Link>
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="empty-state">
        <h2>Summary Not Found</h2>
        <p>The requested summary could not be found.</p>
        <Link to="/" className="button">Back to Home</Link>
      </div>
    );
  }

  const title = summary.topic || summary.title || 'Untitled Summary';
  const bodyText = summary.summary || summary.summary_text || '';
  const sources = summary.source_articles || [];
  const perspectives = summary.perspectives || [];
  const citedSources = extractCitedSources(bodyText);
  const biasSummary = summary.bias_summary || summary.bias_indicators;
  const biasRecords = Array.isArray(summary.bias_indicators)
    ? summary.bias_indicators
    : [];

  const perspectiveBySource = Object.fromEntries(
    perspectives
      .filter((p) => p && p.source)
      .map((p) => [p.source, p.documented_lean || `${p.article_count} article(s)`])
  );

  return (
    <div className="summary-detail">
      <nav className="breadcrumb" aria-label="Breadcrumb">
        <Link to="/">Home</Link>
        <span className="breadcrumb-separator">/</span>
        <span>Summary</span>
      </nav>

      <article className="detail-card card">
        <header className="detail-header">
          <h1>{title}</h1>
          <div className="detail-meta">
            <time dateTime={summary.created_at}>
              {formatDate(summary.created_at)}
            </time>
            {sources.length > 0 && (
              <span className="sources-count">
                {' • '}{sources.length} source article{sources.length !== 1 ? 's' : ''}
              </span>
            )}
            {summary.confidence && (
              <span className="badge badge-secondary" style={{ marginLeft: '8px' }}>
                {summary.confidence} confidence
              </span>
            )}
          </div>
        </header>

        <section className="detail-content">
          <h2 className="section-title">Summary</h2>
          <div className="summary-text-full">
            {bodyText.split('\n').map((paragraph, idx) => (
              <p key={idx}>{paragraph}</p>
            ))}
          </div>
          {citedSources.length > 0 && (
            <p className="detail-meta" style={{ marginTop: '8px' }}>
              <strong>Inline citations:</strong> {citedSources.join(', ')}
            </p>
          )}
        </section>

        {(biasSummary || biasRecords.length > 0) && (
          <section className="detail-bias">
            <h2 className="section-title">Transparency Metrics</h2>
            <BiasIndicators
              indicators={biasSummary}
              records={biasRecords}
              compact={false}
            />
          </section>
        )}

        {sources.length > 0 && (
          <section className="detail-sources">
            <h2 className="section-title">Source Articles</h2>
            <div className="sources-list">
              {sources.map((source, idx) => {
                const sourceName = source.source || source.source_name;
                const publishedAt = source.published_at || source.published_date;
                const perspective =
                  source.perspective || perspectiveBySource[sourceName];

                return (
                  <article key={source.id || idx} className="source-item card">
                    <div className="source-header">
                      <h3 className="source-title">
                        [{idx + 1}] {source.title || 'Untitled'}
                      </h3>
                      {sourceName && (
                        <div className="source-name badge badge-secondary">
                          {sourceName}
                        </div>
                      )}
                    </div>

                    {source.url && (
                      <a
                        href={source.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="source-link"
                      >
                        View Original Article →
                      </a>
                    )}

                    {publishedAt && (
                      <div className="source-meta">
                        Published: {formatDate(publishedAt)}
                      </div>
                    )}

                    {source.author && (
                      <div className="source-meta">Author: {source.author}</div>
                    )}

                    {perspective && (
                      <div className="source-perspective">
                        <strong>Perspective:</strong> {perspective}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          </section>
        )}

        <section className="detail-disclaimer">
          <h3>Disclaimer</h3>
          <p>
            This summary is generated from multiple news sources and may not capture all nuances.
            Always consult the original source articles for complete context and verification.
          </p>
        </section>
      </article>

      <div className="detail-actions">
        <Link to="/" className="button">← Back to Summaries</Link>
      </div>
    </div>
  );
}

export default SummaryDetail;
