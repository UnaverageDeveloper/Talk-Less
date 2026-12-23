/*
 * Talk-Less Transparency Page Component
 * Copyright (C) 2026 Talk-Less Contributors
 * Licensed under AGPL-3.0-or-later
 */

import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { fetchApi, formatDate, REPO_URL } from '../api';
import './Transparency.css';

function Transparency() {
  const [transparencyData, setTransparencyData] = useState(null);

  useEffect(() => {
    let active = true;
    fetchApi('/transparency')
      .then((data) => {
        if (active) setTransparencyData(data);
      })
      .catch(() => {
        // Static documentation remains usable even if backend is offline
      });
    return () => {
      active = false;
    };
  }, []);

  const stats = transparencyData?.pipeline_stats;
  const totals = transparencyData?.totals;
  const config = transparencyData?.configuration;

  return (
    <div className="transparency-page">
      <div className="page-header">
        <h1>Transparency Report</h1>
        <p className="page-subtitle">
          Complete transparency about our methods, algorithms, and limitations
        </p>
      </div>

      {stats && (
        <section className="transparency-section card">
          <h2>Live Pipeline Audit</h2>
          <div className="criteria-grid">
            <div className="criteria-item">
              <h4>Last Pipeline Run</h4>
              <p>
                {stats.last_run ? formatDate(stats.last_run) : 'No runs recorded yet'}
                {stats.last_status ? ` (${stats.last_status})` : ''}
              </p>
            </div>
            <div className="criteria-item">
              <h4>Stored Summaries</h4>
              <p>{totals?.summaries ?? 0} total ({stats.summaries_generated ?? 0} last run)</p>
            </div>
            <div className="criteria-item">
              <h4>Articles Processed</h4>
              <p>{totals?.source_articles ?? 0} indexed ({stats.articles_fetched ?? 0} last run)</p>
            </div>
            <div className="criteria-item">
              <h4>Bias Indicators Logged</h4>
              <p>{totals?.bias_indicators ?? 0} total ({stats.bias_indicators_detected ?? 0} last run)</p>
            </div>
          </div>
          {config && (
            <p className="note">
              <strong>Active Configuration:</strong> {config.configured_sources} configured source(s),{' '}
              model <code>{config.summarization_model}</code>, similarity threshold{' '}
              <code>{config.similarity_threshold}</code>, {config.loaded_word_rules} loaded-word rules,{' '}
              and {config.attribution_rules} attribution rules.
            </p>
          )}
        </section>
      )}

      <section className="transparency-section card">
        <h2>Overview</h2>
        <p>
          This page documents everything about how Talk-Less works. We believe
          transparency is essential for any platform that aggregates and summarizes
          news content.
        </p>
      </section>

      <section className="transparency-section card">
        <h2>Technical Architecture</h2>

        <h3>Pipeline Components</h3>
        <dl className="definition-list">
          <dt>Article Ingestion</dt>
          <dd>
            Articles are collected via RSS feeds and public APIs. We fetch metadata
            (title, URL, publish date, source) and content. No paywalled content
            is accessed.
          </dd>

          <dt>Clustering Algorithm</dt>
          <dd>
            We use DBSCAN clustering with sentence transformer embeddings
            (all-MiniLM-L6-v2, with TF-IDF fallback) to group articles about the same topic.
          </dd>

          <dt>Perspective Analysis</dt>
          <dd>
            Within each cluster, we identify different perspectives across configured
            sources to help ensure diverse viewpoint representation.
          </dd>

          <dt>Summary Generation</dt>
          <dd>
            Summaries are generated using large language models (GPT-4 or Claude, with
            deterministic cited synthesis fallback) emphasizing multi-perspective synthesis
            and citation requirements.
          </dd>

          <dt>Bias Detection</dt>
          <dd>
            Rule-based system checks for loaded language, weak attribution, omission
            flags, and framing issues. Results are displayed transparently.
          </dd>
        </dl>
      </section>

      <section className="transparency-section card">
        <h2>Source Selection Criteria</h2>

        <p>News sources are evaluated on:</p>

        <div className="criteria-grid">
          <div className="criteria-item">
            <h4>Editorial Independence</h4>
            <p>
              Sources must demonstrate independence from political parties,
              governments, or corporate interests that compromise editorial
              judgment.
            </p>
          </div>

          <div className="criteria-item">
            <h4>Fact-Checking Standards</h4>
            <p>
              Must have published corrections policies and demonstrated
              commitment to factual accuracy.
            </p>
          </div>

          <div className="criteria-item">
            <h4>Source Attribution</h4>
            <p>
              Articles must clearly cite sources for claims and distinguish
              between reporting and opinion.
            </p>
          </div>

          <div className="criteria-item">
            <h4>Ideological Diversity</h4>
            <p>
              We intentionally include sources across the political spectrum
              to ensure multiple perspectives.
            </p>
          </div>

          <div className="criteria-item">
            <h4>Professional Standards</h4>
            <p>
              Adherence to journalism ethics codes and professional standards
              organizations.
            </p>
          </div>

          <div className="criteria-item">
            <h4>Technical Accessibility</h4>
            <p>
              Must provide RSS feeds or public APIs that don't require
              authentication or payment.
            </p>
          </div>
        </div>

        <p className="note">
          <strong>Important:</strong> Inclusion does not imply endorsement.
          We include sources we disagree with to ensure perspective diversity.
        </p>
      </section>

      <section className="transparency-section card">
        <h2>Bias Detection Methodology</h2>

        <h3>What We Check For</h3>
        <ul>
          <li>
            <strong>Loaded Language:</strong> Emotionally charged words and phrases
            that reveal bias (e.g., "radical," "extreme," "heroic")
          </li>
          <li>
            <strong>Unsupported Claims:</strong> Statements presented as fact
            without clear source attribution
          </li>
          <li>
            <strong>Attribution Quality:</strong> Whether sources are named,
            credible, and relevant
          </li>
          <li>
            <strong>Framing:</strong> How issues are presented and what context
            is included or excluded
          </li>
          <li>
            <strong>Perspective Balance:</strong> Distribution of viewpoints
            in source articles
          </li>
        </ul>

        <h3>Limitations</h3>
        <p>Our bias detection is:</p>
        <ul>
          <li>Automated and may miss subtle biases</li>
          <li>Based on heuristics that aren't universally agreed upon</li>
          <li>Unable to detect all forms of bias (e.g., selection bias)</li>
          <li>Continuously evolving as we improve our methods</li>
        </ul>
      </section>

      <section className="transparency-section card">
        <h2>Privacy & Data Collection</h2>

        <div className="privacy-statement">
          <h3>What We DON'T Collect:</h3>
          <ul>
            <li>No cookies</li>
            <li>No user tracking or analytics</li>
            <li>No IP address tracking profiles</li>
            <li>No user accounts or profiles</li>
            <li>No personalization based on your behavior</li>
            <li>No data sharing with third parties</li>
          </ul>
        </div>
      </section>

      <section className="transparency-section card">
        <h2>Algorithm Transparency</h2>

        <p>
          All our code is open source under the AGPL-3.0 license.
        </p>

        <p>
          <a
            href={REPO_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="button"
          >
            View Source Code on GitHub →
          </a>
        </p>
      </section>

      <section className="transparency-section card">
        <h2>Accountability & Feedback</h2>

        <p>
          We welcome scrutiny and feedback. If you find errors, biases, or problems:
        </p>

        <ul>
          <li>
            Open an issue on{' '}
            <a
              href={`${REPO_URL}/issues`}
              target="_blank"
              rel="noopener noreferrer"
            >
              GitHub
            </a>
          </li>
          <li>Review and suggest changes to our source list</li>
          <li>Propose improvements to bias detection rules</li>
          <li>Contribute code to fix issues you identify</li>
        </ul>
      </section>

      <section className="transparency-section card cta-section">
        <h2>Questions?</h2>
        <p>
          For more information about our approach and principles:
        </p>
        <div className="cta-buttons">
          <Link to="/about" className="button">
            Learn About Our Mission
          </Link>
          <Link to="/sources" className="button">
            View Our Sources
          </Link>
        </div>
      </section>
    </div>
  );
}

export default Transparency;
