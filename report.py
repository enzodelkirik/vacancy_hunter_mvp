from __future__ import annotations

import re
from collections import Counter
from html import unescape
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from config import SCORING_VERSION, Settings


HANDLED_STATUSES = {"applied", "rejected", "skip", "hold"}
VALID_STATUSES = {"new", "applied", "rejected", "skip", "hold"}

_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")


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
    return re.sub(r"\s+", " ", str(raw_area)).strip()


def _extract_city(raw_area: str) -> str:
    cleaned = _clean_area(raw_area)
    if not cleaned:
        return ""
    city = cleaned.split(",", 1)[0].strip()
    return re.sub(r"^(?:г\.|город|пгт|пос\.|посёлок)\s+", "", city, flags=re.IGNORECASE).strip()


def _strip_text(raw: Any) -> str:
    if raw is None:
        return ""
    unescaped = unescape(_TAG_RE.sub(" ", str(raw)))
    lines = [_MULTI_SPACE_RE.sub(" ", ln).strip() for ln in unescaped.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _normalize_status(raw_status: Any) -> str:
    st = str(raw_status or "new").strip().lower()
    return st if st in VALID_STATUSES else "new"


def _score_val(v: dict[str, Any]) -> float:
    for key in ("total_score", "best_score", "score"):
        val = v.get(key)
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str) and val.strip():
            try:
                return float(val.strip().replace(",", "."))
            except ValueError:
                pass
    return 0.0


def _cfg_float(obj: Any, key: str, default: float) -> float:
    try:
        val = obj[key] if isinstance(obj, dict) else getattr(obj, key, default)
        return float(val)
    except Exception:
        return default


def _cfg_str(obj: Any, key: str, default: str) -> str:
    try:
        val = obj[key] if isinstance(obj, dict) else getattr(obj, key, default)
        return str(val) if val else default
    except Exception:
        return default


def _format_meta_line(v: dict[str, Any]) -> str:
    city = _strip_text(v.get("city") or "") or _extract_city(_strip_text(v.get("area") or "")) or "город не указан"
    fmt = _strip_text(v.get("work_format") or "")
    exp = _strip_text(v.get("experience_norm") or v.get("experience") or "")
    decree = bool(v.get("is_decree")) or ("[декрет]" in str(v.get("reasons") or v.get("matched_keywords") or ""))

    parts = [city]
    if fmt:
        parts.append(f"формат: {fmt}")
    if exp:
        parts.append(f"опыт: {exp}")
    if decree:
        parts.append("[декрет]")
    return " · ".join(parts)


class ReportGenerator:
    def __init__(self, settings: Settings):
        self.settings = settings

    @staticmethod
    def _build_row(v: dict[str, Any]) -> list[Any]:
        vid = _strip_text(v.get("vacancy_id") or "")
        salary_str = _strip_text(v.get("salary") or "") or "[з/п не указана]"
        return [
            round(_score_val(v), 2),
            _strip_text(v.get("priority") or "low"),
            _normalize_status(v.get("status")),
            _strip_text(v.get("title") or ""),
            _strip_text(v.get("company") or ""),
            salary_str,
            _clean_area(_strip_text(v.get("area") or "")),
            _format_meta_line(v),
            _strip_text(v.get("recommended_resume") or v.get("best_profile_name") or ""),
            _strip_text(v.get("reasons") or v.get("matched_keywords") or ""),
            _clean_url(v.get("url") or "", vid),
            vid,
        ]

    @staticmethod
    def _style_sheet(ws: Any, headers: list[str]) -> None:
        header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)
        ws.freeze_panes = "A2"

        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(vertical="center", wrap_text=True)

        col_widths = {
            1: 10,
            2: 12,
            3: 12,
            4: 38,
            5: 28,
            6: 24,
            7: 26,
            8: 30,
            9: 34,
            10: 60,
            11: 36,
            12: 14,
        }
        for col_idx, width in col_widths.items():
            col_letter = ws.cell(row=1, column=col_idx).column_letter
            ws.column_dimensions[col_letter].width = width

        for row_idx in range(2, ws.max_row + 1):
            for col_idx in range(1, len(headers) + 1):
                c = ws.cell(row=row_idx, column=col_idx)
                c.alignment = Alignment(vertical="top", wrap_text=(col_idx in (4, 5, 7, 8, 9, 10)))

    def export_excel(self, vacancies: list[dict[str, Any]], output_path: str | Path | None = None) -> Path:
        excel_default = _cfg_str(self.settings.paths, "excel_path", "output/vacancies_mvp.xlsx")
        target = Path(output_path or excel_default)
        target.parent.mkdir(parents=True, exist_ok=True)

        min_export = _cfg_float(self.settings.scoring, "min_score_to_export", 45.0)

        headers = [
            "Баллы",
            "Приоритет",
            "Статус",
            "Вакансия",
            "Компания",
            "Зарплата",
            "Локация",
            "Город / формат / опыт",
            "Рекомендуемое резюме",
            "Причины / маркеры",
            "Ссылка",
            "ID",
        ]

        wb = Workbook()
        ws = wb.active
        ws.title = "Top Vacancies"
        ws.append(headers)

        active_passed = [
            v
            for v in vacancies
            if _normalize_status(v.get("status")) not in HANDLED_STATUSES and _score_val(v) >= min_export
        ]
        active_passed.sort(key=_score_val, reverse=True)

        for v in active_passed:
            ws.append(self._build_row(v))
        self._style_sheet(ws, headers)

        ws_handled = wb.create_sheet(title="Handled")
        ws_handled.append(headers)

        handled = [v for v in vacancies if _normalize_status(v.get("status")) in HANDLED_STATUSES]
        handled.sort(key=_score_val, reverse=True)

        for v in handled:
            ws_handled.append(self._build_row(v))
        self._style_sheet(ws_handled, headers)

        wb.save(target)
        return target

    def export_markdown(self, vacancies: list[dict[str, Any]], output_path: str | Path | None = None) -> Path:
        report_default = _cfg_str(self.settings.paths, "report_path", "output/report_mvp.md")
        target = Path(output_path or report_default)
        target.parent.mkdir(parents=True, exist_ok=True)

        min_export = _cfg_float(self.settings.scoring, "min_score_to_export", 45.0)
        version = str(self.settings.scoring_version or SCORING_VERSION)

        active_new = [v for v in vacancies if _normalize_status(v.get("status")) not in HANDLED_STATUSES]
        handled = [v for v in vacancies if _normalize_status(v.get("status")) in HANDLED_STATUSES]

        passed_new = [v for v in active_new if _score_val(v) >= min_export]
        passed_new.sort(key=_score_val, reverse=True)

        below_new = [v for v in active_new if _score_val(v) < min_export]
        below_new.sort(key=_score_val)

        profile_counts: Counter[str] = Counter()
        for v in passed_new:
            pname = str(v.get("recommended_resume") or v.get("best_profile_name") or "Без профиля")
            profile_counts[pname] += 1

        prio_counts = Counter(str(v.get("priority") or "low").lower() for v in active_new)
        status_counts = Counter(_normalize_status(v.get("status")) for v in vacancies)
        with_desc = sum(1 for v in vacancies if str(v.get("raw_text") or "").strip())

        lines: list[str] = [
            "# Отчёт по поиску вакансий (Vacancy Hunter MVP)",
            "",
            f"- **Версия правил скоринга:** `{version}`",
            f"- **Порог выгрузки в Excel (`min_score_to_export`):** `{min_export:g}`",
            f"- **Всего вакансий в базе:** `{len(vacancies)}` (новых к разбору: `{len(active_new)}`, разобрано/отработано: `{len(handled)}`)",
            f"- **С загруженным описанием:** `{with_desc}`",
            f"- **Новых вакансий прошли порог выгрузки:** `{len(passed_new)}`",
            f"- **Новых вакансий ниже порога:** `{len(below_new)}`",
            "",
            "## Распределение новых вакансий по 5 резюме (прошедших порог)",
            "",
        ]

        if self.settings.profiles:
            for p in self.settings.profiles:
                pname = str(p.get("name") or p.get("title") or f"Профиль {p.get('id')}")
                lines.append(f"- **{pname}:** {profile_counts.get(pname, 0)}")
        else:
            for pname, cnt in profile_counts.most_common():
                lines.append(f"- **{pname}:** {cnt}")

        lines.extend(
            [
                "",
                "## Распределение по приоритетам (новые к разбору)",
                "",
                f"- **high:** {prio_counts.get('high', 0)}",
                f"- **medium:** {prio_counts.get('medium', 0)}",
                f"- **low:** {prio_counts.get('low', 0)}",
                "",
                "## Распределение по статусам (вся база)",
                "",
                f"- **new:** {status_counts.get('new', 0)}",
                f"- **applied:** {status_counts.get('applied', 0)}",
                f"- **rejected:** {status_counts.get('rejected', 0)}",
                f"- **skip:** {status_counts.get('skip', 0)}",
                f"- **hold:** {status_counts.get('hold', 0)}",
                "",
                "## Топ новых вакансий для рассмотрения",
                "",
            ]
        )

        if not passed_new:
            lines.append("_Новых вакансий с баллом выше порога пока нет._")
            lines.append("")
        else:
            for v in passed_new[:30]:
                vid = _strip_text(v.get("vacancy_id") or "")
                sc = _score_val(v)
                title = _strip_text(v.get("title") or "Без названия")
                company = _strip_text(v.get("company") or "Компания не указана")
                salary = _strip_text(v.get("salary") or "") or "[з/п не указана]"
                meta_info = _format_meta_line(v)
                resume = _strip_text(v.get("recommended_resume") or v.get("best_profile_name") or "")
                reasons = _strip_text(v.get("reasons") or v.get("matched_keywords") or "")
                url = _clean_url(v.get("url") or "", vid)
                lines.append(
                    f"- **[{sc:g} б.] {title}** — *{company}* ({salary} · {meta_info}) | Резюме: `{resume}` | [hh.ru #{vid}]({url})"
                )
                if reasons:
                    lines.append(f"  - Причины: {reasons}")
            lines.append("")

        if handled:
            handled.sort(key=_score_val, reverse=True)
            lines.extend(
                [
                    "## Разобранные / отработанные позиции (скрыты из основного топа)",
                    "",
                ]
            )
            for v in handled[:30]:
                vid = _strip_text(v.get("vacancy_id") or "")
                sc = _score_val(v)
                st = _normalize_status(v.get("status"))
                title = _strip_text(v.get("title") or "Без названия")
                company = _strip_text(v.get("company") or "Компания не указана")
                meta_info = _format_meta_line(v)
                url = _clean_url(v.get("url") or "", vid)
                lines.append(f"- `[{st}]` **[{sc:g} б.] {title}** — *{company}* ({meta_info}) | [hh.ru #{vid}]({url})")
            lines.append("")

        lines.extend(
            [
                "## Примеры вакансий ниже порога (для калибровки правил)",
                "",
            ]
        )
        for v in below_new[:15]:
            vid = _strip_text(v.get("vacancy_id") or "")
            sc = _score_val(v)
            title = _strip_text(v.get("title") or "Без названия")
            reasons = _strip_text(v.get("reasons") or v.get("matched_keywords") or "")
            url = _clean_url(v.get("url") or "", vid)
            lines.append(f"- **[{sc:g} б.] {title}** — [hh.ru #{vid}]({url})")
            if reasons:
                lines.append(f"  - Причины: {reasons}")

        target.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
        return target