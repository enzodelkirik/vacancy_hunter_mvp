from __future__ import annotations

import re
from collections import Counter
from html import unescape
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from config import SCORING_VERSION, Settings


_TAG_RE = re.compile(r"<[^>]+>")
_ARCHIVED_RE = re.compile(r"(архив|archived|закрыт\w*|неактивн\w*)", re.IGNORECASE)
_DUTIES_START_RE = re.compile(
    r"(?:^|\n)\s*(?:основные\s+)?(?:обязанност\w*|задач\w*|задачи\s+на\s+позиции|"
    r"чем\s+предстоит\s+заниматься\??|чем\s+нужно\s+заниматься\??|"
    r"что\s+предстоит\s+делать\??|твои\s+задачи|фокус\s+задач)\s*:?\s*(?:\n|$)",
    re.IGNORECASE,
)
_REQUIREMENTS_START_RE = re.compile(
    r"(?:^|\n)\s*(?:требован\w*|требования\s+к\s+кандидат\w*|пожелан\w*|пожелания\s+к\s+кандидат\w*|"
    r"ожидани\w*|что\s+для\s+нас\s+важно\??|что\s+важно|чего\s+мы\s+жд[её]м\??|"
    r"какой\s+опыт\s+(?:нужен|важен|ждем|ждём)\??|навык\w*|кого\s+мы\s+ищем|"
    r"наш\s+кандидат|кандидат\w*\s+(?:должен|ждём|ждем))\s*:?\s*(?:\n|$)",
    re.IGNORECASE,
)
_SECTION_BOUNDARY_RE = re.compile(
    r"\n\s*(?:основные\s+)?(?:обязанност\w*|задач\w*|задачи\s+на\s+позиции|"
    r"чем\s+предстоит\s+заниматься\??|чем\s+нужно\s+заниматься\??|что\s+предстоит\s+делать\??|"
    r"твои\s+задачи|фокус\s+задач|требован\w*|требования\s+к\s+кандидат\w*|"
    r"пожелан\w*|пожелания\s+к\s+кандидат\w*|ожидани\w*|что\s+для\s+нас\s+важно\??|"
    r"что\s+важно|чего\s+мы\s+жд[её]м\??|какой\s+опыт\s+(?:нужен|важен|ждем|ждём)\??|"
    r"навык\w*|кого\s+мы\s+ищем|услов\w*|мы\s+предлага\w*|что\s+мы\s+предлага\w*|"
    r"будет\s+плюсом)\s*:?(?:\n|$)",
    re.IGNORECASE,
)
_NOISE_LINE_RE = re.compile(
    r"^(обратите\s+внимание|мы\s+—\s+|являемся\s+|наша\s+(?:миссия|команда)|"
    r"компания\s+(?:работает|специализируется|входит)|с\s+\d{4}\s+года|добрый\s+день|"
    r"привет[!.\s]|приветствуем\w*|наш\s+фокус\b|созда[её]м\s+продукт\w*|в\s+портфель\s+входят|"
    r"инвестиционн\w*\s+групп\w*|лидеров\s+рынка|это\s+крупнейш\w*\s+сет\w*|"
    r"помогать\s+бизнесу\s+расти|красивый\s+вид\s+из\s+окна|ит-аккредитац\w*|"
    r"отклик\w*\s+на\s+ваканси\w*|функциональные\s+обязанности\s*:?)",
    re.IGNORECASE,
)
_MULTI_SPACE_RE = re.compile(r"[ \t]+")


def _is_archived_vacancy(vacancy: dict[str, Any]) -> bool:
    if bool(vacancy.get("is_archived")):
        return True
    st = str(vacancy.get("status") or "").strip()
    return bool(st and _ARCHIVED_RE.search(st))


def _clean_url(raw_url: str, vacancy_id: str) -> str:
    u = str(raw_url or "").strip()
    if u:
        return u.split("?", 1)[0]
    if vacancy_id:
        return f"https://hh.ru/vacancy/{vacancy_id}"
    return ""


def _clean_area(raw_area: str) -> str:
    if not raw_area:
        return ""
    cleaned = re.sub(r"\s*,\s*", ", ", raw_area.strip())
    return _MULTI_SPACE_RE.sub(" ", cleaned)


def _to_plain_text(vacancy: dict[str, Any]) -> str:
    raw_text = str(
        vacancy.get("raw_text")
        or vacancy.get("description")
        or vacancy.get("body")
        or ""
    ).strip()
    if not raw_text:
        return ""

    if "<" in raw_text and ">" in raw_text:
        text_with_breaks = re.sub(
            r"</?(?:li|p|br|div|h[1-6]|tr|ul|ol|dt|dd)[^>]*>",
            "\n",
            raw_text,
            flags=re.IGNORECASE,
        )
        plain = unescape(_TAG_RE.sub("", text_with_breaks))
    else:
        plain = unescape(raw_text)

    return plain.replace("\r\n", "\n").replace("\r", "\n")


def _clean_lines_from_segment(segment: str, max_items: int = 4) -> list[str]:
    items: list[str] = []
    for line in segment.splitlines():
        cleaned = re.sub(r"^\s*[-•*▪▸►–—·]+\s*", "", line).strip()
        cleaned = re.sub(r"^\s*\d+[.)]\s*", "", cleaned).strip()
        cleaned = re.sub(r"[;]+$", "", cleaned).strip()
        cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)

        if not cleaned or len(cleaned) < 10:
            continue
        if _NOISE_LINE_RE.search(cleaned):
            continue
        if re.fullmatch(
            r"(обязанности|основные задачи|задачи|требования|пожелания|ожидания|навыки|условия):?",
            cleaned,
            re.IGNORECASE,
        ):
            continue

        if len(cleaned) > 150:
            cleaned = cleaned[:147].rstrip() + "..."
        items.append(cleaned)
        if len(items) >= max_items:
            break

    return items


def _extract_section_items(
    plain: str,
    start_re: re.Pattern[str],
    max_items: int = 4,
    fallback_from_start: bool = False,
) -> list[str]:
    if not plain:
        return []

    start_match = start_re.search(plain)
    if not start_match:
        if not fallback_from_start:
            return []
        return _clean_lines_from_segment(plain, max_items=min(2, max_items))

    segment = plain[start_match.end():]
    stop_match = _SECTION_BOUNDARY_RE.search(segment)
    if stop_match:
        segment = segment[:stop_match.start()]

    return _clean_lines_from_segment(segment, max_items=max_items)


def _extract_duties_list(vacancy: dict[str, Any], max_items: int = 4) -> list[str]:
    plain = _to_plain_text(vacancy)
    return _extract_section_items(
        plain,
        _DUTIES_START_RE,
        max_items=max_items,
        fallback_from_start=True,
    )


def _extract_requirements_list(vacancy: dict[str, Any], max_items: int = 4) -> list[str]:
    plain = _to_plain_text(vacancy)
    return _extract_section_items(
        plain,
        _REQUIREMENTS_START_RE,
        max_items=max_items,
        fallback_from_start=False,
    )


def _format_duties_text(vacancy: dict[str, Any], max_items: int = 4) -> str:
    items = _extract_duties_list(vacancy, max_items=max_items)
    if not items:
        return "блок задач не выделен"
    return "\n".join(f"• {item}" for item in items)


def _format_requirements_text(vacancy: dict[str, Any], max_items: int = 4) -> str:
    items = _extract_requirements_list(vacancy, max_items=max_items)
    if not items:
        return "блок требований не выделен"
    return "\n".join(f"• {item}" for item in items)


class ReportGenerator:
    def __init__(self, settings: Settings):
        self.settings = settings

    def export_excel(self, vacancies: list[dict[str, Any]]) -> Path:
        out_path = Path(self.settings.paths.excel_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        threshold = self.settings.scoring.min_score_to_export
        filtered = [
            v
            for v in vacancies
            if not _is_archived_vacancy(v) and float(v.get("total_score") or 0) >= threshold
        ]
        filtered.sort(
            key=lambda v: (
                float(v.get("total_score") or 0),
                str(v.get("updated_at") or ""),
            ),
            reverse=True,
        )

        wb = Workbook()

        ws = wb.active
        ws.title = "Vacancies"

        headers = [
            "Балл",
            "Резюме",
            "Вакансия / Компания",
            "Зарплата",
            "Город",
            "Ссылка",
            "Обязанности",
            "Требования",
            "Обоснование",
        ]

        header_fill = PatternFill(
            start_color="1F4E78", end_color="1F4E78", fill_type="solid"
        )
        header_font = Font(color="FFFFFF", bold=True, size=10)
        link_font = Font(color="0563C1", underline="single", size=10)

        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        for row_idx, v in enumerate(filtered, start=2):
            vid = str(v.get("vacancy_id") or "")
            clean_url = _clean_url(str(v.get("url") or ""), vid)
            title = str(v.get("title") or "Без названия").strip()
            company = str(v.get("company") or "").strip()
            role_label = f"{title}\n({company})" if company else title
            duties_str = _format_duties_text(v, max_items=4)
            req_str = _format_requirements_text(v, max_items=4)
            reasons_str = str(v.get("matched_keywords") or "")
            area_clean = _clean_area(str(v.get("area") or ""))

            score_val = round(float(v.get("total_score") or 0), 1)
            link_cell_val = (
                f'=HYPERLINK("{clean_url}", "hh.ru #{vid or "link"}")'
                if clean_url
                else "—"
            )

            ws.append(
                [
                    score_val,
                    str(
                        v.get("recommended_resume_title")
                        or v.get("recommended_resume")
                        or ""
                    ),
                    role_label,
                    str(v.get("salary") or "не указана"),
                    area_clean,
                    link_cell_val,
                    duties_str,
                    req_str,
                    reasons_str,
                ]
            )

            ws.cell(row=row_idx, column=1).alignment = Alignment(horizontal="center", vertical="top")
            ws.cell(row=row_idx, column=2).alignment = Alignment(vertical="top", wrap_text=True)
            ws.cell(row=row_idx, column=3).alignment = Alignment(vertical="top", wrap_text=True)
            ws.cell(row=row_idx, column=4).alignment = Alignment(vertical="top", wrap_text=True)
            ws.cell(row=row_idx, column=5).alignment = Alignment(vertical="top", wrap_text=True)

            link_cell = ws.cell(row=row_idx, column=6)
            link_cell.alignment = Alignment(horizontal="center", vertical="top")
            if clean_url:
                link_cell.font = link_font

            ws.cell(row=row_idx, column=7).alignment = Alignment(vertical="top", wrap_text=True)
            ws.cell(row=row_idx, column=8).alignment = Alignment(vertical="top", wrap_text=True)
            ws.cell(row=row_idx, column=9).alignment = Alignment(vertical="top", wrap_text=True)

            line_count = max(
                len(role_label.splitlines()),
                len(duties_str.splitlines()),
                len(req_str.splitlines()),
                2,
            )
            ws.row_dimensions[row_idx].height = min(140, max(28, line_count * 15 + 6))

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:I{max(1, len(filtered) + 1)}"

        column_widths = {
            "A": 8,
            "B": 32,
            "C": 34,
            "D": 22,
            "E": 18,
            "F": 16,
            "G": 52,
            "H": 52,
            "I": 42,
        }
        for col_letter, width in column_widths.items():
            ws.column_dimensions[col_letter].width = width

        ws_details = wb.create_sheet(title="Details")
        profile_codes = [p.code for p in self.settings.profiles]
        detail_headers = [
            "ID",
            "Балл",
            "Приоритет",
            "Статус",
            "Рекомендуемое резюме",
            "Название вакансии",
            "Компания",
            "Зарплата",
            "Локация",
            "Опыт",
            "Формат / График",
            *[f"Балл: {code}" for code in profile_codes],
            "URL",
            "Версия правил",
        ]
        ws_details.append(detail_headers)
        for col_idx in range(1, len(detail_headers) + 1):
            c = ws_details.cell(row=1, column=col_idx)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(vertical="center", wrap_text=True)

        for v in filtered:
            scores_map = v.get("profile_scores") or {}
            if not isinstance(scores_map, dict):
                scores_map = {}

            schedule_or_emp = " / ".join(
                part
                for part in (
                    str(v.get("schedule") or "").strip(),
                    str(v.get("employment") or "").strip(),
                )
                if part
            )
            vid = str(v.get("vacancy_id") or "")
            clean_url = _clean_url(str(v.get("url") or ""), vid)

            ws_details.append(
                [
                    vid,
                    round(float(v.get("total_score") or 0), 2),
                    str(v.get("priority") or ""),
                    str(v.get("status") or "new"),
                    str(
                        v.get("recommended_resume_title")
                        or v.get("recommended_resume")
                        or ""
                    ),
                    str(v.get("title") or ""),
                    str(v.get("company") or ""),
                    str(v.get("salary") or ""),
                    _clean_area(str(v.get("area") or "")),
                    str(v.get("experience") or ""),
                    schedule_or_emp,
                    *[round(float(scores_map.get(code) or 0), 2) for code in profile_codes],
                    clean_url,
                    str(v.get("scoring_version") or SCORING_VERSION),
                ]
            )

        ws_details.freeze_panes = "A2"
        wb.save(out_path)
        return out_path

    def export_markdown(self, vacancies: list[dict[str, Any]]) -> Path:
        report_path = Path(self.settings.paths.report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)

        active_vacancies = [v for v in vacancies if not _is_archived_vacancy(v)]
        archived_count = len(vacancies) - len(active_vacancies)

        threshold = self.settings.scoring.min_score_to_export
        total_count = len(active_vacancies)
        with_desc_count = sum(
            1 for v in active_vacancies if str(v.get("raw_text") or v.get("description") or "").strip()
        )
        passed_count = sum(
            1 for v in active_vacancies if float(v.get("total_score") or 0) >= threshold
        )
        below_count = total_count - passed_count

        resume_counter = Counter(
            str(v.get("recommended_resume_title") or v.get("recommended_resume") or "не определено")
            for v in active_vacancies
            if float(v.get("total_score") or 0) >= threshold
        )
        priority_counter = Counter(
            str(v.get("priority") or "low") for v in active_vacancies
        )
        status_counter = Counter(
            str(v.get("status") or "new") for v in active_vacancies
        )

        sorted_vacancies = sorted(
            active_vacancies,
            key=lambda v: float(v.get("total_score") or 0),
            reverse=True,
        )
        top_vacancies = [
            v for v in sorted_vacancies if float(v.get("total_score") or 0) >= threshold
        ][:20]
        below_sample = [
            v for v in reversed(sorted_vacancies) if float(v.get("total_score") or 0) < threshold
        ][:15]

        lines: list[str] = [
            "# Отчёт по поиску вакансий (Vacancy Hunter MVP)",
            "",
            f"- **Версия правил скоринга:** `{SCORING_VERSION}`",
            f"- **Порог выгрузки в Excel (`min_score_to_export`):** `{threshold}`",
            f"- **Активных вакансий в базе:** `{total_count}` (исключено архивных: `{archived_count}`)",
            f"- **С загруженным описанием:** `{with_desc_count}`",
            f"- **Прошли порог выгрузки:** `{passed_count}`",
            f"- **Ниже порога:** `{below_count}`",
            "",
            "## Распределение прошедших порог по 5 резюме",
            "",
        ]

        for profile in self.settings.profiles:
            cnt = resume_counter.get(profile.title, 0)
            lines.append(f"- **{profile.title}:** {cnt}")

        lines.extend(
            [
                "",
                "## Распределение по приоритетам (активная база)",
                "",
                f"- **high:** {priority_counter.get('high', 0)}",
                f"- **medium:** {priority_counter.get('medium', 0)}",
                f"- **low:** {priority_counter.get('low', 0)}",
                "",
                "## Распределение по статусам (активная база)",
                "",
            ]
        )

        for st, cnt in sorted(status_counter.items()):
            lines.append(f"- **{st}:** {cnt}")

        lines.extend(
            [
                "",
                "## Топ вакансий для рассмотрения",
                "",
            ]
        )

        if not top_vacancies:
            lines.append("Подходящих вакансий выше порога пока нет.")
        else:
            for item in top_vacancies:
                vid = str(item.get("vacancy_id") or "")
                title = str(item.get("title") or "Без названия").strip()
                company = str(item.get("company") or "Компания не указана").strip()
                salary = str(item.get("salary") or "з/п не указана").strip()
                area = _clean_area(str(item.get("area") or ""))
                score = round(float(item.get("total_score") or 0), 1)
                rec = str(
                    item.get("recommended_resume_title")
                    or item.get("recommended_resume")
                    or ""
                )
                clean_url = _clean_url(str(item.get("url") or ""), vid)
                link_label = f"hh.ru #{vid}" if vid else "hh.ru"
                link_md = f"[{link_label}]({clean_url})" if clean_url else link_label
                loc_part = f" · {area}" if area else ""
                reasons = str(item.get("matched_keywords") or "")
                duties = _extract_duties_list(item, max_items=3)
                requirements = _extract_requirements_list(item, max_items=3)

                lines.append(
                    f"- **[{score:g} б.] {title}** — *{company}* ({salary}{loc_part}) | "
                    f"Резюме: `{rec}` | {link_md}"
                )
                if duties:
                    lines.append(f"  - Обязанности: {'; '.join(duties)}")
                if requirements:
                    lines.append(f"  - Требования: {'; '.join(requirements)}")
                if reasons:
                    lines.append(f"  - Причины: {reasons}")

        lines.extend(
            [
                "",
                "## Примеры вакансий ниже порога (для калибровки правил)",
                "",
            ]
        )

        if not below_sample:
            lines.append("Вакансий ниже порога нет.")
        else:
            for item in below_sample:
                vid = str(item.get("vacancy_id") or "")
                title = str(item.get("title") or "Без названия").strip()
                score = round(float(item.get("total_score") or 0), 1)
                clean_url = _clean_url(str(item.get("url") or ""), vid)
                link_label = f"hh.ru #{vid}" if vid else "hh.ru"
                link_md = f"[{link_label}]({clean_url})" if clean_url else link_label
                reasons = str(item.get("matched_keywords") or "")
                lines.append(f"- **[{score:g} б.] {title}** — {link_md}")
                if reasons:
                    lines.append(f"  - Причины: {reasons}")

        report_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
        return report_path