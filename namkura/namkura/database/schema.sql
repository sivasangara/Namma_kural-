-- =====================================================================
-- NammaSolution — MySQL schema
-- Pilot: Sholinganallur, Chennai, Tamil Nadu, India
--
-- Revenue/taluk fields and GCC zone/ward fields are kept SEPARATE.
-- Ward numbers are intentionally left NULL/configurable; populate them
-- from the current official Greater Chennai Corporation source via the
-- admin screen rather than hardcoding outdated data here.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS nammaseolution
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE nammaseolution;

-- ---------------------------------------------------------------- users
CREATE TABLE IF NOT EXISTS users (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(160) NOT NULL,
  mobile      VARCHAR(20)  NOT NULL,
  email       VARCHAR(160) NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_users_mobile (mobile)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ----------------------------------------------------------- complaints
CREATE TABLE IF NOT EXISTS complaints (
  id                  INT AUTO_INCREMENT PRIMARY KEY,
  complaint_code      VARCHAR(32)  NOT NULL UNIQUE,
  user_id             INT          NOT NULL,
  sms_consent_at      DATETIME     NULL,

  category            VARCHAR(64)  NOT NULL,
  description         TEXT         NULL,
  ai_detected_issue   VARCHAR(120) NULL,
  ai_confidence       FLOAT        NULL,
  ai_mode             VARCHAR(32)  NULL,
  severity            VARCHAR(16)  NOT NULL,
  severity_reason     TEXT         NULL,

  latitude            DOUBLE       NOT NULL,
  longitude           DOUBLE       NOT NULL,
  gps_accuracy        FLOAT        NULL,
  address             VARCHAR(255) NULL,

  locality            VARCHAR(120) NULL,
  -- revenue administration
  taluk               VARCHAR(120) NULL,
  district            VARCHAR(120) NULL,
  -- GCC civic administration
  zone                VARCHAR(120) NULL,
  ward                VARCHAR(60)  NULL,

  suggested_authority VARCHAR(160) NULL,
  status              VARCHAR(32)  NOT NULL DEFAULT 'Reported',
  image_url           VARCHAR(255) NULL,
  is_demo             TINYINT(1)   NOT NULL DEFAULT 0,

  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                      ON UPDATE CURRENT_TIMESTAMP,

  CONSTRAINT fk_complaint_user FOREIGN KEY (user_id) REFERENCES users(id)
    ON DELETE CASCADE,
  INDEX idx_complaints_status (status),
  INDEX idx_complaints_severity (severity),
  INDEX idx_complaints_category (category),
  INDEX idx_complaints_locality (locality),
  INDEX idx_complaints_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------- status_updates
CREATE TABLE IF NOT EXISTS status_updates (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  complaint_id  INT          NOT NULL,
  status        VARCHAR(32)  NOT NULL,
  remarks       TEXT         NULL,
  updated_by    VARCHAR(120) NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_status_complaint FOREIGN KEY (complaint_id)
    REFERENCES complaints(id) ON DELETE CASCADE,
  INDEX idx_status_complaint (complaint_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------------------------------------------------------- departments
CREATE TABLE IF NOT EXISTS departments (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(160) NOT NULL,
  category    VARCHAR(64)  NOT NULL,
  description TEXT         NULL,
  active      TINYINT(1)   NOT NULL DEFAULT 1,
  INDEX idx_departments_category (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------ locations
CREATE TABLE IF NOT EXISTS locations (
  id        INT AUTO_INCREMENT PRIMARY KEY,
  locality  VARCHAR(120) NOT NULL,
  taluk     VARCHAR(120) NULL,
  district  VARCHAR(120) NULL,
  zone      VARCHAR(120) NULL,
  ward      VARCHAR(60)  NULL,
  latitude  DOUBLE       NOT NULL,
  longitude DOUBLE       NOT NULL,
  INDEX idx_locations_locality (locality)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
