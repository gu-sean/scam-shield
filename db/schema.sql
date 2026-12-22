-- 사기 탐지 서비스 DB 스키마 (PostgreSQL + pgvector)
-- 사용자 원문은 저장하지 않는다. 개인정보가 들어갈 수 있는 값은 SHA-256 해시로만 보관한다.

CREATE EXTENSION IF NOT EXISTS vector;

-- 사기 사례 원문 (RAG 출처)
CREATE TABLE IF NOT EXISTS scam_case (
  id            BIGSERIAL PRIMARY KEY,
  scam_type     TEXT NOT NULL CHECK (scam_type IN ('phishing', 'impersonation', 'secondhand')),
  title         TEXT NOT NULL,
  source_name   TEXT NOT NULL,        -- 경찰청, 금감원, KISA 등
  source_url    TEXT NOT NULL UNIQUE,
  license       TEXT,                 -- 공공누리 유형 (KOGL-1 = 제1유형 출처표시)
  published_at  DATE,
  fingerprint   TEXT UNIQUE,          -- 본문 해시: 여러 부처가 올린 같은 보도자료 중복 제거
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 사례를 나눈 청크와 임베딩 (bge-m3 = 1024차원)
CREATE TABLE IF NOT EXISTS case_chunk (
  id         BIGSERIAL PRIMARY KEY,
  case_id    BIGINT NOT NULL REFERENCES scam_case(id) ON DELETE CASCADE,
  scam_type  TEXT NOT NULL CHECK (scam_type IN ('phishing', 'impersonation', 'secondhand')),
  content    TEXT NOT NULL,
  embedding  VECTOR(1024) NOT NULL
);
CREATE INDEX IF NOT EXISTS case_chunk_embedding_idx
  ON case_chunk USING hnsw (embedding vector_cosine_ops);

-- 피싱 URL·도메인 블랙리스트
CREATE TABLE IF NOT EXISTS blocklist_url (
  id          BIGSERIAL PRIMARY KEY,
  url_hash    TEXT UNIQUE NOT NULL,
  domain      TEXT NOT NULL,
  source      TEXT NOT NULL CHECK (source IN ('urlhaus', 'safe_browsing', 'user_report', 'manual')),
  host_level  BOOLEAN NOT NULL DEFAULT true,  -- false = 공유 호스트라 URL 전체 일치로만 매칭
  first_seen  TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seen   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS blocklist_url_domain_idx ON blocklist_url (domain);
CREATE INDEX IF NOT EXISTS blocklist_url_last_seen_idx ON blocklist_url (last_seen);

-- 사칭 대상 브랜드와 공식 도메인 (지금은 backend/app/detection/brands.py에 시드가 있다)
CREATE TABLE IF NOT EXISTS protected_brand (
  id               BIGSERIAL PRIMARY KEY,
  name             TEXT NOT NULL UNIQUE,
  keywords         TEXT[] NOT NULL,
  official_domains TEXT[] NOT NULL
);

-- 신고된 계좌·전화번호 (해시만 저장)
CREATE TABLE IF NOT EXISTS reported_identifier (
  id            BIGSERIAL PRIMARY KEY,
  kind          TEXT NOT NULL CHECK (kind IN ('account', 'phone')),
  value_hash    TEXT NOT NULL,
  report_count  INT NOT NULL DEFAULT 1,
  verified      BOOLEAN NOT NULL DEFAULT false,
  UNIQUE (kind, value_hash)
);

-- 번호 신고 기록: 설치(해시)마다 한 표. 서로 다른 설치 3곳 이상이, 서로 다른 네트워크 3곳 이상에서 신고해야 반영한다
CREATE TABLE IF NOT EXISTS reported_identifier_vote (
  kind           TEXT NOT NULL CHECK (kind IN ('account', 'phone')),
  value_hash     TEXT NOT NULL,
  reporter_hash  TEXT NOT NULL,
  network_hash   TEXT NOT NULL DEFAULT '',  -- 신고한 곳의 IP 대역(/24, /48) 해시. IP 원문은 저장하지 않는다
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (kind, value_hash, reporter_hash)
);

-- 위험하다고 나온 글 속 번호의 7일 집계 (backend/app/sightings.py).
-- 세 값 모두 서버 비밀값으로 만든 HMAC이다. 설치·네트워크 값은 번호마다 달라 서로 이을 수 없다
CREATE TABLE IF NOT EXISTS identifier_sighting (
  value_key     TEXT NOT NULL,
  reporter_key  TEXT NOT NULL,
  network_key   TEXT NOT NULL,
  seen_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (value_key, reporter_key)
);
CREATE INDEX IF NOT EXISTS identifier_sighting_seen_at_idx ON identifier_sighting (seen_at);

-- 검사 결과 캐시 (24시간)
CREATE TABLE IF NOT EXISTS check_cache (
  input_hash  TEXT PRIMARY KEY,
  kind        TEXT NOT NULL CHECK (kind IN ('url', 'text')),
  result      JSONB NOT NULL,
  expires_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS check_cache_expires_idx ON check_cache (expires_at);

-- 오탐·미탐 신고
CREATE TABLE IF NOT EXISTS feedback (
  id              BIGSERIAL PRIMARY KEY,
  input_hash      TEXT NOT NULL,
  kind            TEXT NOT NULL CHECK (kind IN ('false_positive', 'false_negative')),
  target          TEXT NOT NULL DEFAULT 'text' CHECK (target IN ('url', 'text')),
  masked_excerpt  TEXT,               -- 마스킹된 일부만 (URL은 호스트까지만)
  install_id      TEXT NOT NULL,      -- 설치 ID의 해시

  status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected')),
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (input_hash, kind, install_id)
);

-- ---------------------------------------------------------------------------
-- 이미 만든 DB를 올리는 변경 (여러 번 실행해도 안전)
-- ---------------------------------------------------------------------------
ALTER TABLE blocklist_url ADD COLUMN IF NOT EXISTS host_level BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE blocklist_url DROP CONSTRAINT IF EXISTS blocklist_url_source_check;
ALTER TABLE blocklist_url ADD CONSTRAINT blocklist_url_source_check
  CHECK (source IN ('urlhaus', 'safe_browsing', 'user_report', 'manual'));

ALTER TABLE scam_case ADD COLUMN IF NOT EXISTS fingerprint TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS scam_case_fingerprint_key ON scam_case (fingerprint);
CREATE UNIQUE INDEX IF NOT EXISTS scam_case_source_url_key ON scam_case (source_url);
ALTER TABLE case_chunk ADD COLUMN IF NOT EXISTS scam_type TEXT NOT NULL DEFAULT 'phishing'
  CHECK (scam_type IN ('phishing', 'impersonation', 'secondhand'));

ALTER TABLE feedback ADD COLUMN IF NOT EXISTS target TEXT NOT NULL DEFAULT 'text' CHECK (target IN ('url', 'text'));
CREATE UNIQUE INDEX IF NOT EXISTS feedback_once_per_install ON feedback (input_hash, kind, install_id);
ALTER TABLE reported_identifier_vote ADD COLUMN IF NOT EXISTS network_hash TEXT NOT NULL DEFAULT '';
