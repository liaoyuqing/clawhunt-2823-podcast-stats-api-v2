"""Deterministic fixture data used by the test suite and by scripts/demo_requests.py.

Every value is invented. The numbers are small on purpose so the expected
aggregates can be recomputed by hand (see docs/checks/expected-values.md).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from app.models import (
    Conversion,
    Episode,
    ListenDaily,
    ListenSourceDaily,
    PodcastColumn,
    RetentionBucket,
    Subscription,
    WorkflowLog,
)

ORG_A = uuid.UUID("11111111-1111-4111-8111-111111111111")
ORG_B = uuid.UUID("22222222-2222-4222-8222-222222222222")
SITE_A = uuid.UUID("11111111-1111-4111-8111-222222222222")
SITE_B = uuid.UUID("22222222-2222-4222-8222-333333333333")
USER_A = uuid.UUID("11111111-1111-4111-8111-333333333333")

COL_A = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
COL_A2 = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000002")
COL_B = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000001")

E1 = uuid.UUID("a0000000-0000-4000-8000-000000000001")
E2 = uuid.UUID("a0000000-0000-4000-8000-000000000002")
E3 = uuid.UUID("a0000000-0000-4000-8000-000000000003")
E4 = uuid.UUID("a0000000-0000-4000-8000-000000000004")
E5 = uuid.UUID("a0000000-0000-4000-8000-000000000005")
E6 = uuid.UUID("a0000000-0000-4000-8000-000000000006")
E7 = uuid.UUID("a0000000-0000-4000-8000-000000000007")
E8 = uuid.UUID("a0000000-0000-4000-8000-000000000008")
E9 = uuid.UUID("b0000000-0000-4000-8000-000000000009")

MARCH_FROM = date(2026, 3, 1)
MARCH_TO = date(2026, 3, 31)

# Hand-computed expectations, repeated here so the tests and the documentation
# cannot drift apart.
EXPECTED = {
    "march": {
        "plays": 330,
        "unique_listeners": 270,
        "listen_seconds": 88800,
        "completed_plays": 157,
        "completion_rate": 47.58,
        "new_subscriptions": 3,
        "intro_requests": 4,
    },
    "previous": {
        "from": date(2026, 1, 29),
        "to": date(2026, 2, 28),
        "plays": 60,
        "unique_listeners": 45,
        "listen_seconds": 18000,
        "completion_rate": 50.0,
        "new_subscriptions": 1,
        "intro_requests": 1,
    },
    "cycle": {"median_days": 11.5, "max_days": 13, "samples": 4},
    "march_all_columns": {"plays": 1329},
    "episode_rank_plays": ["0001", "0002", "0003", "0006"],
}


def dt(year: int, month: int, day: int, hour: int = 2) -> datetime:
    return datetime(year, month, day, hour, 0, 0, tzinfo=timezone.utc)


def seed(session) -> dict:
    """Insert the fixture rows and return the identifiers used by the tests."""
    session.add_all(
        [
            PodcastColumn(
                id=COL_A,
                org_id=ORG_A,
                site_id=SITE_A,
                slug="founder-talk",
                name="创始人播客",
                created_by=USER_A,
            ),
            PodcastColumn(
                id=COL_A2,
                org_id=ORG_A,
                site_id=SITE_A,
                slug="industry-insight",
                name="产业观察",
                created_by=USER_A,
            ),
            PodcastColumn(
                id=COL_B,
                org_id=ORG_B,
                site_id=SITE_B,
                slug="founder-talk",
                name="客户 B 栏目",
            ),
        ]
    )
    session.flush()

    session.add_all(
        [
            Episode(
                id=E1,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                title="第 1 期：产业资源如何连接",
                published_at=dt(2026, 3, 2, 10),
                production_stage="published",
                duration_seconds=2400,
                created_by=USER_A,
            ),
            Episode(
                id=E2,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                title="第 2 期：会员空间的第二曲线",
                published_at=dt(2026, 3, 5, 10),
                production_stage="published",
                duration_seconds=2100,
                created_by=USER_A,
            ),
            Episode(
                id=E3,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                title="第 3 期：招商团队的组织节奏",
                published_at=dt(2026, 3, 8, 10),
                production_stage="published",
                duration_seconds=1980,
                created_by=USER_A,
            ),
            Episode(
                id=E4,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                title="第 4 期：商机流转的数据底座",
                published_at=dt(2026, 3, 12, 10),
                production_stage="published",
                duration_seconds=2250,
                created_by=USER_A,
            ),
            Episode(
                id=E5,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                title="第 5 期：二期规划预告",
                published_at=dt(2026, 4, 15, 10),
                production_stage="published",
                duration_seconds=1800,
                created_by=USER_A,
            ),
            Episode(
                id=E6,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                title="第 6 期：没有流转日志的一期",
                published_at=dt(2026, 3, 25, 10),
                production_stage="published",
                duration_seconds=1500,
                created_by=USER_A,
            ),
            Episode(
                id=E7,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                title="第 7 期：已删除的一期",
                published_at=dt(2026, 3, 3, 10),
                production_stage="published",
                duration_seconds=1200,
                created_by=USER_A,
                deleted_at=dt(2026, 3, 4, 9),
            ),
            Episode(
                id=E8,
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A2,
                title="另一栏目的一期",
                published_at=dt(2026, 3, 6, 10),
                production_stage="published",
                duration_seconds=1600,
                created_by=USER_A,
            ),
            Episode(
                id=E9,
                org_id=ORG_B,
                site_id=SITE_B,
                column_id=COL_B,
                title="客户 B 的一期",
                published_at=dt(2026, 3, 4, 10),
                production_stage="published",
                duration_seconds=1400,
            ),
        ]
    )
    session.flush()

    session.add_all(
        [
            # March listening rows of column A.
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 1),
                plays=120,
                unique_listeners=100,
                listen_seconds=36000,
                completed_plays=60,
            ),
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E2,
                stat_date=date(2026, 3, 1),
                plays=30,
                unique_listeners=25,
                listen_seconds=6000,
                completed_plays=10,
            ),
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 2),
                plays=80,
                unique_listeners=60,
                listen_seconds=24000,
                completed_plays=40,
            ),
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E3,
                stat_date=date(2026, 3, 2),
                plays=40,
                unique_listeners=35,
                listen_seconds=9000,
                completed_plays=20,
            ),
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E2,
                stat_date=date(2026, 3, 3),
                plays=50,
                unique_listeners=40,
                listen_seconds=12000,
                completed_plays=25,
            ),
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E6,
                stat_date=date(2026, 3, 3),
                plays=10,
                unique_listeners=10,
                listen_seconds=1800,
                completed_plays=2,
            ),
            # Soft deleted listening row: must never be aggregated.
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 4),
                plays=9999,
                unique_listeners=9999,
                listen_seconds=999999,
                completed_plays=9999,
                deleted_at=dt(2026, 3, 5, 9),
            ),
            # Soft deleted episode row: its plays must not leak into totals.
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E7,
                stat_date=date(2026, 3, 3),
                plays=500,
                unique_listeners=400,
                listen_seconds=90000,
                completed_plays=300,
            ),
            # Another column of the same org.
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E8,
                stat_date=date(2026, 3, 6),
                plays=999,
                unique_listeners=900,
                listen_seconds=300000,
                completed_plays=500,
            ),
            # Another org.
            ListenDaily(
                org_id=ORG_B,
                site_id=SITE_B,
                episode_id=E9,
                stat_date=date(2026, 3, 1),
                plays=777,
                unique_listeners=700,
                listen_seconds=200000,
                completed_plays=400,
            ),
            # Previous period (the comparison window 2026-01-29..2026-02-28).
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 2, 27),
                plays=40,
                unique_listeners=30,
                listen_seconds=12000,
                completed_plays=20,
            ),
            ListenDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E2,
                stat_date=date(2026, 2, 28),
                plays=20,
                unique_listeners=15,
                listen_seconds=6000,
                completed_plays=10,
            ),
        ]
    )

    session.add_all(
        [
            ListenSourceDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 1),
                source="mini_program",
                plays=80,
                unique_listeners=70,
                listen_seconds=24000,
            ),
            ListenSourceDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 1),
                source="official_account",
                plays=40,
                unique_listeners=30,
                listen_seconds=12000,
            ),
            ListenSourceDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 2),
                source="mini_program",
                plays=50,
                unique_listeners=40,
                listen_seconds=15000,
            ),
            ListenSourceDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 2),
                source="website",
                plays=30,
                unique_listeners=20,
                listen_seconds=9000,
            ),
            # Soft deleted source row.
            ListenSourceDaily(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                stat_date=date(2026, 3, 1),
                source="website",
                plays=10,
                unique_listeners=5,
                listen_seconds=3000,
                deleted_at=dt(2026, 3, 2, 9),
            ),
        ]
    )

    bucket_listeners = [200, 180, 160, 150, 140, 120, 100, 80, 60, 40]
    session.add_all(
        [
            RetentionBucket(
                episode_id=E1,
                bucket_index=index + 1,
                listeners=listeners,
            )
            for index, listeners in enumerate(bucket_listeners)
        ]
    )

    session.add_all(
        [
            Conversion(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                conversion_type="intro_request",
                attribution="direct",
                occurred_at=dt(2026, 3, 1, 12),
            ),
            Conversion(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                conversion_type="intro_request",
                attribution="assisted",
                occurred_at=dt(2026, 3, 2, 12),
            ),
            Conversion(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E2,
                conversion_type="intro_request",
                attribution="direct",
                occurred_at=dt(2026, 3, 3, 12),
            ),
            Conversion(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E3,
                conversion_type="intro_request",
                attribution="assisted",
                occurred_at=dt(2026, 3, 3, 13),
            ),
            # Not an intro request: must not be counted as one.
            Conversion(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                conversion_type="subscription",
                attribution="direct",
                occurred_at=dt(2026, 3, 3, 14),
            ),
            # Another column.
            Conversion(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E8,
                conversion_type="intro_request",
                attribution="direct",
                occurred_at=dt(2026, 3, 6, 12),
            ),
            # Previous period.
            Conversion(
                org_id=ORG_A,
                site_id=SITE_A,
                episode_id=E1,
                conversion_type="intro_request",
                attribution="direct",
                occurred_at=dt(2026, 2, 25, 12),
            ),
            # Another org.
            Conversion(
                org_id=ORG_B,
                site_id=SITE_B,
                episode_id=E9,
                conversion_type="intro_request",
                attribution="direct",
                occurred_at=dt(2026, 3, 2, 12),
            ),
        ]
    )

    session.add_all(
        [
            Subscription(
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                episode_id=E1,
                member_ref="member-001",
                subscribed_at=dt(2026, 3, 2, 8),
            ),
            Subscription(
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                episode_id=E2,
                member_ref="member-002",
                subscribed_at=dt(2026, 3, 3, 8),
            ),
            Subscription(
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                episode_id=E1,
                member_ref="member-003",
                subscribed_at=dt(2026, 3, 5, 8),
            ),
            Subscription(
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A,
                episode_id=E1,
                member_ref="member-004",
                subscribed_at=dt(2026, 2, 27, 8),
            ),
            Subscription(
                org_id=ORG_A,
                site_id=SITE_A,
                column_id=COL_A2,
                episode_id=E8,
                member_ref="member-005",
                subscribed_at=dt(2026, 3, 2, 9),
            ),
            Subscription(
                org_id=ORG_B,
                site_id=SITE_B,
                column_id=COL_B,
                episode_id=E9,
                member_ref="member-006",
                subscribed_at=dt(2026, 3, 2, 10),
            ),
        ]
    )

    stage_logs = [
        # E1: recording first, then the first transition to editing (2026-02-20).
        (E1, "scheduled", "recording", dt(2026, 2, 15, 9), None),
        (E1, "recording", "editing", dt(2026, 2, 20, 9), None),
        # A later transition back to editing must not move the cycle start.
        (E1, "editing", "editing", dt(2026, 2, 25, 9), None),
        (E2, "recording", "editing", dt(2026, 2, 20, 10), None),
        # Soft deleted log: must be ignored (otherwise the cycle would be 23).
        (E2, "recording", "editing", dt(2026, 2, 10, 10), dt(2026, 2, 11, 9)),
        # Recording transition only: must not start the cycle.
        (E3, "scheduled", "recording", dt(2026, 2, 20, 9), None),
        (E3, "recording", "editing", dt(2026, 2, 26, 9), None),
        (E4, "recording", "editing", dt(2026, 2, 27, 9), None),
        (E5, "recording", "editing", dt(2026, 3, 2, 9), None),
        (E9, "recording", "editing", dt(2026, 2, 20, 9), None),
    ]
    session.add_all(
        [
            WorkflowLog(
                org_id=ORG_A if episode != E9 else ORG_B,
                site_id=SITE_A if episode != E9 else SITE_B,
                entity_type="podcast_episode",
                entity_id=episode,
                action="stage_change",
                from_stage=from_stage,
                to_stage=to_stage,
                created_at=created_at,
                deleted_at=deleted_at,
            )
            for episode, from_stage, to_stage, created_at, deleted_at in stage_logs
        ]
    )
    session.flush()
    return {
        "org_a": str(ORG_A),
        "org_b": str(ORG_B),
        "col_a": str(COL_A),
        "episode_ids": [str(E1), str(E2), str(E3), str(E4), str(E5), str(E6), str(E7), str(E8)],
    }