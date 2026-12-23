# Talk-Less Platform - Deployment Guide

## Table of Contents
1. [Prerequisites](#prerequisites)
2. [Quick Start with Docker Compose](#quick-start-with-docker-compose)
3. [Production Deployment](#production-deployment)
4. [Configuration](#configuration)
5. [Monitoring](#monitoring)
6. [Troubleshooting](#troubleshooting)
7. [Security Considerations](#security-considerations)

## Prerequisites

### Required
- Docker 20.10+ and Docker Compose 2.0+
- At least 2GB RAM
- At least 10GB disk space

### Optional
- OpenAI API key, Anthropic API key, or local Ollama server (`OLLAMA_BASE_URL`) for LLM summarization (otherwise the pipeline uses deterministic cited extractive fallback)

### Recommended
- 4GB+ RAM for production
- 50GB+ disk space for long-term storage
- SSL/TLS certificate for HTTPS
- Domain name

## Quick Start with Docker Compose

### 1. Clone the Repository

```bash
git clone https://github.com/UnaverageDeveloper/Talk-Less.git
cd Talk-Less
```

### 2. Configure Environment

```bash
# Copy the example environment file
cp .env.example .env

# Edit .env and add your API keys
nano .env  # or use your preferred editor
```

Example `.env` variables:
```env
DB_PASSWORD=your_secure_password_here
# Optional LLM configuration (falls back to extractive synthesis if unset)
OPENAI_API_KEY=sk-your-openai-key-here
# ANTHROPIC_API_KEY=sk-ant-your-anthropic-key-here
# OLLAMA_BASE_URL=http://host.docker.internal:11434
# PIPELINE_INTERVAL_MINUTES=30
```

### 3. Start Services

`docker-compose.yml` runs 6 services: `redis`, `postgres`, `api` (runs `alembic upgrade head` before starting `uvicorn`), `celery-worker`, `celery-beat`, and `frontend` (Vite production build in `dist/` built on `node:22-alpine` and served by nginx on port `3000:80`).

```bash
# Start all services
docker compose up -d

# Check status
docker compose ps

# View logs
docker compose logs -f
```

### 4. Verify Installation

```bash
# Check API health and Prometheus metrics
curl http://localhost:8000/health
curl http://localhost:8000/metrics

# Access API documentation
open http://localhost:8000/docs
```

## Production Deployment

### Architecture Overview

```
┌─────────────┐
│   Client    │
└──────┬──────┘
       │
┌──────▼──────────────────────────────┐
│      Reverse Proxy (nginx)          │
│   HTTPS, Rate Limiting, Caching     │
└──────┬──────────────────────────────┘
       │
┌──────▼───────────┐    ┌──────────────────┐
│   Talk-Less API  │───▶│      Redis       │
│  (FastAPI +      │    │ (Cache + Celery) │
│   /metrics)      │    └────────▲─────────┘
└──────┬───────────┘             │
       │                ┌────────┴─────────┐
       │                │   celery-beat    │
       │                │   (Scheduler)    │
       │                └────────┬─────────┘
       ▼                         │
┌──────────────────┐    ┌────────▼─────────┐
│    PostgreSQL    │◀───│  celery-worker   │
│ (Alembic Schema) │    │ (Pipeline Runs)  │
└──────────────────┘    └──────────────────┘
```

### Step 1: Server Setup

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Install Docker Compose
sudo apt install docker-compose-plugin

# Create application directory
sudo mkdir -p /opt/talkless
cd /opt/talkless
```

### Step 2: Configure Firewall

```bash
# Allow SSH, HTTP, and HTTPS
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

### Step 3: Set Up SSL/TLS (Recommended)

Using Let's Encrypt with Certbot:

```bash
# Install Certbot
sudo apt install certbot python3-certbot-nginx

# Obtain certificate
sudo certbot certonly --standalone -d your-domain.com

# Certificates will be at:
# /etc/letsencrypt/live/your-domain.com/fullchain.pem
# /etc/letsencrypt/live/your-domain.com/privkey.pem
```

### Step 4: Configure nginx Reverse Proxy

Create `/etc/nginx/sites-available/talkless`:

```nginx
upstream talkless_api {
    server localhost:8000;
}

# Redirect HTTP to HTTPS
server {
    listen 80;
    server_name your-domain.com;
    return 301 https://$server_name$request_uri;
}

# HTTPS server
server {
    listen 443 ssl http2;
    server_name your-domain.com;

    # SSL configuration
    ssl_certificate /etc/letsencrypt/live/your-domain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-domain.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;

    # Security headers
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-XSS-Protection "1; mode=block" always;

    # CORS headers (Talk-Less is public API)
    add_header Access-Control-Allow-Origin "*" always;
    add_header Access-Control-Allow-Methods "GET, OPTIONS" always;
    add_header Access-Control-Allow-Headers "Content-Type" always;

    # Rate limiting
    limit_req_zone $binary_remote_addr zone=api:10m rate=10r/s;
    limit_req zone=api burst=20 nodelay;

    # Proxy to API
    location / {
        proxy_pass http://talkless_api;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Timeouts
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }

    # Cache static responses
    location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
        proxy_pass http://talkless_api;
        expires 7d;
        add_header Cache-Control "public, immutable";
    }
}
```

Enable the site:

```bash
sudo ln -s /etc/nginx/sites-available/talkless /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

### Step 5: Deploy with Docker Compose

```bash
# Clone repository
cd /opt/talkless
git clone https://github.com/UnaverageDeveloper/Talk-Less.git .

# Configure environment
cp .env.example .env
nano .env  # Add your configuration

# Start services
docker-compose up -d

# Enable auto-restart
docker-compose restart
```

### Step 6: Set Up Automatic Updates

Create `/opt/talkless/update.sh`:

```bash
#!/bin/bash
# Talk-Less Auto-Update Script

cd /opt/talkless

# Pull latest changes
git pull origin main

# Rebuild and restart
docker-compose build --no-cache
docker-compose up -d

# Cleanup old images
docker image prune -f

echo "Update completed at $(date)"
```

Make executable and schedule:

```bash
chmod +x /opt/talkless/update.sh

# Add to crontab (weekly updates)
(crontab -l 2>/dev/null; echo "0 3 * * 0 /opt/talkless/update.sh >> /var/log/talkless-update.log 2>&1") | crontab -
```

## Configuration

### Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `DB_PASSWORD` | Yes | `changeme` | PostgreSQL password |
| `OPENAI_API_KEY` | No* | - | OpenAI API key for `gpt-*` models |
| `ANTHROPIC_API_KEY` | No* | - | Anthropic API key for `claude-*` models |
| `OLLAMA_BASE_URL` | No* | `http://localhost:11434` | Ollama server URL when `model` is `ollama/<name>` |
| `LOG_LEVEL` | No | `INFO` | Logging level (`DEBUG`/`INFO`/`WARNING`/`ERROR`) |
| `REDIS_URL` | No | `redis://redis:6379/0` | Redis connection URL (article cache and Celery fallback) |
| `DATABASE_URL` | No | `sqlite:///./talkless.db` | SQLAlchemy / Alembic DB URL (auto-set to PostgreSQL in Compose) |
| `CELERY_BROKER_URL` | No | `REDIS_URL` | Celery broker URL |
| `CELERY_RESULT_BACKEND` | No | `REDIS_URL` | Celery result backend URL |
| `PIPELINE_INTERVAL_MINUTES` | No | `30` | Celery Beat interval between scheduled pipeline runs |
| `VITE_API_URL` | No | `/api` (Docker) / `http://localhost:8000` (dev) | Frontend build-time API base URL (`frontend/Dockerfile` ARG) |

\*If no LLM key or Ollama model is configured, the pipeline falls back to deterministic cited extractive synthesis when `fallback_to_extractive: true`.

### Pipeline Configuration

Edit `backend/config/pipeline_config.yaml`:

```yaml
# Article grouping settings
comparison:
  min_articles_per_group: 2
  similarity_threshold: 0.7
  clustering_method: "agglomerative"   # "agglomerative" or legacy "dbscan"
  clustering_linkage: "complete"       # "complete" or "average"
  tfidf_similarity_threshold: 0.20
  embedding_model: "all-MiniLM-L6-v2"  # or "tfidf"
  max_articles_per_group: 10

# Summarization settings
summarization:
  model: "gpt-4"                       # "gpt-4", "claude-...", "ollama/<name>", or "extractive"
  temperature: 0.3
  max_summary_length: 1000
  min_summary_length: 200
  require_citations: true
  fallback_to_extractive: true

# Bias detection thresholds
bias_detection:
  enabled: true
  min_confidence: "low"
  generate_reports: true
```

### Adding News Sources

Edit `backend/config/sources.yaml`:

```yaml
sources:
  - name: "Your News Source"
    url: "https://example.com/rss"
    type: "rss"
    documented_lean: "center"
    rationale: "Well-established, fact-focused reporting"
    fact_check_rating: "high"
    added_date: "2026-12-24"
    rate_limit:
      requests_per_minute: 10
      burst: 20
```

## Monitoring

### Health Checks

```bash
# API health
curl https://your-domain.com/health

# Redis health
docker-compose exec redis redis-cli ping

# PostgreSQL health
docker-compose exec postgres pg_isready -U talkless
```

### Logs

```bash
# View all logs
docker-compose logs -f

# View specific service
docker compose logs -f api
docker compose logs -f celery-worker
docker compose logs -f celery-beat

# View last 100 lines
docker compose logs --tail=100 api
```

### Metrics

The API exposes non-PII Prometheus metrics at `GET /metrics` (no cookies, user, or IP labels):

```bash
curl http://localhost:8000/metrics
```

Exposed series include:
- `talkless_http_requests_total` and `talkless_http_request_duration_seconds` (by `method`, route template, `status`)
- `talkless_summaries_total`, `talkless_source_articles_total`, `talkless_bias_indicators_total`, `talkless_pipeline_runs_total`
- Latest pipeline run status (`running`/`completed`/`failed`), timestamp, and item counts

## Troubleshooting

### Pipeline Not Running

```bash
# Check Celery worker and Beat logs
docker compose logs celery-worker celery-beat

# Manually trigger pipeline
docker compose exec celery-worker python -m backend.pipeline.run

# Check environment variables
docker compose exec celery-worker env | grep -E '(OPENAI|ANTHROPIC|OLLAMA|DATABASE|REDIS|CELERY|PIPELINE)'
```

### API Not Responding

```bash
# Check API logs
docker-compose logs api

# Test internal connectivity
docker-compose exec api curl http://localhost:8000/health

# Restart API
docker-compose restart api
```

### Database Issues

```bash
# Check PostgreSQL logs
docker-compose logs postgres

# Connect to database
docker-compose exec postgres psql -U talkless -d talkless

# Check connections
docker-compose exec postgres psql -U talkless -d talkless -c "SELECT count(*) FROM pg_stat_activity;"
```

### Redis Connection Issues

```bash
# Check Redis logs
docker-compose logs redis

# Test Redis
docker-compose exec redis redis-cli ping

# Check memory usage
docker-compose exec redis redis-cli info memory
```

### Out of Memory

```bash
# Check container memory
docker stats

# Increase Docker memory limit
# Edit /etc/docker/daemon.json:
{
  "default-ulimits": {
    "memlock": {
      "Hard": -1,
      "Name": "memlock",
      "Soft": -1
    }
  }
}

# Restart Docker
sudo systemctl restart docker
```

## Security Considerations

### 1. API Keys

- **Never commit** `.env` to version control
- Rotate API keys regularly
- Use read-only API keys where possible
- Monitor API usage for anomalies

### 2. Database Security

```bash
# Use strong passwords
openssl rand -base64 32

# Restrict database access
# Edit docker-compose.yml to remove public ports in production
```

### 3. Network Security

- Use firewall rules to restrict access
- Keep services updated
- Monitor logs for suspicious activity
- Use HTTPS everywhere

### 4. AGPL v3 Compliance

Remember: Talk-Less is licensed under AGPL v3

- All modifications must be open-sourced
- If you deploy as a network service, source code must be available
- Include link to source code in API responses
- Maintain AGPL v3 license headers

### 5. Backup Strategy

```bash
# Backup script
#!/bin/bash
DATE=$(date +%Y%m%d_%H%M%S)

# Backup database
docker-compose exec -T postgres pg_dump -U talkless talkless | gzip > backup_${DATE}.sql.gz

# Backup configuration
tar -czf config_${DATE}.tar.gz backend/config/

# Upload to secure location
# aws s3 cp backup_${DATE}.sql.gz s3://your-bucket/backups/
```

## Scaling Considerations

### Horizontal Scaling

For high traffic:

1. **Multiple API instances** behind load balancer
2. **Separate pipeline workers** for parallel processing
3. **Redis cluster** for distributed caching
4. **PostgreSQL read replicas** for query distribution

### Vertical Scaling

- Increase RAM for embedding model cache
- Use GPU instances for faster article processing
- SSD storage for database performance

## Support

- **Documentation**: https://github.com/UnaverageDeveloper/Talk-Less
- **Issues**: https://github.com/UnaverageDeveloper/Talk-Less/issues
- **License**: AGPL v3.0-or-later

---

**Remember**: Talk-Less is a public good project. No monetization, no tracking, no ads. Keep it that way.
