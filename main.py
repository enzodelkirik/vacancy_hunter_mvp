from __future__ import annotations

import argparse
import logging
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from config import Settings
from database import VacancyDatabase
from hh_search import HHSearcher
from report import ReportGenerator
from scoring import VacancyScorer


def setup_logging(log_dir: str | Path = "logs", command: str = "run") -> Path:
    target_dir = Path(log_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = target_dir / f"{command}_{stamp}.log"

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)

    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)

    root_logger.addHandler(stream_handler)
    root_logger.addHandler(file_handler)
    return log_path


def _extract_reason_tags(reasons_text: str) -> list[str]:
    if not reasons_text:
        return []
    tags: list[str] = []
    for part in reasons_text.split(";"):
        item = part.strip()
        if not item:
            continue
        if item.startswith(("стоп ", "ниже ", "размытая ", "профиль:")):
            tag = re.sub(r"\s*\([^)]*\)$", "", item).strip()
            if not tag.startswith("профиль:"):
                tags.append(tag)
    return tags


def _log_summary(
    command: str,
    started_monotonic: float,
    search_elapsed: float,
    load_elapsed: float,
    score_elapsed: float,
    search_stats: dict[str, Any],
    scored_items: list[dict[str, Any]],
    min_export_score: float,
    log_path: Path,
) -> None:
    total_elapsed = time.monotonic() - started_monotonic
    prio_counts = Counter(str(item.get("priority") or "low").lower() for item in scored_items)
    exported_count = sum(
        1
        for item in scored_items
        if float(item.get("total_score", item.get("score", 0.0)) or 0.0) >= min_export_score
    )
    reason_counter: Counter[str] = Counter()
    for item in scored_items:
        for tag in _extract_reason_tags(str(item.get("reasons") or item.get("matched_keywords") or "")):
            reason_counter[tag] += 1

    logging.info("=" * 72)
    logging.info("АВТОСВОДКА ПРОГОНА (%s) | Лог: %s", command, log_path)
    logging.info(
        "Время: всего %.1f сек (поиск: %.1f сек | карточки: %.1f сек | скоринг/отчёт: %.1f сек)",
        total_elapsed,
        search_elapsed,
        load_elapsed,
        score_elapsed,
    )
    if search_stats:
        logging.info(
            "Отбор карточек: уникальных=%s | отсеяно по заголовку=%s | пропущено из БД=%s | загружено=%s",
            search_stats.get("unique_total", 0),
            search_stats.get("title_excluded", 0),
            search_stats.get("skipped_existing", 0),
            search_stats.get("loaded_count", 0),
        )
    logging.info(
        "Скоринг (%s): всего=%s | high=%s | medium=%s | low=%s | прошло порог >=%g: %s",
        len(scored_items),
        len(scored_items),
        prio_counts.get("high", 0),
        prio_counts.get("medium", 0),
        prio_counts.get("low", 0),
        min_export_score,
        exported_count,
    )
    if reason_counter:
        top_tags = ", ".join(f"{k} ({v})" for k, v in reason_counter.most_common(6))
        logging.info("Частые штрафы/маркеры: %s", top_tags)
    logging.info("=" * 72)


def run_search(settings: Settings, log_path: Path) -> None:
    t0 = time.monotonic()
    db = VacancyDatabase(settings.paths.db_path)
    searcher = HHSearcher(settings)
    scorer = VacancyScorer(settings)
    reporter = ReportGenerator(settings)

    existing_ids = db.get_existing_ids_with_details()
    t_search_start = time.monotonic()
    found_vacancies, search_stats = searcher.search_all_with_stats(skip_ids=existing_ids)
    search_elapsed = time.monotonic() - t_search_start
    load_elapsed = float(search_stats.get("load_elapsed", 0.0))

    t_score_start = time.monotonic()
    saved_count = 0
    batch_scored: list[dict[str, Any]] = []
    for vacancy in found_vacancies:
        score_data = scorer.score(vacancy)
        merged = {**vacancy, **score_data}
        db.upsert_vacancy(merged)
        batch_scored.append(merged)
        saved_count += 1

    logging.info("Сохранено/обновлено вакансий в БД: %s", saved_count)

    all_vacancies = db.get_all_vacancies()
    excel_path = reporter.export_excel(all_vacancies)
    report_path = reporter.export_markdown(all_vacancies)
    score_elapsed = time.monotonic() - t_score_start

    logging.info("Excel-выгрузка обновлена: %s", excel_path)
    logging.info("Markdown-отчёт обновлён: %s", report_path)

    _log_summary(
        command="search",
        started_monotonic=t0,
        search_elapsed=search_elapsed,
        load_elapsed=load_elapsed,
        score_elapsed=score_elapsed,
        search_stats=search_stats,
        scored_items=batch_scored or all_vacancies,
        min_export_score=float(settings.scoring.get("min_score_to_export", 20)),
        log_path=log_path,
    )


def run_rescore(settings: Settings, log_path: Path) -> None:
    t0 = time.monotonic()
    db = VacancyDatabase(settings.paths.db_path)
    scorer = VacancyScorer(settings)
    reporter = ReportGenerator(settings)

    all_vacancies = db.get_all_vacancies()
    if not all_vacancies:
        logging.warning("База данных пуста. Сначала выполните команду 'search'.")
        return

    t_score_start = time.monotonic()
    rescored_items: list[dict[str, Any]] = []
    for vacancy in all_vacancies:
        score_data = scorer.score(vacancy)
        db.update_score(vacancy["vacancy_id"], score_data)
        rescored_items.append({**vacancy, **score_data})

    logging.info("Пересчитано вакансий: %s", len(all_vacancies))

    updated_vacancies = db.get_all_vacancies()
    excel_path = reporter.export_excel(updated_vacancies)
    report_path = reporter.export_markdown(updated_vacancies)
    score_elapsed = time.monotonic() - t_score_start

    logging.info("Excel-выгрузка обновлена: %s", excel_path)
    logging.info("Markdown-отчёт обновлён: %s", report_path)

    _log_summary(
        command="rescore",
        started_monotonic=t0,
        search_elapsed=0.0,
        load_elapsed=0.0,
        score_elapsed=score_elapsed,
        search_stats={},
        scored_items=rescored_items,
        min_export_score=float(settings.scoring.get("min_score_to_export", 20)),
        log_path=log_path,
    )


def run_reset(settings: Settings, log_path: Path) -> None:
    targets = [
        Path(settings.paths.db_path),
        Path(settings.paths.excel_path),
        Path(settings.paths.report_path),
    ]
    for target in targets:
        if target.exists():
            target.unlink()
            logging.info("Удалён файл: %s", target)
        else:
            logging.info("Файл не найден (пропущен): %s", target)
    logging.info("Сброс завершён. Лог сохранён: %s", log_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="HH vacancy collector and scorer")
    parser.add_argument("--config", default="config.json", help="Путь к config.json")
    parser.add_argument("--log-dir", default="logs", help="Каталог для автоматических логов")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("search", help="Поиск и загрузка новых вакансий")
    subparsers.add_parser("rescore", help="Пересчёт баллов и отчётов по существующей БД")
    subparsers.add_parser("reset", help="Удаление БД и отчётов")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    log_path = setup_logging(log_dir=args.log_dir, command=args.command)
    settings = Settings.load(args.config)

    if args.command == "search":
        run_search(settings, log_path)
    elif args.command == "rescore":
        run_rescore(settings, log_path)
    elif args.command == "reset":
        run_reset(settings, log_path)


if __name__ == "__main__":
    main()