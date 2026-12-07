from __future__ import annotations

import re
from typing import Any

from config import Settings


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")

_MOSCOW_MO_RE = re.compile(
    r"\b(москва|московск\w*\s+област\w*|зеленоград|химки|мытищ\w*|королев|королёв|"
    r"балаших\w*|люберц\w*|одинцов\w*|красногорск|подольск|домодедово|реутов|долгопрудн\w*|"
    r"раменск\w*|жуковск\w*|истра|чехов|серпухов|клин|дмитров|ногинск|электросталь|видное|ивантеевк\w*)\b",
    re.IGNORECASE,
)
_ABROAD_CIS_RE = re.compile(
    r"\b(беларусь|минск|казахстан|алматы|астана|узбекистан|ташкент|армения|ереван|"
    r"грузия|тбилиси|азербайджан|баку|кыргызстан|бишкек|молдова|кишинев|таджикистан|душанбе|"
    r"снг|оаэ|дубай|абу-даби|кипр|европ\w*|зарубеж\w*|пхукет)\b",
    re.IGNORECASE,
)
_DECREE_RE = re.compile(
    r"\b(декретн\w*\s+ставк\w*|на\s+период\s+отсутствия\s+основного\s+работника|"
    r"на\s+время\s+декрет\w*|на\s+период\s+отпуска\s+по\s+уходу)\b",
    re.IGNORECASE,
)
_MGMT_COORD_RE = re.compile(
    r"\b(операционн\w*\s+директор|\bcoo\b|исполнительн\w*\s+директор|руководител\w*\s+направлени\w*|"
    r"руководител\w*\s+проект\w*|руководител\w*\s+отдел\w*|организационн\w*\s+развити\w*|"
    r"регламент\w*|бизнес-процесс\w*|координац\w*|подрядчик\w*|управленческ\w*\s+отчетност\w*|"
    r"\bии\b|нейросет\w*|\bllm\b)\b",
    re.IGNORECASE,
)
_JUNIOR_SALES_RE = re.compile(
    r"\b(план\s+продаж\w*|активн\w*\s+продаж\w*|холодн\w*\s+звонк\w*|лидогенерац\w*)\b",
    re.IGNORECASE,
)
_EXP_1_3_RE = re.compile(
    r"\b(от\s+1\s+до\s+3|1[\s–-]+3\s*(?:лет|года)|опыт\s+работы\s+от\s+1\s+года)\b",
    re.IGNORECASE,
)
_GREEN_ZONE_RE = re.compile(
    r"\b(координац\w*|подрядчик\w*|дочерн\w*|регламент\w*|процесс\w*|kpi|кпэ|smart|"
    r"контрагент\w*|комплаенс\w*|compliance|безопасн\w*|риск\w*|аналитик\w*|"
    r"мероприят\w*|ивент\w*|event|площадк\w*|объект\w*|спорт\w*|ии|нейросет\w*)\b",
    re.IGNORECASE,
)
_VAGUE_NO_LEVERS_RE = re.compile(
    r"\b(многозадачност\w*|стрессоустойчивост\w*|любые\s+задач\w*|поручен\w*\s+руководител\w*)\b",
    re.IGNORECASE,
)
_BANK_FX_COMPLIANCE_RE = re.compile(
    r"\b(115-фз|aml|kyc|международн\w*\s+платеж\w*|валютн\w*\s+контрол\w*|банковск\w*\s+операц\w*\s+и\s+вэд)\b",
    re.IGNORECASE,
)
_SPORT_RETAIL_RE = re.compile(
    r"\b(директор\s+спортивн\w*\s+магазин\w*|спортивн\w*\s+магазин\w*)\b",
    re.IGNORECASE,
)
_RELOC_OR_TRAVEL_RE = re.compile(
    r"\b(релокац\w*|переезд\w*|командировк\w*|разъездн\w*)\b",
    re.IGNORECASE,
)


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", cleaned).strip().lower()


def _get_description_raw(vacancy: dict[str, Any]) -> str:
    for key in ("description", "raw_text", "body", "snippet_text"):
        val = vacancy.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _compile_pattern(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern.strip(), re.IGNORECASE)


def _extract_city_strict(vacancy: dict[str, Any]) -> str:
    for field in ("city", "area", "raw_area", "address"):
        val = vacancy.get(field)
        if isinstance(val, str) and val.strip():
            cleaned = _SPACE_RE.sub(" ", val.replace("\xa0", " ")).strip()
            first = re.split(r"[,;/|]", cleaned, maxsplit=1)[0].strip()
            first = re.sub(r"\s*\([^)]*\)\s*$", "", first).strip()
            first = re.sub(
                r"^(?:пос[её]лок\s+городского\s+типа|пгт|р\.?\s*п\.?|пос[её]лок|пос\.|г\.|город|д\.|деревня|с\.|село)\s+",
                "",
                first,
                flags=re.IGNORECASE,
            )
            if first:
                return first.strip(" .")
    return "не указан"


def _detect_format(schedule_raw: str, employment_raw: str, full_text: str) -> str:
    src = f"{schedule_raw} {employment_raw} {full_text}".lower()
    if re.search(r"\b(разъездн\w*|в\s+полях|полевой\s+формат)\b", src):
        return "разъездной"
    if re.search(r"\b(гибрид\w*|частично\s+удаленн\w*|частично\s+удалённ\w*)\b", src):
        return "гибрид"
    if re.search(r"\b(удаленн\w*|удалённ\w*|remote|из\s+дома)\b", src):
        return "удалёнка"
    if re.search(r"\b(офис\w*|на\s+территории\s+работодател\w*|полный\s+день)\b", src):
        return "офис"
    return ""


def _normalize_experience(exp_raw: str, full_text: str) -> str:
    src = f"{exp_raw} {full_text}".lower()
    if re.search(r"\b(более\s+6|от\s+6\s+лет|6\+\s*лет)\b", src):
        return "более 6"
    if re.search(r"\b(от\s+3\s+до\s+6|3[\s–-]+6\s*(?:лет|года))\b", src):
        return "3–6"
    if re.search(r"\b(от\s+1\s+до\s+3|1[\s–-]+3\s*(?:лет|года))\b", src):
        return "1–3"
    return _SPACE_RE.sub(" ", str(exp_raw or "")).strip()


def _zone_label(zone_code: str) -> str:
    return {
        "moscow_mo": "Москва/МО",
        "regions_rf": "Регионы РФ",
        "abroad_cis": "Зарубежье/СНГ",
    }.get(zone_code, "Регионы РФ")


def _detect_zone_code(city_label: str, currency: str) -> str:
    city_l = (city_label or "").strip().lower()
    if city_l and city_l != "не указан":
        if _MOSCOW_MO_RE.search(city_l):
            return "moscow_mo"
        if _ABROAD_CIS_RE.search(city_l) or currency.upper() in ("USD", "$", "EUR", "€"):
            return "abroad_cis"
        return "regions_rf"
    if currency.upper() in ("USD", "$", "EUR", "€"):
        return "abroad_cis"
    return "regions_rf"


def _estimate_net_salary_rub(vacancy: dict[str, Any], zone_label: str) -> tuple[float | None, str, str]:
    s_from = vacancy.get("salary_from")
    s_to = vacancy.get("salary_to")
    raw_salary = str(vacancy.get("salary") or "")
    currency = str(vacancy.get("salary_currency") or "").upper()
    gross = vacancy.get("salary_gross")

    val: float | None = None
    if isinstance(s_from, (int, float)) and isinstance(s_to, (int, float)) and s_from > 0 and s_to > 0:
        val = (float(s_from) + float(s_to)) / 2.0
    elif isinstance(s_from, (int, float)) and s_from > 0:
        val = float(s_from)
    elif isinstance(s_to, (int, float)) and s_to > 0:
        val = float(s_to)

    if val is None:
        return None, "[з/п не указана]", zone_label

    if currency in ("USD", "$") or "$" in raw_salary or "USD" in raw_salary.upper():
        val *= 95.0
    elif currency in ("EUR", "€") or "€" in raw_salary or "EUR" in raw_salary.upper():
        val *= 103.0

    if gross is True or "до вычета" in raw_salary.lower() or "gross" in raw_salary.lower():
        val *= 0.87

    return round(val, 0), f"~{int(round(val)):,} ₽ net".replace(",", " "), zone_label


def _clamp_0_100(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 1)


def score_vacancy(
    vacancy: dict[str, Any],
    config: Settings,
    stopwords: set[str] | None = None,
) -> dict[str, Any]:
    title_raw = str(vacancy.get("title") or "")
    desc_raw = _get_description_raw(vacancy)
    schedule_raw = str(vacancy.get("schedule") or "")
    employment_raw = str(vacancy.get("employment") or "")
    exp_raw = str(vacancy.get("experience") or "")

    title = _strip_html(title_raw)
    desc = _strip_html(desc_raw)
    city_label = _extract_city_strict(vacancy)
    full_text = f"{title}\n{city_label.lower()}\n{desc}".strip()

    work_format = _detect_format(schedule_raw, employment_raw, full_text)
    exp_norm = _normalize_experience(exp_raw, full_text)
    is_decree = bool(_DECREE_RE.search(full_text))

    currency = str(vacancy.get("salary_currency") or "")
    zone_code = _detect_zone_code(city_label, currency)
    zone_label = _zone_label(zone_code)
    est_net_rub, salary_label, zone_label = _estimate_net_salary_rub(vacancy, zone_label)

    search_cfg = config.search
    scoring_cfg = config.scoring

    msk_min = float(search_cfg.get("min_salary_moscow_mo", 200000))
    reg_min = float(search_cfg.get("min_salary_regions_rf", 350000))
    cis_min = float(search_cfg.get("min_salary_cis", 500000))

    common_bonus = 0.0
    common_penalty = 0.0
    meta_parts: list[str] = [f"город: {city_label}", f"зона: {zone_label}"]
    if work_format:
        meta_parts.append(f"формат: {work_format}")
    if exp_norm:
        meta_parts.append(f"опыт: {exp_norm}")
    if is_decree:
        meta_parts.append("[декрет]")

    dup_count = int(vacancy.get("duplicate_count") or 0)
    if dup_count > 0:
        meta_parts.append(f"[дублей: {dup_count}]")

    reasons: list[str] = [*meta_parts, f"з/п: {salary_label}"]

    if est_net_rub is not None:
        if zone_code == "moscow_mo":
            if est_net_rub >= msk_min:
                common_bonus += 15.0
                reasons.append(f"з/п проходит порог Москва/МО {int(msk_min):,} ₽ net (+15)".replace(",", " "))
            else:
                msk_pen = float(scoring_cfg.get("moscow_below_threshold_penalty", 14.0))
                common_penalty += msk_pen
                reasons.append(f"з/п ниже порога Москва/МО {int(msk_min):,} ₽ net (-{msk_pen:g})".replace(",", " "))
        elif zone_code == "regions_rf":
            if est_net_rub >= reg_min:
                common_bonus += 15.0
                reasons.append(f"з/п проходит порог Регионы РФ {int(reg_min):,} ₽ net (+15)".replace(",", " "))
            else:
                reg_pen = float(scoring_cfg.get("region_below_threshold_penalty", 28.0))
                common_penalty += reg_pen
                reasons.append(f"з/п ниже порога Регионы РФ {int(reg_min):,} ₽ net (-{reg_pen:g})".replace(",", " "))
        else:
            if est_net_rub >= cis_min:
                common_bonus += 15.0
                reasons.append(f"з/п проходит порог Зарубежье/СНГ {int(cis_min):,} ₽ net (+15)".replace(",", " "))
            else:
                cis_pen = float(scoring_cfg.get("cis_below_threshold_penalty", 20.0))
                common_penalty += cis_pen
                reasons.append(f"з/п ниже порога Зарубежье/СНГ {int(cis_min):,} ₽ net (-{cis_pen:g})".replace(",", " "))
    else:
        no_sal_pen = float(scoring_cfg.get("missing_salary_penalty", 8.0))
        common_penalty += no_sal_pen
        reasons.append(f"[з/п не указана] (-{no_sal_pen:g})")

    if zone_code == "regions_rf":
        has_remote_or_terms = (work_format == "удалёнка") or bool(_RELOC_OR_TRAVEL_RE.search(full_text))
        if not has_remote_or_terms:
            reg_loc_pen = float(scoring_cfg.get("region_no_remote_reloc_penalty", 10.0))
            common_penalty += reg_loc_pen
            reasons.append(f"Регионы РФ без удалёнки/релокации/поездок (-{reg_loc_pen:g})")

    barrier_hits = 0
    barrier_pen = float(scoring_cfg.get("barrier_penalty", 14.0))
    for b_pat in getattr(config, "barrier_patterns", []):
        if _compile_pattern(b_pat).search(full_text):
            barrier_hits += 1
    if barrier_hits:
        total_barrier_pen = min(35.0, round(barrier_hits * barrier_pen, 1))
        common_penalty += total_barrier_pen
        reasons.append(f"[барьер] стоп-требования x{barrier_hits} (-{total_barrier_pen:g})")

    if _BANK_FX_COMPLIANCE_RE.search(full_text):
        fx_pen = float(scoring_cfg.get("bank_fx_compliance_penalty", 14.0))
        common_penalty += fx_pen
        reasons.append(f"узкий банковско-ВЭД/валютный комплаенс (-{fx_pen:g})")

    if _SPORT_RETAIL_RE.search(full_text):
        sr_pen = float(scoring_cfg.get("sport_retail_penalty", 16.0))
        common_penalty += sr_pen
        reasons.append(f"розничный спорт-ритейл (-{sr_pen:g})")

    for pat, pen in config.global_title_penalties:
        if _compile_pattern(str(pat)).search(title):
            soft_pen = min(12.0, round(abs(float(pen)) * 0.65, 1))
            common_penalty += soft_pen
            reasons.append(f"маркер [заг]: {pat} (-{soft_pen:g})")

    for pat, pen in config.global_body_penalties:
        if _compile_pattern(str(pat)).search(desc):
            soft_pen = min(10.0, round(abs(float(pen)) * 0.55, 1))
            common_penalty += soft_pen
            reasons.append(f"маркер [опис]: {pat} (-{soft_pen:g})")

    if stopwords:
        for sw in stopwords:
            sw_clean = _strip_html(sw)
            if sw_clean and sw_clean in full_text:
                common_penalty += 6.0
                reasons.append(f"стоп-слово: {sw_clean} (-6)")

    mgmt_hits = len(_MGMT_COORD_RE.findall(full_text))
    mgmt_cap = float(scoring_cfg.get("mgmt_coord_bonus_cap", 14.0))
    if mgmt_hits:
        mgmt_bonus = min(mgmt_cap, round(mgmt_hits * 1.5, 1))
        common_bonus += mgmt_bonus
        reasons.append(f"управление/координация (+{mgmt_bonus:g})")

    green_hits = len(_GREEN_ZONE_RE.findall(full_text))
    if green_hits:
        green_bonus = min(8.0, round(green_hits * 1.2, 1))
        common_bonus += green_bonus
        reasons.append(f"рычаги/процессы (+{green_bonus:g})")

    has_strong_process = bool(re.search(r"\b(регламент\w*|бизнес-процесс\w*|координац\w*|kpi|кпэ|smart)\b", full_text))
    if _JUNIOR_SALES_RE.search(full_text) and not has_strong_process:
        sales_pen = float(scoring_cfg.get("junior_sales_penalty", 12.0))
        common_penalty += sales_pen
        reasons.append(f"продажно-сбытовой уклон без процессного контура (-{sales_pen:g})")
    if _EXP_1_3_RE.search(full_text) and _JUNIOR_SALES_RE.search(full_text) and not has_strong_process:
        common_penalty += 6.0
        reasons.append("грейд 1–3 + продажи (-6)")

    if _VAGUE_NO_LEVERS_RE.search(desc) and not _GREEN_ZONE_RE.search(title):
        common_penalty += 5.0
        reasons.append("размытая зона/рутина (-5)")

    best_id = 1
    best_name = "Профиль 1"
    best_score = 0.0
    best_reasons: list[str] = []
    profile_scores: dict[str, float] = {}

    for profile in config.profiles:
        pid = int(profile.get("id", 1))
        p_code = str(profile.get("code", f"P{pid}"))
        p_name = str(profile.get("name") or profile.get("title") or f"Профиль {pid}")
        p_weight = float(profile.get("weight", 1.0))

        raw_pos = 0.0
        raw_neg = 0.0
        matched_tags: list[str] = []

        for kw, w in profile.get("title_boost", []):
            if _compile_pattern(str(kw)).search(title):
                add_val = min(22.0, round(float(w) * 2.2, 1))
                raw_pos += add_val
                matched_tags.append(f"+{kw} [заг +{add_val:g}]")

        for kw, w in profile.get("body_boost", []):
            if _compile_pattern(str(kw)).search(desc):
                add_val = min(14.0, round(float(w) * 1.8, 1))
                raw_pos += add_val
                matched_tags.append(f"+{kw} [опис +{add_val:g}]")

        for kw, w in profile.get("negative", []):
            if _compile_pattern(str(kw)).search(full_text):
                neg_val = min(10.0, round(abs(float(w)) * 0.8, 1))
                raw_neg += neg_val
                matched_tags.append(f"-{kw} (-{neg_val:g})")

        capped_pos = min(65.0, raw_pos * p_weight)
        total_p = _clamp_0_100(capped_pos + common_bonus - common_penalty - raw_neg)

        profile_scores[p_code] = total_p
        profile_scores[str(pid)] = total_p

        if total_p > best_score:
            best_score = total_p
            best_id = pid
            best_name = p_name
            best_reasons = matched_tags[:8]

    high_th = float(scoring_cfg.get("priority_high", 65))
    med_th = float(scoring_cfg.get("priority_medium", 40))
    if best_score >= high_th:
        priority = "high"
    elif best_score >= med_th:
        priority = "medium"
    else:
        priority = "low"

    full_reasons_str = "; ".join(
        [
            f"рейтинг: {best_score:g}/100 ({best_name})",
            *reasons,
            *best_reasons,
        ]
    )

    return {
        "scoring_version": config.scoring_version,
        "best_profile_id": best_id,
        "best_profile_name": best_name,
        "recommended_resume": best_name,
        "recommended_resume_title": best_name,
        "best_score": best_score,
        "score": best_score,
        "total_score": best_score,
        "priority": priority,
        "reasons": full_reasons_str,
        "matched_keywords": full_reasons_str,
        "profile_scores": profile_scores,
        "city": city_label,
        "zone": zone_label,
        "work_format": work_format,
        "experience_norm": exp_norm,
        "is_decree": is_decree,
    }


class VacancyScorer:
    def __init__(self, config: Settings, stopwords: set[str] | None = None) -> None:
        self.config = config
        self.stopwords = stopwords or set()

    def score(self, vacancy: dict[str, Any]) -> dict[str, Any]:
        return score_vacancy(vacancy, self.config, self.stopwords)

    def score_vacancy(self, vacancy: dict[str, Any]) -> dict[str, Any]:
        return score_vacancy(vacancy, self.config, self.stopwords)