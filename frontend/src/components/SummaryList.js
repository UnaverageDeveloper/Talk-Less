/*
 * Talk-Less Summary List Component
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React, { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import BiasIndicators from './BiasIndicators';
import { fetchApi, formatDate } from '../api';
import './SummaryList.css';

function SummaryList() {
  const [summaries, setSummaries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [hasMore, setHasMore] = useState(false);

  const itemsPerPage = 10;

  const fetchSummaries = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const offset = (page - 1) * itemsPerPage;
      const data = await fetchApi(`/summaries?offset=${offset}&limit=${itemsPerPage}`);
      const list = data.summaries || [];
      setSummaries(list);

      if (typeof data.total === 'number') {
        const total = Math.max(1, Math.ceil(data.total / itemsPerPage));
        setTotalPages(total);
        setHasMore(page < total);
      } else {
        setHasMore(list.length === itemsPerPage);
      }
    } catch (err) {
      console.error('Error fetching summaries:', err);
      setError('Failed to load summaries. Please check if the backend is running.');
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    fetchSummaries();
  }, [fetchSummaries]);

  const handlePrevPage = () => {
    if (page > 1) {
      setPage(page - 1);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  const handleNextPage = () => {
    if (hasMore) {
      setPage(page + 1);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  if (loading && summaries.length === 0) {
    return <div className="loading">Loading summaries</div>;
  }

  if (error) {
    return (
      <div className="error">
        <div className="error-title">Error</div>
        <p>{error}</p>
        <button onClick={fetchSummaries}>Retry</button>
      </div>
    );
  }

  if (!loading && summaries.length === 0) {
    return (
      <div className="empty-state">
        <h2>No Summaries Available</h2>
        <p>Run the news pipeline or check back later for summaries.</p>
      </div>
    );
  }

  return (
    <div className="summary-list">
      <div className="page-header">
        <h1>Latest News Summaries</h1>
        <p className="page-description">
          Multi-perspective news summaries aggregated from diverse sources.
          All summaries include source attribution and transparency metrics.
        </p>
      </div>

      <div className="summaries-container">
        {summaries.map((summary) => {
          const title = summary.topic || summary.title || 'Untitled Summary';
          const text = summary.summary || summary.summary_text || '';
          const sourcesCount =
            summary.sources_count ??
            (Array.isArray(summary.source_articles) ? summary.source_articles.length : 0);
          const biasData = summary.bias_summary || summary.bias_indicators;

          return (
            <article key={summary.id} className="summary-card card">
              <div className="summary-header">
                <Link to={`/summary/${summary.id}`} className="summary-title-link">
                  <h2 className="card-title">{title}</h2>
                </Link>
                <div className="card-meta">
                  <time dateTime={summary.created_at}>
                    {formatDate(summary.created_at)}
                  </time>
                  {sourcesCount > 0 && (
                    <span className="sources-count">
                      {' • '}{sourcesCount} source{sourcesCount !== 1 ? 's' : ''}
                    </span>
                  )}
                  {summary.confidence && (
                    <span className="badge badge-secondary" style={{ marginLeft: '8px' }}>
                      {summary.confidence} confidence
                    </span>
                  )}
                </div>
              </div>

              <div className="summary-content">
                <p className="summary-text">
                  {text.substring(0, 300)}
                  {text.length > 300 ? '...' : ''}
                </p>
              </div>

              {biasData && <BiasIndicators indicators={biasData} compact={true} />}

              <div className="summary-footer">
                <Link to={`/summary/${summary.id}`} className="read-more-link">
                  Read Full Summary →
                </Link>
              </div>
            </article>
          );
        })}
      </div>

      {(page > 1 || hasMore) && (
        <div className="pagination">
          <button
            onClick={handlePrevPage}
            disabled={page === 1}
            aria-label="Previous page"
          >
            ← Previous
          </button>

          <span className="page-info">
            Page {page} {totalPages > 1 && `of ${totalPages}`}
          </span>

          <button
            onClick={handleNextPage}
            disabled={!hasMore}
            aria-label="Next page"
          >
            Next →
          </button>
        </div>
      )}

      {loading && (
        <div className="loading-overlay">
          <div className="loading">Loading</div>
        </div>
      )}
    </div>
  );
}

export default SummaryList;
