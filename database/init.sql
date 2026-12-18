-- CompetitorIQ MySQL 8 Schema (Additive & Non-Destructive)
-- Creates the competitoriq database and its 6 core tables if they do not exist.

CREATE DATABASE IF NOT EXISTS competitoriq
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE competitoriq;

CREATE TABLE IF NOT EXISTS competitors (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(150) NOT NULL,
  slug VARCHAR(150) NOT NULL,
  website_url VARCHAR(500) NULL,
  logo_url VARCHAR(500) NULL,
  description TEXT NULL,
  industry VARCHAR(150) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  CONSTRAINT uq_competitors_name UNIQUE (name),
  CONSTRAINT uq_competitors_slug UNIQUE (slug),
  INDEX ix_competitors_is_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS sources (
  id INT AUTO_INCREMENT PRIMARY KEY,
  competitor_id INT NOT NULL,
  source_name VARCHAR(200) NOT NULL,
  source_type VARCHAR(32) NOT NULL,
  url VARCHAR(700) NOT NULL,
  canonical_url VARCHAR(700) NOT NULL,
  max_items INT NOT NULL DEFAULT 5,
  link_selector VARCHAR(300) NULL,
  article_link_pattern VARCHAR(500) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  last_collected_at DATETIME(6) NULL,
  last_status VARCHAR(32) NULL,
  last_error TEXT NULL,
  last_items_collected INT NOT NULL DEFAULT 0,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  CONSTRAINT fk_sources_competitor_id FOREIGN KEY (competitor_id)
    REFERENCES competitors(id) ON DELETE RESTRICT,
  CONSTRAINT uq_sources_canonical_url UNIQUE (canonical_url),
  INDEX ix_sources_competitor_active (competitor_id, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS collected_content (
  id INT AUTO_INCREMENT PRIMARY KEY,
  competitor_id INT NOT NULL,
  source_id INT NULL,
  source_type VARCHAR(32) NOT NULL,
  source_url VARCHAR(1000) NOT NULL,
  canonical_url VARCHAR(700) NOT NULL,
  url_dedup_key VARCHAR(700) NOT NULL,
  title VARCHAR(500) NOT NULL,
  content LONGTEXT NOT NULL,
  summary TEXT NULL,
  author VARCHAR(255) NULL,
  tags_json JSON NULL,
  content_hash CHAR(64) NOT NULL,
  published_at DATETIME(6) NULL,
  published_at_raw VARCHAR(128) NULL,
  collected_at DATETIME(6) NOT NULL,
  processing_status VARCHAR(32) NOT NULL DEFAULT 'pending',
  processing_error TEXT NULL,
  CONSTRAINT fk_collected_content_competitor_id FOREIGN KEY (competitor_id)
    REFERENCES competitors(id) ON DELETE RESTRICT,
  CONSTRAINT fk_collected_content_source_id FOREIGN KEY (source_id)
    REFERENCES sources(id) ON DELETE SET NULL,
  CONSTRAINT uq_collected_content_hash UNIQUE (content_hash),
  CONSTRAINT uq_collected_content_url_dedup_key UNIQUE (url_dedup_key),
  INDEX ix_collected_content_canonical_url (canonical_url),
  INDEX ix_collected_content_competitor_collected (competitor_id, collected_at),
  INDEX ix_collected_content_published_at (published_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS competitor_events (
  id INT AUTO_INCREMENT PRIMARY KEY,
  competitor_id INT NOT NULL,
  content_id INT NOT NULL,
  title VARCHAR(500) NOT NULL,
  summary TEXT NOT NULL,
  description TEXT NOT NULL,
  category VARCHAR(64) NOT NULL,
  importance VARCHAR(16) NOT NULL,
  confidence VARCHAR(16) NOT NULL,
  is_relevant TINYINT(1) NOT NULL DEFAULT 1,
  key_features_json JSON NULL,
  verified_facts_json JSON NULL,
  evidence_quotes_json JSON NULL,
  prices_or_metrics_json JSON NULL,
  business_significance TEXT NOT NULL,
  potential_competitive_impact TEXT NOT NULL,
  evidence_strength_rationale TEXT NOT NULL,
  source_url VARCHAR(1000) NOT NULL,
  canonical_url VARCHAR(700) NOT NULL,
  published_at DATETIME(6) NULL,
  collected_at DATETIME(6) NOT NULL,
  extraction_model VARCHAR(128) NOT NULL,
  extracted_at DATETIME(6) NOT NULL,
  hindsight_bank_id VARCHAR(128) NOT NULL,
  hindsight_document_id VARCHAR(128) NOT NULL,
  hindsight_status VARCHAR(32) NOT NULL,
  hindsight_items_count INT NOT NULL DEFAULT 0,
  hindsight_error TEXT NULL,
  hindsight_retained_at DATETIME(6) NULL,
  is_new TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  CONSTRAINT fk_competitor_events_competitor_id FOREIGN KEY (competitor_id)
    REFERENCES competitors(id) ON DELETE RESTRICT,
  CONSTRAINT fk_competitor_events_content_id FOREIGN KEY (content_id)
    REFERENCES collected_content(id) ON DELETE RESTRICT,
  CONSTRAINT uq_competitor_events_content_id UNIQUE (content_id),
  INDEX ix_competitor_events_competitor_pub (competitor_id, published_at),
  INDEX ix_competitor_events_category (category),
  INDEX ix_competitor_events_importance (importance),
  INDEX ix_competitor_events_hindsight_doc (hindsight_document_id),
  INDEX ix_competitor_events_hindsight_status (hindsight_status),
  INDEX ix_competitor_events_is_new (is_new)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS reports (
  id INT AUTO_INCREMENT PRIMARY KEY,
  competitor_id INT NULL,
  title VARCHAR(300) NOT NULL,
  report_type VARCHAR(64) NOT NULL,
  summary TEXT NOT NULL,
  content LONGTEXT NOT NULL,
  hindsight_bank_id VARCHAR(128) NULL,
  based_on_count INT NOT NULL DEFAULT 0,
  metadata_json JSON NULL,
  created_at DATETIME(6) NOT NULL,
  CONSTRAINT fk_reports_competitor_id FOREIGN KEY (competitor_id)
    REFERENCES competitors(id) ON DELETE RESTRICT,
  INDEX ix_reports_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS notifications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  competitor_id INT NULL,
  event_id INT NULL,
  title VARCHAR(300) NOT NULL,
  message TEXT NOT NULL,
  severity VARCHAR(32) NOT NULL DEFAULT 'info',
  is_read TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME(6) NOT NULL,
  CONSTRAINT fk_notifications_competitor_id FOREIGN KEY (competitor_id)
    REFERENCES competitors(id) ON DELETE RESTRICT,
  CONSTRAINT fk_notifications_event_id FOREIGN KEY (event_id)
    REFERENCES competitor_events(id) ON DELETE SET NULL,
  INDEX ix_notifications_unread_created (is_read, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
