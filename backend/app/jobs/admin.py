"""운영자 도구: 신고 검토, 번호 확인 처리, 블랙리스트 수동 등록, 통계.

    uv run python -m app.jobs.admin stats
    uv run python -m app.jobs.admin feedback list            # 검토 대기 신고
    uv run python -m app.jobs.admin feedback accept 12 --label secondhand
    uv run python -m app.jobs.admin feedback reject 13
    uv run python -m app.jobs.admin identifier verify 010-1234-5678 --kind phone
    uv run python -m app.jobs.admin blocklist add https://fake-bank.example
    uv run python -m app.jobs.admin blocklist remove https://fake-bank.example

- 텍스트 신고를 승인하면 마스킹된 본문을 eval/reported.tsv에 라벨과 함께 남겨 평가셋으로 씀
  오탐 신고의 라벨은 normal임
- 번호는 이 컴퓨터에서 해시로 바꿔 조회함. 원래 번호는 DB에 보내지 않음
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from psycopg_pool import ConnectionPool

from app.config import get_settings
from app.detection.masking import hash_identifier
from app.jobs import utf8_console
from app.jobs.evaluate import LABELS
from app.stores.blocklist import Entry, PostgresBlocklistStore, url_hash
from app.stores.db import open_pool

REPORTED_FILE = Path(__file__).resolve().parents[2] / "eval" / "reported.tsv"
SCAM_LABELS = sorted(LABELS - {"normal"})


@dataclass(frozen=True)
class FeedbackRow:
    id: int
    kind: str
    target: str
    excerpt: str
    status: str
    created_at: str


def stats(pool: ConnectionPool) -> dict[str, list[tuple]]:
    queries = {
        "블랙리스트 (출처별)": "SELECT source, count(*) FROM blocklist_url GROUP BY 1 ORDER BY 1",
        "신고 (상태·종류별)": "SELECT status, kind, count(*) FROM feedback GROUP BY 1, 2 ORDER BY 1, 2",
        "번호 신고": (
            "SELECT kind, count(*) AS total, count(*) FILTER (WHERE verified) AS verified, "
            "count(*) FILTER (WHERE report_count >= 3) AS counted FROM reported_identifier GROUP BY 1 ORDER BY 1"
        ),
        "사례": "SELECT (SELECT count(*) FROM scam_case), (SELECT count(*) FROM case_chunk)",
    }
    with pool.connection() as conn:
        return {name: conn.execute(sql).fetchall() for name, sql in queries.items()}


def list_feedback(pool: ConnectionPool, status: str = "pending", limit: int = 20) -> list[FeedbackRow]:
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id, kind, target, coalesce(masked_excerpt, ''), status, to_char(created_at, 'YYYY-MM-DD HH24:MI') "
            "FROM feedback WHERE status = %s ORDER BY created_at LIMIT %s",
            (status, limit),
        ).fetchall()
    return [FeedbackRow(*r) for r in rows]


def review_feedback(
    pool: ConnectionPool, feedback_id: int, accept: bool, label: str | None = None, out: Path = REPORTED_FILE
) -> FeedbackRow:
    """승인한 텍스트 신고는 평가셋 파일에 한 줄 추가함. 미탐 승인에는 사기 유형 라벨이 필요함"""
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT id, kind, target, coalesce(masked_excerpt, ''), status, to_char(created_at, 'YYYY-MM-DD HH24:MI') "
            "FROM feedback WHERE id = %s",
            (feedback_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"신고 {feedback_id}번이 없습니다")
        fb = FeedbackRow(*row)
        if accept and fb.target == "text":
            if fb.kind == "false_positive":
                label = "normal"
            elif label not in SCAM_LABELS:
                raise ValueError(f"미탐 신고를 승인하려면 --label {'|'.join(SCAM_LABELS)} 중 하나가 필요합니다")
            append_example(out, label, fb.excerpt)
        conn.execute(
            "UPDATE feedback SET status = %s WHERE id = %s", ("accepted" if accept else "rejected", feedback_id)
        )
    return fb


def append_example(path: Path, label: str, text: str) -> None:
    line = " ".join(text.split())  # 탭·줄바꿈이 있으면 TSV가 깨짐
    if not line:
        return
    if not path.exists():
        path.write_text("# 사용자 신고에서 승인한 메시지 (마스킹됨). 형식: 라벨<TAB>본문\n", encoding="utf-8")
    existing = path.read_text(encoding="utf-8")
    if f"\t{line}\n" in existing:
        return
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{label}\t{line}\n")


def verify_identifier(pool: ConnectionPool, kind: str, number: str, verified: bool = True) -> str:
    value_hash = hash_identifier(number)
    with pool.connection() as conn:
        conn.execute(
            "INSERT INTO reported_identifier (kind, value_hash, report_count, verified) VALUES (%s, %s, 0, %s) "
            "ON CONFLICT (kind, value_hash) DO UPDATE SET verified = EXCLUDED.verified",
            (kind, value_hash, verified),
        )
    return value_hash


def blocklist_add(pool: ConnectionPool, url: str) -> None:
    PostgresBlocklistStore(pool).upsert([Entry(url=url, source="manual")])


def blocklist_remove(pool: ConnectionPool, url: str) -> int:
    with pool.connection() as conn:
        return conn.execute("DELETE FROM blocklist_url WHERE url_hash = %s", (url_hash(url),)).rowcount


def main(argv: list[str] | None = None) -> None:
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats", help="블랙리스트·신고·사례 수")

    fb = sub.add_parser("feedback", help="오탐·미탐 신고 검토").add_subparsers(dest="action", required=True)
    fb_list = fb.add_parser("list")
    fb_list.add_argument("--status", choices=["pending", "accepted", "rejected"], default="pending")
    fb_list.add_argument("--limit", type=int, default=20)
    for name in ("accept", "reject"):
        p = fb.add_parser(name)
        p.add_argument("id", type=int)
        if name == "accept":
            p.add_argument("--label", choices=SCAM_LABELS, help="미탐 신고의 사기 유형")

    ident = sub.add_parser("identifier", help="번호·계좌 확인 처리").add_subparsers(dest="action", required=True)
    for name in ("verify", "unverify"):
        p = ident.add_parser(name)
        p.add_argument("number", help="전화번호 또는 계좌번호 (이 컴퓨터에서 해시로 바꿔 보낸다)")
        p.add_argument("--kind", choices=["phone", "account"], required=True)

    bl = sub.add_parser("blocklist", help="위험 URL 수동 등록").add_subparsers(dest="action", required=True)
    for name in ("add", "remove"):
        bl.add_parser(name).add_argument("url")

    args = parser.parse_args(argv)
    pool = open_pool(get_settings().database_url, "admin")
    if pool is None:
        sys.exit("DB에 연결하지 못했습니다 (docker compose up -d db)")
    try:
        run(pool, args)
    except ValueError as e:
        sys.exit(str(e))
    finally:
        pool.close()


def run(pool: ConnectionPool, args: argparse.Namespace) -> None:
    if args.cmd == "stats":
        for name, rows in stats(pool).items():
            print(f"[{name}]")
            for r in rows or [("(없음)",)]:
                print("  " + "  ".join(str(v) for v in r))
    elif args.cmd == "feedback" and args.action == "list":
        for f in list_feedback(pool, args.status, args.limit):
            print(f"#{f.id} {f.created_at} {f.kind} {f.target} | {f.excerpt}")
    elif args.cmd == "feedback":
        fb = review_feedback(pool, args.id, args.action == "accept", getattr(args, "label", None))
        print(f"#{fb.id} {'승인' if args.action == 'accept' else '반려'}")
    elif args.cmd == "identifier":
        value_hash = verify_identifier(pool, args.kind, args.number, args.action == "verify")
        print(f"{args.kind} {value_hash[:12]}… {'확인됨' if args.action == 'verify' else '확인 해제'}")
    elif args.cmd == "blocklist" and args.action == "add":
        blocklist_add(pool, args.url)
        print("등록했습니다 (source=manual)")
    elif args.cmd == "blocklist":
        print(f"{blocklist_remove(pool, args.url)}건 삭제")


if __name__ == "__main__":
    main()
