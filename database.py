from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


VALID_STATUSES = {"new", "applied", "rejected", "skip", "hold"}


def normalize_company_title_key(company: Any, title: Any) -> str:
    c = re.sub(r"\s+", " ", str(company or "").strip().lower())
    t = re.sub(r"\s+", " ", str(title or "").strip().lower())
    return f"{c}||{t}"


class VacancyDatabase:
    def __init__(self, db_path: str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vacancies (
                    vacancy_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    company TEXT DEFAULT '',
                    salary TEXT DEFAULT '',
                    salary_from INTEGER,
                    salary_to INTEGER,
                    salary_currency TEXT DEFAULT '',
                    salary_gross INTEGER,
                    area TEXT DEFAULT '',
                    experience TEXT DEFAULT '',
                    employment TEXT DEFAULT '',
                    schedule TEXT DEFAULT '',
                    published_at TEXT DEFAULT '',
                    url TEXT NOT NULL,
                    source_queries TEXT DEFAULT '[]',
                    raw_text TEXT DEFAULT '',
                    details_loaded INTEGER DEFAULT 0,
                    total_score REAL DEFAULT 0,
                    priority TEXT DEFAULT 'low',
                    recommended_resume TEXT DEFAULT '',
                    recommended_resume_title TEXT DEFAULT '',
                    profile_scores TEXT DEFAULT '{}',
                    matched_keywords TEXT DEFAULT '',
                    stopwords TEXT DEFAULT '',
                    scoring_version TEXT DEFAULT '',
                    status TEXT DEFAULT 'new',
                    date_found TEXT DEFAULT '',
                    date_reviewed TEXT DEFAULT '',
                    updated_at TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reviewed_registry (
                    registry_key TEXT PRIMARY KEY,
                    vacancy_id TEXT DEFAULT '',
                    company TEXT DEFAULT '',
                    title TEXT DEFAULT '',
                    status TEXT NOT NULL,
                    reviewed_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vacancies_score ON vacancies(total_score DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vacancies_status ON vacancies(status)")

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    @staticmethod
    def _normalize_status(status: Any) -> str:
        st = str(status or "new").strip().lower()
        return st if st in VALID_STATUSES else "new"

    def get_existing_ids_with_details(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT vacancy_id FROM vacancies WHERE raw_text != '' OR details_loaded = 1"
            ).fetchall()
        return {str(r["vacancy_id"]) for r in rows}

    def get_reviewed_company_title_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT company, title, status FROM vacancies WHERE COALESCE(status, 'new') != 'new'"
            ).fetchall()
            for r in rows:
                k = normalize_company_title_key(r["company"], r["title"])
                if k != "||":
                    mapping[k] = self._normalize_status(r["status"])

            reg_rows = conn.execute("SELECT registry_key, company, title, status FROM reviewed_registry").fetchall()
            for r in reg_rows:
                st = self._normalize_status(r["status"])
                if st != "new":
                    k = r["registry_key"] or normalize_company_title_key(r["company"], r["title"])
                    if k and k != "||":
                        mapping[k] = st
        return mapping

    def set_status(self, vacancy_id: str, status: str) -> None:
        norm = self._normalize_status(status)
        now = self._now_iso()
        reviewed = now if norm != "new" else ""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT vacancy_id, company, title FROM vacancies WHERE vacancy_id = ?",
                (str(vacancy_id),),
            ).fetchone()
            conn.execute(
                """
                UPDATE vacancies
                SET status = ?, date_reviewed = CASE WHEN ? != '' THEN ? ELSE date_reviewed END, updated_at = ?
                WHERE vacancy_id = ?
                """,
                (norm, reviewed, reviewed, now, str(vacancy_id)),
            )
            if row and norm != "new":
                key = normalize_company_title_key(row["company"], row["title"])
                if key != "||":
                    conn.execute(
                        """
                        INSERT INTO reviewed_registry (registry_key, vacancy_id, company, title, status, reviewed_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT(registry_key) DO UPDATE SET
                            vacancy_id = excluded.vacancy_id,
                            status = excluded.status,
                            reviewed_at = excluded.reviewed_at
                        """,
                        (key, str(vacancy_id), str(row["company"] or ""), str(row["title"] or ""), norm, now),
                    )

    def set_statuses_bulk(self, mapping: dict[str, str]) -> int:
        updated = 0
        for vid, st in mapping.items():
            self.set_status(str(vid), str(st))
            updated += 1
        return updated

    def upsert_vacancy(self, item: dict[str, Any]) -> None:
        vid = str(item["vacancy_id"])
        now = self._now_iso()
        source_queries = item.get("source_queries", [])
        if not isinstance(source_queries, str):
            source_queries = json.dumps(source_queries, ensure_ascii=False)

        profile_scores = item.get("profile_scores", {})
        if not isinstance(profile_scores, str):
            profile_scores = json.dumps(profile_scores, ensure_ascii=False)

        raw_text = str(item.get("raw_text") or "")
        details_loaded = 1 if raw_text.strip() else int(item.get("details_loaded") or 0)
        total_score = float(item.get("total_score", item.get("score", 0.0)) or 0.0)
        salary_gross_raw = item.get("salary_gross")
        salary_gross = 1 if salary_gross_raw is True else (0 if salary_gross_raw is False else None)

        company_str = str(item.get("company") or "")
        title_str = str(item.get("title") or "")
        ct_key = normalize_company_title_key(company_str, title_str)

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT status, date_found, date_reviewed FROM vacancies WHERE vacancy_id = ?",
                (vid,),
            ).fetchone()

            reg_row = None
            if ct_key != "||":
                reg_row = conn.execute(
                    "SELECT status FROM reviewed_registry WHERE registry_key = ?",
                    (ct_key,),
                ).fetchone()

            if existing:
                prev_status = self._normalize_status(existing["status"])
                incoming_status = self._normalize_status(item.get("status"))
                status = incoming_status if "status" in item and incoming_status != "new" else prev_status
                if status == "new" and reg_row:
                    status = self._normalize_status(reg_row["status"])
                date_found = existing["date_found"] or now
                date_reviewed = existing["date_reviewed"] or (now if status != "new" else "")
            else:
                incoming_status = self._normalize_status(item.get("status"))
                if incoming_status != "new":
                    status = incoming_status
                elif reg_row:
                    status = self._normalize_status(reg_row["status"])
                else:
                    status = "new"
                date_found = item.get("date_found") or now
                date_reviewed = item.get("date_reviewed") or (now if status != "new" else "")

            conn.execute(
                """
                INSERT INTO vacancies (
                    vacancy_id, title, company, salary, salary_from, salary_to,
                    salary_currency, salary_gross, area, experience, employment,
                    schedule, published_at, url, source_queries, raw_text,
                    details_loaded, total_score, priority, recommended_resume,
                    recommended_resume_title, profile_scores, matched_keywords,
                    stopwords, scoring_version, status, date_found, date_reviewed, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                ON CONFLICT(vacancy_id) DO UPDATE SET
                    title = excluded.title,
                    company = CASE WHEN excluded.company != '' THEN excluded.company ELSE vacancies.company END,
                    salary = CASE WHEN excluded.salary != '' THEN excluded.salary ELSE vacancies.salary END,
                    salary_from = COALESCE(excluded.salary_from, vacancies.salary_from),
                    salary_to = COALESCE(excluded.salary_to, vacancies.salary_to),
                    salary_currency = CASE WHEN excluded.salary_currency != '' THEN excluded.salary_currency ELSE vacancies.salary_currency END,
                    salary_gross = COALESCE(excluded.salary_gross, vacancies.salary_gross),
                    area = CASE WHEN excluded.area != '' THEN excluded.area ELSE vacancies.area END,
                    experience = CASE WHEN excluded.experience != '' THEN excluded.experience ELSE vacancies.experience END,
                    employment = CASE WHEN excluded.employment != '' THEN excluded.employment ELSE vacancies.employment END,
                    schedule = CASE WHEN excluded.schedule != '' THEN excluded.schedule ELSE vacancies.schedule END,
                    published_at = CASE WHEN excluded.published_at != '' THEN excluded.published_at ELSE vacancies.published_at END,
                    url = excluded.url,
                    source_queries = excluded.source_queries,
                    raw_text = CASE WHEN excluded.raw_text != '' THEN excluded.raw_text ELSE vacancies.raw_text END,
                    details_loaded = CASE WHEN excluded.details_loaded = 1 THEN 1 ELSE vacancies.details_loaded END,
                    total_score = excluded.total_score,
                    priority = excluded.priority,
                    recommended_resume = excluded.recommended_resume,
                    recommended_resume_title = excluded.recommended_resume_title,
                    profile_scores = excluded.profile_scores,
                    matched_keywords = excluded.matched_keywords,
                    stopwords = excluded.stopwords,
                    scoring_version = excluded.scoring_version,
                    status = excluded.status,
                    date_reviewed = excluded.date_reviewed,
                    updated_at = excluded.updated_at
                """,
                (
                    vid,
                    title_str,
                    company_str,
                    str(item.get("salary") or ""),
                    item.get("salary_from"),
                    item.get("salary_to"),
                    str(item.get("salary_currency") or ""),
                    salary_gross,
                    str(item.get("area") or ""),
                    str(item.get("experience") or ""),
                    str(item.get("employment") or ""),
                    str(item.get("schedule") or ""),
                    str(item.get("published_at") or ""),
                    str(item.get("url") or f"https://hh.ru/vacancy/{vid}"),
                    source_queries,
                    raw_text,
                    details_loaded,
                    total_score,
                    str(item.get("priority") or "low"),
                    str(item.get("recommended_resume") or item.get("best_profile_name") or ""),
                    str(item.get("recommended_resume_title") or item.get("best_profile_name") or ""),
                    profile_scores,
                    str(item.get("matched_keywords") or item.get("reasons") or ""),
                    str(item.get("stopwords") or ""),
                    str(item.get("scoring_version") or ""),
                    status,
                    date_found,
                    date_reviewed,
                    now,
                ),
            )

    def update_score(self, vacancy_id: str, score_data: dict[str, Any]) -> None:
        now = self._now_iso()
        profile_scores = score_data.get("profile_scores", {})
        if not isinstance(profile_scores, str):
            profile_scores = json.dumps(profile_scores, ensure_ascii=False)
        total_score = float(score_data.get("total_score", score_data.get("score", 0.0)) or 0.0)

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE vacancies
                SET total_score = ?,
                    priority = ?,
                    recommended_resume = ?,
                    recommended_resume_title = ?,
                    profile_scores = ?,
                    matched_keywords = ?,
                    scoring_version = ?,
                    updated_at = ?
                WHERE vacancy_id = ?
                """,
                (
                    total_score,
                    str(score_data.get("priority") or "low"),
                    str(score_data.get("recommended_resume") or score_data.get("best_profile_name") or ""),
                    str(score_data.get("recommended_resume_title") or score_data.get("best_profile_name") or ""),
                    profile_scores,
                    str(score_data.get("matched_keywords") or score_data.get("reasons") or ""),
                    str(score_data.get("scoring_version") or ""),
                    now,
                    str(vacancy_id),
                ),
            )

    def get_all_vacancies(self, include_handled: bool = True) -> list[dict[str, Any]]:
        query = "SELECT * FROM vacancies"
        if not include_handled:
            query += " WHERE COALESCE(status, 'new') NOT IN ('applied', 'rejected', 'skip', 'hold')"
        query += " ORDER BY total_score DESC"
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [dict(r) for r in rows]