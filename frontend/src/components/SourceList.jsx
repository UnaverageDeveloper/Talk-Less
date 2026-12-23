/*
 * Talk-Less Source List Component
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React, { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { fetchApi, formatDate } from '../api';
import './SourceList.css';

function SourceList() {
  const [sources, setSources] = useState([]);
  const [criteria, setCriteria] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchSources = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const data = await fetchApi('/sources');
      setSources(data.sources || []);
      setCriteria(data.selection_criteria || []);
    } catch (err) {
      console.error('Error fetching sources:', err);
      setError('Failed to load sources. Please check if the backend is running.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSources();
  }, [fetchSources]);

  if (loading) {
    return <div className="loading">Loading sources</div>;
  }

  if (error) {
    return (
      <div className="error">
        <div className="error-title">Error</div>
        <p>{error}</p>
        <button onClick={fetchSources}>Retry</button>
      </div>
    );
  }

  if (sources.length === 0) {
    return (
      <div className="empty-state">
        <h2>No Sources Available</h2>
        <p>News sources have not been configured yet.</p>
      </div>
    );
  }

  return (
    <div className="source-list">
      <div className="page-header">
        <h1>News Sources</h1>
        <p className="page-description">
          We aggregate news from diverse sources representing multiple perspectives.
          Our selection criteria prioritize editorial independence, fact-checking standards,
          and ideological diversity.
        </p>
      </div>

      <section className="sources-info">
        <h2>Source Selection Principles</h2>
        <ul>
          {criteria.length > 0 ? (
            criteria.map((item, idx) => <li key={idx}>{item}</li>)
          ) : (
            <>
              <li><strong>Diversity:</strong> Sources span the ideological spectrum</li>
              <li><strong>Credibility:</strong> Established editorial standards and fact-checking</li>
              <li><strong>Transparency:</strong> Clear attribution and sourcing practices</li>
              <li><strong>Independence:</strong> Editorial independence from external influence</li>
            </>
          )}
        </ul>
      </section>

      <div className="sources-grid">
        {sources.map((source, idx) => {
          const lean = source.documented_lean || source.bias_label;
          return (
            <article key={source.name || idx} className="source-card card">
              <div className="source-card-header">
                <h3 className="source-card-title">{source.name}</h3>
                {lean && <span className="badge badge-secondary">{lean}</span>}
              </div>

              {source.url && (
                <a
                  href={source.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="source-url"
                >
                  {source.url}
                </a>
              )}

              {(source.rationale || source.description) && (
                <p className="source-description">
                  {source.rationale || source.description}
                </p>
              )}

              <div className="source-metadata">
                {source.fact_check_rating && (
                  <div className="source-meta-item">
                    <strong>Fact-Check Rating:</strong> {source.fact_check_rating}
                  </div>
                )}
                {source.type && (
                  <div className="source-meta-item">
                    <strong>Feed Type:</strong> {source.type.toUpperCase()}
                  </div>
                )}
                {source.added_date && (
                  <div className="source-meta-item">
                    <strong>Added:</strong> {source.added_date}
                  </div>
                )}
                <div className="source-meta-item">
                  <strong>Articles Indexed:</strong> {source.article_count ?? 0}
                </div>
                {source.last_fetch && (
                  <div className="source-meta-item">
                    <strong>Last Fetched:</strong> {formatDate(source.last_fetch)}
                  </div>
                )}
              </div>
            </article>
          );
        })}
      </div>

      <section className="sources-methodology">
        <h2>Methodology</h2>
        <p>
          Sources are selected through a rigorous evaluation process considering:
        </p>
        <ol>
          <li>Historical accuracy and correction policies</li>
          <li>Editorial independence and transparency</li>
          <li>Fact-checking practices and source attribution</li>
          <li>Representation of diverse perspectives</li>
          <li>Professional journalism standards</li>
        </ol>
        <p>
          We continuously monitor source quality and adjust our selection as needed.
          For detailed methodology, see our <Link to="/transparency">Transparency page</Link>.
        </p>
      </section>
    </div>
  );
}

export default SourceList;
