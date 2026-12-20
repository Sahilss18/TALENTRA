-- Talentra initial logical/physical schema
-- PostgreSQL 16+ recommended. pgvector and btree_gist are required.
-- IDs: BIGINT GENERATED ALWAYS AS IDENTITY. Timestamps: TIMESTAMPTZ (UTC).
-- Money: NUMERIC + ISO currency code. Names: singular snake_case.

BEGIN;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE SCHEMA IF NOT EXISTS master;
CREATE SCHEMA IF NOT EXISTS identity;
CREATE SCHEMA IF NOT EXISTS organisation;
CREATE SCHEMA IF NOT EXISTS profile;
CREATE SCHEMA IF NOT EXISTS jobs;
CREATE SCHEMA IF NOT EXISTS ai;
CREATE SCHEMA IF NOT EXISTS transparency;
CREATE SCHEMA IF NOT EXISTS sourcing;
CREATE SCHEMA IF NOT EXISTS gig;
CREATE SCHEMA IF NOT EXISTS billing;
CREATE SCHEMA IF NOT EXISTS licensing;
CREATE SCHEMA IF NOT EXISTS comms;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS integration;

-- Shared audit columns are repeated on business tables so each record is independently auditable.

-- 1. MASTER DATA -------------------------------------------------------------
CREATE TABLE master.country (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  iso2 CHAR(2) NOT NULL UNIQUE,
  iso3 CHAR(3) UNIQUE,
  name VARCHAR(150) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE master.state (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  country_id BIGINT NOT NULL REFERENCES master.country(id) ON DELETE RESTRICT,
  code VARCHAR(20), name VARCHAR(150) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(country_id, name)
);
CREATE TABLE master.city (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  state_id BIGINT NOT NULL REFERENCES master.state(id) ON DELETE RESTRICT,
  name VARCHAR(150) NOT NULL, latitude NUMERIC(9,6), longitude NUMERIC(9,6),
  source_name VARCHAR(100), source_place_ref VARCHAR(255), is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
  CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180), UNIQUE(state_id, name)
);
CREATE TABLE master.skill (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(80) NOT NULL UNIQUE, name VARCHAR(150) NOT NULL,
  category_code VARCHAR(50), is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE master.qualification (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(80) NOT NULL UNIQUE, name VARCHAR(150) NOT NULL,
  level_code VARCHAR(50), is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE master.industry (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(80) NOT NULL UNIQUE, name VARCHAR(150) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE master.job_role (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(80) NOT NULL UNIQUE, name VARCHAR(150) NOT NULL,
  industry_id BIGINT REFERENCES master.industry(id) ON DELETE SET NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE master.language (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(12) NOT NULL UNIQUE, name VARCHAR(100) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE master.lookup_type (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(80) NOT NULL UNIQUE, description VARCHAR(500)
);
CREATE TABLE master.lookup_value (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  lookup_type_id BIGINT NOT NULL REFERENCES master.lookup_type(id) ON DELETE RESTRICT,
  code VARCHAR(80) NOT NULL, display_name VARCHAR(150) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE, sort_order INTEGER NOT NULL DEFAULT 0,
  UNIQUE(lookup_type_id, code)
);
CREATE TABLE master.lookup_value_translation (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  lookup_value_id BIGINT NOT NULL REFERENCES master.lookup_value(id) ON DELETE CASCADE,
  language_id BIGINT NOT NULL REFERENCES master.language(id) ON DELETE RESTRICT,
  display_name VARCHAR(150) NOT NULL,
  UNIQUE(lookup_value_id, language_id)
);
CREATE TABLE master.ui_translation (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  translation_key VARCHAR(180) NOT NULL,
  language_id BIGINT NOT NULL REFERENCES master.language(id) ON DELETE RESTRICT,
  translated_text TEXT NOT NULL,
  UNIQUE(translation_key, language_id)
);

-- 2. IDENTITY & ADMINISTRATION -----------------------------------------------
CREATE TABLE identity.user_account (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email VARCHAR(254) NOT NULL UNIQUE,
  phone_e164 VARCHAR(16), phone_country_code CHAR(2),
  display_name VARCHAR(150) NOT NULL,
  account_status VARCHAR(30) NOT NULL DEFAULT 'pending',
  email_verified_at TIMESTAMPTZ, phone_verified_at TIMESTAMPTZ,
  preferred_language_id BIGINT REFERENCES master.language(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by BIGINT,
  deleted_at TIMESTAMPTZ,
  CHECK (account_status IN ('pending','active','suspended','closed')),
  CHECK (phone_e164 IS NULL OR phone_e164 ~ '^\+[1-9][0-9]{7,14}$')
);
CREATE TABLE identity.credential (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  credential_type VARCHAR(30) NOT NULL DEFAULT 'password',
  password_hash TEXT NOT NULL,
  password_changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(user_account_id, credential_type)
);
CREATE TABLE identity.role (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(50) NOT NULL UNIQUE, name VARCHAR(100) NOT NULL,
  is_system_role BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE identity.permission (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(100) NOT NULL UNIQUE, description VARCHAR(500)
);
CREATE TABLE identity.role_permission (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  role_id BIGINT NOT NULL REFERENCES identity.role(id) ON DELETE CASCADE,
  permission_id BIGINT NOT NULL REFERENCES identity.permission(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(role_id, permission_id)
);
CREATE TABLE identity.user_role (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  role_id BIGINT NOT NULL REFERENCES identity.role(id) ON DELETE RESTRICT,
  organisation_id BIGINT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  UNIQUE(user_account_id, role_id, organisation_id)
);
CREATE TABLE identity.user_session (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  device_identifier VARCHAR(255) NOT NULL,
  refresh_token_hash TEXT NOT NULL UNIQUE,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(), last_activity_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL, ended_at TIMESTAMPTZ,
  end_reason VARCHAR(50), ip_address INET, user_agent TEXT,
  CHECK (expires_at > started_at), CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE INDEX idx_user_session_active ON identity.user_session(user_account_id, expires_at) WHERE ended_at IS NULL;
CREATE TABLE identity.consent_record (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  consent_type VARCHAR(80) NOT NULL, policy_version VARCHAR(40) NOT NULL,
  granted BOOLEAN NOT NULL, recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(), withdrawn_at TIMESTAMPTZ,
  source_ip INET, metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE TABLE identity.audit_event (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  actor_user_id BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  action_code VARCHAR(100) NOT NULL, entity_schema VARCHAR(63) NOT NULL,
  entity_table VARCHAR(63) NOT NULL, entity_id BIGINT,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(), ip_address INET,
  correlation_id UUID, before_data JSONB, after_data JSONB,
  reason_code VARCHAR(80)
);
CREATE INDEX idx_audit_event_entity ON identity.audit_event(entity_schema, entity_table, entity_id, occurred_at DESC);
CREATE TABLE identity.block_entry (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  blocker_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  blocked_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  reason_code VARCHAR(80), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (blocker_user_id <> blocked_user_id), UNIQUE(blocker_user_id, blocked_user_id)
);
ALTER TABLE identity.user_account ADD CONSTRAINT fk_user_created_by FOREIGN KEY(created_by) REFERENCES identity.user_account(id) ON DELETE SET NULL;
ALTER TABLE identity.user_account ADD CONSTRAINT fk_user_updated_by FOREIGN KEY(updated_by) REFERENCES identity.user_account(id) ON DELETE SET NULL;

-- 3. ORGANISATION & ACCOUNT --------------------------------------------------
CREATE TABLE organisation.organisation (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  legal_name VARCHAR(200) NOT NULL, display_name VARCHAR(200) NOT NULL,
  organisation_type VARCHAR(40) NOT NULL,
  website_url TEXT, industry_id BIGINT REFERENCES master.industry(id) ON DELETE SET NULL,
  verification_status VARCHAR(30) NOT NULL DEFAULT 'unverified', account_status VARCHAR(30) NOT NULL DEFAULT 'pending',
  parent_organisation_id BIGINT REFERENCES organisation.organisation(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  deleted_at TIMESTAMPTZ,
  CHECK (organisation_type IN ('employer','client','staffing_agency','consultancy','campus')),
  CHECK (verification_status IN ('unverified','pending','verified','rejected','expired'))
);
CREATE TABLE organisation.organisation_location (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE CASCADE,
  city_id BIGINT REFERENCES master.city(id) ON DELETE SET NULL,
  address_line TEXT, postal_code VARCHAR(20), country_id BIGINT REFERENCES master.country(id) ON DELETE RESTRICT,
  is_head_office BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL
);
CREATE TABLE organisation.organisation_identifier (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE CASCADE,
  country_id BIGINT NOT NULL REFERENCES master.country(id) ON DELETE RESTRICT,
  identifier_type VARCHAR(50) NOT NULL, identifier_value_encrypted BYTEA NOT NULL,
  identifier_lookup_hash CHAR(64), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(country_id, identifier_type, identifier_lookup_hash)
);
CREATE TABLE organisation.verification_record (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE CASCADE,
  provider_code VARCHAR(80) NOT NULL, provider_reference VARCHAR(255), status VARCHAR(30) NOT NULL,
  verified_at TIMESTAMPTZ, expires_at TIMESTAMPTZ, result_token TEXT, metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL
);
CREATE TABLE organisation.recruiter_mapping (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE CASCADE,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  mapping_status VARCHAR(20) NOT NULL DEFAULT 'active', valid_from DATE NOT NULL DEFAULT CURRENT_DATE,
  valid_to DATE, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK (valid_to IS NULL OR valid_to >= valid_from), UNIQUE(organisation_id, user_account_id, valid_from)
);
CREATE TABLE organisation.account_admin (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE CASCADE,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  UNIQUE(organisation_id, user_account_id)
);

-- 4. CANDIDATE PROFILE -------------------------------------------------------
CREATE TABLE profile.candidate_profile (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL UNIQUE REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  headline VARCHAR(200), summary TEXT, date_of_birth DATE,
  current_city_id BIGINT REFERENCES master.city(id) ON DELETE SET NULL,
  total_experience_months INTEGER NOT NULL DEFAULT 0 CHECK(total_experience_months >= 0),
  current_salary NUMERIC(14,2), current_salary_currency CHAR(3),
  expected_salary NUMERIC(14,2), expected_salary_currency CHAR(3),
  availability_code VARCHAR(40), profile_visibility VARCHAR(20) NOT NULL DEFAULT 'private',
  completion_score NUMERIC(5,2) NOT NULL DEFAULT 0 CHECK(completion_score BETWEEN 0 AND 100),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  deleted_at TIMESTAMPTZ,
  CHECK ((current_salary IS NULL) = (current_salary_currency IS NULL)),
  CHECK ((expected_salary IS NULL) = (expected_salary_currency IS NULL))
);
CREATE TABLE identity.candidate_organisation_block (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE CASCADE,
  reason_code VARCHAR(80), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(candidate_profile_id, organisation_id)
);
CREATE TABLE profile.candidate_contact (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  contact_type VARCHAR(20) NOT NULL, contact_value_encrypted BYTEA NOT NULL,
  contact_lookup_hash CHAR(64), country_id BIGINT REFERENCES master.country(id) ON DELETE SET NULL,
  is_primary BOOLEAN NOT NULL DEFAULT FALSE, verified_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE profile.education (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  qualification_id BIGINT REFERENCES master.qualification(id) ON DELETE SET NULL,
  institution_name VARCHAR(200) NOT NULL, field_of_study VARCHAR(150), start_date DATE, end_date DATE,
  grade_value VARCHAR(40), grade_scale VARCHAR(30), country_id BIGINT REFERENCES master.country(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
);
CREATE TABLE profile.work_experience (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  employer_name VARCHAR(200) NOT NULL, job_title VARCHAR(150) NOT NULL, employment_type_code VARCHAR(40),
  start_date DATE NOT NULL, end_date DATE, is_current BOOLEAN NOT NULL DEFAULT FALSE,
  description TEXT, city_id BIGINT REFERENCES master.city(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK (end_date IS NULL OR end_date >= start_date), CHECK (NOT is_current OR end_date IS NULL)
);
CREATE TABLE profile.candidate_skill (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  skill_id BIGINT NOT NULL REFERENCES master.skill(id) ON DELETE RESTRICT,
  proficiency_code VARCHAR(30), months_experience INTEGER CHECK(months_experience IS NULL OR months_experience >= 0),
  evidence_source VARCHAR(30) NOT NULL DEFAULT 'self_reported', verified BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(candidate_profile_id, skill_id)
);
CREATE TABLE profile.candidate_language (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  language_id BIGINT NOT NULL REFERENCES master.language(id) ON DELETE RESTRICT,
  proficiency_code VARCHAR(30), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(candidate_profile_id, language_id)
);
CREATE TABLE profile.resume (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  title VARCHAR(150) NOT NULL, is_default BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), deleted_at TIMESTAMPTZ
);
CREATE TABLE profile.resume_version (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  resume_id BIGINT NOT NULL REFERENCES profile.resume(id) ON DELETE CASCADE,
  version_number INTEGER NOT NULL CHECK(version_number > 0), file_storage_key TEXT NOT NULL,
  mime_type VARCHAR(100) NOT NULL, file_sha256 CHAR(64) NOT NULL,
  extracted_text TEXT, content_language VARCHAR(12), parse_status VARCHAR(30) NOT NULL DEFAULT 'pending',
  uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now(), uploaded_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  UNIQUE(resume_id, version_number), UNIQUE(resume_id, file_sha256)
);
CREATE TABLE profile.resume_template (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  template_name VARCHAR(120) NOT NULL, template_key VARCHAR(80) NOT NULL UNIQUE,
  language_id BIGINT REFERENCES master.language(id) ON DELETE SET NULL,
  template_storage_key TEXT NOT NULL, is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE profile.candidate_project (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  project_name VARCHAR(180) NOT NULL, description TEXT, role_name VARCHAR(120),
  start_date DATE, end_date DATE, project_url TEXT, outcome TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK(end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
);
CREATE TABLE profile.project_skill (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_project_id BIGINT NOT NULL REFERENCES profile.candidate_project(id) ON DELETE CASCADE,
  skill_id BIGINT NOT NULL REFERENCES master.skill(id) ON DELETE RESTRICT,
  UNIQUE(candidate_project_id, skill_id)
);
CREATE TABLE profile.assessment (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  assessment_name VARCHAR(180) NOT NULL, provider_code VARCHAR(80), skill_id BIGINT REFERENCES master.skill(id) ON DELETE SET NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE profile.assessment_score (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  assessment_id BIGINT NOT NULL REFERENCES profile.assessment(id) ON DELETE RESTRICT,
  score NUMERIC(8,2) NOT NULL, max_score NUMERIC(8,2) NOT NULL,
  completed_at TIMESTAMPTZ NOT NULL, verification_ref VARCHAR(255),
  CHECK(max_score > 0 AND score >= 0 AND score <= max_score)
);
CREATE TABLE profile.course_enrolment (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  course_name VARCHAR(200) NOT NULL, provider_name VARCHAR(150), status VARCHAR(30) NOT NULL,
  enrolled_at DATE, completed_at DATE, certificate_url TEXT,
  CHECK(completed_at IS NULL OR enrolled_at IS NULL OR completed_at >= enrolled_at)
);
CREATE TABLE profile.profile_view_history (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE RESTRICT,
  viewer_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  viewed_at TIMESTAMPTZ NOT NULL DEFAULT now(), organisation_id BIGINT REFERENCES organisation.organisation(id) ON DELETE SET NULL
);
CREATE INDEX idx_profile_view_candidate_time ON profile.profile_view_history(candidate_profile_id, viewed_at DESC);
CREATE TABLE profile.candidate_activity (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  activity_code VARCHAR(80) NOT NULL, occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(), metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE TABLE profile.candidate_search_history (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  search_query TEXT, filters JSONB NOT NULL DEFAULT '{}'::jsonb, searched_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE profile.job_bookmark (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  job_requirement_id BIGINT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(candidate_profile_id, job_requirement_id)
);
ALTER TABLE identity.user_role ADD CONSTRAINT fk_user_role_organisation FOREIGN KEY(organisation_id) REFERENCES organisation.organisation(id) ON DELETE CASCADE;

CREATE TABLE profile.referral_event (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  referrer_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  referred_user_id BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  referral_code VARCHAR(80) NOT NULL, event_code VARCHAR(50) NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(), metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- 5. JOBS & APPLICATIONS -----------------------------------------------------
CREATE TABLE jobs.job_requirement (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  created_by BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  job_role_id BIGINT REFERENCES master.job_role(id) ON DELETE SET NULL,
  title VARCHAR(200) NOT NULL, description TEXT NOT NULL, content_language VARCHAR(12),
  employment_type_code VARCHAR(40), work_type_code VARCHAR(40), seniority_code VARCHAR(40),
  min_experience_months INTEGER, max_experience_months INTEGER,
  min_salary NUMERIC(14,2), max_salary NUMERIC(14,2), salary_currency CHAR(3),
  city_id BIGINT REFERENCES master.city(id) ON DELETE SET NULL,
  positions_count INTEGER NOT NULL DEFAULT 1 CHECK(positions_count > 0),
  status VARCHAR(30) NOT NULL DEFAULT 'draft', is_published BOOLEAN NOT NULL DEFAULT FALSE,
  open_to_consultants BOOLEAN NOT NULL DEFAULT FALSE,
  application_deadline TIMESTAMPTZ, published_at TIMESTAMPTZ, closed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  deleted_at TIMESTAMPTZ,
  CHECK(min_experience_months IS NULL OR min_experience_months >= 0),
  CHECK(max_experience_months IS NULL OR max_experience_months >= 0),
  CHECK(max_experience_months IS NULL OR min_experience_months IS NULL OR max_experience_months >= min_experience_months),
  CHECK(max_salary IS NULL OR min_salary IS NULL OR max_salary >= min_salary),
  CHECK((min_salary IS NULL AND max_salary IS NULL AND salary_currency IS NULL) OR salary_currency IS NOT NULL)
);
CREATE INDEX idx_job_requirement_search ON jobs.job_requirement(status, city_id, job_role_id) WHERE deleted_at IS NULL;
CREATE TABLE jobs.job_position (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_requirement_id BIGINT NOT NULL REFERENCES jobs.job_requirement(id) ON DELETE CASCADE,
  position_code VARCHAR(50), position_title VARCHAR(150), positions_count INTEGER NOT NULL CHECK(positions_count > 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE jobs.job_skill (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_requirement_id BIGINT NOT NULL REFERENCES jobs.job_requirement(id) ON DELETE CASCADE,
  skill_id BIGINT NOT NULL REFERENCES master.skill(id) ON DELETE RESTRICT,
  requirement_level VARCHAR(20) NOT NULL, importance_weight NUMERIC(5,2) NOT NULL DEFAULT 1,
  min_months_experience INTEGER, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK(requirement_level IN ('mandatory','preferred')), CHECK(importance_weight BETWEEN 0 AND 100),
  UNIQUE(job_requirement_id, skill_id)
);
CREATE TABLE jobs.questionnaire (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_requirement_id BIGINT NOT NULL REFERENCES jobs.job_requirement(id) ON DELETE CASCADE,
  title VARCHAR(180) NOT NULL, is_required BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE jobs.question (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  questionnaire_id BIGINT NOT NULL REFERENCES jobs.questionnaire(id) ON DELETE CASCADE,
  question_text TEXT NOT NULL, question_type VARCHAR(30) NOT NULL,
  is_required BOOLEAN NOT NULL DEFAULT TRUE, sort_order INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE jobs.application (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_requirement_id BIGINT NOT NULL REFERENCES jobs.job_requirement(id) ON DELETE RESTRICT,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE RESTRICT,
  resume_version_id BIGINT REFERENCES profile.resume_version(id) ON DELETE SET NULL,
  current_status VARCHAR(30) NOT NULL DEFAULT 'applied',
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now(), withdrawn_at TIMESTAMPTZ,
  source_code VARCHAR(40) NOT NULL DEFAULT 'direct',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(job_requirement_id, candidate_profile_id)
);
CREATE INDEX idx_application_job_status ON jobs.application(job_requirement_id, current_status, applied_at DESC);
CREATE INDEX idx_application_candidate_time ON jobs.application(candidate_profile_id, applied_at DESC);
ALTER TABLE profile.job_bookmark ADD CONSTRAINT fk_job_bookmark_requirement FOREIGN KEY(job_requirement_id) REFERENCES jobs.job_requirement(id) ON DELETE CASCADE;

CREATE TABLE jobs.application_status_history (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL REFERENCES jobs.application(id) ON DELETE RESTRICT,
  from_status VARCHAR(30), to_status VARCHAR(30) NOT NULL,
  changed_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  reason_code VARCHAR(80), notes TEXT, changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE jobs.application_answer (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL REFERENCES jobs.application(id) ON DELETE CASCADE,
  question_id BIGINT NOT NULL REFERENCES jobs.question(id) ON DELETE RESTRICT,
  answer_text TEXT, answer_json JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(application_id, question_id)
);
CREATE TABLE jobs.shortlist_history (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL REFERENCES jobs.application(id) ON DELETE RESTRICT,
  recruiter_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  action_code VARCHAR(30) NOT NULL, notes TEXT, occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE jobs.interview (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL REFERENCES jobs.application(id) ON DELETE RESTRICT,
  interview_type VARCHAR(40) NOT NULL, scheduled_start TIMESTAMPTZ NOT NULL, scheduled_end TIMESTAMPTZ NOT NULL,
  timezone_name VARCHAR(80), meeting_reference TEXT, status VARCHAR(30) NOT NULL DEFAULT 'scheduled',
  feedback_summary TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK(scheduled_end > scheduled_start)
);
CREATE TABLE jobs.offer (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL UNIQUE REFERENCES jobs.application(id) ON DELETE RESTRICT,
  offer_status VARCHAR(30) NOT NULL DEFAULT 'draft', salary_amount NUMERIC(14,2), salary_currency CHAR(3),
  issued_at TIMESTAMPTZ, expires_at TIMESTAMPTZ, responded_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK((salary_amount IS NULL) = (salary_currency IS NULL)), CHECK(expires_at IS NULL OR issued_at IS NULL OR expires_at >= issued_at)
);
CREATE TABLE jobs.join_record (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL UNIQUE REFERENCES jobs.application(id) ON DELETE RESTRICT,
  joined_on DATE NOT NULL, employment_reference VARCHAR(100), recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  recorded_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL
);

-- 6. AI MATCHING & GOVERNANCE ------------------------------------------------
CREATE TABLE ai.model_registry (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider_code VARCHAR(30) NOT NULL, model_name VARCHAR(150) NOT NULL,
  model_version VARCHAR(100), model_type VARCHAR(30) NOT NULL,
  embedding_dimensions INTEGER, is_active BOOLEAN NOT NULL DEFAULT TRUE,
  configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(provider_code, model_name, model_version)
);
-- Dimension 768 is the initial embedding contract. Change via a versioned migration if the selected model differs.
CREATE TABLE ai.candidate_embedding (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  resume_version_id BIGINT REFERENCES profile.resume_version(id) ON DELETE CASCADE,
  model_registry_id BIGINT NOT NULL REFERENCES ai.model_registry(id) ON DELETE RESTRICT,
  embedding vector(768) NOT NULL, source_hash CHAR(64) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(resume_version_id, model_registry_id, source_hash)
);
CREATE INDEX idx_candidate_embedding_hnsw ON ai.candidate_embedding USING hnsw (embedding vector_cosine_ops);
CREATE TABLE ai.job_embedding (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_requirement_id BIGINT NOT NULL REFERENCES jobs.job_requirement(id) ON DELETE CASCADE,
  model_registry_id BIGINT NOT NULL REFERENCES ai.model_registry(id) ON DELETE RESTRICT,
  embedding vector(768) NOT NULL, source_hash CHAR(64) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(job_requirement_id, model_registry_id, source_hash)
);
CREATE INDEX idx_job_embedding_hnsw ON ai.job_embedding USING hnsw (embedding vector_cosine_ops);
CREATE TABLE ai.match_evaluation (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL REFERENCES jobs.application(id) ON DELETE RESTRICT,
  model_registry_id BIGINT NOT NULL REFERENCES ai.model_registry(id) ON DELETE RESTRICT,
  resume_version_id BIGINT REFERENCES profile.resume_version(id) ON DELETE SET NULL,
  job_version_hash CHAR(64) NOT NULL,
  total_score NUMERIC(5,2) NOT NULL CHECK(total_score BETWEEN 0 AND 100),
  mandatory_score NUMERIC(5,2), preferred_score NUMERIC(5,2), experience_score NUMERIC(5,2),
  project_score NUMERIC(5,2), qualification_score NUMERIC(5,2), semantic_score NUMERIC(5,2),
  eligibility_status VARCHAR(30) NOT NULL, explanation JSONB NOT NULL DEFAULT '{}'::jsonb,
  evaluated_at TIMESTAMPTZ NOT NULL DEFAULT now(), requires_human_review BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX idx_match_evaluation_rank ON ai.match_evaluation(application_id, total_score DESC, evaluated_at DESC);
CREATE TABLE ai.match_evidence (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  match_evaluation_id BIGINT NOT NULL REFERENCES ai.match_evaluation(id) ON DELETE CASCADE,
  skill_id BIGINT REFERENCES master.skill(id) ON DELETE SET NULL,
  requirement_type VARCHAR(20) NOT NULL, evidence_status VARCHAR(30) NOT NULL,
  evidence_text TEXT, resume_section VARCHAR(80), source_page INTEGER,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE ai.prompt_template (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  template_key VARCHAR(100) NOT NULL, version INTEGER NOT NULL,
  provider_preference VARCHAR(30) NOT NULL DEFAULT 'local', prompt_text TEXT NOT NULL,
  output_schema JSONB, is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(template_key, version)
);
CREATE TABLE ai.model_run (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_registry_id BIGINT REFERENCES ai.model_registry(id) ON DELETE SET NULL,
  user_account_id BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  task_code VARCHAR(80) NOT NULL, provider_used VARCHAR(30) NOT NULL,
  input_hash CHAR(64), output_valid BOOLEAN NOT NULL DEFAULT FALSE,
  latency_ms INTEGER, token_count INTEGER, status VARCHAR(30) NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(), metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- 7. TRANSPARENT DECISIONS & APPEALS -----------------------------------------
CREATE TABLE transparency.reason_code (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code VARCHAR(80) NOT NULL UNIQUE, category VARCHAR(40) NOT NULL,
  candidate_visible BOOLEAN NOT NULL DEFAULT TRUE, is_active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE transparency.decision_record (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL REFERENCES jobs.application(id) ON DELETE RESTRICT,
  decision_code VARCHAR(30) NOT NULL, decision_source VARCHAR(20) NOT NULL,
  decided_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  match_evaluation_id BIGINT REFERENCES ai.match_evaluation(id) ON DELETE SET NULL,
  candidate_explanation TEXT, internal_notes TEXT,
  decided_at TIMESTAMPTZ NOT NULL DEFAULT now(), supersedes_decision_id BIGINT REFERENCES transparency.decision_record(id) ON DELETE SET NULL,
  CHECK(decision_code IN ('shortlisted','rejected','selected','offer_issued','withdrawn','hold')),
  CHECK(decision_source IN ('human','rule','system'))
);
CREATE TABLE transparency.decision_reason (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  decision_record_id BIGINT NOT NULL REFERENCES transparency.decision_record(id) ON DELETE CASCADE,
  reason_code_id BIGINT NOT NULL REFERENCES transparency.reason_code(id) ON DELETE RESTRICT,
  evidence_detail TEXT, is_primary BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE transparency.decision_appeal (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  decision_record_id BIGINT NOT NULL REFERENCES transparency.decision_record(id) ON DELETE RESTRICT,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE RESTRICT,
  appeal_text TEXT NOT NULL, status VARCHAR(30) NOT NULL DEFAULT 'submitted',
  submitted_at TIMESTAMPTZ NOT NULL DEFAULT now(), resolved_at TIMESTAMPTZ
);
CREATE TABLE transparency.appeal_review (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  decision_appeal_id BIGINT NOT NULL REFERENCES transparency.decision_appeal(id) ON DELETE RESTRICT,
  reviewer_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  outcome_code VARCHAR(30) NOT NULL, review_notes TEXT,
  reviewed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 8. SOURCING & CONSULTANT MARKETPLACE ---------------------------------------
CREATE TABLE sourcing.sourcing_request (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_requirement_id BIGINT NOT NULL REFERENCES jobs.job_requirement(id) ON DELETE CASCADE,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  created_by BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  request_status VARCHAR(30) NOT NULL DEFAULT 'open', target_count INTEGER NOT NULL CHECK(target_count > 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE sourcing.consultant_request (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  sourcing_request_id BIGINT NOT NULL REFERENCES sourcing.sourcing_request(id) ON DELETE CASCADE,
  consultant_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  response_status VARCHAR(20) NOT NULL DEFAULT 'pending', responded_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(sourcing_request_id, consultant_user_id)
);
CREATE TABLE sourcing.sourcing_shortlist (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  consultant_request_id BIGINT NOT NULL REFERENCES sourcing.consultant_request(id) ON DELETE CASCADE,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE RESTRICT,
  submitted_by BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  notes TEXT, submitted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(consultant_request_id, candidate_profile_id)
);
CREATE OR REPLACE FUNCTION sourcing.require_consultant_open_job()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_open BOOLEAN;
BEGIN
  SELECT jr.open_to_consultants INTO v_open
  FROM sourcing.sourcing_request sr
  JOIN jobs.job_requirement jr ON jr.id = sr.job_requirement_id
  WHERE sr.id = NEW.sourcing_request_id;
  IF COALESCE(v_open, FALSE) = FALSE THEN
    RAISE EXCEPTION 'job requirement is not open to consultants';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER trg_consultant_open_job
BEFORE INSERT OR UPDATE ON sourcing.consultant_request
FOR EACH ROW EXECUTE FUNCTION sourcing.require_consultant_open_job();
CREATE TABLE sourcing.outreach_batch (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  created_by BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  batch_name VARCHAR(150) NOT NULL, status VARCHAR(30) NOT NULL DEFAULT 'draft',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE sourcing.outreach_recipient (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  outreach_batch_id BIGINT NOT NULL REFERENCES sourcing.outreach_batch(id) ON DELETE CASCADE,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE RESTRICT,
  delivery_status VARCHAR(30) NOT NULL DEFAULT 'pending', provider_reference VARCHAR(255),
  sent_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(outreach_batch_id, candidate_profile_id)
);

-- 9. GIG MARKETPLACE ---------------------------------------------------------
CREATE TABLE gig.gig_worker_profile (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL UNIQUE REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  bio TEXT, is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE gig.gig_service (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gig_worker_profile_id BIGINT NOT NULL REFERENCES gig.gig_worker_profile(id) ON DELETE CASCADE,
  service_name VARCHAR(180) NOT NULL, description TEXT,
  rate_amount NUMERIC(14,2), rate_currency CHAR(3), rate_unit VARCHAR(30),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK((rate_amount IS NULL) = (rate_currency IS NULL)), CHECK(rate_amount IS NULL OR rate_amount >= 0)
);
CREATE TABLE gig.gig_availability (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gig_worker_profile_id BIGINT NOT NULL REFERENCES gig.gig_worker_profile(id) ON DELETE CASCADE,
  available_from TIMESTAMPTZ NOT NULL, available_to TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK(available_to > available_from)
);
CREATE TABLE gig.gig_request (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  requester_organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  created_by BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  title VARCHAR(200) NOT NULL, description TEXT NOT NULL,
  starts_at TIMESTAMPTZ NOT NULL, ends_at TIMESTAMPTZ NOT NULL,
  price_type VARCHAR(20) NOT NULL, price_amount NUMERIC(14,2) NOT NULL, currency CHAR(3) NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'open', created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK(ends_at > starts_at), CHECK(price_amount >= 0), CHECK(price_type IN ('fixed','hourly','daily','project'))
);
CREATE TABLE gig.gig_application (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gig_request_id BIGINT NOT NULL REFERENCES gig.gig_request(id) ON DELETE RESTRICT,
  gig_worker_profile_id BIGINT NOT NULL REFERENCES gig.gig_worker_profile(id) ON DELETE RESTRICT,
  application_status VARCHAR(30) NOT NULL DEFAULT 'applied', applied_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(gig_request_id, gig_worker_profile_id)
);
CREATE TABLE gig.gig_assignment (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gig_application_id BIGINT NOT NULL UNIQUE REFERENCES gig.gig_application(id) ON DELETE RESTRICT,
  gig_worker_profile_id BIGINT NOT NULL REFERENCES gig.gig_worker_profile(id) ON DELETE RESTRICT,
  starts_at TIMESTAMPTZ NOT NULL, ends_at TIMESTAMPTZ NOT NULL,
  assignment_status VARCHAR(30) NOT NULL DEFAULT 'accepted',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK(ends_at > starts_at),
  EXCLUDE USING gist (gig_worker_profile_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&)
);
CREATE TABLE gig.gig_handoff (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gig_assignment_id BIGINT NOT NULL UNIQUE REFERENCES gig.gig_assignment(id) ON DELETE RESTRICT,
  external_system_code VARCHAR(80) NOT NULL, handoff_reference VARCHAR(255) NOT NULL,
  external_status VARCHAR(40), last_reconciled_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(external_system_code, handoff_reference)
);
CREATE TABLE gig.gig_earnings_snapshot (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gig_assignment_id BIGINT NOT NULL REFERENCES gig.gig_assignment(id) ON DELETE RESTRICT,
  external_reference VARCHAR(255) NOT NULL, earnings_type VARCHAR(30) NOT NULL,
  amount NUMERIC(14,2) NOT NULL, currency CHAR(3) NOT NULL, source_updated_at TIMESTAMPTZ,
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(gig_assignment_id, external_reference)
);
CREATE TABLE gig.gig_worker_list (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  requester_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  gig_worker_profile_id BIGINT NOT NULL REFERENCES gig.gig_worker_profile(id) ON DELETE CASCADE,
  list_type VARCHAR(20) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK(list_type IN ('favourite','blacklist')), UNIQUE(requester_user_id, gig_worker_profile_id, list_type)
);
CREATE TABLE gig.gig_rating (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gig_assignment_id BIGINT NOT NULL UNIQUE REFERENCES gig.gig_assignment(id) ON DELETE RESTRICT,
  rated_by BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  rating SMALLINT NOT NULL CHECK(rating BETWEEN 1 AND 5), review_text TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 10. SUBSCRIPTIONS, WALLET & PAYMENTS ---------------------------------------
CREATE TABLE billing.plan (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_code VARCHAR(60) NOT NULL UNIQUE, plan_name VARCHAR(120) NOT NULL,
  price_amount NUMERIC(14,2) NOT NULL DEFAULT 0, currency CHAR(3) NOT NULL,
  billing_interval VARCHAR(20) NOT NULL, is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK(price_amount >= 0)
);
CREATE TABLE billing.plan_entitlement (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_id BIGINT NOT NULL REFERENCES billing.plan(id) ON DELETE CASCADE,
  entitlement_code VARCHAR(80) NOT NULL, entitlement_value JSONB NOT NULL,
  UNIQUE(plan_id, entitlement_code)
);
CREATE TABLE billing.subscription (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  plan_id BIGINT NOT NULL REFERENCES billing.plan(id) ON DELETE RESTRICT,
  status VARCHAR(30) NOT NULL DEFAULT 'pending', starts_at DATE NOT NULL, ends_at DATE NOT NULL,
  auto_renew BOOLEAN NOT NULL DEFAULT FALSE, cancelled_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK(ends_at >= starts_at),
  EXCLUDE USING gist (organisation_id WITH =, daterange(starts_at, ends_at, '[]') WITH &&) WHERE (status IN ('active','pending'))
);
CREATE TABLE billing.wallet (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL UNIQUE REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  currency CHAR(3) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE billing.wallet_ledger (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  wallet_id BIGINT NOT NULL REFERENCES billing.wallet(id) ON DELETE RESTRICT,
  entry_type VARCHAR(30) NOT NULL, amount NUMERIC(14,2) NOT NULL,
  currency CHAR(3) NOT NULL, reference_type VARCHAR(50), reference_id BIGINT,
  reverses_entry_id BIGINT REFERENCES billing.wallet_ledger(id) ON DELETE RESTRICT,
  idempotency_key VARCHAR(150) NOT NULL UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK(amount <> 0)
);
CREATE INDEX idx_wallet_ledger_wallet_time ON billing.wallet_ledger(wallet_id, created_at DESC);
CREATE VIEW billing.wallet_balance AS
SELECT wallet_id, currency, COALESCE(SUM(amount), 0)::NUMERIC(14,2) AS balance
FROM billing.wallet_ledger GROUP BY wallet_id, currency;
CREATE TABLE billing.payment_order (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  gateway_code VARCHAR(50) NOT NULL, gateway_reference VARCHAR(255),
  amount NUMERIC(14,2) NOT NULL, currency CHAR(3) NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'created', idempotency_key VARCHAR(150) NOT NULL UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK(amount > 0), UNIQUE(gateway_code, gateway_reference)
);
CREATE TABLE billing.invoice (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  payment_order_id BIGINT NOT NULL UNIQUE REFERENCES billing.payment_order(id) ON DELETE RESTRICT,
  invoice_number VARCHAR(80) NOT NULL UNIQUE, issued_at TIMESTAMPTZ NOT NULL,
  amount NUMERIC(14,2) NOT NULL, currency CHAR(3) NOT NULL, document_storage_key TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE billing.refund (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  payment_order_id BIGINT NOT NULL REFERENCES billing.payment_order(id) ON DELETE RESTRICT,
  gateway_refund_reference VARCHAR(255), amount NUMERIC(14,2) NOT NULL, currency CHAR(3) NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'requested', reason_code VARCHAR(80),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CHECK(amount > 0)
);
CREATE TABLE billing.credit_consumption (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  wallet_id BIGINT NOT NULL REFERENCES billing.wallet(id) ON DELETE RESTRICT,
  action_code VARCHAR(50) NOT NULL, reference_type VARCHAR(50) NOT NULL, reference_id BIGINT NOT NULL,
  ledger_entry_id BIGINT NOT NULL REFERENCES billing.wallet_ledger(id) ON DELETE RESTRICT,
  consumed_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(action_code, reference_type, reference_id)
);
CREATE TABLE billing.profile_download_history (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE RESTRICT,
  downloaded_by BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  organisation_id BIGINT NOT NULL REFERENCES organisation.organisation(id) ON DELETE RESTRICT,
  credit_consumption_id BIGINT REFERENCES billing.credit_consumption(id) ON DELETE RESTRICT,
  downloaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 11. LICENCES, SEATS & DEVICES ----------------------------------------------
CREATE TABLE licensing.licence (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  subscription_id BIGINT NOT NULL REFERENCES billing.subscription(id) ON DELETE RESTRICT,
  max_users INTEGER NOT NULL CHECK(max_users > 0), max_devices_per_user INTEGER NOT NULL CHECK(max_devices_per_user > 0),
  status VARCHAR(30) NOT NULL DEFAULT 'active', created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE licensing.seat_allocation (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  licence_id BIGINT NOT NULL REFERENCES licensing.licence(id) ON DELETE RESTRICT,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  allocated_at TIMESTAMPTZ NOT NULL DEFAULT now(), released_at TIMESTAMPTZ,
  allocated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX uq_active_seat_user ON licensing.seat_allocation(licence_id, user_account_id) WHERE released_at IS NULL;
CREATE UNIQUE INDEX uq_active_user_licence_seat ON licensing.seat_allocation(user_account_id) WHERE released_at IS NULL;
CREATE TABLE licensing.registered_device (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  device_identifier VARCHAR(255) NOT NULL, device_name VARCHAR(150), registered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  revoked_at TIMESTAMPTZ, revoked_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  UNIQUE(user_account_id, device_identifier)
);
CREATE TABLE licensing.login_attempt (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  device_identifier VARCHAR(255), attempted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  success BOOLEAN NOT NULL, failure_reason VARCHAR(80), ip_address INET
);
CREATE TABLE licensing.session_revocation (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_session_id BIGINT NOT NULL REFERENCES identity.user_session(id) ON DELETE RESTRICT,
  revoked_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  reason_code VARCHAR(80) NOT NULL, revoked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 12. NOTIFICATIONS, COMMUNITY & SUPPORT -------------------------------------
CREATE TABLE comms.notification_preference (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  channel_code VARCHAR(30) NOT NULL, notification_type VARCHAR(80) NOT NULL,
  is_enabled BOOLEAN NOT NULL DEFAULT TRUE, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(user_account_id, channel_code, notification_type)
);
CREATE TABLE comms.job_alert_preference (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL REFERENCES profile.candidate_profile(id) ON DELETE CASCADE,
  alert_name VARCHAR(120) NOT NULL, search_filters JSONB NOT NULL,
  frequency_code VARCHAR(20) NOT NULL, is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE comms.notification (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  notification_type VARCHAR(80) NOT NULL, template_key VARCHAR(120) NOT NULL,
  template_data JSONB NOT NULL DEFAULT '{}'::jsonb, read_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE comms.notification_delivery (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  notification_id BIGINT NOT NULL REFERENCES comms.notification(id) ON DELETE CASCADE,
  channel_code VARCHAR(30) NOT NULL, provider_code VARCHAR(50), provider_reference VARCHAR(255),
  delivery_status VARCHAR(30) NOT NULL DEFAULT 'queued', attempted_at TIMESTAMPTZ,
  delivered_at TIMESTAMPTZ, failure_code VARCHAR(80), idempotency_key VARCHAR(150) NOT NULL UNIQUE
);
CREATE INDEX idx_notification_delivery_status ON comms.notification_delivery(delivery_status, attempted_at);
CREATE TABLE comms.community_post (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  author_user_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  content TEXT NOT NULL, content_language VARCHAR(12), visibility VARCHAR(20) NOT NULL DEFAULT 'public',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), deleted_at TIMESTAMPTZ
);
CREATE TABLE comms.community_reaction (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  community_post_id BIGINT NOT NULL REFERENCES comms.community_post(id) ON DELETE CASCADE,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  reaction_code VARCHAR(30) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(community_post_id, user_account_id, reaction_code)
);
CREATE TABLE comms.support_ticket (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE RESTRICT,
  subject VARCHAR(200) NOT NULL, description TEXT NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'open', priority VARCHAR(20) NOT NULL DEFAULT 'normal',
  assigned_to BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE comms.faq (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question TEXT NOT NULL, answer TEXT NOT NULL,
  language_id BIGINT REFERENCES master.language(id) ON DELETE SET NULL,
  category_code VARCHAR(80), is_published BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE comms.privacy_preference (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL UNIQUE REFERENCES identity.user_account(id) ON DELETE CASCADE,
  profile_searchable BOOLEAN NOT NULL DEFAULT FALSE,
  allow_recruiter_contact BOOLEAN NOT NULL DEFAULT TRUE,
  allow_ai_processing BOOLEAN NOT NULL DEFAULT FALSE,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 12A. EXTERNAL INTEGRATION BOUNDARIES --------------------------------------
CREATE TABLE integration.integration_event (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider_code VARCHAR(80) NOT NULL, event_type VARCHAR(100) NOT NULL,
  external_event_id VARCHAR(255) NOT NULL, idempotency_key VARCHAR(180) NOT NULL UNIQUE,
  processing_status VARCHAR(30) NOT NULL DEFAULT 'received', payload_hash CHAR(64) NOT NULL,
  received_at TIMESTAMPTZ NOT NULL DEFAULT now(), processed_at TIMESTAMPTZ,
  failure_code VARCHAR(100), metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  UNIQUE(provider_code, external_event_id)
);
CREATE TABLE integration.sync_checkpoint (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  source_system VARCHAR(80) NOT NULL, entity_type VARCHAR(80) NOT NULL,
  sync_direction VARCHAR(20) NOT NULL, cursor_value TEXT,
  last_success_at TIMESTAMPTZ, last_attempt_at TIMESTAMPTZ,
  status VARCHAR(30) NOT NULL DEFAULT 'pending', error_summary TEXT,
  UNIQUE(source_system, entity_type, sync_direction),
  CHECK(sync_direction IN ('inbound','outbound','bidirectional'))
);
CREATE TABLE integration.external_reference (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider_code VARCHAR(80) NOT NULL, entity_type VARCHAR(80) NOT NULL,
  internal_entity_id BIGINT NOT NULL, external_reference VARCHAR(255) NOT NULL,
  last_synced_at TIMESTAMPTZ, sync_status VARCHAR(30) NOT NULL DEFAULT 'pending',
  UNIQUE(provider_code, entity_type, external_reference),
  UNIQUE(provider_code, entity_type, internal_entity_id)
);

-- 13. ANALYTICS STAR-SCHEMA STARTER ------------------------------------------
CREATE TABLE analytics.dim_date (
  date_key INTEGER PRIMARY KEY, full_date DATE NOT NULL UNIQUE,
  year_number SMALLINT NOT NULL, quarter_number SMALLINT NOT NULL,
  month_number SMALLINT NOT NULL, month_name VARCHAR(20) NOT NULL,
  day_number SMALLINT NOT NULL, weekday_number SMALLINT NOT NULL
);
CREATE TABLE analytics.dim_candidate (
  candidate_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  candidate_profile_id BIGINT NOT NULL, effective_from TIMESTAMPTZ NOT NULL,
  effective_to TIMESTAMPTZ, is_current BOOLEAN NOT NULL DEFAULT TRUE,
  city_id BIGINT, experience_band VARCHAR(40), created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE analytics.dim_job (
  job_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_requirement_id BIGINT NOT NULL, organisation_id BIGINT,
  role_id BIGINT, industry_id BIGINT, work_type_code VARCHAR(40),
  effective_from TIMESTAMPTZ NOT NULL, effective_to TIMESTAMPTZ,
  is_current BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE analytics.fact_application (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL, candidate_key BIGINT REFERENCES analytics.dim_candidate(candidate_key),
  job_key BIGINT REFERENCES analytics.dim_job(job_key), applied_date_key INTEGER REFERENCES analytics.dim_date(date_key),
  status_code VARCHAR(30) NOT NULL, application_count INTEGER NOT NULL DEFAULT 1,
  time_to_first_review_hours NUMERIC(12,2), time_to_decision_hours NUMERIC(12,2), loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_fact_application_job_date ON analytics.fact_application(job_key, applied_date_key);
CREATE TABLE analytics.fact_hiring (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_key BIGINT REFERENCES analytics.dim_job(job_key), candidate_key BIGINT REFERENCES analytics.dim_candidate(candidate_key),
  offer_date_key INTEGER REFERENCES analytics.dim_date(date_key), joined_date_key INTEGER REFERENCES analytics.dim_date(date_key),
  offer_count INTEGER NOT NULL DEFAULT 0, join_count INTEGER NOT NULL DEFAULT 0,
  offer_amount NUMERIC(14,2), currency CHAR(3), loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 14. COMMON INDEXES ---------------------------------------------------------
CREATE INDEX idx_candidate_profile_city ON profile.candidate_profile(current_city_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_candidate_skill_skill ON profile.candidate_skill(skill_id, candidate_profile_id);
CREATE INDEX idx_resume_version_parse_status ON profile.resume_version(parse_status, uploaded_at);
CREATE INDEX idx_job_skill_skill ON jobs.job_skill(skill_id, job_requirement_id);
CREATE INDEX idx_job_published_deadline ON jobs.job_requirement(application_deadline) WHERE is_published = TRUE AND deleted_at IS NULL;
CREATE INDEX idx_organisation_recruiter_user ON organisation.recruiter_mapping(user_account_id, organisation_id);
CREATE INDEX idx_gig_request_status_window ON gig.gig_request(status, starts_at, ends_at);

-- 14A. STANDARD AUDIT COLUMNS ------------------------------------------------
-- The docket requires created_at/created_by/updated_at/updated_by on business tables.
-- Add missing columns consistently; nullable actor IDs cover system-created/imported rows.
DO $$
DECLARE r RECORD;
BEGIN
  FOR r IN
    SELECT table_schema, table_name
    FROM information_schema.tables
    WHERE table_schema IN ('master','identity','organisation','profile','jobs','ai','transparency','sourcing','gig','billing','licensing','comms','analytics','integration')
      AND table_type = 'BASE TABLE'
  LOOP
    EXECUTE format('ALTER TABLE %I.%I ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT now()', r.table_schema, r.table_name);
    EXECUTE format('ALTER TABLE %I.%I ADD COLUMN IF NOT EXISTS created_by BIGINT', r.table_schema, r.table_name);
    EXECUTE format('ALTER TABLE %I.%I ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now()', r.table_schema, r.table_name);
    EXECUTE format('ALTER TABLE %I.%I ADD COLUMN IF NOT EXISTS updated_by BIGINT', r.table_schema, r.table_name);
    IF NOT EXISTS (
      SELECT 1 FROM information_schema.table_constraints tc
      WHERE tc.constraint_schema = r.table_schema AND tc.table_name = r.table_name
        AND tc.constraint_name = 'fk_' || r.table_name || '_created_by'
    ) THEN
      EXECUTE format('ALTER TABLE %I.%I ADD CONSTRAINT %I FOREIGN KEY (created_by) REFERENCES identity.user_account(id) ON DELETE SET NULL',
        r.table_schema, r.table_name, 'fk_' || r.table_name || '_created_by');
    END IF;
    IF NOT EXISTS (
      SELECT 1 FROM information_schema.table_constraints tc
      WHERE tc.constraint_schema = r.table_schema AND tc.table_name = r.table_name
        AND tc.constraint_name = 'fk_' || r.table_name || '_updated_by'
    ) THEN
      EXECUTE format('ALTER TABLE %I.%I ADD CONSTRAINT %I FOREIGN KEY (updated_by) REFERENCES identity.user_account(id) ON DELETE SET NULL',
        r.table_schema, r.table_name, 'fk_' || r.table_name || '_updated_by');
    END IF;
  END LOOP;
END $$;

-- 15. AUDIT IMMUTABILITY -----------------------------------------------------
CREATE OR REPLACE FUNCTION identity.reject_audit_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_event is append-only';
END;
$$;
CREATE TRIGGER trg_audit_event_immutable
BEFORE UPDATE OR DELETE ON identity.audit_event
FOR EACH ROW EXECUTE FUNCTION identity.reject_audit_mutation();

CREATE TRIGGER trg_wallet_ledger_immutable
BEFORE UPDATE OR DELETE ON billing.wallet_ledger
FOR EACH ROW EXECUTE FUNCTION identity.reject_audit_mutation();
CREATE TRIGGER trg_application_status_history_immutable
BEFORE UPDATE OR DELETE ON jobs.application_status_history
FOR EACH ROW EXECUTE FUNCTION identity.reject_audit_mutation();
CREATE TRIGGER trg_profile_download_history_immutable
BEFORE UPDATE OR DELETE ON billing.profile_download_history
FOR EACH ROW EXECUTE FUNCTION identity.reject_audit_mutation();
CREATE TRIGGER trg_gig_earnings_snapshot_immutable
BEFORE UPDATE OR DELETE ON gig.gig_earnings_snapshot
FOR EACH ROW EXECUTE FUNCTION identity.reject_audit_mutation();
CREATE TRIGGER trg_decision_record_immutable
BEFORE UPDATE OR DELETE ON transparency.decision_record
FOR EACH ROW EXECUTE FUNCTION identity.reject_audit_mutation();

-- 16. LICENCE SEAT CONCURRENCY -----------------------------------------------
CREATE OR REPLACE FUNCTION licensing.enforce_seat_limit()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_limit INTEGER; v_count INTEGER;
BEGIN
  IF NEW.released_at IS NULL THEN
    SELECT max_users INTO v_limit FROM licensing.licence WHERE id = NEW.licence_id FOR UPDATE;
    SELECT count(*) INTO v_count FROM licensing.seat_allocation
      WHERE licence_id = NEW.licence_id AND released_at IS NULL;
    IF v_count >= v_limit THEN
      RAISE EXCEPTION 'licence user-seat limit reached';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER trg_enforce_seat_limit
BEFORE INSERT ON licensing.seat_allocation
FOR EACH ROW EXECUTE FUNCTION licensing.enforce_seat_limit();

-- 17. DEVICE LIMIT AT LOGIN --------------------------------------------------
-- Call inside the login transaction: lock the licence row, count unexpired active sessions,
-- then create the registered device/session only if the limit is not exceeded.
CREATE OR REPLACE FUNCTION licensing.assert_device_capacity(p_user_id BIGINT)
RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE v_limit INTEGER; v_licence_id BIGINT; v_active_count INTEGER;
BEGIN
  SELECT l.id, l.max_devices_per_user INTO v_licence_id, v_limit
  FROM licensing.licence l
  JOIN licensing.seat_allocation sa ON sa.licence_id = l.id
  WHERE sa.user_account_id = p_user_id AND sa.released_at IS NULL AND l.status = 'active'
  ORDER BY l.id LIMIT 1 FOR UPDATE OF l;
  IF v_limit IS NULL THEN RETURN; END IF;
  SELECT count(DISTINCT device_identifier) INTO v_active_count
  FROM identity.user_session
  WHERE user_account_id = p_user_id AND ended_at IS NULL AND expires_at > now();
  IF v_active_count >= v_limit THEN
    RAISE EXCEPTION 'licence device limit reached';
  END IF;
END;
$$;

COMMIT;

-- IMPORTANT IMPLEMENTATION NOTES:
-- 1. Add RLS policies after defining tenant context and connection-pool strategy.
-- 2. Add application_status_history and audit_event writes through controlled service functions/triggers.
-- 3. Enforce blocked-candidate visibility in every candidate search/download query (or RLS policy).
-- 4. The job_bookmark FK to jobs.job_requirement is added after both schemas exist in this migration if desired.
-- 5. Embedding dimension 768 is a versioned contract; confirm the selected Ollama model output dimension.
-- 6. Analytics dimensions/facts are ETL targets; do not use them as transactional source of truth.
