from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.core.config import DATABASE_PATH, ensure_directories
from app.core.dedupe import compute_dedupe_key, normalize_domain, normalize_phone, normalize_text
from app.core.logger import utc_now
from app.models.audit import PitchAngleResult, QualificationResult, WebsiteAuditResult
from app.models.lead import LeadCreate, LeadStatus
from app.models.search_task import SearchTaskCreate
from app.models.source import model_to_dict
from app.services.lead_validation_service import (
    classify_email_contact_intent,
    company_name_similarity,
    has_valid_contact_path,
    is_valid_company_for_export,
    normalize_whatsapp_url,
    normalized_company_name,
    select_best_contact_path,
)


def get_connection(db_path: Path | str = DATABASE_PATH) -> sqlite3.Connection:
    ensure_directories()
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except sqlite3.OperationalError:
        pass
    return conn


def init_db(conn: sqlite3.Connection | None = None) -> None:
    own_connection = conn is None
    conn = conn or get_connection()
    statements = [
        """
        CREATE TABLE IF NOT EXISTS research_runs (
            run_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_name TEXT NOT NULL,
            country TEXT,
            state_region TEXT,
            city TEXT,
            area TEXT,
            niche TEXT,
            target_type TEXT,
            high_ticket_mode INTEGER,
            research_depth TEXT,
            target_verified_leads INTEGER,
            max_search_queries INTEGER,
            max_pages_total INTEGER,
            max_runtime_minutes REAL,
            started_at TEXT,
            completed_at TEXT,
            status TEXT NOT NULL DEFAULT 'created',
            total_candidates_found INTEGER DEFAULT 0,
            total_new_leads INTEGER DEFAULT 0,
            total_duplicates INTEGER DEFAULT 0,
            total_rejected INTEGER DEFAULT 0,
            total_needs_review INTEGER DEFAULT 0,
            total_verified INTEGER DEFAULT 0,
            total_exported INTEGER DEFAULT 0,
            notes TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS searched_queries (
            query_id INTEGER PRIMARY KEY AUTOINCREMENT,
            normalized_query TEXT NOT NULL,
            raw_query TEXT NOT NULL,
            country TEXT,
            state_region TEXT,
            city TEXT,
            niche TEXT,
            target_type TEXT,
            run_id INTEGER,
            searched_at TEXT NOT NULL,
            result_count INTEGER DEFAULT 0,
            useful_leads_found INTEGER DEFAULT 0,
            duplicate_count INTEGER DEFAULT 0,
            rejected_count INTEGER DEFAULT 0,
            timeout_count INTEGER DEFAULT 0,
            quality_score INTEGER DEFAULT 0,
            cooldown_until TEXT,
            FOREIGN KEY(run_id) REFERENCES research_runs(run_id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS visited_domains (
            domain_id INTEGER PRIMARY KEY AUTOINCREMENT,
            normalized_domain TEXT NOT NULL UNIQUE,
            first_seen_run_id INTEGER,
            last_seen_run_id INTEGER,
            last_visited_at TEXT,
            total_visits INTEGER DEFAULT 0,
            last_status TEXT,
            lead_id INTEGER,
            is_rejected_source INTEGER DEFAULT 0,
            rejection_reason TEXT,
            cooldown_until TEXT,
            cooldown_type TEXT,
            cooldown_reason TEXT,
            last_quality_status TEXT,
            last_canonical_lead_id INTEGER,
            source_type TEXT DEFAULT 'search',
            notes TEXT,
            FOREIGN KEY(first_seen_run_id) REFERENCES research_runs(run_id) ON DELETE SET NULL,
            FOREIGN KEY(last_seen_run_id) REFERENCES research_runs(run_id) ON DELETE SET NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS search_tasks (
            task_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER,
            country TEXT,
            state_region TEXT,
            city TEXT,
            area TEXT,
            niche TEXT,
            target_type TEXT,
            query_template TEXT NOT NULL,
            final_query TEXT NOT NULL,
            priority INTEGER DEFAULT 50,
            status TEXT NOT NULL DEFAULT 'pending',
            attempt_count INTEGER DEFAULT 0,
            max_attempts INTEGER DEFAULT 3,
            leads_found INTEGER DEFAULT 0,
            verified_leads_found INTEGER DEFAULT 0,
            duplicate_count INTEGER DEFAULT 0,
            rejected_count INTEGER DEFAULT 0,
            timeout_count INTEGER DEFAULT 0,
            quality_score INTEGER DEFAULT 0,
            last_error TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT,
            cooldown_until TEXT,
            FOREIGN KEY(run_id) REFERENCES research_runs(run_id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS research_run_checkpoints (
            checkpoint_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL UNIQUE,
            current_task_id INTEGER,
            last_completed_task_id INTEGER,
            current_item_key TEXT,
            last_completed_item_key TEXT,
            tasks_completed INTEGER DEFAULT 0,
            tasks_failed INTEGER DEFAULT 0,
            items_processed INTEGER DEFAULT 0,
            items_skipped INTEGER DEFAULT 0,
            items_failed INTEGER DEFAULT 0,
            new_records_created INTEGER DEFAULT 0,
            existing_records_updated INTEGER DEFAULT 0,
            duplicate_records_skipped INTEGER DEFAULT 0,
            consecutive_errors INTEGER DEFAULT 0,
            last_error_summary TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(run_id) REFERENCES research_runs(run_id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS research_run_items (
            item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            task_id INTEGER,
            item_key TEXT NOT NULL,
            normalized_domain TEXT,
            source_url TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            lead_id INTEGER,
            attempt_count INTEGER DEFAULT 0,
            last_error TEXT,
            notes TEXT,
            started_at TEXT,
            completed_at TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(run_id) REFERENCES research_runs(run_id) ON DELETE CASCADE,
            FOREIGN KEY(task_id) REFERENCES search_tasks(task_id) ON DELETE SET NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE SET NULL,
            UNIQUE(run_id, item_key)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS scheduler_state (
            scheduler_id INTEGER PRIMARY KEY,
            scheduler_enabled INTEGER DEFAULT 0,
            target_record_count INTEGER DEFAULT 100,
            max_runtime_minutes_per_session REAL DEFAULT 180,
            max_tasks_per_session INTEGER DEFAULT 300,
            max_records_processed_per_session INTEGER DEFAULT 2000,
            max_consecutive_failures INTEGER DEFAULT 10,
            auto_pause_when_target_reached INTEGER DEFAULT 1,
            auto_resume_next_session INTEGER DEFAULT 0,
            skip_unchanged_records INTEGER DEFAULT 1,
            skip_previously_exported_records INTEGER DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'disabled',
            current_verified_count INTEGER DEFAULT 0,
            completed_sessions INTEGER DEFAULT 0,
            last_run_id INTEGER,
            last_started_at TEXT,
            last_completed_at TEXT,
            next_run_at TEXT,
            processed_records_count INTEGER DEFAULT 0,
            skipped_duplicates_count INTEGER DEFAULT 0,
            skipped_unchanged_count INTEGER DEFAULT 0,
            failures_count INTEGER DEFAULT 0,
            notes TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(last_run_id) REFERENCES research_runs(run_id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_name TEXT NOT NULL,
            category TEXT,
            website TEXT,
            location TEXT,
            city TEXT,
            area TEXT,
            contact_page_url TEXT,
            public_phone TEXT,
            public_email TEXT,
            whatsapp_link TEXT,
            decision_maker_name TEXT,
            decision_maker_title TEXT,
            decision_maker_source_url TEXT,
            decision_maker_public_email TEXT,
            decision_maker_public_phone TEXT,
            decision_maker_notes TEXT,
            decision_maker_status TEXT NOT NULL DEFAULT 'not_started',
            social_links TEXT DEFAULT '{}',
            source_url TEXT,
            source_name TEXT,
            date_collected TEXT,
            notes TEXT,
            status TEXT NOT NULL DEFAULT 'new',
            audit_status TEXT NOT NULL DEFAULT 'not_started',
            review_notes TEXT,
            dedupe_key TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_leads_dedupe ON leads(dedupe_key)",
        """
        CREATE TABLE IF NOT EXISTS lead_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_name TEXT NOT NULL,
            source_type TEXT,
            allowed_method TEXT,
            source_url TEXT,
            compliance_notes TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS website_audits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            website TEXT NOT NULL,
            load_status TEXT,
            http_status INTEGER,
            response_time_ms INTEGER,
            is_slow INTEGER,
            has_contact_form INTEGER,
            has_whatsapp INTEGER,
            has_live_chat INTEGER,
            has_booking INTEGER,
            has_projects INTEGER,
            has_clear_ctas INTEGER,
            has_above_fold_capture INTEGER,
            has_automation_indicators INTEGER,
            has_chatbot INTEGER,
            forms_too_basic INTEGER,
            phone_hard_to_find INTEGER,
            mobile_friendly INTEGER,
            premium_brand_signal INTEGER,
            advertising_loss_risk INTEGER,
            contact_page_url TEXT,
            discovered_email TEXT,
            discovered_phone TEXT,
            discovered_whatsapp TEXT,
            lead_capture_gap TEXT,
            summary TEXT,
            errors TEXT DEFAULT '[]',
            raw_signals TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS qualification_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            score INTEGER NOT NULL,
            category TEXT NOT NULL,
            score_breakdown TEXT DEFAULT '{}',
            reasons TEXT DEFAULT '[]',
            created_at TEXT NOT NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS pitch_angles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            main_gap TEXT,
            why_it_matters TEXT,
            lost_revenue_angle TEXT,
            outreach_hook TEXT,
            suggested_pitch_angle TEXT,
            suggested_first_message TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS review_status (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            notes TEXT,
            reviewer TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS lead_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            field_name TEXT NOT NULL,
            value TEXT,
            source_url TEXT,
            evidence_snippet TEXT,
            confidence_score INTEGER,
            evidence_type TEXT,
            pages_observed TEXT DEFAULT '[]',
            collected_at TEXT NOT NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS lead_triggers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            trigger_type TEXT NOT NULL,
            trigger_summary TEXT,
            source_url TEXT,
            evidence_snippet TEXT,
            confidence_score INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS exports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            export_id INTEGER,
            export_name TEXT,
            export_type TEXT,
            run_id INTEGER,
            export_scope TEXT,
            format TEXT NOT NULL,
            file_path TEXT NOT NULL,
            lead_count INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            total_exported INTEGER,
            exported_lead_ids TEXT DEFAULT '[]',
            includes_previously_exported INTEGER DEFAULT 0,
            notes TEXT,
            FOREIGN KEY(run_id) REFERENCES research_runs(run_id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS api_usage (
            usage_id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            run_id INTEGER,
            task_id INTEGER,
            query TEXT,
            request_type TEXT,
            requests_used INTEGER DEFAULT 0,
            estimated_cost_usd REAL DEFAULT 0,
            status TEXT,
            http_status INTEGER,
            error_message TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(run_id) REFERENCES research_runs(run_id) ON DELETE SET NULL,
            FOREIGN KEY(task_id) REFERENCES search_tasks(task_id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            message TEXT NOT NULL,
            source TEXT,
            lead_id INTEGER,
            metadata TEXT DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_research_runs_status ON research_runs(status, started_at)",
        "CREATE INDEX IF NOT EXISTS idx_searched_queries_run ON searched_queries(run_id, normalized_query)",
        "CREATE INDEX IF NOT EXISTS idx_visited_domains_run ON visited_domains(last_seen_run_id, normalized_domain)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_search_tasks_run_query ON search_tasks(run_id, final_query)",
        "CREATE INDEX IF NOT EXISTS idx_search_tasks_queue ON search_tasks(run_id, status, priority, cooldown_until)",
        "CREATE INDEX IF NOT EXISTS idx_research_run_items_run_status ON research_run_items(run_id, status, normalized_domain)",
        "CREATE INDEX IF NOT EXISTS idx_scheduler_state_status ON scheduler_state(status, updated_at)",
        "CREATE INDEX IF NOT EXISTS idx_api_usage_provider_created ON api_usage(provider, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_api_usage_run_task ON api_usage(provider, run_id, task_id)",
    ]
    for statement in statements:
        conn.execute(statement)
    _ensure_lead_columns(conn)
    _ensure_lead_evidence_columns(conn)
    _ensure_visited_domain_columns(conn)
    _ensure_research_run_columns(conn)
    _ensure_scheduler_state_columns(conn)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_run_memory ON leads(current_run_id, first_seen_run_id, last_seen_run_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_normalized_domain ON leads(normalized_domain)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_export_status ON leads(export_status, updated_since_last_export)")
    _ensure_export_columns(conn)
    _ensure_search_task_columns(conn)
    _backfill_contact_path_consistency(conn)
    _clear_confirmed_bad_public_emails(conn)
    _clean_existing_whatsapp_links(conn)
    _migrate_legacy_research_run(conn)
    conn.commit()
    if own_connection:
        conn.close()


def _ensure_lead_columns(conn: sqlite3.Connection) -> None:
    existing_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(leads)").fetchall()
    }
    required_columns = {
        "company_name": "TEXT",
        "clean_company_name": "TEXT",
        "raw_company_title": "TEXT",
        "company_name_confidence_score": "INTEGER",
        "official_website": "TEXT",
        "official_website_confidence_score": "INTEGER",
        "country": "TEXT",
        "state_region": "TEXT",
        "business_category": "TEXT",
        "target_type": "TEXT",
        "business_entity_type": "TEXT",
        "target_match_status": "TEXT",
        "contact_review_note": "TEXT",
        "phone_status": "TEXT",
        "phone_source_url": "TEXT",
        "phone_confidence_score": "INTEGER",
        "email_status": "TEXT",
        "email_contact_intent": "TEXT",
        "email_source_url": "TEXT",
        "email_confidence_score": "INTEGER",
        "email_verification_status": "TEXT DEFAULT 'not_checked'",
        "email_verification_checked_at": "TEXT",
        "email_verification_notes": "TEXT",
        "email_verification_mx_host": "TEXT",
        "email_verification_smtp_code": "INTEGER",
        "whatsapp_url": "TEXT",
        "whatsapp_source_url": "TEXT",
        "contact_form_url": "TEXT",
        "inquiry_form_url": "TEXT",
        "crm_form_url": "TEXT",
        "company_linkedin_url": "TEXT",
        "company_linkedin_confidence": "INTEGER",
        "company_instagram_url": "TEXT",
        "company_instagram_confidence": "INTEGER",
        "company_facebook_url": "TEXT",
        "company_facebook_confidence": "INTEGER",
        "company_x_url": "TEXT",
        "company_x_confidence": "INTEGER",
        "company_youtube_url": "TEXT",
        "company_youtube_confidence": "INTEGER",
        "decision_maker_linkedin_url": "TEXT",
        "decision_maker_linkedin_confidence": "INTEGER",
        "decision_maker_instagram_url": "TEXT",
        "decision_maker_instagram_confidence": "INTEGER",
        "decision_maker_profile_source_url": "TEXT",
        "decision_maker_profile_status": "TEXT",
        "public_leadership_page_url": "TEXT",
        "social_enrichment_status": "TEXT DEFAULT 'not_started'",
        "social_enrichment_notes": "TEXT",
        "updated_since_last_export": "INTEGER",
        "export_status": "TEXT",
        "first_seen_run_id": "INTEGER",
        "last_seen_run_id": "INTEGER",
        "current_run_id": "INTEGER",
        "last_researched_at": "TEXT",
        "last_exported_at": "TEXT",
        "export_count": "INTEGER DEFAULT 0",
        "last_export_id": "INTEGER",
        "is_archived": "INTEGER DEFAULT 0",
        "is_duplicate_of": "INTEGER",
        "lead_version": "INTEGER DEFAULT 1",
        "normalized_domain": "TEXT",
        "normalized_company_name": "TEXT",
        "facebook_url": "TEXT",
        "instagram_url": "TEXT",
        "source_urls": "TEXT DEFAULT '[]'",
        "decision_maker_name": "TEXT",
        "decision_maker_title": "TEXT",
        "decision_maker_source_url": "TEXT",
        "decision_maker_confidence": "INTEGER",
        "decision_maker_confidence_score": "INTEGER",
        "decision_maker_contact_status": "TEXT",
        "decision_maker_public_email": "TEXT",
        "decision_maker_public_phone": "TEXT",
        "decision_maker_notes": "TEXT",
        "decision_maker_status": "TEXT NOT NULL DEFAULT 'not_started'",
        "primary_decision_maker_name": "TEXT",
        "primary_decision_maker_title": "TEXT",
        "primary_decision_maker_source_url": "TEXT",
        "primary_decision_maker_confidence": "TEXT",
        "additional_decision_makers_json": "TEXT DEFAULT '[]'",
        "validation_sources": "TEXT DEFAULT '[]'",
        "validation_sources_count": "INTEGER",
        "validation_status": "TEXT",
        "validation_notes": "TEXT",
        "confidence_score": "INTEGER",
        "real_estate_relevance_score": "INTEGER",
        "high_ticket_score": "INTEGER",
        "lead_capture_gap": "TEXT",
        "website_audit_summary": "TEXT",
        "lost_opportunity_angle": "TEXT",
        "pitch_angle": "TEXT",
        "suggested_first_message": "TEXT",
        "best_contact_path": "TEXT",
        "best_contact_path_type": "TEXT",
        "best_contact_path_quality": "TEXT",
        "best_contact_source_url": "TEXT",
        "contact_path": "TEXT",
        "contact_path_type": "TEXT",
        "contact_path_quality": "TEXT",
        "has_valid_website": "INTEGER",
        "has_contact_path": "INTEGER",
        "location_match": "INTEGER",
        "not_duplicate": "INTEGER",
        "not_aggregator_only": "INTEGER",
        "high_ticket_mode": "INTEGER",
        "research_depth": "TEXT",
        "export_quality_status": "TEXT",
        "export_quality_notes": "TEXT",
        "rejection_type": "TEXT",
        "rejection_reason": "TEXT",
        "manual_review_status": "TEXT",
        "canonical_lead_id": "INTEGER",
        "merged_from_lead_ids": "TEXT DEFAULT '[]'",
        "merge_notes": "TEXT",
        "quality_recalculated_at": "TEXT",
        "needs_manual_review": "INTEGER DEFAULT 0",
        "icp_fit_score": "INTEGER",
        "icp_fit_grade": "TEXT",
        "lead_tier": "TEXT",
        "data_confidence_score": "INTEGER",
        "contact_confidence_score": "INTEGER",
        "sales_opportunity_confidence_score": "INTEGER",
        "do_not_contact_flags": "TEXT DEFAULT '[]'",
        "account_brief": "TEXT",
        "company_summary": "TEXT",
        "why_good_lead": "TEXT",
        "strongest_trigger": "TEXT",
        "best_offer_match": "TEXT",
        "why_this_offer": "TEXT",
        "expected_business_impact": "TEXT",
        "offer_match_confidence_score": "INTEGER",
        "first_outreach_message": "TEXT",
        "follow_up_message_1": "TEXT",
        "follow_up_message_2": "TEXT",
        "discovery_call_opener": "TEXT",
        "discovery_questions": "TEXT DEFAULT '[]'",
        "likely_objection": "TEXT",
        "objection_response": "TEXT",
        "reachability_pre_score": "INTEGER",
        "reachability_summary": "TEXT",
        "observed_tooling": "TEXT DEFAULT '[]'",
        "objection_context": "TEXT",
        "freshness_score": "INTEGER",
        "stale_lead_label": "TEXT",
        "next_research_at": "TEXT",
        "re_research_reason": "TEXT",
        "research_effort_level_reached": "INTEGER",
        "research_completion_status": "TEXT",
        "partial_research_reason": "TEXT",
        "public_contact_review_status": "TEXT",
        "lead_journey_review_status": "TEXT",
        "safe_outreach_summary": "TEXT",
        "manual_review_reason": "TEXT",
        "effort_level_reached": "INTEGER",
        "processing_completion_status": "TEXT",
        "partial_processing_reason": "TEXT",
        "safe_summary": "TEXT",
        "last_processing_stage": "TEXT",
        "processing_time_seconds": "REAL",
        "registry_verification_status": "TEXT DEFAULT 'not_started'",
        "registry_authority": "TEXT",
        "registry_record_name": "TEXT",
        "registry_record_id": "TEXT",
        "registry_source_url": "TEXT",
        "registry_confidence_score": "INTEGER",
        "registry_evidence_snippet": "TEXT",
        "registry_checked_at": "TEXT",
        "registry_review_note": "TEXT",
        "source_type": "TEXT DEFAULT 'search'",
        "reactivated_hot": "INTEGER DEFAULT 0",
        "contact_status": "TEXT DEFAULT 'not_contacted'",
        "first_contacted_at": "TEXT",
        "last_contacted_at": "TEXT",
        "last_reply_at": "TEXT",
        "next_follow_up_at": "TEXT",
        "contact_channel_used": "TEXT",
        "outreach_notes": "TEXT",
        "outreach_count": "INTEGER DEFAULT 0",
    }
    for column, column_type in required_columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE leads ADD COLUMN {column} {column_type}")


def _ensure_visited_domain_columns(conn: sqlite3.Connection) -> None:
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(visited_domains)").fetchall()}
    required_columns = {
        "cooldown_type": "TEXT",
        "cooldown_reason": "TEXT",
        "last_quality_status": "TEXT",
        "last_canonical_lead_id": "INTEGER",
        "source_type": "TEXT DEFAULT 'search'",
        "meta_ad_checked_at": "TEXT",
        "meta_ad_active": "INTEGER DEFAULT 0",
    }
    for column, column_type in required_columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE visited_domains ADD COLUMN {column} {column_type}")


def _ensure_lead_evidence_columns(conn: sqlite3.Connection) -> None:
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(lead_evidence)").fetchall()}
    required_columns = {
        "pages_observed": "TEXT DEFAULT '[]'",
        "evidence_type": "TEXT",
    }
    for column, column_type in required_columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE lead_evidence ADD COLUMN {column} {column_type}")


def _ensure_research_run_columns(conn: sqlite3.Connection) -> None:
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(research_runs)").fetchall()}
    required_columns = {
        "current_task_id": "INTEGER",
        "tasks_completed": "INTEGER DEFAULT 0",
        "tasks_failed": "INTEGER DEFAULT 0",
        "queries_used": "INTEGER DEFAULT 0",
        "pages_visited": "INTEGER DEFAULT 0",
        "verified_leads_found": "INTEGER DEFAULT 0",
        "strong_leads_found": "INTEGER DEFAULT 0",
        "duplicates_skipped": "INTEGER DEFAULT 0",
        "rejected_count": "INTEGER DEFAULT 0",
        "elapsed_minutes": "REAL DEFAULT 0",
        "estimated_remaining_to_goal": "INTEGER DEFAULT 0",
        "delay_between_searches_seconds": "REAL",
        "delay_between_website_visits_seconds": "REAL",
        "max_searches_per_hour": "INTEGER",
        "max_domains_per_hour": "INTEGER",
        "max_pages_per_domain": "INTEGER",
        "max_consecutive_errors": "INTEGER",
        "max_retries_per_task": "INTEGER",
        "search_budget": "INTEGER",
        "search_timeout_seconds": "REAL",
        "page_load_timeout_seconds": "REAL",
        "selector_timeout_seconds": "REAL",
        "total_domain_timeout_seconds": "REAL",
        "total_task_timeout_seconds": "REAL",
        "browser_restart_after_domains": "INTEGER",
        "max_tasks_per_run": "INTEGER",
        "max_items_per_run": "INTEGER",
        "task_timeout_seconds": "REAL",
        "item_timeout_seconds": "REAL",
        "delay_between_tasks_seconds": "REAL",
        "delay_between_items_seconds": "REAL",
        "checkpoint_after_each_task": "INTEGER DEFAULT 1",
        "checkpoint_after_each_item": "INTEGER DEFAULT 1",
        "last_completed_task_id": "INTEGER",
        "current_item_key": "TEXT",
        "last_completed_item_key": "TEXT",
        "items_processed": "INTEGER DEFAULT 0",
        "items_skipped": "INTEGER DEFAULT 0",
        "items_failed": "INTEGER DEFAULT 0",
        "new_records_created": "INTEGER DEFAULT 0",
        "existing_records_updated": "INTEGER DEFAULT 0",
        "duplicate_records_skipped": "INTEGER DEFAULT 0",
        "consecutive_errors": "INTEGER DEFAULT 0",
        "last_error_summary": "TEXT",
        "use_brave_search": "INTEGER DEFAULT 1",
        "use_portal_directories": "INTEGER DEFAULT 1",
        "use_meta_ad_library": "INTEGER DEFAULT 1",
    }
    for column, column_type in required_columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE research_runs ADD COLUMN {column} {column_type}")


def _ensure_export_columns(conn: sqlite3.Connection) -> None:
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(exports)").fetchall()}
    required_columns = {
        "export_id": "INTEGER",
        "export_name": "TEXT",
        "export_type": "TEXT",
        "run_id": "INTEGER",
        "export_scope": "TEXT",
        "total_exported": "INTEGER",
        "exported_lead_ids": "TEXT DEFAULT '[]'",
        "includes_previously_exported": "INTEGER DEFAULT 0",
        "notes": "TEXT",
    }
    for column, column_type in required_columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE exports ADD COLUMN {column} {column_type}")
    conn.execute("UPDATE exports SET export_id = id WHERE export_id IS NULL")
    conn.execute("UPDATE exports SET export_type = format WHERE export_type IS NULL OR export_type = ''")
    conn.execute("UPDATE exports SET total_exported = lead_count WHERE total_exported IS NULL")
    conn.execute(
        """
        UPDATE exports
        SET export_name = COALESCE(NULLIF(export_name, ''), format || ' export')
        WHERE export_name IS NULL OR export_name = ''
        """
    )
    conn.execute(
        """
        UPDATE exports
        SET export_scope = COALESCE(NULLIF(export_scope, ''), 'all_approved_reexport')
        WHERE export_scope IS NULL OR export_scope = ''
        """
    )


def _ensure_search_task_columns(conn: sqlite3.Connection) -> None:
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(search_tasks)").fetchall()}
    required_columns = {
        "run_id": "INTEGER",
        "country": "TEXT",
        "state_region": "TEXT",
        "city": "TEXT",
        "area": "TEXT",
        "niche": "TEXT",
        "target_type": "TEXT",
        "query_template": "TEXT",
        "final_query": "TEXT",
        "priority": "INTEGER DEFAULT 50",
        "status": "TEXT DEFAULT 'pending'",
        "attempt_count": "INTEGER DEFAULT 0",
        "max_attempts": "INTEGER DEFAULT 3",
        "leads_found": "INTEGER DEFAULT 0",
        "verified_leads_found": "INTEGER DEFAULT 0",
        "duplicate_count": "INTEGER DEFAULT 0",
        "rejected_count": "INTEGER DEFAULT 0",
        "timeout_count": "INTEGER DEFAULT 0",
        "quality_score": "INTEGER DEFAULT 0",
        "last_error": "TEXT",
        "created_at": "TEXT",
        "started_at": "TEXT",
        "completed_at": "TEXT",
        "cooldown_until": "TEXT",
    }
    for column, column_type in required_columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE search_tasks ADD COLUMN {column} {column_type}")


def _ensure_scheduler_state_columns(conn: sqlite3.Connection) -> None:
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(scheduler_state)").fetchall()}
    required_columns = {
        "scheduler_enabled": "INTEGER DEFAULT 0",
        "target_record_count": "INTEGER DEFAULT 100",
        "max_runtime_minutes_per_session": "REAL DEFAULT 180",
        "max_tasks_per_session": "INTEGER DEFAULT 300",
        "max_records_processed_per_session": "INTEGER DEFAULT 2000",
        "max_consecutive_failures": "INTEGER DEFAULT 10",
        "auto_pause_when_target_reached": "INTEGER DEFAULT 1",
        "auto_resume_next_session": "INTEGER DEFAULT 0",
        "skip_unchanged_records": "INTEGER DEFAULT 1",
        "skip_previously_exported_records": "INTEGER DEFAULT 1",
        "status": "TEXT DEFAULT 'disabled'",
        "current_verified_count": "INTEGER DEFAULT 0",
        "completed_sessions": "INTEGER DEFAULT 0",
        "last_run_id": "INTEGER",
        "last_started_at": "TEXT",
        "last_completed_at": "TEXT",
        "next_run_at": "TEXT",
        "processed_records_count": "INTEGER DEFAULT 0",
        "skipped_duplicates_count": "INTEGER DEFAULT 0",
        "skipped_unchanged_count": "INTEGER DEFAULT 0",
        "failures_count": "INTEGER DEFAULT 0",
        "notes": "TEXT",
        "updated_at": "TEXT",
    }
    for column, column_type in required_columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE scheduler_state ADD COLUMN {column} {column_type}")


def _migrate_legacy_research_run(conn: sqlite3.Connection) -> None:
    lead_count = conn.execute("SELECT COUNT(*) AS count FROM leads").fetchone()["count"]
    if not lead_count:
        return
    legacy_run_id = _get_or_create_legacy_run(conn)
    rows = conn.execute(
        """
        SELECT id, business_name, company_name, clean_company_name, website, official_website,
               first_seen_run_id, last_seen_run_id, current_run_id, last_exported_at,
               export_status, export_count, lead_version, is_archived, updated_since_last_export
        FROM leads
        """
    ).fetchall()
    for row in rows:
        lead = dict(row)
        domain = normalize_domain(lead.get("official_website") or lead.get("website"))
        company = normalized_company_name(
            lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name")
        )
        export_status = lead.get("export_status") or (
            "exported" if lead.get("last_exported_at") else "never_exported"
        )
        conn.execute(
            """
            UPDATE leads
            SET first_seen_run_id = COALESCE(first_seen_run_id, ?),
                last_seen_run_id = COALESCE(last_seen_run_id, ?),
                current_run_id = COALESCE(current_run_id, ?),
                export_status = COALESCE(NULLIF(export_status, ''), ?),
                export_count = COALESCE(export_count, 0),
                is_archived = COALESCE(is_archived, 0),
                lead_version = COALESCE(lead_version, 1),
                updated_since_last_export = COALESCE(updated_since_last_export, 0),
                normalized_domain = COALESCE(NULLIF(normalized_domain, ''), ?),
                normalized_company_name = COALESCE(NULLIF(normalized_company_name, ''), ?)
            WHERE id = ?
            """,
            (legacy_run_id, legacy_run_id, legacy_run_id, export_status, domain, company, lead["id"]),
        )
    _refresh_research_run_stats(conn, legacy_run_id)


def _backfill_contact_path_consistency(conn: sqlite3.Connection) -> None:
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(leads)").fetchall()}
    required = {
        "best_contact_path",
        "best_contact_path_type",
        "best_contact_path_quality",
        "best_contact_source_url",
        "contact_path",
        "contact_path_type",
        "contact_path_quality",
    }
    if not required.issubset(existing_columns):
        return
    rows = conn.execute(
        """
        SELECT * FROM leads
        WHERE best_contact_path IS NULL
           OR best_contact_path_type IS NULL
           OR best_contact_path_quality IS NULL
           OR contact_path_type IS NULL
           OR contact_path_quality IS NULL
        """
    ).fetchall()
    for row in rows:
        lead = row_to_dict(row) or {}
        selection = select_best_contact_path(
            contact_path=lead.get("best_contact_path") or lead.get("contact_path"),
            public_email=lead.get("public_email"),
            email_source_url=lead.get("email_source_url"),
            email_contact_intent=lead.get("email_contact_intent"),
            public_phone=lead.get("public_phone"),
            phone_source_url=lead.get("phone_source_url"),
            whatsapp_url=lead.get("whatsapp_url") or lead.get("whatsapp_link"),
            whatsapp_source_url=lead.get("whatsapp_source_url"),
            contact_form_url=lead.get("contact_form_url") or lead.get("contact_page_url"),
            inquiry_form_url=lead.get("inquiry_form_url"),
            crm_form_url=lead.get("crm_form_url"),
            company_linkedin_url=lead.get("company_linkedin_url"),
            facebook_url=lead.get("facebook_url"),
            instagram_url=lead.get("instagram_url"),
            email_confidence_score=int(lead.get("email_confidence_score") or 0),
            phone_confidence_score=int(lead.get("phone_confidence_score") or 0),
        )
        conn.execute(
            """
            UPDATE leads
            SET best_contact_path = ?,
                best_contact_path_type = ?,
                best_contact_path_quality = ?,
                best_contact_source_url = ?,
                contact_path = ?,
                contact_path_type = ?,
                contact_path_quality = ?,
                has_contact_path = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                selection.best_contact_path,
                selection.best_contact_path_type,
                selection.best_contact_path_quality,
                selection.best_contact_source_url,
                selection.best_contact_path,
                selection.best_contact_path_type,
                selection.best_contact_path_quality,
                1 if selection.best_contact_path_quality in {"strong", "medium"} else 0,
                utc_now(),
                lead["id"],
            ),
        )


def row_to_dict(row: sqlite3.Row | None) -> Dict[str, Any] | None:
    if row is None:
        return None
    result = dict(row)
    for key in (
        "social_links",
        "source_urls",
        "validation_sources",
        "errors",
        "raw_signals",
        "score_breakdown",
        "reasons",
        "metadata",
        "do_not_contact_flags",
        "discovery_questions",
        "observed_tooling",
        "exported_lead_ids",
        "merged_from_lead_ids",
        "pages_observed",
    ):
        if key in result and isinstance(result[key], str):
            try:
                result[key] = json.loads(result[key])
            except json.JSONDecodeError:
                pass
    return result


EXTRA_LEAD_COLUMNS = {
    "company_name",
    "clean_company_name",
    "raw_company_title",
    "company_name_confidence_score",
    "official_website",
    "official_website_confidence_score",
    "country",
    "state_region",
    "business_category",
    "target_type",
    "business_entity_type",
    "target_match_status",
    "contact_review_note",
    "phone_status",
    "phone_source_url",
    "phone_confidence_score",
    "email_status",
    "email_contact_intent",
    "email_source_url",
    "email_confidence_score",
    "email_verification_status",
    "email_verification_checked_at",
    "email_verification_notes",
    "email_verification_mx_host",
    "email_verification_smtp_code",
    "whatsapp_url",
    "whatsapp_source_url",
    "contact_form_url",
    "inquiry_form_url",
    "crm_form_url",
    "company_linkedin_url",
    "company_linkedin_confidence",
    "company_instagram_url",
    "company_instagram_confidence",
    "company_facebook_url",
    "company_facebook_confidence",
    "company_x_url",
    "company_x_confidence",
    "company_youtube_url",
    "company_youtube_confidence",
    "decision_maker_linkedin_url",
    "decision_maker_linkedin_confidence",
    "decision_maker_instagram_url",
    "decision_maker_instagram_confidence",
    "decision_maker_profile_source_url",
    "decision_maker_profile_status",
    "public_leadership_page_url",
    "social_enrichment_status",
    "social_enrichment_notes",
    "updated_since_last_export",
    "export_status",
    "first_seen_run_id",
    "last_seen_run_id",
    "current_run_id",
    "last_researched_at",
    "last_exported_at",
    "export_count",
    "last_export_id",
    "is_archived",
    "is_duplicate_of",
    "lead_version",
    "normalized_domain",
    "normalized_company_name",
    "facebook_url",
    "instagram_url",
    "source_urls",
    "source_type",
    "reactivated_hot",
    "contact_status",
    "first_contacted_at",
    "last_contacted_at",
    "last_reply_at",
    "next_follow_up_at",
    "contact_channel_used",
    "outreach_notes",
    "outreach_count",
    "decision_maker_confidence",
    "decision_maker_confidence_score",
    "decision_maker_contact_status",
    "primary_decision_maker_name",
    "primary_decision_maker_title",
    "primary_decision_maker_source_url",
    "primary_decision_maker_confidence",
    "additional_decision_makers_json",
    "validation_sources",
    "validation_sources_count",
    "validation_status",
    "validation_notes",
    "confidence_score",
    "real_estate_relevance_score",
    "high_ticket_score",
    "lead_capture_gap",
    "website_audit_summary",
    "lost_opportunity_angle",
    "pitch_angle",
    "suggested_first_message",
    "best_contact_path",
    "best_contact_path_type",
    "best_contact_path_quality",
    "best_contact_source_url",
    "contact_path",
    "contact_path_type",
    "contact_path_quality",
    "has_valid_website",
    "has_contact_path",
    "location_match",
    "not_duplicate",
    "not_aggregator_only",
    "high_ticket_mode",
    "research_depth",
    "export_quality_status",
    "export_quality_notes",
    "rejection_type",
    "rejection_reason",
    "manual_review_status",
    "canonical_lead_id",
    "merged_from_lead_ids",
    "merge_notes",
    "quality_recalculated_at",
    "needs_manual_review",
    "icp_fit_score",
    "icp_fit_grade",
    "lead_tier",
    "data_confidence_score",
    "contact_confidence_score",
    "sales_opportunity_confidence_score",
    "do_not_contact_flags",
    "account_brief",
    "company_summary",
    "why_good_lead",
    "strongest_trigger",
    "best_offer_match",
    "why_this_offer",
    "expected_business_impact",
    "offer_match_confidence_score",
    "first_outreach_message",
    "follow_up_message_1",
    "follow_up_message_2",
    "discovery_call_opener",
    "discovery_questions",
    "likely_objection",
    "objection_response",
    "reachability_pre_score",
    "reachability_summary",
    "observed_tooling",
    "objection_context",
    "freshness_score",
    "stale_lead_label",
    "next_research_at",
    "re_research_reason",
    "research_effort_level_reached",
    "research_completion_status",
    "partial_research_reason",
    "public_contact_review_status",
    "lead_journey_review_status",
    "safe_outreach_summary",
    "manual_review_reason",
    "effort_level_reached",
    "processing_completion_status",
    "partial_processing_reason",
    "safe_summary",
    "last_processing_stage",
    "processing_time_seconds",
    "registry_verification_status",
    "registry_authority",
    "registry_record_name",
    "registry_record_id",
    "registry_source_url",
    "registry_confidence_score",
    "registry_evidence_snippet",
    "registry_checked_at",
    "registry_review_note",
}


def _encode_lead_value(value: Any) -> Any:
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    if hasattr(value, "value"):
        return value.value
    return value


def _clear_confirmed_bad_public_emails(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT
            id, email_verification_status, email_status, public_phone, phone_source_url, phone_confidence_score,
            whatsapp_url, whatsapp_link, whatsapp_source_url, contact_form_url, contact_page_url,
            inquiry_form_url, crm_form_url, company_linkedin_url, facebook_url, instagram_url,
            best_contact_path, best_contact_path_type, contact_path, contact_path_type
        FROM leads
        WHERE LOWER(COALESCE(email_verification_status, '')) IN ('undeliverable', 'invalid_syntax', 'no_mx')
        """
    ).fetchall()
    for row in rows:
        fallback_contact_path = ""
        if str(row["best_contact_path_type"] or row["contact_path_type"] or "").lower() != "email":
            fallback_contact_path = row["best_contact_path"] or row["contact_path"] or ""
        selection = select_best_contact_path(
            contact_path=fallback_contact_path,
            public_email=None,
            public_phone=row["public_phone"],
            phone_source_url=row["phone_source_url"],
            whatsapp_url=row["whatsapp_url"] or row["whatsapp_link"],
            whatsapp_source_url=row["whatsapp_source_url"],
            contact_form_url=row["contact_form_url"] or row["contact_page_url"],
            inquiry_form_url=row["inquiry_form_url"],
            crm_form_url=row["crm_form_url"],
            company_linkedin_url=row["company_linkedin_url"],
            facebook_url=row["facebook_url"],
            instagram_url=row["instagram_url"],
            email_confidence_score=0,
            phone_confidence_score=int(row["phone_confidence_score"] or 0),
        )
        conn.execute(
            """
            UPDATE leads
            SET
                public_email = '',
                email_confidence_score = 0,
                email_contact_intent = 'weak_contact',
                email_status = COALESCE(NULLIF(email_verification_status, ''), email_status),
                best_contact_path = ?,
                best_contact_path_type = ?,
                best_contact_path_quality = ?,
                best_contact_source_url = ?,
                contact_path = ?,
                contact_path_type = ?,
                contact_path_quality = ?,
                has_contact_path = ?
            WHERE id = ?
            """,
            (
                selection.best_contact_path or "",
                selection.best_contact_path_type,
                selection.best_contact_path_quality,
                selection.best_contact_source_url or "",
                selection.best_contact_path or "",
                selection.best_contact_path_type,
                selection.best_contact_path_quality,
                1 if selection.best_contact_path_quality in {"strong", "medium"} else 0,
                row["id"],
            ),
        )


def _clean_existing_whatsapp_links(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT id, whatsapp_url, whatsapp_link, best_contact_path, best_contact_path_type, contact_path, contact_path_type
        FROM leads
        WHERE COALESCE(whatsapp_url, '') LIKE '%wa.me%'
           OR COALESCE(whatsapp_url, '') LIKE '%api.whatsapp.com%'
           OR COALESCE(whatsapp_link, '') LIKE '%wa.me%'
           OR COALESCE(whatsapp_link, '') LIKE '%api.whatsapp.com%'
           OR COALESCE(best_contact_path, '') LIKE '%wa.me%'
           OR COALESCE(best_contact_path, '') LIKE '%api.whatsapp.com%'
           OR COALESCE(contact_path, '') LIKE '%wa.me%'
           OR COALESCE(contact_path, '') LIKE '%api.whatsapp.com%'
           OR (LOWER(COALESCE(best_contact_path_type, '')) = 'whatsapp' AND COALESCE(best_contact_path, '') != '')
           OR (LOWER(COALESCE(contact_path_type, '')) = 'whatsapp' AND COALESCE(contact_path, '') != '')
        """
    ).fetchall()
    for row in rows:
        updates: dict[str, Any] = {}
        for field in ["whatsapp_url", "whatsapp_link"]:
            value = row[field]
            clean = normalize_whatsapp_url(value)
            if clean and clean != value:
                updates[field] = clean
        if str(row["best_contact_path_type"] or "").lower() == "whatsapp" or "wa.me" in str(row["best_contact_path"] or "").lower() or "api.whatsapp.com" in str(row["best_contact_path"] or "").lower():
            clean = normalize_whatsapp_url(row["best_contact_path"])
            if clean and clean != row["best_contact_path"]:
                updates["best_contact_path"] = clean
        if str(row["contact_path_type"] or "").lower() == "whatsapp" or "wa.me" in str(row["contact_path"] or "").lower() or "api.whatsapp.com" in str(row["contact_path"] or "").lower():
            clean = normalize_whatsapp_url(row["contact_path"])
            if clean and clean != row["contact_path"]:
                updates["contact_path"] = clean
        if updates:
            assignments = ", ".join(f"{key} = ?" for key in updates)
            values = list(updates.values()) + [row["id"]]
            conn.execute(f"UPDATE leads SET {assignments} WHERE id = ?", values)


def _normalize_contact_data(data: Dict[str, Any]) -> None:
    clean_whatsapp = normalize_whatsapp_url(data.get("whatsapp_url") or data.get("whatsapp_link"))
    if clean_whatsapp:
        data["whatsapp_url"] = clean_whatsapp
        data["whatsapp_link"] = clean_whatsapp
    selection = select_best_contact_path(
        contact_path=data.get("best_contact_path") or data.get("contact_path"),
        public_email=data.get("public_email"),
        email_source_url=data.get("email_source_url"),
        email_contact_intent=data.get("email_contact_intent"),
        public_phone=data.get("public_phone"),
        phone_source_url=data.get("phone_source_url"),
        whatsapp_url=data.get("whatsapp_url") or data.get("whatsapp_link"),
        whatsapp_source_url=data.get("whatsapp_source_url"),
        contact_form_url=data.get("contact_form_url") or data.get("contact_page_url"),
        inquiry_form_url=data.get("inquiry_form_url"),
        crm_form_url=data.get("crm_form_url"),
        company_linkedin_url=data.get("company_linkedin_url"),
        facebook_url=data.get("facebook_url"),
        instagram_url=data.get("instagram_url"),
        email_confidence_score=int(data.get("email_confidence_score") or 0),
        phone_confidence_score=int(data.get("phone_confidence_score") or 0),
    )
    data["best_contact_path"] = selection.best_contact_path
    data["best_contact_path_type"] = selection.best_contact_path_type
    data["best_contact_path_quality"] = selection.best_contact_path_quality
    data["best_contact_source_url"] = selection.best_contact_source_url
    data["contact_path"] = selection.best_contact_path
    data["contact_path_type"] = selection.best_contact_path_type
    data["contact_path_quality"] = selection.best_contact_path_quality
    data["has_contact_path"] = selection.best_contact_path_quality in {"strong", "medium"}
    if selection.best_contact_path_type == "email" and selection.best_contact_path and not data.get("public_email"):
        data["public_email"] = selection.best_contact_path.replace("mailto:", "").split("?", 1)[0]
        data["email_source_url"] = data.get("email_source_url") or selection.best_contact_source_url
        data["email_contact_intent"] = data.get("email_contact_intent") or classify_email_contact_intent(data["public_email"])
        data["email_confidence_score"] = data.get("email_confidence_score") or 70
    if selection.best_contact_path_type == "phone" and selection.best_contact_path and not data.get("public_phone"):
        data["public_phone"] = selection.best_contact_path.replace("tel:", "")
        data["phone_source_url"] = data.get("phone_source_url") or selection.best_contact_source_url
        data["phone_confidence_score"] = data.get("phone_confidence_score") or 70
    if selection.best_contact_path_type == "whatsapp" and selection.best_contact_path and not data.get("whatsapp_url"):
        data["whatsapp_url"] = selection.best_contact_path
        data["whatsapp_source_url"] = data.get("whatsapp_source_url") or selection.best_contact_source_url


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _future_utc(days: int = 7) -> str:
    return (datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)).isoformat()


def _future_utc_from(now_dt: datetime, days: int) -> str:
    return (now_dt.astimezone(timezone.utc).replace(microsecond=0) + timedelta(days=days)).isoformat()


RE_RESEARCH_TRIGGER_TYPES = {
    "new_project_launch",
    "register_interest_path",
    "expression_of_interest",
    "payment_plan_offer",
    "coming_soon_launch",
    "new_project_content_detected",
}


CANONICAL_REJECTION_COOLDOWN_DAYS = {
    "no_contact_path": 14,
    "weak_confidence": 30,
    "low_quality_score": 30,
    "dead_website": 60,
    "tier_1_exported": 60,
    "unknown": 30,
}

PERMANENT_REJECTION_REASONS = {
    "wrong_location",
    "wrong_country",
    "aggregator",
    "article_or_blog",
}

CANONICAL_REJECTION_REASONS = set(CANONICAL_REJECTION_COOLDOWN_DAYS) | PERMANENT_REJECTION_REASONS


def _truthy(value: Any) -> bool:
    return value in {True, 1, "1", "true", "True", "yes", "YES"}


def _normalize_query(raw_query: str | None) -> str:
    return " ".join((raw_query or "").strip().lower().split())


def _row_dict(row: sqlite3.Row | None) -> Dict[str, Any] | None:
    return row_to_dict(row) if row is not None else None


def _get_or_create_legacy_run(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT run_id FROM research_runs WHERE run_name = ? ORDER BY run_id LIMIT 1",
        ("Legacy imported data",),
    ).fetchone()
    if row:
        return int(row["run_id"])
    now = utc_now()
    cursor = conn.execute(
        """
        INSERT INTO research_runs(
            run_name, research_depth, started_at, completed_at, status, notes
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "Legacy imported data",
            "legacy",
            now,
            now,
            "completed",
            "Automatically created to preserve existing leads before run lifecycle tracking was enabled.",
        ),
    )
    return int(cursor.lastrowid)


def _get_active_run_row(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM research_runs
        WHERE status IN ('running', 'created', 'paused')
          AND run_name != 'Legacy imported data'
        ORDER BY started_at DESC, run_id DESC
        LIMIT 1
        """
    ).fetchone()


def _normalize_lifecycle_data(conn: sqlite3.Connection, data: Dict[str, Any]) -> None:
    domain = normalize_domain(data.get("official_website") or data.get("website"))
    company = normalized_company_name(
        data.get("clean_company_name") or data.get("company_name") or data.get("business_name")
    )
    if domain:
        data["normalized_domain"] = data.get("normalized_domain") or domain
    if company:
        data["normalized_company_name"] = data.get("normalized_company_name") or company

    run = _get_active_run_row(conn)
    run_id = int(run["run_id"]) if run else _get_or_create_legacy_run(conn)
    now = utc_now()
    data["first_seen_run_id"] = data.get("first_seen_run_id") or run_id
    data["last_seen_run_id"] = data.get("last_seen_run_id") or run_id
    data["current_run_id"] = data.get("current_run_id") or run_id
    data["last_researched_at"] = data.get("last_researched_at") or now
    data["export_status"] = data.get("export_status") or "never_exported"
    data["export_count"] = data.get("export_count") if data.get("export_count") is not None else 0
    data["is_archived"] = bool(data.get("is_archived") or False)
    data["lead_version"] = data.get("lead_version") or 1
    data["updated_since_last_export"] = bool(data.get("updated_since_last_export") or False)
    if data.get("freshness_score") is None:
        data["freshness_score"] = 100
    data["stale_lead_label"] = data.get("stale_lead_label") or "Fresh"
    status_value = data.get("status").value if hasattr(data.get("status"), "value") else data.get("status")
    if status_value == LeadStatus.REJECTED.value:
        reason_source = data.get("rejection_reason") or data.get("export_quality_notes") or data.get("validation_notes") or data.get("notes")
        data["rejection_reason"] = canonical_rejection_reason(reason_source, data)
        data["rejection_type"] = data.get("rejection_type") or "system_rejected"


def create_research_run(
    conn: sqlite3.Connection,
    run_name: str | None = None,
    *,
    country: str | None = None,
    state_region: str | None = None,
    city: str | None = None,
    area: str | None = None,
    niche: str | None = None,
    target_type: str | None = None,
    high_ticket_mode: bool | None = None,
    research_depth: str | None = None,
    target_verified_leads: int | None = None,
    max_search_queries: int | None = None,
    max_pages_total: int | None = None,
    max_runtime_minutes: float | None = None,
    max_tasks_per_run: int | None = None,
    max_items_per_run: int | None = None,
    delay_between_searches_seconds: float | None = None,
    max_consecutive_errors: int | None = None,
    max_retries_per_task: int | None = None,
    task_timeout_seconds: float | None = None,
    item_timeout_seconds: float | None = None,
    delay_between_tasks_seconds: float | None = None,
    delay_between_items_seconds: float | None = None,
    checkpoint_after_each_task: bool | None = None,
    checkpoint_after_each_item: bool | None = None,
    use_brave_search: bool | None = None,
    use_portal_directories: bool | None = None,
    use_meta_ad_library: bool | None = None,
    status: str = "running",
    notes: str | None = None,
    target: Any | None = None,
) -> int:
    init_db(conn)
    if target is not None:
        country = country if country is not None else getattr(target, "country", None)
        state_region = state_region if state_region is not None else getattr(target, "state_region", None)
        city = city if city is not None else getattr(target, "city", None)
        area = area if area is not None else getattr(target, "area", None)
        niche = niche if niche is not None else getattr(target, "niche", None)
        target_type = target_type if target_type is not None else getattr(target, "target_type", None)
        high_ticket_mode = (
            high_ticket_mode if high_ticket_mode is not None else getattr(target, "high_ticket_mode", None)
        )
        research_depth = research_depth if research_depth is not None else getattr(target, "research_depth", None)
        target_verified_leads = (
            target_verified_leads if target_verified_leads is not None else getattr(target, "max_leads", None)
        )
        max_search_queries = (
            max_search_queries if max_search_queries is not None else getattr(target, "max_search_queries", None)
        )
        max_pages_total = (
            max_pages_total if max_pages_total is not None else getattr(target, "max_pages_per_website", None)
        )
        runtime_seconds = getattr(target, "max_runtime_seconds", None)
        if max_runtime_minutes is None and runtime_seconds:
            max_runtime_minutes = round(float(runtime_seconds) / 60.0, 2)
    run_name = run_name or "Research run"
    cursor = conn.execute(
        """
        INSERT INTO research_runs(
            run_name, country, state_region, city, area, niche, target_type,
            high_ticket_mode, research_depth, target_verified_leads, max_search_queries,
            max_pages_total, max_runtime_minutes, max_tasks_per_run, max_items_per_run,
            delay_between_searches_seconds, max_consecutive_errors, max_retries_per_task, task_timeout_seconds,
            item_timeout_seconds, delay_between_tasks_seconds, delay_between_items_seconds,
            checkpoint_after_each_task, checkpoint_after_each_item,
            use_brave_search, use_portal_directories, use_meta_ad_library,
            started_at, status, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_name,
            country,
            state_region,
            city,
            area,
            niche,
            target_type,
            1 if high_ticket_mode else 0,
            research_depth,
            target_verified_leads,
            max_search_queries,
            max_pages_total,
            max_runtime_minutes,
            max_tasks_per_run,
            max_items_per_run,
            delay_between_searches_seconds,
            max_consecutive_errors,
            max_retries_per_task,
            task_timeout_seconds,
            item_timeout_seconds,
            delay_between_tasks_seconds,
            delay_between_items_seconds,
            None if checkpoint_after_each_task is None else (1 if checkpoint_after_each_task else 0),
            None if checkpoint_after_each_item is None else (1 if checkpoint_after_each_item else 0),
            1 if use_brave_search is None else (1 if use_brave_search else 0),
            1 if use_portal_directories is None else (1 if use_portal_directories else 0),
            1 if use_meta_ad_library is None else (1 if use_meta_ad_library else 0),
            utc_now(),
            status,
            notes,
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def get_active_run(conn: sqlite3.Connection) -> Dict[str, Any] | None:
    init_db(conn)
    return _row_dict(_get_active_run_row(conn))


def get_research_run(conn: sqlite3.Connection, run_id: int) -> Dict[str, Any] | None:
    init_db(conn)
    row = conn.execute("SELECT * FROM research_runs WHERE run_id = ?", (run_id,)).fetchone()
    return _row_dict(row)


def get_latest_research_run(conn: sqlite3.Connection, include_legacy: bool = False) -> Dict[str, Any] | None:
    init_db(conn)
    if include_legacy:
        row = conn.execute("SELECT * FROM research_runs ORDER BY started_at DESC, run_id DESC LIMIT 1").fetchone()
    else:
        row = conn.execute(
            """
            SELECT * FROM research_runs
            WHERE run_name != 'Legacy imported data'
            ORDER BY started_at DESC, run_id DESC
            LIMIT 1
            """
        ).fetchone()
    return _row_dict(row)


def list_research_runs(conn: sqlite3.Connection, include_legacy: bool = False, limit: int = 100) -> List[Dict[str, Any]]:
    init_db(conn)
    if include_legacy:
        rows = conn.execute(
            "SELECT * FROM research_runs ORDER BY COALESCE(started_at, completed_at) DESC, run_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM research_runs
            WHERE run_name != 'Legacy imported data'
            ORDER BY COALESCE(started_at, completed_at) DESC, run_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def _refresh_research_run_stats(conn: sqlite3.Connection, run_id: int) -> None:
    stats = conn.execute(
        """
        SELECT
            SUM(CASE WHEN first_seen_run_id = ? THEN 1 ELSE 0 END) AS total_new_leads,
            SUM(CASE WHEN is_duplicate_of IS NOT NULL THEN 1 ELSE 0 END) AS total_duplicates,
            SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) AS total_rejected,
            SUM(CASE WHEN status = 'needs_review' THEN 1 ELSE 0 END) AS total_needs_review,
            SUM(CASE WHEN validation_status IN ('verified', 'partially_verified') THEN 1 ELSE 0 END) AS total_verified,
            SUM(CASE WHEN last_export_id IS NOT NULL OR export_status = 'exported' THEN 1 ELSE 0 END) AS total_exported
        FROM leads
        WHERE first_seen_run_id = ? OR last_seen_run_id = ? OR current_run_id = ?
        """,
        (run_id, run_id, run_id, run_id),
    ).fetchone()
    candidates = conn.execute(
        "SELECT COALESCE(SUM(result_count), 0) AS total FROM searched_queries WHERE run_id = ?",
        (run_id,),
    ).fetchone()["total"]
    conn.execute(
        """
        UPDATE research_runs
        SET total_candidates_found = COALESCE(NULLIF(total_candidates_found, 0), ?),
            total_new_leads = ?,
            total_duplicates = ?,
            total_rejected = ?,
            total_needs_review = ?,
            total_verified = ?,
            total_exported = ?
        WHERE run_id = ?
        """,
        (
            int(candidates or 0),
            int(stats["total_new_leads"] or 0),
            int(stats["total_duplicates"] or 0),
            int(stats["total_rejected"] or 0),
            int(stats["total_needs_review"] or 0),
            int(stats["total_verified"] or 0),
            int(stats["total_exported"] or 0),
            run_id,
        ),
    )


def update_research_run_stats(conn: sqlite3.Connection, run_id: int, **stats: Any) -> None:
    init_db(conn)
    allowed = {
        "total_candidates_found",
        "total_new_leads",
        "total_duplicates",
        "total_rejected",
        "total_needs_review",
        "total_verified",
        "total_exported",
        "notes",
    }
    clean = {key: value for key, value in stats.items() if key in allowed}
    if clean:
        assignments = [f"{key} = ?" for key in clean]
        values = list(clean.values()) + [run_id]
        conn.execute(f"UPDATE research_runs SET {', '.join(assignments)} WHERE run_id = ?", values)
    _refresh_research_run_stats(conn, run_id)
    conn.commit()


def update_research_run_progress(conn: sqlite3.Connection, run_id: int, **progress: Any) -> None:
    init_db(conn)
    allowed = {
        "current_task_id",
        "last_completed_task_id",
        "current_item_key",
        "last_completed_item_key",
        "tasks_completed",
        "tasks_failed",
        "items_processed",
        "items_skipped",
        "items_failed",
        "new_records_created",
        "existing_records_updated",
        "duplicate_records_skipped",
        "consecutive_errors",
        "last_error_summary",
        "queries_used",
        "pages_visited",
        "verified_leads_found",
        "strong_leads_found",
        "duplicates_skipped",
        "rejected_count",
        "elapsed_minutes",
        "estimated_remaining_to_goal",
        "notes",
    }
    clean = {key: value for key, value in progress.items() if key in allowed}
    if not clean:
        return
    assignments = [f"{key} = ?" for key in clean]
    values = list(clean.values()) + [run_id]
    conn.execute(f"UPDATE research_runs SET {', '.join(assignments)} WHERE run_id = ?", values)
    conn.commit()


CHECKPOINT_FIELDS = (
    "current_task_id",
    "last_completed_task_id",
    "current_item_key",
    "last_completed_item_key",
    "tasks_completed",
    "tasks_failed",
    "items_processed",
    "items_skipped",
    "items_failed",
    "new_records_created",
    "existing_records_updated",
    "duplicate_records_skipped",
    "consecutive_errors",
    "last_error_summary",
)


def save_run_checkpoint(conn: sqlite3.Connection, run_id: int, **checkpoint: Any) -> Dict[str, Any]:
    init_db(conn)
    now = utc_now()
    clean = {key: value for key, value in checkpoint.items() if key in CHECKPOINT_FIELDS}
    row = conn.execute(
        "SELECT checkpoint_id FROM research_run_checkpoints WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    if row:
        if clean:
            assignments = [f"{key} = ?" for key in clean]
            values = list(clean.values()) + [now, run_id]
            conn.execute(
                f"""
                UPDATE research_run_checkpoints
                SET {', '.join(assignments)}, updated_at = ?
                WHERE run_id = ?
                """,
                values,
            )
    else:
        data = {key: clean.get(key) for key in CHECKPOINT_FIELDS}
        columns = ["run_id", *CHECKPOINT_FIELDS, "updated_at"]
        placeholders = ", ".join("?" for _ in columns)
        conn.execute(
            f"INSERT INTO research_run_checkpoints({', '.join(columns)}) VALUES ({placeholders})",
            [run_id, *[data.get(key) for key in CHECKPOINT_FIELDS], now],
        )
    update_research_run_progress(conn, run_id, **clean)
    conn.commit()
    return get_run_checkpoint(conn, run_id) or {}


def get_run_checkpoint(conn: sqlite3.Connection, run_id: int) -> Dict[str, Any] | None:
    init_db(conn)
    row = conn.execute(
        "SELECT * FROM research_run_checkpoints WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    return _row_dict(row)


def get_run_item_state(conn: sqlite3.Connection, run_id: int, item_key: str) -> Dict[str, Any] | None:
    init_db(conn)
    if not item_key:
        return None
    row = conn.execute(
        "SELECT * FROM research_run_items WHERE run_id = ? AND item_key = ?",
        (run_id, item_key),
    ).fetchone()
    return _row_dict(row)


def mark_run_item_state(
    conn: sqlite3.Connection,
    run_id: int,
    item_key: str,
    *,
    task_id: int | None = None,
    normalized_domain: str | None = None,
    source_url: str | None = None,
    status: str = "pending",
    lead_id: int | None = None,
    increment_attempt_count: bool = False,
    last_error: str | None = None,
    notes: str | None = None,
) -> Dict[str, Any]:
    init_db(conn)
    if not item_key:
        raise ValueError("item_key is required")
    now = utc_now()
    row = conn.execute(
        "SELECT * FROM research_run_items WHERE run_id = ? AND item_key = ?",
        (run_id, item_key),
    ).fetchone()
    completed_at = now if status in {
        "completed",
        "existing_record_reused",
        "skipped_duplicate",
        "skipped_low_quality",
        "partial",
        "failed",
        "needs_manual_review",
    } else None
    if row:
        conn.execute(
            """
            UPDATE research_run_items
            SET task_id = COALESCE(?, task_id),
                normalized_domain = COALESCE(NULLIF(?, ''), normalized_domain),
                source_url = COALESCE(NULLIF(?, ''), source_url),
                status = ?,
                lead_id = COALESCE(?, lead_id),
                attempt_count = COALESCE(attempt_count, 0) + ?,
                last_error = COALESCE(?, last_error),
                notes = COALESCE(?, notes),
                started_at = CASE WHEN ? = 'processing' THEN COALESCE(started_at, ?) ELSE started_at END,
                completed_at = COALESCE(?, completed_at),
                updated_at = ?
            WHERE run_id = ? AND item_key = ?
            """,
            (
                task_id,
                normalized_domain,
                source_url,
                status,
                lead_id,
                1 if increment_attempt_count else 0,
                last_error,
                notes,
                status,
                now,
                completed_at,
                now,
                run_id,
                item_key,
            ),
        )
    else:
        conn.execute(
            """
            INSERT INTO research_run_items(
                run_id, task_id, item_key, normalized_domain, source_url, status,
                lead_id, attempt_count, last_error, notes, started_at, completed_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                task_id,
                item_key,
                normalized_domain,
                source_url,
                status,
                lead_id,
                1 if increment_attempt_count else 0,
                last_error,
                notes,
                now if status == "processing" else None,
                completed_at,
                now,
            ),
        )
    conn.commit()
    return get_run_item_state(conn, run_id, item_key) or {}


def should_skip_run_item(conn: sqlite3.Connection, run_id: int, item_key: str) -> Tuple[bool, str]:
    init_db(conn)
    state = get_run_item_state(conn, run_id, item_key)
    if not state:
        return False, "Item has not been processed in this run."
    if state.get("status") in {
        "completed",
        "existing_record_reused",
        "skipped_duplicate",
        "skipped_low_quality",
        "failed",
        "needs_manual_review",
    }:
        return True, f"Item already reached terminal state: {state.get('status')}."
    return False, "Item can be processed."


def get_run_progress(conn: sqlite3.Connection, run_id: int) -> Dict[str, Any]:
    init_db(conn)
    run = get_research_run(conn, run_id) or {}
    checkpoint = get_run_checkpoint(conn, run_id) or {}
    task_counts = conn.execute(
        """
        SELECT
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed,
            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,
            SUM(CASE WHEN status IN ('skipped', 'cooldown') THEN 1 ELSE 0 END) AS skipped
        FROM search_tasks
        WHERE run_id = ?
        """,
        (run_id,),
    ).fetchone()
    item_counts = conn.execute(
        """
        SELECT
            SUM(CASE WHEN status IN ('completed', 'partial', 'needs_manual_review') THEN 1 ELSE 0 END) AS processed,
            SUM(CASE WHEN status LIKE 'skipped_%' OR status = 'existing_record_reused' THEN 1 ELSE 0 END) AS skipped,
            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,
            SUM(CASE WHEN status = 'skipped_duplicate' THEN 1 ELSE 0 END) AS duplicate_skipped,
            SUM(CASE WHEN status = 'existing_record_reused' THEN 1 ELSE 0 END) AS existing_reused
        FROM research_run_items
        WHERE run_id = ?
        """,
        (run_id,),
    ).fetchone()
    started = _parse_utc(run.get("started_at"))
    elapsed_minutes = 0.0
    if started:
        elapsed_minutes = round((datetime.now(timezone.utc) - started).total_seconds() / 60, 2)
    strong = int(run.get("strong_leads_found") or 0)
    target = int(run.get("target_verified_leads") or 0)
    return {
        "run_id": run_id,
        "run_status": run.get("status"),
        "elapsed_minutes": elapsed_minutes,
        "current_task_id": checkpoint.get("current_task_id") or run.get("current_task_id"),
        "current_task": checkpoint.get("current_task_id") or run.get("current_task_id"),
        "tasks_completed": int(checkpoint.get("tasks_completed") or task_counts["completed"] or 0),
        "tasks_failed": int(checkpoint.get("tasks_failed") or task_counts["failed"] or 0),
        "tasks_skipped": int(task_counts["skipped"] or 0),
        "items_processed": int(checkpoint.get("items_processed") or item_counts["processed"] or 0),
        "items_skipped": int(checkpoint.get("items_skipped") or item_counts["skipped"] or 0),
        "items_failed": int(checkpoint.get("items_failed") or item_counts["failed"] or 0),
        "duplicates_skipped": int(
            checkpoint.get("duplicate_records_skipped")
            or run.get("duplicates_skipped")
            or item_counts["duplicate_skipped"]
            or 0
        ),
        "new_records_created": int(checkpoint.get("new_records_created") or run.get("new_records_created") or 0),
        "existing_records_updated": int(
            checkpoint.get("existing_records_updated") or run.get("existing_records_updated") or 0
        ),
        "existing_records_reused": int(item_counts["existing_reused"] or 0),
        "consecutive_errors": int(checkpoint.get("consecutive_errors") or run.get("consecutive_errors") or 0),
        "queries_used": int(checkpoint.get("queries_used") or run.get("queries_used") or 0),
        "max_search_queries": int(run.get("max_search_queries") or 0),
        "progress_toward_target": strong,
        "target_verified_leads": target,
        "last_checkpoint_time": checkpoint.get("updated_at"),
        "last_error_summary": checkpoint.get("last_error_summary") or run.get("last_error_summary"),
    }


def complete_research_run(
    conn: sqlite3.Connection,
    run_id: int,
    status: str = "completed",
    notes: str | None = None,
    **stats: Any,
) -> None:
    init_db(conn)
    if stats:
        update_research_run_stats(conn, run_id, **stats)
    _refresh_research_run_stats(conn, run_id)
    conn.execute(
        """
        UPDATE research_runs
        SET status = ?, completed_at = ?, notes = COALESCE(?, notes)
        WHERE run_id = ?
        """,
        (status, utc_now(), notes, run_id),
    )
    conn.commit()


def pause_research_run(conn: sqlite3.Connection, run_id: int, notes: str | None = None) -> None:
    init_db(conn)
    conn.execute(
        "UPDATE research_runs SET status = 'paused', notes = COALESCE(?, notes) WHERE run_id = ?",
        (notes, run_id),
    )
    conn.commit()


def resume_research_run(conn: sqlite3.Connection, run_id: int) -> Dict[str, Any] | None:
    init_db(conn)
    checkpoint = get_run_checkpoint(conn, run_id)
    conn.execute(
        """
        UPDATE search_tasks
        SET status = CASE
                WHEN COALESCE(attempt_count, 0) < COALESCE(max_attempts, 3) THEN 'retry_pending'
                ELSE 'failed'
            END,
            completed_at = NULL
        WHERE run_id = ? AND status = 'running'
        """,
        (run_id,),
    )
    conn.execute(
        """
        UPDATE research_run_items
        SET status = 'partial',
            notes = COALESCE(notes, 'Item was saved as partial before resume.'),
            completed_at = COALESCE(completed_at, ?),
            updated_at = ?
        WHERE run_id = ? AND status = 'processing'
        """,
        (utc_now(), utc_now(), run_id),
    )
    conn.execute(
        "UPDATE research_runs SET status = 'running', completed_at = NULL WHERE run_id = ?",
        (run_id,),
    )
    conn.commit()
    return checkpoint


def pause_run(conn: sqlite3.Connection, run_id: int, notes: str | None = None) -> None:
    pause_research_run(conn, run_id, notes=notes)


def resume_run(conn: sqlite3.Connection, run_id: int) -> None:
    resume_research_run(conn, run_id)


def stop_run(conn: sqlite3.Connection, run_id: int, notes: str | None = None) -> None:
    init_db(conn)
    conn.execute(
        """
        UPDATE research_runs
        SET status = 'stopped_by_user', completed_at = ?, notes = COALESCE(?, notes)
        WHERE run_id = ?
        """,
        (utc_now(), notes, run_id),
    )
    conn.commit()


SCHEDULER_CONFIG_FIELDS = {
    "scheduler_enabled",
    "target_record_count",
    "max_runtime_minutes_per_session",
    "max_tasks_per_session",
    "max_records_processed_per_session",
    "max_consecutive_failures",
    "auto_pause_when_target_reached",
    "auto_resume_next_session",
    "skip_unchanged_records",
    "skip_previously_exported_records",
}

SCHEDULER_STATE_FIELDS = {
    *SCHEDULER_CONFIG_FIELDS,
    "status",
    "current_verified_count",
    "completed_sessions",
    "last_run_id",
    "last_started_at",
    "last_completed_at",
    "next_run_at",
    "processed_records_count",
    "skipped_duplicates_count",
    "skipped_unchanged_count",
    "failures_count",
    "notes",
}


def _scheduler_defaults() -> Dict[str, Any]:
    return {
        "scheduler_id": 1,
        "scheduler_enabled": 0,
        "target_record_count": 100,
        "max_runtime_minutes_per_session": 180,
        "max_tasks_per_session": 300,
        "max_records_processed_per_session": 2000,
        "max_consecutive_failures": 10,
        "auto_pause_when_target_reached": 1,
        "auto_resume_next_session": 0,
        "skip_unchanged_records": 1,
        "skip_previously_exported_records": 1,
        "status": "disabled",
        "current_verified_count": 0,
        "completed_sessions": 0,
        "processed_records_count": 0,
        "skipped_duplicates_count": 0,
        "skipped_unchanged_count": 0,
        "failures_count": 0,
        "notes": "",
    }


def _ensure_scheduler_state_row(conn: sqlite3.Connection, scheduler_id: int = 1) -> None:
    row = conn.execute("SELECT scheduler_id FROM scheduler_state WHERE scheduler_id = ?", (scheduler_id,)).fetchone()
    if row:
        return
    defaults = _scheduler_defaults()
    defaults["scheduler_id"] = scheduler_id
    defaults["updated_at"] = utc_now()
    columns = list(defaults.keys())
    placeholders = ", ".join("?" for _ in columns)
    conn.execute(
        f"INSERT INTO scheduler_state({', '.join(columns)}) VALUES ({placeholders})",
        [defaults[column] for column in columns],
    )
    conn.commit()


def get_scheduler_state(conn: sqlite3.Connection, scheduler_id: int = 1) -> Dict[str, Any]:
    init_db(conn)
    _ensure_scheduler_state_row(conn, scheduler_id)
    row = conn.execute("SELECT * FROM scheduler_state WHERE scheduler_id = ?", (scheduler_id,)).fetchone()
    return row_to_dict(row) or {}


def update_scheduler_state(conn: sqlite3.Connection, scheduler_id: int = 1, **fields: Any) -> Dict[str, Any]:
    init_db(conn)
    _ensure_scheduler_state_row(conn, scheduler_id)
    clean = {key: value for key, value in fields.items() if key in SCHEDULER_STATE_FIELDS}
    bool_fields = {
        "scheduler_enabled",
        "auto_pause_when_target_reached",
        "auto_resume_next_session",
        "skip_unchanged_records",
        "skip_previously_exported_records",
    }
    for key in list(clean.keys()):
        if key in bool_fields:
            clean[key] = 1 if clean[key] else 0
    clean["updated_at"] = utc_now()
    assignments = [f"{key} = ?" for key in clean]
    values = list(clean.values()) + [scheduler_id]
    conn.execute(f"UPDATE scheduler_state SET {', '.join(assignments)} WHERE scheduler_id = ?", values)
    conn.commit()
    return get_scheduler_state(conn, scheduler_id)


def update_scheduler_settings(conn: sqlite3.Connection, scheduler_id: int = 1, **settings: Any) -> Dict[str, Any]:
    clean = {key: value for key, value in settings.items() if key in SCHEDULER_CONFIG_FIELDS}
    if "scheduler_enabled" in clean:
        clean["status"] = "ready" if clean["scheduler_enabled"] else "disabled"
    return update_scheduler_state(conn, scheduler_id, **clean)


def refresh_scheduler_counts(
    conn: sqlite3.Connection,
    scheduler_id: int = 1,
    *,
    run_id: int | None = None,
    increment_completed_sessions: bool = False,
) -> Dict[str, Any]:
    init_db(conn)
    _ensure_scheduler_state_row(conn, scheduler_id)
    verified_row = conn.execute(
        """
        SELECT COUNT(*) AS count
        FROM leads
        WHERE status IN (?, ?)
          AND validation_status IN ('verified', 'partially_verified')
          AND COALESCE(is_archived, 0) = 0
          AND is_duplicate_of IS NULL
          AND COALESCE(export_status, 'never_exported') != 'do_not_export'
        """,
        (LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value),
    ).fetchone()
    current_verified = int(verified_row["count"] or 0)
    processed = skipped_duplicates = skipped_unchanged = 0
    if run_id:
        processed_row = conn.execute(
            """
            SELECT
                COUNT(*) AS processed,
                SUM(CASE WHEN status = 'skipped_duplicate' THEN 1 ELSE 0 END) AS skipped_duplicates
            FROM research_run_items
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()
        unchanged_row = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM research_run_items rri
            JOIN leads l ON l.normalized_domain = rri.normalized_domain
            WHERE rri.run_id = ?
              AND rri.status = 'skipped_duplicate'
              AND COALESCE(l.export_status, '') = 'exported'
              AND COALESCE(l.updated_since_last_export, 0) = 0
            """,
            (run_id,),
        ).fetchone()
        processed = int(processed_row["processed"] or 0)
        skipped_duplicates = int(processed_row["skipped_duplicates"] or 0)
        skipped_unchanged = int(unchanged_row["count"] or 0)
    current = get_scheduler_state(conn, scheduler_id)
    fields = {
        "current_verified_count": current_verified,
        "processed_records_count": max(int(current.get("processed_records_count") or 0), processed),
        "skipped_duplicates_count": max(int(current.get("skipped_duplicates_count") or 0), skipped_duplicates),
        "skipped_unchanged_count": max(int(current.get("skipped_unchanged_count") or 0), skipped_unchanged),
    }
    if increment_completed_sessions:
        fields["completed_sessions"] = int(current.get("completed_sessions") or 0) + 1
    return update_scheduler_state(conn, scheduler_id, **fields)


def get_scheduler_progress(conn: sqlite3.Connection, scheduler_id: int = 1) -> Dict[str, Any]:
    state = get_scheduler_state(conn, scheduler_id)
    state = refresh_scheduler_counts(conn, scheduler_id, run_id=state.get("last_run_id"))
    target = int(state.get("target_record_count") or 0)
    verified = int(state.get("current_verified_count") or 0)
    progress: Dict[str, Any] = dict(state)
    progress["target_remaining"] = max(0, target - verified)
    progress["run_progress"] = get_run_progress(conn, int(state["last_run_id"])) if state.get("last_run_id") else {}
    return progress


def assign_lead_to_run(conn: sqlite3.Connection, lead_id: int, run_id: int) -> None:
    init_db(conn)
    lead = conn.execute(
        "SELECT business_name, company_name, clean_company_name, website, official_website FROM leads WHERE id = ?",
        (lead_id,),
    ).fetchone()
    if not lead:
        return
    lead_dict = dict(lead)
    domain = normalize_domain(lead_dict.get("official_website") or lead_dict.get("website"))
    company = normalized_company_name(
        lead_dict.get("clean_company_name") or lead_dict.get("company_name") or lead_dict.get("business_name")
    )
    conn.execute(
        """
        UPDATE leads
        SET first_seen_run_id = COALESCE(first_seen_run_id, ?),
            last_seen_run_id = ?,
            current_run_id = ?,
            last_researched_at = ?,
            normalized_domain = COALESCE(NULLIF(normalized_domain, ''), ?),
            normalized_company_name = COALESCE(NULLIF(normalized_company_name, ''), ?),
            export_status = COALESCE(NULLIF(export_status, ''), 'never_exported'),
            export_count = COALESCE(export_count, 0),
            is_archived = COALESCE(is_archived, 0),
            lead_version = COALESCE(lead_version, 1),
            updated_at = ?
        WHERE id = ?
        """,
        (run_id, run_id, run_id, utc_now(), domain, company, utc_now(), lead_id),
    )
    _refresh_research_run_stats(conn, run_id)
    conn.commit()


def record_lead_export(conn: sqlite3.Connection, lead_id: int, export_id: int) -> None:
    init_db(conn)
    conn.execute(
        """
        UPDATE leads
        SET last_exported_at = ?,
            last_export_id = ?,
            export_count = COALESCE(export_count, 0) + 1,
            export_status = 'exported',
            updated_since_last_export = 0,
            updated_at = ?
        WHERE id = ?
        """,
        (utc_now(), export_id, utc_now(), lead_id),
    )
    row = conn.execute("SELECT current_run_id, last_seen_run_id FROM leads WHERE id = ?", (lead_id,)).fetchone()
    run_id = int(row["current_run_id"] or row["last_seen_run_id"] or 0) if row else 0
    if run_id:
        _refresh_research_run_stats(conn, run_id)
    conn.commit()


def record_api_usage(
    conn: sqlite3.Connection,
    *,
    provider: str,
    run_id: int | None = None,
    task_id: int | None = None,
    query: str | None = None,
    request_type: str = "web_search",
    requests_used: int = 1,
    estimated_cost_usd: float = 0.0,
    status: str = "success",
    http_status: int | None = None,
    error_message: str | None = None,
    created_at: str | None = None,
) -> int:
    init_db(conn)
    cursor = conn.execute(
        """
        INSERT INTO api_usage(
            provider, run_id, task_id, query, request_type, requests_used,
            estimated_cost_usd, status, http_status, error_message, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            provider,
            run_id,
            task_id,
            query or "",
            request_type,
            int(requests_used or 0),
            float(estimated_cost_usd or 0.0),
            status,
            http_status,
            (error_message or "")[:500],
            created_at or utc_now(),
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def get_api_usage_count(
    conn: sqlite3.Connection,
    *,
    provider: str,
    run_id: int | None = None,
    task_id: int | None = None,
    request_type: str | None = None,
    since: str | None = None,
) -> int:
    init_db(conn)
    clauses = ["provider = ?"]
    params: List[Any] = [provider]
    if run_id is not None:
        clauses.append("run_id = ?")
        params.append(run_id)
    if task_id is not None:
        clauses.append("task_id = ?")
        params.append(task_id)
    if request_type is not None:
        clauses.append("request_type = ?")
        params.append(request_type)
    if since is not None:
        clauses.append("created_at >= ?")
        params.append(since)
    row = conn.execute(
        f"SELECT COALESCE(SUM(requests_used), 0) AS total FROM api_usage WHERE {' AND '.join(clauses)}",
        tuple(params),
    ).fetchone()
    return int(row["total"] or 0) if row else 0


def get_api_usage_summary(
    conn: sqlite3.Connection,
    *,
    provider: str = "brave",
    run_id: int | None = None,
) -> Dict[str, Any]:
    init_db(conn)
    today_prefix = datetime.now(timezone.utc).date().isoformat()
    today_since = f"{today_prefix}T00:00:00"
    today = conn.execute(
        """
        SELECT COALESCE(SUM(requests_used), 0) AS requests,
               COALESCE(SUM(estimated_cost_usd), 0) AS cost
        FROM api_usage
        WHERE provider = ? AND created_at >= ?
        """,
        (provider, today_since),
    ).fetchone()
    if run_id is not None:
        run_row = conn.execute(
            """
            SELECT COALESCE(SUM(requests_used), 0) AS requests,
                   COALESCE(SUM(estimated_cost_usd), 0) AS cost
            FROM api_usage
            WHERE provider = ? AND run_id = ?
            """,
            (provider, run_id),
        ).fetchone()
    else:
        run_row = None
    last = conn.execute(
        """
        SELECT status, http_status, error_message, created_at
        FROM api_usage
        WHERE provider = ?
        ORDER BY created_at DESC, usage_id DESC
        LIMIT 1
        """,
        (provider,),
    ).fetchone()
    return {
        "provider": provider,
        "requests_used_today": int(today["requests"] or 0) if today else 0,
        "estimated_cost_today": float(today["cost"] or 0.0) if today else 0.0,
        "requests_used_in_run": int(run_row["requests"] or 0) if run_row else 0,
        "estimated_cost_in_run": float(run_row["cost"] or 0.0) if run_row else 0.0,
        "last_api_status": last["status"] if last else "",
        "last_http_status": last["http_status"] if last else None,
        "last_api_error": last["error_message"] if last else "",
        "last_api_at": last["created_at"] if last else "",
    }


def list_api_usage(
    conn: sqlite3.Connection,
    *,
    provider: str | None = None,
    run_id: int | None = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    init_db(conn)
    clauses: List[str] = []
    params: List[Any] = []
    if provider:
        clauses.append("provider = ?")
        params.append(provider)
    if run_id is not None:
        clauses.append("run_id = ?")
        params.append(run_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT *
        FROM api_usage
        {where}
        ORDER BY created_at DESC, usage_id DESC
        LIMIT ?
        """,
        tuple(params + [int(limit)]),
    ).fetchall()
    return [_row_dict(row) for row in rows]


def _boolish(value: Any) -> bool:
    return value in {True, 1, "1", "true", "True", "yes", "YES"}


def _lead_is_archived(lead: Dict[str, Any] | None) -> bool:
    return bool(lead) and _boolish(lead.get("is_archived"))


def _lead_is_do_not_export(lead: Dict[str, Any] | None) -> bool:
    if not lead:
        return False
    return lead.get("export_status") == "do_not_export" or lead.get("status") == "do_not_export"


def _lead_is_manual_blocked(conn: sqlite3.Connection, lead: Dict[str, Any] | None) -> bool:
    if not lead:
        return False
    lead_id = int(lead.get("id") or 0)
    return _lead_is_archived(lead) or _lead_is_do_not_export(lead) or _is_manual_rejected(conn, lead_id, lead)


def _lead_passes_complete_quality(lead: Dict[str, Any] | None) -> bool:
    if not lead:
        return False
    passes, _reason = _canonical_quality_reason(lead)
    if not passes:
        return False
    if lead.get("status") == LeadStatus.REJECTED.value:
        return False
    if lead.get("rejection_type") in {"system_rejected", "manual_rejected", "do_not_export"}:
        return False
    if lead.get("export_quality_status") == "rejected":
        return False
    return True


SALES_CONTACT_RECHECK_HOURS = 6
BAD_EMAIL_VERIFICATION_STATUSES = {"undeliverable", "invalid_syntax", "no_mx"}


def _email_domain(value: str | None) -> str:
    text = str(value or "").strip().lower()
    if "@" not in text:
        return ""
    return text.rsplit("@", 1)[-1].replace("www.", "")


def _contact_route_recheck_reason(lead: Dict[str, Any] | None, now_dt: datetime) -> str:
    if not lead:
        return ""
    if _lead_is_archived(lead) or _lead_is_do_not_export(lead) or lead.get("rejection_type") == "manual_rejected":
        return ""
    checked_at = _parse_utc(str(lead.get("last_researched_at") or lead.get("updated_at") or lead.get("created_at") or ""))
    if not checked_at:
        return "Lead contact route needs recheck before reuse."
    if (now_dt - checked_at).total_seconds() > SALES_CONTACT_RECHECK_HOURS * 3600:
        return "Lead contact route is older than the Sales Action freshness window; recheck before reuse."

    method = str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "").strip().lower()
    if method == "whatsapp":
        raw_values = [
            lead.get("best_contact_path"),
            lead.get("contact_path"),
            lead.get("whatsapp_url"),
            lead.get("whatsapp_link"),
        ]
        for raw in raw_values:
            text = str(raw or "").strip()
            if not text:
                continue
            if "wa.me" not in text.lower() and "api.whatsapp.com" not in text.lower():
                continue
            normalized = normalize_whatsapp_url(text)
            if not normalized or normalized != text:
                return "Saved WhatsApp contact route needs recheck before reuse."
    if method == "email":
        status = str(lead.get("email_verification_status") or lead.get("email_status") or "").strip().lower()
        if status in BAD_EMAIL_VERIFICATION_STATUSES:
            return "Saved email was rejected by verification; recheck contact route before reuse."
        email_domain = _email_domain(lead.get("public_email") or lead.get("best_contact_path") or lead.get("contact_path"))
        website_domain = normalize_domain(lead.get("official_website") or lead.get("website"))
        if email_domain and website_domain and email_domain != website_domain and not email_domain.endswith(f".{website_domain}"):
            return "Saved email domain does not match the official website; recheck contact route before reuse."
    if method == "phone":
        status = str(lead.get("phone_status") or "").strip().lower()
        confidence = int(lead.get("phone_confidence_score") or 0)
        if status in {"invalid", "rejected", "low_confidence"} or (confidence and confidence < 70):
            return "Saved phone contact route needs recheck before reuse."
    return ""


def _get_canonical_lead_for_domain(
    conn: sqlite3.Connection,
    domain: str,
    memory: Dict[str, Any] | None = None,
) -> Dict[str, Any] | None:
    candidate_ids = []
    if memory:
        candidate_ids.extend(
            [
                memory.get("last_canonical_lead_id"),
                memory.get("lead_id"),
            ]
        )
    for lead_id in candidate_ids:
        if not lead_id:
            continue
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        lead = _row_dict(row)
        if not lead:
            continue
        parent_id = lead.get("is_duplicate_of") or lead.get("canonical_lead_id")
        if parent_id and int(parent_id) != int(lead.get("id") or 0):
            parent = conn.execute("SELECT * FROM leads WHERE id = ?", (parent_id,)).fetchone()
            return _row_dict(parent) or lead
        return lead
    row = conn.execute(
        """
        SELECT *
        FROM leads
        WHERE normalized_domain = ?
        ORDER BY
            CASE WHEN is_duplicate_of IS NULL THEN 0 ELSE 1 END ASC,
            updated_at DESC,
            id DESC
        LIMIT 1
        """,
        (domain,),
    ).fetchone()
    return _row_dict(row)


def _infer_domain_cooldown_type(
    conn: sqlite3.Connection,
    lead: Dict[str, Any] | None,
    *,
    last_status: str | None,
    is_rejected_source: bool,
    rejection_reason: str | None,
) -> str | None:
    if _lead_is_manual_blocked(conn, lead):
        return "manual_block_cooldown"
    if lead and _lead_passes_complete_quality(lead) and not is_rejected_source:
        return "complete_lead_cooldown"
    reason = (rejection_reason or "").lower()
    if is_rejected_source and any(token in reason for token in ["no contact", "missing contact", "partial", "incomplete"]):
        return "incomplete_data_retry_cooldown"
    if lead and lead.get("status") == LeadStatus.REJECTED.value and not has_valid_contact_path(lead):
        return "incomplete_data_retry_cooldown"
    if is_rejected_source or last_status == LeadStatus.REJECTED.value:
        return "weak_rejected_source_cooldown"
    return None


def _lead_wrong_location(lead: Dict[str, Any] | None) -> bool:
    return bool(lead and lead.get("location_match") in {False, 0, "0", "false", "False"})


def _lead_exported_tier1(lead: Dict[str, Any] | None) -> bool:
    return bool(
        lead
        and str(lead.get("lead_tier") or "").startswith("Tier 1")
        and lead.get("export_status") == "exported"
        and not _truthy(lead.get("updated_since_last_export"))
    )


def canonical_rejection_reason(reason: str | None = None, lead: Dict[str, Any] | None = None) -> str:
    raw = str(reason or "").strip()
    lowered = raw.lower().replace("-", "_").replace(" ", "_")
    if lowered in CANONICAL_REJECTION_REASONS:
        return lowered
    text = str(reason or "").strip().lower()
    if _lead_exported_tier1(lead):
        return "tier_1_exported"
    if _lead_wrong_location(lead):
        return "wrong_location"
    if not text:
        return "unknown"
    if any(token in text for token in ["wrong country", "country mismatch", "outside country"]):
        return "wrong_country"
    if any(token in text for token in ["wrong location", "location_match is false", "location mismatch", "outside target"]):
        return "wrong_location"
    if "aggregator" in text:
        return "aggregator"
    if any(token in text for token in ["article", "blog", "listicle", "magazine", "news page"]):
        return "article_or_blog"
    if any(token in text for token in ["dead website", "website unreachable", "site unavailable", "website down", "dns", "ssl", "404", "timeout"]):
        return "dead_website"
    if any(token in text for token in ["no_contact_path", "has_contact_path is false", "missing contact", "no public contact", "no valid contact"]):
        return "no_contact_path"
    if any(token in text for token in ["weak confidence", "low confidence", "official_website_confidence_score below", "validation_status is weak"]):
        return "weak_confidence"
    if any(token in text for token in ["low quality", "quality score", "real_estate_relevance_score below", "weak niche", "not a fit", "high-ticket mode found weak"]):
        return "low_quality_score"
    if any(token in text for token in ["website verification failed", "has_valid_website is false"]):
        return "dead_website"
    return "unknown"


def _use_legacy_no_contact_cooldown(reason: str | None) -> bool:
    return str(reason or "").strip().lower() in {"no contact path", "no contact path found."}


def _canonical_cooldown_type(reason: str, current_type: str | None = None) -> str:
    if reason in PERMANENT_REJECTION_REASONS:
        return "permanent_skip"
    if reason == "tier_1_exported":
        return "complete_lead_cooldown"
    if reason == "no_contact_path":
        return "incomplete_data_retry_cooldown"
    return current_type or "weak_rejected_source_cooldown"


def calculate_domain_cooldown_policy(
    lead: Dict[str, Any] | None,
    *,
    last_status: str | None = None,
    is_rejected_source: bool = False,
    rejection_reason: str | None = None,
    cooldown_type: str | None = None,
    now_dt: datetime | None = None,
) -> Dict[str, Any]:
    now_dt = now_dt or datetime.now(timezone.utc)
    reason = (rejection_reason or "").lower()
    inferred = cooldown_type
    canonical_reason = canonical_rejection_reason(rejection_reason, lead)
    has_rejection_context = bool(rejection_reason) or is_rejected_source or last_status == LeadStatus.REJECTED.value or _lead_exported_tier1(lead)
    if canonical_reason in PERMANENT_REJECTION_REASONS:
        return {
            "cooldown_type": "permanent_skip",
            "cooldown_until": None,
            "cooldown_reason": f"Permanent skip: {canonical_reason}; no automatic recheck.",
            "rejection_reason": canonical_reason,
        }
    if has_rejection_context and canonical_reason in CANONICAL_REJECTION_COOLDOWN_DAYS and not _use_legacy_no_contact_cooldown(rejection_reason):
        days = CANONICAL_REJECTION_COOLDOWN_DAYS[canonical_reason]
        label = "Freshness re-check only" if canonical_reason == "tier_1_exported" else "Re-queue after cooldown"
        return {
            "cooldown_type": _canonical_cooldown_type(canonical_reason, inferred),
            "cooldown_until": _future_utc_from(now_dt, days),
            "cooldown_reason": f"{label}: {canonical_reason}; retry after {days} days.",
            "rejection_reason": canonical_reason,
        }
    if not inferred:
        if lead and (
            _lead_is_archived(lead)
            or _lead_is_do_not_export(lead)
            or lead.get("rejection_type") == "manual_rejected"
            or lead.get("manual_review_status") == "rejected"
        ):
            inferred = "manual_block_cooldown"
        elif _lead_wrong_location(lead) or "wrong location" in reason:
            inferred = "weak_rejected_source_cooldown"
        elif lead and not has_valid_contact_path(lead):
            inferred = "incomplete_data_retry_cooldown"
        elif any(token in reason for token in ["no contact", "missing contact", "partial", "incomplete"]):
            inferred = "incomplete_data_retry_cooldown"
        elif _lead_exported_tier1(lead):
            inferred = "complete_lead_cooldown"
        elif is_rejected_source or last_status == LeadStatus.REJECTED.value:
            inferred = "weak_rejected_source_cooldown"

    if inferred == "manual_block_cooldown":
        return {
            "cooldown_type": inferred,
            "cooldown_until": None,
            "cooldown_reason": "Manual block, archive, or do-not-export decision; no automatic recheck.",
            "rejection_reason": canonical_reason,
        }
    if _lead_wrong_location(lead) or "wrong location" in reason:
        return {
            "cooldown_type": inferred or "weak_rejected_source_cooldown",
            "cooldown_until": None,
            "cooldown_reason": "Wrong location; no automatic recheck.",
            "rejection_reason": "wrong_location",
        }
    if inferred == "incomplete_data_retry_cooldown":
        return {
            "cooldown_type": inferred,
            "cooldown_until": _future_utc_from(now_dt, 30),
            "cooldown_reason": "Incomplete data or no public contact path; retry after 30 days.",
            "rejection_reason": canonical_reason,
        }
    if _lead_exported_tier1(lead):
        return {
            "cooldown_type": inferred or "complete_lead_cooldown",
            "cooldown_until": _future_utc_from(now_dt, 60),
            "cooldown_reason": "Exported Tier 1 lead; recheck after 60 days.",
            "rejection_reason": "tier_1_exported",
        }
    if inferred == "weak_rejected_source_cooldown":
        return {
            "cooldown_type": inferred,
            "cooldown_until": _future_utc_from(now_dt, 7),
            "cooldown_reason": rejection_reason or "Weak/rejected source cooldown.",
            "rejection_reason": canonical_reason,
        }
    return {"cooldown_type": inferred, "cooldown_until": None, "cooldown_reason": rejection_reason, "rejection_reason": canonical_reason}


def mark_domain_visited(
    conn: sqlite3.Connection,
    domain_or_url: str,
    run_id: int | None = None,
    *,
    lead_id: int | None = None,
    last_status: str | None = None,
    is_rejected_source: bool = False,
    rejection_reason: str | None = None,
    cooldown_until: str | None = None,
    cooldown_type: str | None = None,
    cooldown_reason: str | None = None,
    last_quality_status: str | None = None,
    last_canonical_lead_id: int | None = None,
    source_type: str | None = "search",
    notes: str | None = None,
) -> int | None:
    init_db(conn)
    domain = normalize_domain(domain_or_url)
    if not domain:
        return None
    lead = get_lead(conn, lead_id) if lead_id else _get_canonical_lead_for_domain(conn, domain)
    if lead and not last_canonical_lead_id:
        last_canonical_lead_id = int(lead.get("canonical_lead_id") or lead.get("id") or 0) or None
    if not cooldown_type:
        cooldown_type = _infer_domain_cooldown_type(
            conn,
            lead,
            last_status=last_status,
            is_rejected_source=is_rejected_source,
            rejection_reason=rejection_reason,
        )
    policy = calculate_domain_cooldown_policy(
        lead,
        last_status=last_status,
        is_rejected_source=is_rejected_source,
        rejection_reason=rejection_reason,
        cooldown_type=cooldown_type,
    )
    cooldown_type = policy.get("cooldown_type") or cooldown_type
    cooldown_until = cooldown_until or policy.get("cooldown_until")
    cooldown_reason = cooldown_reason or policy.get("cooldown_reason") or rejection_reason
    if policy.get("rejection_reason") and (is_rejected_source or last_status == LeadStatus.REJECTED.value or policy.get("rejection_reason") == "tier_1_exported"):
        rejection_reason = str(policy.get("rejection_reason"))
        if lead_id and is_rejected_source:
            conn.execute(
                """
                UPDATE leads
                SET rejection_reason = COALESCE(rejection_reason, ?),
                    rejection_type = COALESCE(rejection_type, 'system_rejected'),
                    updated_at = ?
                WHERE id = ?
                """,
                (rejection_reason, utc_now(), lead_id),
            )
    last_quality_status = last_quality_status or ("complete" if lead and _lead_passes_complete_quality(lead) else last_status)
    if (
        is_rejected_source
        and not cooldown_until
        and cooldown_type not in {"manual_block_cooldown", "permanent_skip", None}
        and "no automatic recheck" not in str(cooldown_reason or "").lower()
    ):
        cooldown_until = _future_utc(days=7)
    now = utc_now()
    row = conn.execute("SELECT * FROM visited_domains WHERE normalized_domain = ?", (domain,)).fetchone()
    if row:
        conn.execute(
            """
            UPDATE visited_domains
            SET last_seen_run_id = COALESCE(?, last_seen_run_id),
                last_visited_at = ?,
                total_visits = COALESCE(total_visits, 0) + 1,
                last_status = COALESCE(?, last_status),
                lead_id = COALESCE(?, lead_id),
                is_rejected_source = CASE WHEN ? THEN 1 ELSE is_rejected_source END,
                rejection_reason = COALESCE(?, rejection_reason),
                cooldown_until = COALESCE(?, cooldown_until),
                cooldown_type = COALESCE(?, cooldown_type),
                cooldown_reason = COALESCE(?, cooldown_reason),
                last_quality_status = COALESCE(?, last_quality_status),
                last_canonical_lead_id = COALESCE(?, last_canonical_lead_id),
                source_type = COALESCE(?, source_type),
                notes = COALESCE(?, notes)
            WHERE normalized_domain = ?
            """,
            (
                run_id,
                now,
                last_status,
                lead_id,
                1 if is_rejected_source else 0,
                rejection_reason,
                cooldown_until,
                cooldown_type,
                cooldown_reason,
                last_quality_status,
                last_canonical_lead_id,
                source_type,
                notes,
                domain,
            ),
        )
        domain_id = int(row["domain_id"])
    else:
        cursor = conn.execute(
            """
            INSERT INTO visited_domains(
                normalized_domain, first_seen_run_id, last_seen_run_id, last_visited_at,
                total_visits, last_status, lead_id, is_rejected_source, rejection_reason,
                cooldown_until, cooldown_type, cooldown_reason, last_quality_status,
                last_canonical_lead_id, source_type, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                domain,
                run_id,
                run_id,
                now,
                1,
                last_status,
                lead_id,
                1 if is_rejected_source else 0,
                rejection_reason,
                cooldown_until,
                cooldown_type,
                cooldown_reason,
                last_quality_status,
                last_canonical_lead_id,
                source_type,
                notes,
            ),
        )
        domain_id = int(cursor.lastrowid)
    conn.commit()
    return domain_id


def mark_query_searched(
    conn: sqlite3.Connection,
    raw_query: str,
    *,
    country: str | None = None,
    state_region: str | None = None,
    city: str | None = None,
    niche: str | None = None,
    target_type: str | None = None,
    run_id: int | None = None,
    result_count: int = 0,
    useful_leads_found: int = 0,
    duplicate_count: int = 0,
    rejected_count: int = 0,
    timeout_count: int = 0,
    quality_score: int | None = None,
    cooldown_until: str | None = None,
) -> int:
    init_db(conn)
    normalized = _normalize_query(raw_query)
    total_negative = duplicate_count + rejected_count + timeout_count
    if quality_score is None:
        quality_score = max(0, useful_leads_found * 20 - total_negative * 5)
    row = conn.execute(
        """
        SELECT query_id FROM searched_queries
        WHERE normalized_query = ? AND COALESCE(run_id, 0) = COALESCE(?, 0)
        ORDER BY searched_at DESC, query_id DESC LIMIT 1
        """,
        (normalized, run_id),
    ).fetchone()
    if row:
        conn.execute(
            """
            UPDATE searched_queries
            SET searched_at = ?,
                result_count = ?,
                useful_leads_found = ?,
                duplicate_count = ?,
                rejected_count = ?,
                timeout_count = ?,
                quality_score = ?,
                cooldown_until = COALESCE(?, cooldown_until)
            WHERE query_id = ?
            """,
            (
                utc_now(),
                result_count,
                useful_leads_found,
                duplicate_count,
                rejected_count,
                timeout_count,
                quality_score,
                cooldown_until,
                row["query_id"],
            ),
        )
        query_id = int(row["query_id"])
    else:
        cursor = conn.execute(
            """
            INSERT INTO searched_queries(
                normalized_query, raw_query, country, state_region, city, niche, target_type,
                run_id, searched_at, result_count, useful_leads_found, duplicate_count,
                rejected_count, timeout_count, quality_score, cooldown_until
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                normalized,
                raw_query,
                country,
                state_region,
                city,
                niche,
                target_type,
                run_id,
                utc_now(),
                result_count,
                useful_leads_found,
                duplicate_count,
                rejected_count,
                timeout_count,
                quality_score,
                cooldown_until,
            ),
        )
        query_id = int(cursor.lastrowid)
    conn.commit()
    return query_id


def get_domain_memory(conn: sqlite3.Connection, domain_or_url: str) -> Dict[str, Any] | None:
    domain = normalize_domain(domain_or_url)
    if not domain:
        return None
    row = conn.execute("SELECT * FROM visited_domains WHERE normalized_domain = ?", (domain,)).fetchone()
    return _row_dict(row)


def get_query_memory(conn: sqlite3.Connection, raw_query: str, run_id: int | None = None) -> Dict[str, Any] | None:
    normalized = _normalize_query(raw_query)
    if not normalized:
        return None
    if run_id is None:
        row = conn.execute(
            "SELECT * FROM searched_queries WHERE normalized_query = ? ORDER BY searched_at DESC, query_id DESC LIMIT 1",
            (normalized,),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT * FROM searched_queries
            WHERE normalized_query = ? AND run_id = ?
            ORDER BY searched_at DESC, query_id DESC LIMIT 1
            """,
            (normalized, run_id),
        ).fetchone()
    return _row_dict(row)


def calculate_lead_freshness(lead: Dict[str, Any], now_dt: datetime | None = None) -> Dict[str, Any]:
    now_dt = now_dt or datetime.now(timezone.utc)
    last_checked = _parse_utc(
        str(lead.get("last_researched_at") or lead.get("updated_at") or lead.get("created_at") or "")
    )
    if not last_checked:
        return {
            "freshness_score": 35,
            "stale_lead_label": "Needs re-research",
            "next_research_at": now_dt.replace(microsecond=0).isoformat(),
            "re_research_reason": "No last researched timestamp is available.",
        }
    age_days = max(0, int((now_dt - last_checked).total_seconds() // 86400))
    fresh_signal = _truthy(lead.get("updated_since_last_export")) or any(
        token in str(lead.get("re_research_reason") or "").lower()
        for token in ["new launch", "register-interest", "register interest", "eoi", "payment plan"]
    )
    if age_days <= 30 or fresh_signal:
        score = 100 if fresh_signal else 95
        label = "Fresh signal" if fresh_signal else "Fresh"
        next_at = lead.get("next_research_at") or _future_utc_from(last_checked, 60 if lead.get("lead_tier") == "Tier 1: Contact immediately" else 90)
        reason = lead.get("re_research_reason") or "Recently researched."
    elif age_days <= 60:
        score = 80
        label = "Aging"
        next_at = lead.get("next_research_at") or _future_utc_from(last_checked, 90)
        reason = "Record is aging but not stale."
    elif age_days < 90:
        score = 65
        label = "Review soon"
        next_at = lead.get("next_research_at") or _future_utc_from(last_checked, 90)
        reason = "Record should be reviewed soon."
    else:
        score = 40
        label = "Stale: re-research recommended"
        next_at = now_dt.replace(microsecond=0).isoformat()
        reason = "No fresh signal in 90+ days; confidence should decay until rechecked."
    return {
        "freshness_score": score,
        "stale_lead_label": label,
        "next_research_at": next_at,
        "re_research_reason": reason,
    }


def refresh_lead_freshness(conn: sqlite3.Connection, lead_id: int, now_dt: datetime | None = None) -> Dict[str, Any]:
    lead = get_lead(conn, lead_id)
    if not lead:
        raise ValueError(f"Lead not found: {lead_id}")
    freshness = calculate_lead_freshness(lead, now_dt=now_dt)
    update_lead_fields(conn, lead_id, freshness)
    return freshness


def _lead_due_for_research(lead: Dict[str, Any] | None, now_dt: datetime) -> Tuple[bool, str]:
    if not lead:
        return False, ""
    if _lead_wrong_location(lead) or _lead_is_archived(lead) or _lead_is_do_not_export(lead) or lead.get("rejection_type") == "manual_rejected":
        return False, ""
    next_research = _parse_utc(str(lead.get("next_research_at") or ""))
    if next_research and next_research <= now_dt:
        return True, "Lead is due for scheduled re-research."
    freshness = calculate_lead_freshness(lead, now_dt=now_dt)
    if int(freshness.get("freshness_score") or 100) <= 40:
        return True, "Lead is stale and should be re-researched."
    return False, ""


def mark_lead_research_signal(
    conn: sqlite3.Connection,
    lead_id: int,
    trigger_types: Iterable[str],
    *,
    source_url: str | None = None,
    evidence_snippet: str | None = None,
) -> bool:
    lead = get_lead(conn, lead_id)
    if not lead:
        raise ValueError(f"Lead not found: {lead_id}")
    matched = sorted({str(trigger) for trigger in trigger_types if str(trigger) in RE_RESEARCH_TRIGGER_TYPES})
    if not matched:
        return False
    now = datetime.now(timezone.utc).replace(microsecond=0)
    reason = f"Fresh project/launch signal detected: {', '.join(matched)}."
    updates = {
        "freshness_score": 100,
        "stale_lead_label": "Fresh signal",
        "next_research_at": _future_utc_from(now, 60),
        "re_research_reason": reason,
        "last_researched_at": now.isoformat(),
    }
    if lead.get("export_status") == "exported":
        updates["export_status"] = "updated_after_export"
        updates["updated_since_last_export"] = True
    elif _truthy(lead.get("updated_since_last_export")):
        updates["updated_since_last_export"] = True
    update_lead_fields(conn, lead_id, updates)
    conn.execute(
        """
        INSERT INTO lead_evidence(
            lead_id, field_name, value, source_url, evidence_snippet, confidence_score, evidence_type, pages_observed, collected_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            lead_id,
            "re_research_trigger",
            ", ".join(matched),
            source_url or lead.get("official_website") or lead.get("website") or "",
            evidence_snippet or reason,
            85,
            "re_research_trigger",
            "[]",
            now.isoformat(),
        ),
    )
    conn.commit()
    return True


def should_skip_domain(conn: sqlite3.Connection, domain_or_url: str, run_id: int | None = None) -> Tuple[bool, str]:
    init_db(conn)
    domain = normalize_domain(domain_or_url)
    if not domain:
        return True, "Domain could not be normalized."
    memory = get_domain_memory(conn, domain)
    lead = _get_canonical_lead_for_domain(conn, domain, memory)
    now_dt = datetime.now(timezone.utc)
    if memory:
        cooldown = _parse_utc(memory.get("cooldown_until"))
        cooldown_type = memory.get("cooldown_type") or ""
        canonical_reason = canonical_rejection_reason(memory.get("rejection_reason") or (lead or {}).get("rejection_reason"), lead)
        has_rejection_context = bool(memory.get("rejection_reason") or (lead or {}).get("rejection_reason")) or bool(memory.get("is_rejected_source")) or memory.get("last_status") == LeadStatus.REJECTED.value
        if cooldown_type == "manual_block_cooldown" or _lead_is_manual_blocked(conn, lead):
            return True, "Domain is manually blocked, archived, or marked do_not_export."
        if canonical_reason in PERMANENT_REJECTION_REASONS or cooldown_type == "permanent_skip":
            readable_reason = canonical_reason.replace("_", " ")
            return True, f"Domain is permanently skipped because rejection reason is {readable_reason}."
        if canonical_reason == "tier_1_exported":
            if cooldown and cooldown > now_dt:
                return True, "Exported Tier 1 domain is waiting for its freshness re-check cooldown."
            return False, "Tier 1 exported cooldown expired; low-effort freshness check only."
        if (
            cooldown_type == "incomplete_data_retry_cooldown"
            and cooldown
            and cooldown > now_dt
            and "incomplete data or no public contact path" in str(memory.get("cooldown_reason") or "").lower()
        ):
            return False, "Incomplete data cooldown allows lightweight recheck."
        if has_rejection_context and canonical_reason in CANONICAL_REJECTION_COOLDOWN_DAYS and cooldown and cooldown > now_dt:
            return True, f"Domain is still in {canonical_reason} cooldown until {cooldown.isoformat()}."
        if has_rejection_context and canonical_reason in CANONICAL_REJECTION_COOLDOWN_DAYS and cooldown and cooldown <= now_dt:
            return False, f"{canonical_reason} cooldown expired; domain can be re-queued."
        if cooldown and cooldown > now_dt:
            due, due_reason = _lead_due_for_research(lead, now_dt)
            if due:
                return False, due_reason
            contact_recheck_reason = _contact_route_recheck_reason(lead, now_dt)
            if contact_recheck_reason:
                return False, contact_recheck_reason
            if cooldown_type == "complete_lead_cooldown" and _lead_passes_complete_quality(lead):
                return True, "Canonical lead is complete and unchanged."
            if lead and lead.get("export_status") == "exported" and not bool(lead.get("updated_since_last_export")):
                return True, "Domain already exported and unchanged."
            if cooldown_type == "weak_rejected_source_cooldown" and not (
                lead
                and lead.get("status") == LeadStatus.REJECTED.value
                and lead.get("rejection_type") != "manual_rejected"
                and not has_valid_contact_path(lead)
            ):
                return True, "Rejected source is still on cooldown."
            if cooldown_type == "incomplete_data_retry_cooldown":
                return True, "Domain has incomplete data cooldown and is not ready to retry yet."
        if run_id and memory.get("last_seen_run_id") == run_id and memory.get("last_visited_at"):
            if not lead:
                return True, "Domain was already researched in this run."
            if _lead_is_manual_blocked(conn, lead):
                return True, "Domain is manually blocked, archived, or marked do_not_export."
            if lead and lead.get("export_status") == "exported" and not bool(lead.get("updated_since_last_export")):
                return True, "Domain already exported and unchanged."
            if lead and _lead_passes_complete_quality(lead):
                return True, "Domain is already attached to a complete lead in this run."
            if cooldown_type == "incomplete_data_retry_cooldown" or (
                lead and lead.get("status") == LeadStatus.REJECTED.value and lead.get("rejection_type") != "manual_rejected"
            ):
                return True, "Domain was already seen in this run and prior data was incomplete."
    if lead:
        if lead.get("is_duplicate_of"):
            return True, "Domain belongs to a duplicate lead."
        if _lead_is_manual_blocked(conn, lead):
            return True, "Domain is manually blocked, archived, or marked do_not_export."
        if _lead_wrong_location(lead):
            return True, "Domain is wrong location; no automatic recheck."
        due, due_reason = _lead_due_for_research(lead, now_dt)
        if due:
            return False, due_reason
        contact_recheck_reason = _contact_route_recheck_reason(lead, now_dt)
        if contact_recheck_reason:
            return False, contact_recheck_reason
        if lead.get("export_status") == "exported" and not bool(lead.get("updated_since_last_export")):
            return True, "Domain already exported and unchanged."
        if run_id and memory and memory.get("last_seen_run_id") == run_id and _lead_passes_complete_quality(lead):
            return True, "Domain is already attached to a complete lead in this run."
    return False, "Domain can be researched."


def should_run_low_effort_freshness_check(conn: sqlite3.Connection, domain_or_url: str) -> bool:
    init_db(conn)
    domain = normalize_domain(domain_or_url)
    if not domain:
        return False
    memory = get_domain_memory(conn, domain)
    lead = _get_canonical_lead_for_domain(conn, domain, memory)
    if not memory:
        return False
    canonical_reason = canonical_rejection_reason(memory.get("rejection_reason") or (lead or {}).get("rejection_reason"), lead)
    if canonical_reason != "tier_1_exported":
        return False
    cooldown = _parse_utc(memory.get("cooldown_until"))
    return bool(cooldown and cooldown <= datetime.now(timezone.utc))


REUSED_EXISTING_LEAD_REASON = "Existing saved record reused. Reprocessing skipped to save budget."


def get_reusable_existing_lead_for_domain(conn: sqlite3.Connection, domain_or_url: str) -> Dict[str, Any] | None:
    """Return a dashboard/diagnostic payload for a saved canonical lead hidden behind cooldown."""

    init_db(conn)
    domain = normalize_domain(domain_or_url)
    if not domain:
        return None
    memory = get_domain_memory(conn, domain)
    lead = _get_canonical_lead_for_domain(conn, domain, memory)
    if not lead:
        return None
    if lead.get("is_duplicate_of"):
        return None
    if _lead_is_manual_blocked(conn, lead):
        return None
    if _contact_route_recheck_reason(lead, datetime.now(timezone.utc)):
        return None
    company = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "").strip()
    website = str(lead.get("official_website") or lead.get("website") or "").strip()
    has_reusable_contact = has_valid_contact_path(lead) or any(
        str(lead.get(key) or "").strip()
        for key in [
            "public_email",
            "public_phone",
            "whatsapp_url",
            "whatsapp_link",
            "contact_form_url",
            "contact_page_url",
            "inquiry_form_url",
            "crm_form_url",
        ]
    )
    if not (company and website and has_reusable_contact):
        return None
    return {
        "result_status": "existing_record_reused",
        "status_label": "Existing record reused",
        "canonical_lead_id": int(lead.get("canonical_lead_id") or lead.get("id")),
        "clean_company_name": company,
        "company_name": company,
        "website": website,
        "country": lead.get("country") or lead.get("location"),
        "city": lead.get("city"),
        "business_type": lead.get("business_category") or lead.get("category") or lead.get("target_type"),
        "business_entity_type": lead.get("business_entity_type"),
        "target_match_status": lead.get("target_match_status"),
        "contact_review_note": lead.get("contact_review_note"),
        "best_contact_path": lead.get("best_contact_path") or lead.get("contact_path"),
        "best_contact_path_type": lead.get("best_contact_path_type") or lead.get("contact_path_type"),
        "best_contact_path_quality": lead.get("best_contact_path_quality") or lead.get("contact_path_quality"),
        "best_available_method": lead.get("best_contact_path_type") or lead.get("contact_path_type"),
        "best_available_value": lead.get("best_contact_path") or lead.get("contact_path"),
        "email": lead.get("public_email"),
        "phone": lead.get("public_phone"),
        "whatsapp": lead.get("whatsapp_url") or lead.get("whatsapp_link"),
        "contact_page": lead.get("contact_form_url") or lead.get("contact_page_url") or lead.get("inquiry_form_url"),
        "company_linkedin_url": lead.get("company_linkedin_url"),
        "instagram_url": lead.get("company_instagram_url") or lead.get("instagram_url"),
        "lead_status": lead.get("status"),
        "review_status": lead.get("status"),
        "export_status": lead.get("export_status"),
        "last_researched_at": lead.get("last_researched_at") or lead.get("updated_at"),
        "last_reviewed": lead.get("last_researched_at") or lead.get("updated_at"),
        "updated_since_last_export": bool(lead.get("updated_since_last_export")),
        "reuse_reason": REUSED_EXISTING_LEAD_REASON,
        "cooldown_until": memory.get("cooldown_until") if memory else None,
        "cooldown_type": memory.get("cooldown_type") if memory else None,
        "cooldown_reason": memory.get("cooldown_reason") or memory.get("rejection_reason") if memory else None,
    }


def should_skip_query(conn: sqlite3.Connection, raw_query: str, run_id: int | None = None) -> Tuple[bool, str]:
    init_db(conn)
    normalized = _normalize_query(raw_query)
    if not normalized:
        return True, "Query is empty after normalization."
    memory = get_query_memory(conn, raw_query, run_id=run_id)
    now_dt = datetime.now(timezone.utc)
    if memory:
        cooldown = _parse_utc(memory.get("cooldown_until"))
        if cooldown and cooldown > now_dt:
            return True, f"Query is on cooldown until {memory.get('cooldown_until')}."
        if run_id and memory.get("run_id") == run_id:
            return True, "Query was already searched in this run."
        result_count = int(memory.get("result_count") or 0)
        useful = int(memory.get("useful_leads_found") or 0)
        weak = int(memory.get("duplicate_count") or 0) + int(memory.get("rejected_count") or 0)
        if result_count and useful == 0 and weak >= result_count:
            return True, "Previous query results were mostly duplicates or rejected leads."
    return False, "Query can be searched."


def calculate_search_task_quality_score(
    *,
    verified_leads_found: int = 0,
    leads_found: int = 0,
    duplicate_count: int = 0,
    rejected_count: int = 0,
    timeout_count: int = 0,
) -> int:
    return (
        int(verified_leads_found or 0) * 20
        + int(leads_found or 0) * 5
        - int(duplicate_count or 0) * 5
        - int(rejected_count or 0) * 3
        - int(timeout_count or 0) * 2
    )


def create_search_task(conn: sqlite3.Connection, task: SearchTaskCreate | Dict[str, Any]) -> int | None:
    init_db(conn)
    data = model_to_dict(task) if hasattr(task, "dict") or hasattr(task, "model_dump") else dict(task)
    if hasattr(data.get("status"), "value"):
        data["status"] = data["status"].value
    final_query = " ".join((data.get("final_query") or "").split())
    if not final_query:
        return None
    query_template = data.get("query_template") or final_query
    quality_score = data.get("quality_score")
    if quality_score is None:
        quality_score = calculate_search_task_quality_score(
            verified_leads_found=int(data.get("verified_leads_found") or 0),
            leads_found=int(data.get("leads_found") or 0),
            duplicate_count=int(data.get("duplicate_count") or 0),
            rejected_count=int(data.get("rejected_count") or 0),
            timeout_count=int(data.get("timeout_count") or 0),
        )
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO search_tasks(
            run_id, country, state_region, city, area, niche, target_type,
            query_template, final_query, priority, status, attempt_count, max_attempts,
            leads_found, verified_leads_found, duplicate_count, rejected_count,
            timeout_count, quality_score, last_error, created_at, cooldown_until
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data.get("run_id"),
            data.get("country"),
            data.get("state_region"),
            data.get("city"),
            data.get("area"),
            data.get("niche"),
            data.get("target_type"),
            query_template,
            final_query,
            int(data.get("priority") or 50),
            data.get("status") or "pending",
            int(data.get("attempt_count") or 0),
            int(data.get("max_attempts") or 3),
            int(data.get("leads_found") or 0),
            int(data.get("verified_leads_found") or 0),
            int(data.get("duplicate_count") or 0),
            int(data.get("rejected_count") or 0),
            int(data.get("timeout_count") or 0),
            int(quality_score or 0),
            data.get("last_error"),
            utc_now(),
            data.get("cooldown_until"),
        ),
    )
    conn.commit()
    if cursor.rowcount == 0:
        return None
    return int(cursor.lastrowid)


def create_search_tasks(conn: sqlite3.Connection, tasks: Iterable[SearchTaskCreate | Dict[str, Any]]) -> List[int]:
    task_ids: List[int] = []
    for task in tasks:
        task_id = create_search_task(conn, task)
        if task_id is not None and task_id not in task_ids:
            task_ids.append(task_id)
    return task_ids


def list_search_tasks(
    conn: sqlite3.Connection,
    run_id: int | None = None,
    status: str | None = None,
    limit: int = 500,
) -> List[Dict[str, Any]]:
    init_db(conn)
    filters = []
    values: List[Any] = []
    if run_id is not None:
        filters.append("run_id = ?")
        values.append(run_id)
    if status is not None:
        filters.append("status = ?")
        values.append(status)
    where = "WHERE " + " AND ".join(filters) if filters else ""
    values.append(limit)
    rows = conn.execute(
        f"""
        SELECT * FROM search_tasks
        {where}
        ORDER BY priority DESC, created_at ASC, task_id ASC
        LIMIT ?
        """,
        values,
    ).fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def update_search_task(
    conn: sqlite3.Connection,
    task_id: int,
    *,
    status: str | None = None,
    increment_attempt_count: bool = False,
    leads_found: int | None = None,
    verified_leads_found: int | None = None,
    duplicate_count: int | None = None,
    rejected_count: int | None = None,
    timeout_count: int | None = None,
    priority: int | None = None,
    last_error: str | None = None,
    cooldown_until: str | None = None,
) -> None:
    init_db(conn)
    current = conn.execute("SELECT * FROM search_tasks WHERE task_id = ?", (task_id,)).fetchone()
    if not current:
        return
    merged = dict(current)
    for key, value in {
        "leads_found": leads_found,
        "verified_leads_found": verified_leads_found,
        "duplicate_count": duplicate_count,
        "rejected_count": rejected_count,
        "timeout_count": timeout_count,
    }.items():
        if value is not None:
            merged[key] = value
    quality_score = calculate_search_task_quality_score(
        verified_leads_found=int(merged.get("verified_leads_found") or 0),
        leads_found=int(merged.get("leads_found") or 0),
        duplicate_count=int(merged.get("duplicate_count") or 0),
        rejected_count=int(merged.get("rejected_count") or 0),
        timeout_count=int(merged.get("timeout_count") or 0),
    )
    assignments = [
        "leads_found = ?",
        "verified_leads_found = ?",
        "duplicate_count = ?",
        "rejected_count = ?",
        "timeout_count = ?",
        "quality_score = ?",
    ]
    values: List[Any] = [
        int(merged.get("leads_found") or 0),
        int(merged.get("verified_leads_found") or 0),
        int(merged.get("duplicate_count") or 0),
        int(merged.get("rejected_count") or 0),
        int(merged.get("timeout_count") or 0),
        quality_score,
    ]
    if increment_attempt_count:
        assignments.append("attempt_count = COALESCE(attempt_count, 0) + 1")
    if status is not None:
        assignments.append("status = ?")
        values.append(status)
        if status == "running":
            assignments.append("started_at = COALESCE(started_at, ?)")
            values.append(utc_now())
        if status in {"completed", "failed", "skipped", "cooldown"}:
            assignments.append("completed_at = ?")
            values.append(utc_now())
    if last_error is not None:
        assignments.append("last_error = ?")
        values.append(last_error)
    if priority is not None:
        assignments.append("priority = ?")
        values.append(int(priority))
    if cooldown_until is not None:
        assignments.append("cooldown_until = ?")
        values.append(cooldown_until)
    values.append(task_id)
    conn.execute(f"UPDATE search_tasks SET {', '.join(assignments)} WHERE task_id = ?", values)
    conn.commit()


def get_next_search_task(conn: sqlite3.Connection, run_id: int) -> Dict[str, Any] | None:
    init_db(conn)
    now = utc_now()
    recent = conn.execute(
        """
        SELECT city, target_type FROM search_tasks
        WHERE run_id = ? AND status IN ('running', 'completed')
        ORDER BY COALESCE(completed_at, started_at, created_at) DESC, task_id DESC
        LIMIT 1
        """,
        (run_id,),
    ).fetchone()
    recent_city = recent["city"] if recent else None
    recent_target_type = recent["target_type"] if recent else None
    rows = conn.execute(
        """
        SELECT st.*
        FROM search_tasks st
        WHERE st.run_id = ?
          AND st.status IN ('pending', 'retry_pending')
          AND (st.cooldown_until IS NULL OR st.cooldown_until <= ?)
          AND st.attempt_count < st.max_attempts
        ORDER BY
          CASE WHEN st.city IS NOT NULL AND st.city != ? THEN 0 ELSE 1 END ASC,
          CASE WHEN st.target_type IS NOT NULL AND st.target_type != ? THEN 0 ELSE 1 END ASC,
          st.priority DESC,
          st.created_at ASC,
          st.task_id ASC
        LIMIT 25
        """,
        (run_id, now, recent_city or "", recent_target_type or ""),
    ).fetchall()
    for row in rows:
        task = row_to_dict(row)
        if not task:
            continue
        skip_query, _reason = should_skip_query(conn, task.get("final_query") or "", run_id=run_id)
        if not skip_query:
            return task
    return None


def _update_extra_lead_columns(conn: sqlite3.Connection, lead_id: int, data: Dict[str, Any]) -> None:
    clean = {
        key: _encode_lead_value(value)
        for key, value in data.items()
        if key in EXTRA_LEAD_COLUMNS and value not in (None, "")
    }
    if not clean:
        return
    max_quality_fields = {
        "company_name_confidence_score",
        "official_website_confidence_score",
        "phone_confidence_score",
        "email_confidence_score",
        "decision_maker_confidence",
        "decision_maker_confidence_score",
        "validation_sources_count",
        "confidence_score",
        "real_estate_relevance_score",
        "high_ticket_score",
        "icp_fit_score",
        "data_confidence_score",
        "contact_confidence_score",
        "sales_opportunity_confidence_score",
        "offer_match_confidence_score",
        "company_linkedin_confidence",
        "company_instagram_confidence",
        "company_facebook_confidence",
        "company_x_confidence",
        "company_youtube_confidence",
        "decision_maker_linkedin_confidence",
        "decision_maker_instagram_confidence",
    }
    default_replace_fields = {
        "email_verification_status": {"not_checked"},
        "decision_maker_status": {"not_started"},
    }
    assignments = []
    values = []
    for key, value in clean.items():
        if key in max_quality_fields:
            assignments.append(f"{key} = MAX(COALESCE({key}, 0), ?)")
        elif key in default_replace_fields:
            placeholders = ", ".join("?" for _item in default_replace_fields[key])
            assignments.append(f"{key} = CASE WHEN {key} IS NULL OR {key} = '' OR {key} IN ({placeholders}) THEN ? ELSE {key} END")
            values.extend(sorted(default_replace_fields[key]))
        else:
            assignments.append(f"{key} = COALESCE(NULLIF({key}, ''), ?)")
        values.append(value)
    assignments.append("updated_at = ?")
    values.extend([utc_now(), lead_id])
    conn.execute(f"UPDATE leads SET {', '.join(assignments)} WHERE id = ?", values)
    conn.commit()


def insert_source_event(
    conn: sqlite3.Connection,
    source_name: str,
    source_type: str,
    allowed_method: str,
    compliance_notes: str,
    enabled: bool,
    source_url: str | None = None,
) -> int:
    created_at = utc_now()
    cursor = conn.execute(
        """
        INSERT INTO lead_sources(
            source_name, source_type, allowed_method, source_url, compliance_notes, enabled, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source_name,
            source_type,
            allowed_method,
            source_url,
            compliance_notes,
            1 if enabled else 0,
            created_at,
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def _find_duplicate_lead(conn: sqlite3.Connection, data: Dict[str, Any]) -> sqlite3.Row | None:
    domain = normalize_domain(data.get("official_website") or data.get("website"))
    phone = normalize_phone(data.get("public_phone"))
    email = (data.get("public_email") or "").strip().lower()
    company_name = data.get("business_name") or data.get("company_name")
    rows = conn.execute(
        """
        SELECT id, business_name, website, official_website, public_phone, public_email, city, country, status
        FROM leads
        ORDER BY updated_at DESC
        """
    ).fetchall()
    for row in rows:
        existing = dict(row)
        existing_domain = normalize_domain(existing.get("official_website") or existing.get("website"))
        if domain and existing_domain and domain == existing_domain:
            return row
        if email and (existing.get("public_email") or "").strip().lower() == email:
            return row
        if phone and normalize_phone(existing.get("public_phone")) == phone:
            return row
        same_location = (
            not data.get("city")
            or not existing.get("city")
            or normalize_text(data.get("city")) == normalize_text(existing.get("city"))
        )
        if same_location and company_name_similarity(company_name, existing.get("business_name")) >= 0.9:
            return row
    return None


CONTACT_QUALITY_RANK = {"none": 0, "weak": 1, "medium": 2, "strong": 3}


def _latest_review_status(conn: sqlite3.Connection, lead_id: int) -> str | None:
    row = conn.execute(
        """
        SELECT status FROM review_status
        WHERE lead_id = ?
        ORDER BY updated_at DESC, id DESC
        LIMIT 1
        """,
        (lead_id,),
    ).fetchone()
    return row["status"] if row else None


def _is_manual_rejected(conn: sqlite3.Connection, lead_id: int, lead: Dict[str, Any]) -> bool:
    if lead.get("rejection_type") == "manual_rejected":
        return True
    return _latest_review_status(conn, lead_id) == "rejected"


def _canonical_quality_reason(lead: Dict[str, Any]) -> tuple[bool, str]:
    if _lead_is_archived(lead):
        return False, "lead is archived"
    if _lead_is_do_not_export(lead):
        return False, "lead is marked do_not_export"
    if lead.get("validation_status") not in {"verified", "partially_verified"}:
        return False, "validation is not verified or partially verified"
    if int(lead.get("official_website_confidence_score") or 0) < 60:
        return False, "official website confidence is below 60"
    if int(lead.get("real_estate_relevance_score") or 0) < 70:
        return False, "real estate relevance is below 70"
    if not has_valid_contact_path(lead):
        return False, "no strong or medium public contact path"
    if not is_valid_company_for_export(lead):
        return False, "company name is not valid enough"
    return True, "quality gates passed"


def _merge_improvement_notes(before: Dict[str, Any], after: Dict[str, Any]) -> tuple[bool, str]:
    notes: List[str] = []
    before_contact = CONTACT_QUALITY_RANK.get(str(before.get("best_contact_path_quality") or before.get("contact_path_quality") or "none"), 0)
    after_contact = CONTACT_QUALITY_RANK.get(str(after.get("best_contact_path_quality") or after.get("contact_path_quality") or "none"), 0)
    if after_contact > before_contact:
        notes.append("contact path")
    if int(after.get("official_website_confidence_score") or 0) > int(before.get("official_website_confidence_score") or 0):
        notes.append("official website confidence")
    if int(after.get("real_estate_relevance_score") or 0) > int(before.get("real_estate_relevance_score") or 0):
        notes.append("real estate relevance")
    before_validation = before.get("validation_status")
    after_validation = after.get("validation_status")
    if before_validation not in {"verified", "partially_verified"} and after_validation in {"verified", "partially_verified"}:
        notes.append("validation")
    if not notes:
        return False, "Duplicate candidate merged into existing lead. No stronger qualifying data was found."
    return True, "Duplicate candidate merged into existing lead. New data improved " + ", ".join(notes) + "."


def _set_canonical_merge_decision(
    conn: sqlite3.Connection,
    lead_id: int,
    before: Dict[str, Any],
) -> None:
    after = get_lead(conn, lead_id) or {}
    improved, improvement_note = _merge_improvement_notes(before, after)
    passes, reason = _canonical_quality_reason(after)
    now = utc_now()
    current_status = after.get("status")
    export_status = after.get("export_status")
    assignments: Dict[str, Any] = {
        "canonical_lead_id": lead_id,
        "quality_recalculated_at": now,
        "merge_notes": "",
    }

    if _is_manual_rejected(conn, lead_id, after):
        assignments.update(
            {
                "status": LeadStatus.REJECTED.value,
                "rejection_type": "manual_rejected",
                "manual_review_status": "needs_manual_review",
                "needs_manual_review": True,
                "merge_notes": "Duplicate candidate merged into existing lead. Existing manual rejection preserved.",
                "export_quality_status": "rejected",
                "export_quality_notes": "Lead has improved data but remains manually rejected." if improved else reason,
            }
        )
    elif _lead_is_do_not_export(after):
        assignments.update(
            {
                "status": LeadStatus.REJECTED.value,
                "rejection_type": "do_not_export",
                "rejection_reason": "User marked this canonical lead do_not_export.",
                "manual_review_status": "do_not_export",
                "needs_manual_review": True,
                "merge_notes": "Duplicate candidate merged into existing lead. Existing do_not_export decision preserved.",
                "export_quality_status": "rejected",
                "export_quality_notes": "Lead is marked do_not_export.",
            }
        )
    elif _lead_is_archived(after):
        assignments.update(
            {
                "status": LeadStatus.REJECTED.value,
                "rejection_type": "manual_rejected",
                "rejection_reason": "Lead is archived.",
                "manual_review_status": "needs_manual_review",
                "needs_manual_review": True,
                "merge_notes": "Duplicate candidate merged into existing lead. Existing archived/manual block preserved.",
                "export_quality_status": "rejected",
                "export_quality_notes": "Lead is archived.",
            }
        )
    elif passes:
        next_status = LeadStatus.APPROVED.value if current_status == LeadStatus.APPROVED.value else LeadStatus.NEEDS_REVIEW.value
        assignments.update(
            {
                "status": next_status,
                "rejection_type": None,
                "rejection_reason": None,
                "manual_review_status": "needs_review" if next_status == LeadStatus.NEEDS_REVIEW.value else "approved",
                "needs_manual_review": next_status == LeadStatus.NEEDS_REVIEW.value,
                "export_quality_status": "candidate",
                "export_quality_notes": "Canonical lead passed quality gates after duplicate merge.",
                "merge_notes": f"{improvement_note} Status upgraded to {next_status}.",
            }
        )
        if str(after.get("lead_tier") or "").startswith("Reject"):
            assignments["lead_tier"] = None
    else:
        next_status = current_status if current_status == LeadStatus.APPROVED.value else LeadStatus.REJECTED.value
        assignments.update(
            {
                "status": next_status,
                "rejection_type": None if next_status == LeadStatus.APPROVED.value else "system_rejected",
                "rejection_reason": None if next_status == LeadStatus.APPROVED.value else reason,
                "manual_review_status": "approved" if next_status == LeadStatus.APPROVED.value else "rejected",
                "needs_manual_review": False,
                "export_quality_status": "candidate" if next_status == LeadStatus.APPROVED.value else "rejected",
                "export_quality_notes": "Canonical lead remains approved." if next_status == LeadStatus.APPROVED.value else reason,
                "merge_notes": f"Duplicate candidate merged into existing lead. Still rejected because {reason}.",
            }
        )
    if improved and before.get("export_status") == "exported" and not bool(before.get("updated_since_last_export")):
        assignments["export_status"] = "updated_after_export"
        assignments["updated_since_last_export"] = True
    clean = {key: value for key, value in assignments.items() if key in EXTRA_LEAD_COLUMNS or key == "status"}
    set_sql = ", ".join(f"{key} = ?" for key in clean)
    values = [_encode_lead_value(value) for value in clean.values()]
    values.extend([utc_now(), lead_id])
    conn.execute(f"UPDATE leads SET {set_sql}, updated_at = ? WHERE id = ?", values)
    conn.commit()


def insert_or_update_lead(conn: sqlite3.Connection, lead: LeadCreate) -> Tuple[int, bool]:
    init_db(conn)
    now = utc_now()
    data = model_to_dict(lead)
    if hasattr(data.get("status"), "value"):
        data["status"] = data["status"].value
    _normalize_contact_data(data)
    _normalize_lifecycle_data(conn, data)
    data["date_collected"] = data.get("date_collected") or now[:10]
    social_links = json.dumps(data.get("social_links") or {}, ensure_ascii=False)
    dedupe_key = compute_dedupe_key(
        data.get("business_name"),
        data.get("official_website") or data.get("website"),
        data.get("public_phone"),
        data.get("public_email"),
    )
    existing = None
    if dedupe_key:
        existing = conn.execute("SELECT id FROM leads WHERE dedupe_key = ?", (dedupe_key,)).fetchone()
    if existing is None:
        existing = _find_duplicate_lead(conn, data)
    if existing:
        lead_id = int(existing["id"])
        before_merge = get_lead(conn, lead_id) or {}
        conn.execute(
            """
            UPDATE leads
            SET
                category = COALESCE(NULLIF(category, ''), ?),
                website = COALESCE(NULLIF(website, ''), ?),
                location = COALESCE(NULLIF(location, ''), ?),
                city = COALESCE(NULLIF(city, ''), ?),
                area = COALESCE(NULLIF(area, ''), ?),
                contact_page_url = COALESCE(NULLIF(contact_page_url, ''), ?),
                public_phone = COALESCE(NULLIF(public_phone, ''), ?),
                public_email = COALESCE(NULLIF(public_email, ''), ?),
                whatsapp_link = COALESCE(NULLIF(whatsapp_link, ''), ?),
                decision_maker_name = COALESCE(NULLIF(decision_maker_name, ''), ?),
                decision_maker_title = COALESCE(NULLIF(decision_maker_title, ''), ?),
                decision_maker_source_url = COALESCE(NULLIF(decision_maker_source_url, ''), ?),
                decision_maker_public_email = COALESCE(NULLIF(decision_maker_public_email, ''), ?),
                decision_maker_public_phone = COALESCE(NULLIF(decision_maker_public_phone, ''), ?),
                decision_maker_notes = COALESCE(NULLIF(decision_maker_notes, ''), ?),
                decision_maker_status = COALESCE(NULLIF(decision_maker_status, ''), ?),
                source_url = COALESCE(NULLIF(source_url, ''), ?),
                source_name = COALESCE(NULLIF(source_name, ''), ?),
                notes = COALESCE(NULLIF(notes, ''), ?),
                updated_at = ?
            WHERE id = ?
            """,
            (
                data.get("category"),
                data.get("website"),
                data.get("location"),
                data.get("city"),
                data.get("area"),
                data.get("contact_page_url"),
                data.get("public_phone"),
                data.get("public_email"),
                data.get("whatsapp_link"),
                data.get("decision_maker_name"),
                data.get("decision_maker_title"),
                data.get("decision_maker_source_url"),
                data.get("decision_maker_public_email"),
                data.get("decision_maker_public_phone"),
                data.get("decision_maker_notes"),
                data.get("decision_maker_status"),
                data.get("source_url"),
                data.get("source_name"),
                data.get("notes"),
                now,
                lead_id,
            ),
        )
        conn.commit()
        current = get_lead(conn, lead_id) or {}
        if int(data.get("company_name_confidence_score") or 0) > int(current.get("company_name_confidence_score") or 0):
            conn.execute(
                "UPDATE leads SET business_name = ?, company_name = ?, updated_at = ? WHERE id = ?",
                (data.get("business_name"), data.get("company_name") or data.get("business_name"), utc_now(), lead_id),
            )
            conn.commit()
        _update_extra_lead_columns(conn, lead_id, data)
        assign_lead_to_run(conn, lead_id, int(data["current_run_id"]))
        protected_merge_fields = {
            "business_name",
            "company_name",
            "clean_company_name",
            "raw_company_title",
            "website",
            "official_website",
            "export_status",
            "last_exported_at",
            "export_count",
            "last_export_id",
            "updated_since_last_export",
            "is_archived",
            "rejection_type",
            "rejection_reason",
            "manual_review_status",
            "needs_manual_review",
            "canonical_lead_id",
            "merged_from_lead_ids",
            "merge_notes",
            "quality_recalculated_at",
        }
        merge_update = {key: value for key, value in data.items() if key not in protected_merge_fields}
        if int(data.get("company_name_confidence_score") or 0) > int(before_merge.get("company_name_confidence_score") or 0):
            merge_update.update(
                {
                    "business_name": data.get("business_name"),
                    "company_name": data.get("company_name") or data.get("business_name"),
                    "clean_company_name": data.get("clean_company_name") or data.get("company_name") or data.get("business_name"),
                    "raw_company_title": data.get("raw_company_title"),
                }
            )
        if int(data.get("official_website_confidence_score") or 0) > int(before_merge.get("official_website_confidence_score") or 0):
            merge_update["official_website"] = data.get("official_website")
            merge_update["website"] = data.get("website")
        update_lead_fields(conn, lead_id, merge_update)
        _set_canonical_merge_decision(conn, lead_id, before_merge)
        return lead_id, True

    cursor = conn.execute(
        """
        INSERT INTO leads(
            business_name, category, website, location, city, area, contact_page_url,
            public_phone, public_email, whatsapp_link, social_links, source_url,
            source_name, date_collected, notes, status, audit_status,
            decision_maker_name, decision_maker_title, decision_maker_source_url,
            decision_maker_public_email, decision_maker_public_phone,
            decision_maker_notes, decision_maker_status, dedupe_key, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data["business_name"],
            data.get("category"),
            data.get("website"),
            data.get("location"),
            data.get("city"),
            data.get("area"),
            data.get("contact_page_url"),
            data.get("public_phone"),
            data.get("public_email"),
            data.get("whatsapp_link"),
            social_links,
            data.get("source_url"),
            data.get("source_name"),
            data["date_collected"],
            data.get("notes"),
            data.get("status", LeadStatus.NEW.value),
            data.get("audit_status", "not_started"),
            data.get("decision_maker_name"),
            data.get("decision_maker_title"),
            data.get("decision_maker_source_url"),
            data.get("decision_maker_public_email"),
            data.get("decision_maker_public_phone"),
            data.get("decision_maker_notes"),
            data.get("decision_maker_status", "not_started"),
            dedupe_key,
            now,
            now,
        ),
    )
    conn.commit()
    lead_id = int(cursor.lastrowid)
    _update_extra_lead_columns(conn, lead_id, data)
    assign_lead_to_run(conn, lead_id, int(data["current_run_id"]))
    return lead_id, False


def list_leads(conn: sqlite3.Connection, status: str | None = None) -> List[Dict[str, Any]]:
    init_db(conn)
    if status:
        rows = conn.execute("SELECT * FROM leads WHERE status = ? ORDER BY updated_at DESC", (status,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM leads ORDER BY updated_at DESC").fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def get_lead(conn: sqlite3.Connection, lead_id: int) -> Dict[str, Any] | None:
    init_db(conn)
    row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    return row_to_dict(row)


def update_lead_status(
    conn: sqlite3.Connection,
    lead_id: int,
    status: str,
    review_notes: str | None = None,
    audit_status: str | None = None,
) -> None:
    fields = ["status = ?", "updated_at = ?"]
    values: List[Any] = [status, utc_now()]
    if review_notes is not None:
        fields.append("review_notes = ?")
        values.append(review_notes)
    if audit_status is not None:
        fields.append("audit_status = ?")
        values.append(audit_status)
    if status == LeadStatus.REJECTED.value or status == "rejected":
        fields.append("lead_tier = ?")
        values.append("Reject: do not contact")
        fields.append("rejection_type = COALESCE(NULLIF(rejection_type, ''), ?)")
        values.append("system_rejected")
        fields.append("rejection_reason = COALESCE(?, rejection_reason)")
        values.append(review_notes)
        fields.append("manual_review_status = COALESCE(NULLIF(manual_review_status, ''), ?)")
        values.append("rejected")
    values.append(lead_id)
    conn.execute(f"UPDATE leads SET {', '.join(fields)} WHERE id = ?", values)
    conn.commit()


def update_lead_fields(conn: sqlite3.Connection, lead_id: int, fields: Dict[str, Any]) -> None:
    allowed = {
        "business_name",
        "company_name",
        "clean_company_name",
        "raw_company_title",
        "company_name_confidence_score",
        "category",
        "website",
        "official_website",
        "official_website_confidence_score",
        "location",
        "country",
        "state_region",
        "city",
        "area",
        "business_category",
        "target_type",
        "business_entity_type",
        "target_match_status",
        "contact_review_note",
        "contact_page_url",
        "public_phone",
        "phone_status",
        "phone_source_url",
        "phone_confidence_score",
        "public_email",
        "email_status",
        "email_contact_intent",
        "email_source_url",
        "email_confidence_score",
        "email_verification_status",
        "email_verification_checked_at",
        "email_verification_notes",
        "email_verification_mx_host",
        "email_verification_smtp_code",
        "whatsapp_link",
        "whatsapp_url",
        "whatsapp_source_url",
        "contact_form_url",
        "inquiry_form_url",
        "crm_form_url",
        "company_linkedin_url",
        "company_linkedin_confidence",
        "company_instagram_url",
        "company_instagram_confidence",
        "company_facebook_url",
        "company_facebook_confidence",
        "company_x_url",
        "company_x_confidence",
        "company_youtube_url",
        "company_youtube_confidence",
        "decision_maker_linkedin_url",
        "decision_maker_linkedin_confidence",
        "decision_maker_instagram_url",
        "decision_maker_instagram_confidence",
        "decision_maker_profile_source_url",
        "decision_maker_profile_status",
        "public_leadership_page_url",
        "social_enrichment_status",
        "social_enrichment_notes",
        "updated_since_last_export",
        "export_status",
        "first_seen_run_id",
        "last_seen_run_id",
        "current_run_id",
        "last_researched_at",
        "last_exported_at",
        "export_count",
        "last_export_id",
        "is_archived",
        "is_duplicate_of",
        "lead_version",
        "normalized_domain",
        "normalized_company_name",
        "facebook_url",
        "instagram_url",
        "source_urls",
        "decision_maker_name",
        "decision_maker_title",
        "decision_maker_source_url",
        "decision_maker_confidence",
        "decision_maker_confidence_score",
        "decision_maker_contact_status",
        "decision_maker_public_email",
        "decision_maker_public_phone",
        "decision_maker_notes",
        "decision_maker_status",
        "primary_decision_maker_name",
        "primary_decision_maker_title",
        "primary_decision_maker_source_url",
        "primary_decision_maker_confidence",
        "additional_decision_makers_json",
        "validation_sources",
        "validation_sources_count",
        "validation_status",
        "validation_notes",
        "confidence_score",
        "real_estate_relevance_score",
        "high_ticket_score",
        "lead_capture_gap",
        "website_audit_summary",
        "lost_opportunity_angle",
        "pitch_angle",
        "suggested_first_message",
        "best_contact_path",
        "best_contact_path_type",
        "best_contact_path_quality",
        "best_contact_source_url",
        "contact_path",
        "contact_path_type",
        "contact_path_quality",
        "has_valid_website",
        "has_contact_path",
        "location_match",
        "not_duplicate",
        "not_aggregator_only",
        "high_ticket_mode",
        "research_depth",
        "export_quality_status",
        "export_quality_notes",
        "rejection_type",
        "rejection_reason",
        "manual_review_status",
        "canonical_lead_id",
        "merged_from_lead_ids",
        "merge_notes",
        "quality_recalculated_at",
        "needs_manual_review",
        "source_url",
        "notes",
        "review_notes",
        "icp_fit_score",
        "icp_fit_grade",
        "lead_tier",
        "data_confidence_score",
        "contact_confidence_score",
        "sales_opportunity_confidence_score",
        "do_not_contact_flags",
        "account_brief",
        "company_summary",
        "why_good_lead",
        "strongest_trigger",
        "best_offer_match",
        "why_this_offer",
        "expected_business_impact",
        "offer_match_confidence_score",
        "first_outreach_message",
        "follow_up_message_1",
        "follow_up_message_2",
        "discovery_call_opener",
        "discovery_questions",
        "likely_objection",
        "objection_response",
        "reachability_pre_score",
        "reachability_summary",
        "observed_tooling",
        "objection_context",
        "freshness_score",
        "stale_lead_label",
        "next_research_at",
        "re_research_reason",
        "research_effort_level_reached",
        "research_completion_status",
        "partial_research_reason",
        "public_contact_review_status",
        "lead_journey_review_status",
        "safe_outreach_summary",
        "manual_review_reason",
        "effort_level_reached",
        "processing_completion_status",
        "partial_processing_reason",
        "safe_summary",
        "last_processing_stage",
        "processing_time_seconds",
        "registry_verification_status",
        "registry_authority",
        "registry_record_name",
        "registry_record_id",
        "registry_source_url",
        "registry_confidence_score",
        "registry_evidence_snippet",
        "registry_checked_at",
        "registry_review_note",
        "source_type",
        "reactivated_hot",
        "contact_status",
        "first_contacted_at",
        "last_contacted_at",
        "last_reply_at",
        "next_follow_up_at",
        "contact_channel_used",
        "outreach_notes",
        "outreach_count",
    }
    clean = {key: value for key, value in fields.items() if key in allowed}
    if not clean:
        return
    current_for_export = get_lead(conn, lead_id) or {}
    identity_fields = {"business_name", "company_name", "clean_company_name", "website", "official_website"}
    if {"business_name", "website", "official_website", "public_phone", "public_email"} & set(clean):
        current = get_lead(conn, lead_id) or {}
        merged = {**current, **clean}
        clean["dedupe_key"] = compute_dedupe_key(
            merged.get("business_name"),
            merged.get("official_website") or merged.get("website"),
            merged.get("public_phone"),
            merged.get("public_email"),
        )
        allowed.add("dedupe_key")
    if identity_fields & set(clean):
        current = get_lead(conn, lead_id) or {}
        merged = {**current, **clean}
        clean["normalized_domain"] = normalize_domain(merged.get("official_website") or merged.get("website"))
        clean["normalized_company_name"] = normalized_company_name(
            merged.get("clean_company_name") or merged.get("company_name") or merged.get("business_name")
        )
    contact_fields = {
        "contact_path",
        "public_email",
        "email_source_url",
        "email_contact_intent",
        "email_confidence_score",
        "public_phone",
        "phone_source_url",
        "phone_confidence_score",
        "whatsapp_url",
        "whatsapp_link",
        "whatsapp_source_url",
        "contact_form_url",
        "contact_page_url",
        "inquiry_form_url",
        "crm_form_url",
        "company_linkedin_url",
        "facebook_url",
        "instagram_url",
        "best_contact_path",
        "best_contact_path_type",
        "best_contact_path_quality",
        "best_contact_source_url",
    }
    if contact_fields & set(clean):
        current = current_for_export or get_lead(conn, lead_id) or {}
        merged = {**current, **clean}
        selection = select_best_contact_path(
            contact_path=merged.get("best_contact_path") or merged.get("contact_path"),
            public_email=merged.get("public_email"),
            email_source_url=merged.get("email_source_url"),
            email_contact_intent=merged.get("email_contact_intent"),
            public_phone=merged.get("public_phone"),
            phone_source_url=merged.get("phone_source_url"),
            whatsapp_url=merged.get("whatsapp_url") or merged.get("whatsapp_link"),
            whatsapp_source_url=merged.get("whatsapp_source_url"),
            contact_form_url=merged.get("contact_form_url") or merged.get("contact_page_url"),
            inquiry_form_url=merged.get("inquiry_form_url"),
            crm_form_url=merged.get("crm_form_url"),
            company_linkedin_url=merged.get("company_linkedin_url"),
            facebook_url=merged.get("facebook_url"),
            instagram_url=merged.get("instagram_url"),
            email_confidence_score=int(merged.get("email_confidence_score") or 0),
            phone_confidence_score=int(merged.get("phone_confidence_score") or 0),
        )
        clean.update(
            {
                "best_contact_path": selection.best_contact_path,
                "best_contact_path_type": selection.best_contact_path_type,
                "best_contact_path_quality": selection.best_contact_path_quality,
                "best_contact_source_url": selection.best_contact_source_url,
                "contact_path": selection.best_contact_path,
                "contact_path_type": selection.best_contact_path_type,
                "contact_path_quality": selection.best_contact_path_quality,
                "has_contact_path": selection.best_contact_path_quality in {"strong", "medium"},
            }
        )
        if selection.best_contact_path_type == "email" and selection.best_contact_path and not merged.get("public_email"):
            clean["public_email"] = selection.best_contact_path.replace("mailto:", "").split("?", 1)[0]
            clean["email_source_url"] = merged.get("email_source_url") or selection.best_contact_source_url
            clean["email_contact_intent"] = merged.get("email_contact_intent") or classify_email_contact_intent(clean["public_email"])
            clean["email_confidence_score"] = merged.get("email_confidence_score") or 70
        if selection.best_contact_path_type == "phone" and selection.best_contact_path and not merged.get("public_phone"):
            clean["public_phone"] = selection.best_contact_path.replace("tel:", "")
            clean["phone_source_url"] = merged.get("phone_source_url") or selection.best_contact_source_url
            clean["phone_confidence_score"] = merged.get("phone_confidence_score") or 70
        if selection.best_contact_path_type == "whatsapp" and selection.best_contact_path and not merged.get("whatsapp_url"):
            clean["whatsapp_url"] = selection.best_contact_path
            clean["whatsapp_source_url"] = merged.get("whatsapp_source_url") or selection.best_contact_source_url
    non_export_lifecycle_fields = {
        "last_exported_at",
        "last_export_id",
        "export_count",
        "export_status",
        "updated_since_last_export",
        "export_quality_status",
        "export_quality_notes",
        "last_researched_at",
        "freshness_score",
        "stale_lead_label",
        "next_research_at",
        "re_research_reason",
    }
    meaningful_update_fields = set(clean) - non_export_lifecycle_fields
    if (
        meaningful_update_fields
        and current_for_export.get("export_status") == "exported"
        and not clean.get("last_exported_at")
    ):
        clean["export_status"] = "updated_after_export"
        clean["updated_since_last_export"] = True
    assignments = [f"{key} = ?" for key in clean]
    values = [_encode_lead_value(value) for value in clean.values()]
    assignments.append("updated_at = ?")
    values.append(utc_now())
    values.append(lead_id)
    conn.execute(f"UPDATE leads SET {', '.join(assignments)} WHERE id = ?", values)
    conn.commit()


def save_decision_maker(conn: sqlite3.Connection, lead_id: int, result: Any) -> None:
    data = model_to_dict(result) if hasattr(result, "dict") or hasattr(result, "model_dump") else dict(result)
    confidence = int(data.get("confidence") or 0)
    is_high_confidence = confidence >= 70 and bool(data.get("name"))
    additional_candidates = data.get("additional_decision_makers") or []
    if not is_high_confidence:
        data["name"] = None
        data["title"] = None
        data["source_url"] = data.get("source_url") if data.get("public_email") or data.get("public_phone") else None
    fields = {
        "decision_maker_name": data.get("name"),
        "decision_maker_title": data.get("title"),
        "decision_maker_source_url": data.get("source_url"),
        "decision_maker_confidence": confidence,
        "decision_maker_confidence_score": confidence,
        "decision_maker_contact_status": data.get("contact_status") or data.get("status"),
        "decision_maker_public_email": data.get("public_email"),
        "decision_maker_public_phone": data.get("public_phone"),
        "decision_maker_notes": data.get("notes") or data.get("blocked_reason"),
        "decision_maker_status": data.get("status", "not_found"),
        "additional_decision_makers_json": additional_candidates,
    }
    if is_high_confidence:
        fields.update(
            {
                "primary_decision_maker_name": data.get("name"),
                "primary_decision_maker_title": data.get("title"),
                "primary_decision_maker_source_url": data.get("source_url"),
                "primary_decision_maker_confidence": "high",
            }
        )
    update_lead_fields(conn, lead_id, fields)
    if data.get("evidence_snippet") or additional_candidates:
        conn.execute(
            """
            INSERT INTO lead_evidence(
                lead_id, field_name, value, source_url, evidence_snippet,
                confidence_score, evidence_type, pages_observed, collected_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                "decision_maker_press_news",
                json.dumps(
                    {
                        "primary": {
                            "name": data.get("name"),
                            "title": data.get("title"),
                            "confidence": "high" if is_high_confidence else "needs_review",
                        },
                        "additional": additional_candidates,
                    },
                    ensure_ascii=False,
                ),
                data.get("source_url") or "",
                data.get("evidence_snippet") or "Public press/news decision-maker candidates found.",
                confidence,
                "decision_maker_press_news",
                json.dumps(data.get("pages_checked") or [], ensure_ascii=False),
                utc_now(),
            ),
        )
        conn.commit()


def save_audit(conn: sqlite3.Connection, lead_id: int, audit: WebsiteAuditResult) -> int:
    data = model_to_dict(audit)
    bool_fields = [
        "is_slow",
        "has_contact_form",
        "has_whatsapp",
        "has_live_chat",
        "has_booking",
        "has_projects",
        "has_clear_ctas",
        "has_above_fold_capture",
        "has_automation_indicators",
        "has_chatbot",
        "forms_too_basic",
        "phone_hard_to_find",
        "mobile_friendly",
        "premium_brand_signal",
        "advertising_loss_risk",
    ]
    for field in bool_fields:
        data[field] = 1 if data.get(field) else 0
    cursor = conn.execute(
        """
        INSERT INTO website_audits(
            lead_id, website, load_status, http_status, response_time_ms, is_slow,
            has_contact_form, has_whatsapp, has_live_chat, has_booking, has_projects,
            has_clear_ctas, has_above_fold_capture, has_automation_indicators,
            has_chatbot, forms_too_basic, phone_hard_to_find, mobile_friendly,
            premium_brand_signal, advertising_loss_risk, contact_page_url,
            discovered_email, discovered_phone, discovered_whatsapp, lead_capture_gap,
            summary, errors, raw_signals, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            lead_id,
            data["website"],
            data.get("load_status"),
            data.get("http_status"),
            data.get("response_time_ms"),
            data["is_slow"],
            data["has_contact_form"],
            data["has_whatsapp"],
            data["has_live_chat"],
            data["has_booking"],
            data["has_projects"],
            data["has_clear_ctas"],
            data["has_above_fold_capture"],
            data["has_automation_indicators"],
            data["has_chatbot"],
            data["forms_too_basic"],
            data["phone_hard_to_find"],
            data["mobile_friendly"],
            data["premium_brand_signal"],
            data["advertising_loss_risk"],
            data.get("contact_page_url"),
            data.get("discovered_email"),
            data.get("discovered_phone"),
            data.get("discovered_whatsapp"),
            data.get("lead_capture_gap"),
            data.get("summary"),
            json.dumps(data.get("errors") or [], ensure_ascii=False),
            json.dumps(data.get("raw_signals") or {}, ensure_ascii=False),
            utc_now(),
        ),
    )
    conn.execute(
        """
        UPDATE leads
        SET audit_status = ?, contact_page_url = COALESCE(NULLIF(contact_page_url, ''), ?),
            public_email = COALESCE(NULLIF(public_email, ''), ?),
            public_phone = COALESCE(NULLIF(public_phone, ''), ?),
            whatsapp_link = COALESCE(NULLIF(whatsapp_link, ''), ?),
            lead_capture_gap = COALESCE(NULLIF(lead_capture_gap, ''), ?),
            website_audit_summary = COALESCE(NULLIF(website_audit_summary, ''), ?),
            updated_at = ?
        WHERE id = ?
        """,
        (
            data.get("load_status", "completed"),
            data.get("contact_page_url"),
            data.get("discovered_email"),
            data.get("discovered_phone"),
            data.get("discovered_whatsapp"),
            data.get("lead_capture_gap"),
            data.get("summary"),
            utc_now(),
            lead_id,
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def get_latest_audit(conn: sqlite3.Connection, lead_id: int) -> Dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM website_audits WHERE lead_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (lead_id,),
    ).fetchone()
    return row_to_dict(row)


def save_score(conn: sqlite3.Connection, lead_id: int, result: QualificationResult) -> int:
    data = model_to_dict(result)
    cursor = conn.execute(
        """
        INSERT INTO qualification_scores(lead_id, score, category, score_breakdown, reasons, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            lead_id,
            int(data["score"]),
            data["category"],
            json.dumps(data.get("score_breakdown") or {}, ensure_ascii=False),
            json.dumps(data.get("reasons") or [], ensure_ascii=False),
            utc_now(),
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def get_latest_score(conn: sqlite3.Connection, lead_id: int) -> Dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM qualification_scores WHERE lead_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (lead_id,),
    ).fetchone()
    return row_to_dict(row)


def save_pitch(conn: sqlite3.Connection, lead_id: int, result: PitchAngleResult) -> int:
    data = model_to_dict(result)
    cursor = conn.execute(
        """
        INSERT INTO pitch_angles(
            lead_id, main_gap, why_it_matters, lost_revenue_angle, outreach_hook,
            suggested_pitch_angle, suggested_first_message, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            lead_id,
            data["main_gap"],
            data["why_it_matters"],
            data["lost_revenue_angle"],
            data["outreach_hook"],
            data["suggested_pitch_angle"],
            data["suggested_first_message"],
            utc_now(),
        ),
    )
    update_lead_fields(
        conn,
        lead_id,
        {
            "lead_capture_gap": data.get("main_gap"),
            "lost_opportunity_angle": data.get("lost_revenue_angle"),
            "pitch_angle": data.get("suggested_pitch_angle"),
            "suggested_first_message": data.get("suggested_first_message"),
        },
    )
    conn.commit()
    return int(cursor.lastrowid)


def get_latest_pitch(conn: sqlite3.Connection, lead_id: int) -> Dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM pitch_angles WHERE lead_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (lead_id,),
    ).fetchone()
    return row_to_dict(row)


def save_evidence_records(conn: sqlite3.Connection, lead_id: int, records: Iterable[Any]) -> None:
    conn.execute("DELETE FROM lead_evidence WHERE lead_id = ?", (lead_id,))
    now = utc_now()
    for record in records:
        data = model_to_dict(record) if hasattr(record, "dict") or hasattr(record, "model_dump") else dict(record)
        conn.execute(
            """
            INSERT INTO lead_evidence(
                lead_id, field_name, value, source_url, evidence_snippet, confidence_score, evidence_type, pages_observed, collected_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                data.get("field_name"),
                data.get("value"),
                data.get("source_url"),
                data.get("evidence_snippet"),
                int(data.get("confidence_score") or 0),
                data.get("evidence_type") or data.get("field_name"),
                json.dumps(data.get("pages_observed") or [], ensure_ascii=False),
                now,
            ),
        )
    conn.commit()


def list_evidence_records(conn: sqlite3.Connection, lead_id: int | None = None) -> List[Dict[str, Any]]:
    if lead_id is None:
        rows = conn.execute("SELECT * FROM lead_evidence ORDER BY collected_at DESC, id DESC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM lead_evidence WHERE lead_id = ? ORDER BY collected_at DESC, id DESC",
            (lead_id,),
        ).fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def save_trigger_records(conn: sqlite3.Connection, lead_id: int, records: Iterable[Any]) -> None:
    conn.execute("DELETE FROM lead_triggers WHERE lead_id = ?", (lead_id,))
    now = utc_now()
    for record in records:
        data = model_to_dict(record) if hasattr(record, "dict") or hasattr(record, "model_dump") else dict(record)
        conn.execute(
            """
            INSERT INTO lead_triggers(
                lead_id, trigger_type, trigger_summary, source_url, evidence_snippet, confidence_score, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                data.get("trigger_type"),
                data.get("trigger_summary"),
                data.get("source_url"),
                data.get("evidence_snippet"),
                int(data.get("confidence_score") or 0),
                now,
            ),
        )
    conn.commit()


def list_trigger_records(conn: sqlite3.Connection, lead_id: int | None = None) -> List[Dict[str, Any]]:
    if lead_id is None:
        rows = conn.execute("SELECT * FROM lead_triggers ORDER BY confidence_score DESC, created_at DESC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM lead_triggers WHERE lead_id = ? ORDER BY confidence_score DESC, created_at DESC",
            (lead_id,),
        ).fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def save_review(
    conn: sqlite3.Connection,
    lead_id: int,
    status: str,
    notes: str | None = None,
    reviewer: str = "local_user",
) -> int:
    now = utc_now()
    cursor = conn.execute(
        """
        INSERT INTO review_status(lead_id, status, notes, reviewer, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (lead_id, status, notes, reviewer, now, now),
    )
    mapped_status = {
        "approved": LeadStatus.APPROVED.value,
        "rejected": LeadStatus.REJECTED.value,
        "needs_more_research": LeadStatus.NEEDS_REVIEW.value,
        "edited": LeadStatus.NEEDS_REVIEW.value,
    }.get(status, LeadStatus.NEEDS_REVIEW.value)
    update_lead_status(conn, lead_id, mapped_status, review_notes=notes)
    if status == "rejected":
        update_lead_fields(
            conn,
            lead_id,
            {
                "rejection_type": "manual_rejected",
                "rejection_reason": notes or "User manually rejected this lead.",
                "manual_review_status": "rejected",
                "needs_manual_review": False,
            },
        )
    elif status in {"approved", "needs_more_research", "edited"}:
        update_lead_fields(
            conn,
            lead_id,
            {
                "rejection_type": None,
                "rejection_reason": None,
                "manual_review_status": "approved" if status == "approved" else "needs_review",
                "needs_manual_review": status != "approved",
            },
        )
    conn.commit()
    return int(cursor.lastrowid)


def create_export_record(
    conn: sqlite3.Connection,
    export_format: str,
    file_path: str,
    lead_count: int,
    *,
    export_name: str | None = None,
    run_id: int | None = None,
    export_scope: str = "current_run_only",
    exported_lead_ids: Iterable[int] | None = None,
    includes_previously_exported: bool = False,
    notes: str | None = None,
) -> int:
    init_db(conn)
    lead_ids = [int(lead_id) for lead_id in (exported_lead_ids or [])]
    cursor = conn.execute(
        """
        INSERT INTO exports(
            export_name, export_type, run_id, export_scope, format, file_path, lead_count,
            created_at, total_exported, exported_lead_ids, includes_previously_exported, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            export_name or f"{export_format.upper()} export",
            export_format,
            run_id,
            export_scope,
            export_format,
            file_path,
            lead_count,
            utc_now(),
            lead_count,
            json.dumps(lead_ids),
            1 if includes_previously_exported else 0,
            notes,
        ),
    )
    export_id = int(cursor.lastrowid)
    conn.execute("UPDATE exports SET export_id = ? WHERE id = ?", (export_id, export_id))
    conn.commit()
    return export_id


EXPORT_SCOPES = {
    "current_run_only",
    "never_exported_only",
    "updated_since_last_export",
    "selected_leads_only",
    "all_approved_reexport",
}


def get_leads_for_export(
    conn: sqlite3.Connection,
    export_scope: str = "current_run_only",
    selected_run_id: int | None = None,
    selected_lead_ids: Iterable[int] | None = None,
    *,
    allow_reexport: bool = False,
    only_not_contacted: bool = False,
) -> List[Dict[str, Any]]:
    init_db(conn)
    export_scope = export_scope or "current_run_only"
    if export_scope not in EXPORT_SCOPES:
        raise ValueError(f"Unsupported export scope: {export_scope}")
    if export_scope == "all_approved_reexport" and not allow_reexport:
        raise PermissionError("all_approved_reexport requires explicit confirmation.")
    if export_scope == "selected_leads_only" and selected_lead_ids is None:
        raise ValueError("selected_leads_only requires selected_lead_ids.")

    values: List[Any] = []
    filters = [
        "status IN (?, ?)",
        "COALESCE(is_archived, 0) = 0",
        "is_duplicate_of IS NULL",
        "COALESCE(export_status, 'never_exported') != 'do_not_export'",
        "(rejection_type IS NULL OR rejection_type NOT IN ('manual_rejected', 'system_rejected', 'do_not_export', 'duplicate_merged'))",
        "(canonical_lead_id IS NULL OR canonical_lead_id = id)",
    ]
    values.extend([LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value])

    if export_scope == "current_run_only":
        if not selected_run_id:
            run = get_latest_research_run(conn, include_legacy=False)
            selected_run_id = int(run["run_id"]) if run else None
        if not selected_run_id:
            return []
        filters.append(
            """
            (
                first_seen_run_id = ?
                OR current_run_id = ?
                OR last_seen_run_id = ?
            )
            """
        )
        values.extend([selected_run_id, selected_run_id, selected_run_id])
        filters.append(
            """
            (
                COALESCE(export_status, 'never_exported') != 'exported'
                OR COALESCE(updated_since_last_export, 0) = 1
            )
            """
        )
    elif export_scope == "never_exported_only":
        filters.append("COALESCE(export_status, 'never_exported') = 'never_exported'")
        filters.append("last_exported_at IS NULL")
    elif export_scope == "updated_since_last_export":
        filters.append("COALESCE(export_status, '') = 'updated_after_export'")
        filters.append("COALESCE(updated_since_last_export, 0) = 1")
    elif export_scope == "selected_leads_only":
        ids = [int(lead_id) for lead_id in (selected_lead_ids or [])]
        if not ids:
            return []
        placeholders = ", ".join("?" for _ in ids)
        filters.append(f"id IN ({placeholders})")
        values.extend(ids)
        if not allow_reexport:
            filters.append(
                """
                (
                    COALESCE(export_status, 'never_exported') != 'exported'
                    OR COALESCE(updated_since_last_export, 0) = 1
                )
                """
            )
    elif export_scope == "all_approved_reexport":
        pass

    if only_not_contacted:
        filters.append("COALESCE(contact_status, 'not_contacted') = 'not_contacted'")

    where = " AND ".join(f"({filter_sql})" for filter_sql in filters)
    rows = conn.execute(
        f"""
        SELECT id
        FROM leads
        WHERE {where}
        ORDER BY updated_at DESC, id DESC
        """,
        values,
    ).fetchall()
    lead_ids = [int(row["id"]) for row in rows]
    return get_full_lead_records(conn, lead_ids=lead_ids)


def list_logs(conn: sqlite3.Connection, limit: int = 200) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM activity_logs ORDER BY created_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def list_exports(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM exports ORDER BY created_at DESC, id DESC").fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def get_full_lead_records(
    conn: sqlite3.Connection, status: str | None = None, lead_ids: Iterable[int] | None = None
) -> List[Dict[str, Any]]:
    leads = list_leads(conn, status=status)
    if lead_ids is not None:
        allowed_ids = {int(lead_id) for lead_id in lead_ids}
        leads = [lead for lead in leads if int(lead["id"]) in allowed_ids]
    records: List[Dict[str, Any]] = []
    for lead in leads:
        lead_id = int(lead["id"])
        domain_key = lead.get("normalized_domain") or lead.get("official_website") or lead.get("website")
        domain_memory = get_domain_memory(conn, domain_key) or {}
        reusable = get_reusable_existing_lead_for_domain(conn, domain_key) if domain_memory.get("cooldown_until") else None
        record = {
            "lead": lead,
            "audit": get_latest_audit(conn, lead_id) or {},
            "score": get_latest_score(conn, lead_id) or {},
            "pitch": get_latest_pitch(conn, lead_id) or {},
            "evidence": list_evidence_records(conn, lead_id),
            "triggers": list_trigger_records(conn, lead_id),
            "domain_memory": domain_memory,
        }
        if reusable:
            record["result_status"] = reusable["result_status"]
            record["reuse_reason"] = reusable["reuse_reason"]
        records.append(record)
    return records
