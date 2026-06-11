from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.agents.country_research_planner import CountryResearchPlanner
from app.core.database import (
    calculate_search_task_quality_score,
    create_search_task,
    create_search_tasks,
    get_query_memory,
    get_next_search_task,
    list_search_tasks,
    mark_query_searched,
    should_skip_query,
    update_search_task,
)
from tests.backend_test_utils import make_run


def test_plan_creates_run_tied_tasks_without_duplicate_final_queries(temp_db):
    run_id = make_run(temp_db)
    tasks = [
        {"run_id": run_id, "country": "UAE", "city": "Dubai", "target_type": "developer", "final_query": "Dubai developer contact"},
        {"run_id": run_id, "country": "UAE", "city": "Dubai", "target_type": "developer", "final_query": "Dubai developer contact"},
    ]
    ids = create_search_tasks(temp_db, tasks)

    assert len(ids) == 1
    stored = list_search_tasks(temp_db, run_id=run_id)
    assert len(stored) == 1
    assert stored[0]["run_id"] == run_id


def test_next_task_skips_completed_cooldown_and_exhausted_tasks(temp_db):
    run_id = make_run(temp_db)
    completed = create_search_task(temp_db, {"run_id": run_id, "final_query": "completed", "status": "completed"})
    cooldown = create_search_task(
        temp_db,
        {
            "run_id": run_id,
            "final_query": "cooldown",
            "status": "pending",
            "cooldown_until": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        },
    )
    exhausted = create_search_task(
        temp_db,
        {"run_id": run_id, "final_query": "exhausted", "status": "retry_pending", "attempt_count": 2, "max_attempts": 2},
    )
    selected = create_search_task(temp_db, {"run_id": run_id, "final_query": "selected", "status": "pending", "priority": 90})

    task = get_next_search_task(temp_db, run_id)
    assert task["task_id"] == selected
    assert completed and cooldown and exhausted


def test_retry_pending_and_priority_changes_work(temp_db):
    run_id = make_run(temp_db)
    low = create_search_task(temp_db, {"run_id": run_id, "final_query": "low priority", "priority": 10})
    high = create_search_task(temp_db, {"run_id": run_id, "final_query": "retry high", "status": "retry_pending", "priority": 20})
    update_search_task(temp_db, low, priority=100)
    update_search_task(temp_db, high, increment_attempt_count=True, last_error="temporary provider error")

    task = get_next_search_task(temp_db, run_id)
    assert task["task_id"] == low


def test_task_quality_score_and_planner_rotation_are_stable(temp_db):
    assert calculate_search_task_quality_score(verified_leads_found=2, leads_found=3, duplicate_count=1, rejected_count=2, timeout_count=1) == 42

    tasks = CountryResearchPlanner().plan(country="United States", target_verified_leads=12, niche="real estate")
    cities = [task.city for task in tasks[:6]]
    target_types = [task.target_type for task in tasks[:30]]
    assert len(set(task.final_query for task in tasks)) == len(tasks)
    assert len(set(cities)) > 1
    assert len(set(target_types)) > 1


def test_planner_prioritizes_fresh_discovery_before_seed_brands(temp_db):
    tasks = CountryResearchPlanner().plan(
        country="United Arab Emirates",
        target_verified_leads=10,
        niche="developer / premium brokerage",
        high_ticket_mode=True,
        research_depth="deep",
    )
    planned_queries = [task.final_query.lower() for task in tasks]
    seed_brands = ["emaar", "damac", "nakheel", "meraas", "sobha"]
    first_seed_index = next(
        (index for index, query in enumerate(planned_queries) if any(seed in query for seed in seed_brands)),
        None,
    )
    first_fresh_index = next(
        (
            index
            for index, query in enumerate(planned_queries)
            if any(term in query for term in ["request callback", "book a viewing", "register interest"])
        ),
        None,
    )

    assert any(term in query for query in planned_queries[:20] for term in ["request callback", "book a viewing", "register interest"])
    assert first_seed_index is not None
    assert first_fresh_index is not None
    assert first_fresh_index < first_seed_index


def test_planner_front_loads_sales_action_yield_queries_for_uae(temp_db):
    tasks = CountryResearchPlanner().plan(
        country="United Arab Emirates",
        city="Dubai",
        target_verified_leads=10,
        niche="developer / premium brokerage",
        high_ticket_mode=True,
        research_depth="deep",
    )
    planned_queries = [task.final_query.lower() for task in tasks[:12]]
    joined = " | ".join(planned_queries)

    assert any(term in joined for term in ["our projects", "sales gallery", "register your interest"])
    assert any(term in joined for term in ["book an appointment", "request callback", "contact us"])
    assert any(task.priority >= 90 for task in tasks[:12])


def test_query_memory_learns_duplicate_heavy_outcomes(temp_db):
    run_id = make_run(temp_db)
    mark_query_searched(
        temp_db,
        "Dubai duplicate-heavy developer contact",
        country="United Arab Emirates",
        city="Dubai",
        run_id=run_id,
        result_count=4,
        useful_leads_found=0,
        duplicate_count=3,
        rejected_count=1,
        quality_score=-20,
    )

    memory = get_query_memory(temp_db, "Dubai duplicate-heavy developer contact", run_id=run_id)
    skip, reason = should_skip_query(temp_db, "Dubai duplicate-heavy developer contact", run_id=None)

    assert memory["duplicate_count"] == 3
    assert skip is True
    assert "duplicates" in reason.lower() or "rejected" in reason.lower()
