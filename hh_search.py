from __future__ import annotations

import logging
import random
import re
import time
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import Settings


class HHSearcher:
    BASE_URL = "https://hh.ru"

    HARD_TITLE_EXCLUDES = [
        r"\bассистент\w*\b",
        r"\bпомощник\w*\b",
        r"\bстажер\w*\b|\bстажёр\w*\b|\bintern\b|\bjunior\b|\bмладш\w*\b",
        r"\bsmm\b|\bтаргетолог\w*\b|\bкопирайтер\w*\b|\bдизайнер\w*\b|\bui/ux\b|\bбренд-?менеджер\w*\b",
        r"\bпвз\b|пункт\s+выдачи|курьер\w*|кладовщик\w*|кассир\w*|продавец-консультант\w*|консультант\s+торгового\s+зала|клиентский\s+менеджер\w*|рекрутер\w*|бортпроводник\w*|диспетчер\w*|санитарк\w*|медсестр\w*|медицинск\w*\s+сестр\w*|врач\w*|прораб\w*|монтажник\w*|разнорабоч\w*|водител\w*",
        r"охранник\w*|контролер\s+кпп|начальник\s+охраны|\bучо\b|\bлко\b",
        r"\bтренер\w*\b|\bинструктор\w*\b|\bпедагог\w*\b|\bдоцент\w*\b|\bпроректор\w*\b|\bстюард\w*\b|\bконтролер-распорядител\w*\b",
        r"\bбухгалтер\w*\b|\bюрист\w*\b|\bюрисконсульт\w*\b|\bкадров\w*\s+делопроизводств\w*\b|\bохрана\s+труд\w*\b|\bпожарн\w*\s+безопасност\w*\b|\bмобилизацион\w*\b|\bго\s+и\s+чс\b",
        r"\bфармацевт\w*\b|\bпровизор\w*\b|\bуправляющ\w*\s+магазин\w*\b|\bдиректор\s+ресторан\w*\b|\bадминистратор\w*\b|\bторгов\w*\s+сектор\w*\b|\bтаксопарк\w*\b",
        r"\bзакупк\w*\b|\bтендер\w*\b|\b44-фз\b|\b223-фз\b|\bкатегорийн\w*\s+менеджер\w*\b",
        r"\bdevops\b|\bdwh\b|\bmdm\b|\bразработчик\w*\b|\bпрограммист\w*\b|\bbackend\b|\bfrontend\b|\bbi-?аналитик\w*\b",
        r"\bплотник\w*|\bремонтник\w*|\bэлектрогазосварщик\w*|\bоператор\s+колл?-?центра\w*|\bначинающ\w*\s+специалист\w*\s+по\s+продажам\b",
        # Рабочие, технические и линейные роли
        r"\bэлектрослесарь\w*|\bэлектромонт[её]р\w*|\bстаночник\w*|\bналадчик\w*|\bслесарь\w*|\bоператор\s+станк\w*|\bоператор\s+котельн\w*|\bоператор\s+очистн\w*|\bоператор\s+товарн\w*|\bоператор\s+технологическ\w*|\bоператор\s+поста\b|\bмашинист\w*|\bаппаратчик\w*|\bтрубопроводчик\w*|\bтракторист\w*|\bдозировщик\w*|\bсупервайзер\s+по\s+бурению\b|\bначальник\s+восстановительн\w*\s+поезд\w*|\bуборщик\w*|\bуборщиц\w*|\bразнорабоч\w*|\bмонтажник\w*|\bпрораб\w*|\bводител\w*",
        # Розница, общепит, сервис, КЦ и линейные продажи
        r"\bдиректор\s+магазин\w*|\bзаместитель\s+директора\s+минимаркет\w*|\bдиректор\s+групп\w*\s+магазин\w*|\bуправляющ\w*\s+пиццери\w*|\bбренд-?шеф\w*|\bоператор\s+по\s+работе\s+с\s+клиент\w*|\bоператор\s+контактн\w*\s+центр\w*|\bконсультант\s+онлайн\s+чат\w*|\bменеджер\s+по\s+продажам\s+в\s+салон\b|\bагент\s+по\s+недвижим\w*|\bриэлтор\w*|\bпродавец\w*",
        # Узкие профильные роли вне целевого контура
        r"\bфинансов\w*\s+директор\w*|\bглавн\w*\s+конструктор\w*|\bархитектор\w*|\bспециалист\s+асу\s+тп\b|\bасутп\b|\bkubernetes\b|\bинженер\s+сетевой\s+безопасност\w*|\bдиректор\s+по\s+проектировани\w*\s+и\s+строительств\w*|\bменеджер\s+по\s+офлайн-?продвижени\w*",
    ]

    def __init__(self, settings: Settings):
        self.settings = settings
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 "
                    "(KHTML, like Gecko) "
                    "Chrome/128.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
            }
        )
        patterns = list(self.HARD_TITLE_EXCLUDES) + list(getattr(settings, "prefilter_title_skip", []))
        self._compiled_title_excludes = [re.compile(p, re.IGNORECASE) for p in patterns if p.strip()]
        self._last_title_excluded = 0
        self._last_dedup_merged = 0
        self._last_early_stops = 0

    def _sleep(self) -> None:
        delay_min = float(self.settings.search.get("request_delay_min", 0.35))
        delay_max = float(self.settings.search.get("request_delay_max", 0.85))
        if delay_max < delay_min:
            delay_max = delay_min
        time.sleep(random.uniform(delay_min, delay_max))

    @classmethod
    def _normalize_hh_host(cls, url: str) -> str:
        if not url:
            return cls.BASE_URL
        return re.sub(r"^https?://[a-z0-9-]+\.hh\.ru", cls.BASE_URL, url.strip(), flags=re.IGNORECASE)

    def _get_timeout(self) -> tuple[float, float]:
        connect_t = float(self.settings.search.get("connect_timeout", 4.0))
        read_t = float(self.settings.search.get("read_timeout", 10.0))
        return (connect_t, read_t)

    def _request(self, url: str, params: dict[str, Any] | None = None) -> requests.Response:
        retries = max(1, int(self.settings.search.get("max_retries", 2)))
        current_url = self._normalize_hh_host(url)
        timeout = self._get_timeout()
        last_exc: Exception | None = None

        for attempt in range(1, retries + 1):
            try:
                response = self.session.get(current_url, params=params, timeout=timeout, allow_redirects=True)
                final_norm = self._normalize_hh_host(str(response.url or current_url))
                if final_norm != str(response.url or ""):
                    response.url = final_norm

                if response.status_code == 429:
                    wait_seconds = 5 * attempt
                    logging.warning("429 Too Many Requests (%s/%s). Пауза %s сек.", attempt, retries, wait_seconds)
                    time.sleep(wait_seconds)
                    continue

                if response.status_code >= 500:
                    wait_seconds = 1.5 * attempt
                    logging.warning("Ошибка hh.ru %s (%s/%s). Пауза %s сек.", response.status_code, attempt, retries, wait_seconds)
                    time.sleep(wait_seconds)
                    continue

                if response.status_code >= 400:
                    raise RuntimeError(f"Ошибка запроса {response.status_code}: {current_url}")

                return response
            except requests.RequestException as exc:
                last_exc = exc
                current_url = self._normalize_hh_host(current_url)
                logging.warning("Сетевая ошибка %s (%s/%s): %s", current_url, attempt, retries, exc)
                if attempt < retries:
                    time.sleep(1.5 * attempt)

        if last_exc:
            raise RuntimeError(f"Не удалось выполнить запрос к {current_url}: {last_exc}") from last_exc
        raise RuntimeError(f"Превышено число попыток запроса к {current_url}")

    @staticmethod
    def _extract_vacancy_id(link: str) -> str | None:
        match = re.search(r"/vacancy/(\d+)", link or "")
        return match.group(1) if match else None

    @staticmethod
    def _clean_text(value: str) -> str:
        text = str(value or "").replace("\u200b", " ").replace("\xa0", " ")
        return re.sub(r"\s+", " ", text).strip()

    @classmethod
    def _extract_city_from_area(cls, raw_area: str) -> str:
        cleaned = cls._clean_text(raw_area)
        if not cleaned:
            return ""
        first_part = re.split(r"[,;/|]", cleaned, maxsplit=1)[0].strip()
        first_part = re.sub(r"\s*\([^)]*\)\s*$", "", first_part).strip()
        first_part = re.sub(
            r"^(?:пос[её]лок\s+городского\s+типа|пгт|р\.?\s*п\.?|пос[её]лок|пос\.|г\.|город|д\.|деревня|с\.|село)\s+",
            "",
            first_part,
            flags=re.IGNORECASE,
        )
        return first_part.strip(" .")

    @classmethod
    def _normalize_dedup_key(cls, vacancy: dict[str, Any]) -> str:
        company = cls._clean_text(str(vacancy.get("company") or "")).lower()
        company = re.sub(r"\b(ооо|ао|зао|пао|ип|нко|ано|фгуп|гбу)\b", "", company)
        company = re.sub(r"[^a-zа-яё0-9]+", " ", company).strip()

        title = cls._clean_text(str(vacancy.get("title") or "")).lower()
        title = re.sub(r"\([^)]*\)", " ", title)
        title = re.sub(r"\b(в|на|по|г\.?|город)\s+[a-zа-яё-]+$", "", title).strip()
        title = re.sub(r"[^a-zа-яё0-9]+", " ", title).strip()

        city = cls._extract_city_from_area(str(vacancy.get("area") or "")).lower()
        city = re.sub(r"[^a-zа-яё0-9]+", " ", city).strip()

        if not company and not title:
            return f"id:{vacancy.get('vacancy_id', '')}"
        return f"{company}|{title}|{city}"

    def _extract_salary(
        self, container: Any
    ) -> tuple[str, int | None, int | None, str, bool | None]:
        if container is None:
            return "", None, None, "", None

        text = self._clean_text(container.get_text(" ", strip=True))
        if not text:
            return "", None, None, "", None

        currency_match = re.search(r"(₽|руб\.?|RUB|USD|\$|EUR|€)", text, re.IGNORECASE)
        currency = currency_match.group(1) if currency_match else ""

        gross: bool | None = None
        if re.search(r"до\s+вычета\s+налогов|gross", text, re.IGNORECASE):
            gross = True
        elif re.search(r"на\s+руки|net", text, re.IGNORECASE):
            gross = False

        raw_numbers = re.findall(r"\d[\d\s]*(?:[.,]\d+)?", text)
        numbers: list[int] = []
        for raw_num in raw_numbers:
            digits_only = re.sub(r"[\s,]", "", raw_num).split(".")[0]
            if digits_only.isdigit():
                numbers.append(int(digits_only))

        salary_from: int | None = None
        salary_to: int | None = None

        has_from = bool(re.search(r"\bот\b", text, re.IGNORECASE))
        has_to = bool(re.search(r"\bдо\b", text, re.IGNORECASE))

        if has_from and numbers:
            salary_from = numbers[0]
        if has_to and len(numbers) >= 2:
            salary_to = numbers[-1]
        elif has_to and numbers and not has_from:
            salary_to = numbers[0]
        if salary_from is None and salary_to is None and len(numbers) == 1:
            salary_from = numbers[0]

        return text, salary_from, salary_to, currency, gross

    def _is_title_excluded(self, title: str) -> bool:
        normalized = self._clean_text(title).lower()
        if not normalized:
            return True
        return any(pattern.search(normalized) for pattern in self._compiled_title_excludes)

    def _parse_search_page(self, html: str, source_query: str) -> tuple[list[dict[str, Any]], int, int]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("a[data-qa='serp-item__title']")
        vacancies: list[dict[str, Any]] = []
        excluded_on_page = 0
        raw_cards_count = len(cards)

        for card in cards:
            raw_href = (card.get("href") or "").strip()
            link = self._normalize_hh_host(urljoin(self.BASE_URL, raw_href)) if raw_href else ""

            vacancy_id = self._extract_vacancy_id(link)
            if not vacancy_id:
                continue

            title = self._clean_text(card.get_text(" ", strip=True))
            if self._is_title_excluded(title):
                excluded_on_page += 1
                continue

            card_container = card.find_parent(attrs={"data-qa": "vacancy-serp__vacancy"})
            if card_container is None:
                card_container = card.find_parent("article") or card.find_parent("div")

            salary_container = None
            experience_container = None
            area_container = None
            company_container = None
            if card_container:
                salary_container = card_container.select_one("[data-qa='vacancy-serp__vacancy-compensation']")
                experience_container = card_container.select_one("[data-qa='vacancy-serp__vacancy-work-experience']")
                area_container = card_container.select_one("[data-qa='vacancy-serp__vacancy-address']")
                company_container = card_container.select_one("[data-qa='vacancy-serp__vacancy-employer-text'], [data-qa='vacancy-serp__vacancy-employer']")

            salary_text, salary_from, salary_to, currency, gross = self._extract_salary(salary_container)
            experience = self._clean_text(experience_container.get_text(" ", strip=True)) if experience_container else ""
            raw_area = self._clean_text(area_container.get_text(" ", strip=True)) if area_container else ""
            city = self._extract_city_from_area(raw_area)
            company = self._clean_text(company_container.get_text(" ", strip=True)) if company_container else ""

            vacancies.append(
                {
                    "vacancy_id": vacancy_id,
                    "title": title,
                    "company": company,
                    "salary": salary_text,
                    "salary_from": salary_from,
                    "salary_to": salary_to,
                    "salary_currency": currency,
                    "salary_gross": gross,
                    "area": city or raw_area,
                    "raw_area": raw_area,
                    "city": city,
                    "experience": experience,
                    "employment": "",
                    "schedule": "",
                    "published_at": "",
                    "url": link,
                    "source_queries": [source_query],
                    "raw_text": "",
                }
            )

        return vacancies, excluded_on_page, raw_cards_count

    def _extract_field_by_label(self, soup: BeautifulSoup, label_pattern: str) -> str:
        labels = soup.find_all(string=re.compile(label_pattern, re.IGNORECASE))
        for label in labels:
            parent = label.find_parent(["p", "div", "li", "span"])
            if parent:
                text = self._clean_text(parent.get_text(" ", strip=True))
                cleaned = re.sub(rf"^{label_pattern}\s*:?\s*", "", text, flags=re.IGNORECASE)
                cleaned = self._clean_text(cleaned)
                if cleaned:
                    return cleaned
        return ""

    def _extract_published_at(self, soup: BeautifulSoup) -> str:
        time_tag = soup.find("time")
        if time_tag:
            dt_val = time_tag.get("datetime") or time_tag.get_text(" ", strip=True)
            cleaned = self._clean_text(str(dt_val or ""))
            if cleaned:
                return cleaned

        text = self._clean_text(soup.get_text(" ", strip=True))
        match = re.search(r"(?:Опубликована|Опубликовано)\s*:?\s*(\d{1,2}\s+\w+\s+\d{4})", text, re.IGNORECASE)
        return match.group(1) if match else ""

    def _extract_description(self, soup: BeautifulSoup) -> str:
        desc = soup.select_one("[data-qa='vacancy-description']")
        if not desc:
            return ""
        raw = desc.get_text("\n", strip=True)
        lines = [self._clean_text(line) for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)

    def _extract_vacancy_area(self, soup: BeautifulSoup) -> str:
        loc_el = soup.select_one("[data-qa='vacancy-view-location']")
        if loc_el:
            txt = self._clean_text(loc_el.get_text(" ", strip=True))
            if txt:
                return txt

        addr_el = soup.select_one("[data-qa='vacancy-view-raw-address']")
        if addr_el:
            txt = self._clean_text(addr_el.get_text(" ", strip=True))
            if txt:
                return txt
        return ""

    def _parse_vacancy_page(self, html: str) -> dict[str, Any]:
        soup = BeautifulSoup(html, "html.parser")

        company_el = soup.select_one("[data-qa='vacancy-company-name']")
        company = self._clean_text(company_el.get_text(" ", strip=True)) if company_el else ""

        raw_area = self._extract_vacancy_area(soup)
        city = self._extract_city_from_area(raw_area)

        salary_el = soup.select_one("[data-qa='vacancy-salary']")
        salary_text, salary_from, salary_to, currency, gross = self._extract_salary(salary_el)

        exp_el = soup.select_one("[data-qa='vacancy-experience']")
        experience = self._clean_text(exp_el.get_text(" ", strip=True)) if exp_el else ""

        employment = self._extract_field_by_label(soup, r"Занятость")
        schedule = self._extract_field_by_label(soup, r"(?:График\s+работы|Формат\s+работы)")

        return {
            "company": company,
            "salary": salary_text,
            "salary_from": salary_from,
            "salary_to": salary_to,
            "salary_currency": currency,
            "salary_gross": gross,
            "area": city or raw_area,
            "raw_area": raw_area,
            "city": city,
            "experience": experience,
            "employment": employment,
            "schedule": schedule,
            "published_at": self._extract_published_at(soup),
            "raw_text": self._extract_description(soup),
        }

    def _load_vacancy_details(self, vacancy: dict[str, Any]) -> dict[str, Any]:
        clean_url = self._normalize_hh_host(vacancy["url"])
        response = self._request(clean_url)
        details = self._parse_vacancy_page(response.text)
        merged = {**vacancy, "url": clean_url}
        for key, val in details.items():
            if val not in ("", None):
                merged[key] = val
        return merged

    def search_query(self, query: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        url = f"{self.BASE_URL}/search/vacancy"
        excluded_total = 0
        max_pages = int(self.settings.search.get("pages", 2))
        per_page = int(self.settings.search.get("per_page", 50))
        area_param = self.settings.search.get("area_id", "113")

        for page in range(max_pages):
            params: dict[str, Any] = {
                "text": query,
                "per_page": per_page,
                "page": page,
            }
            if area_param:
                params["area"] = area_param
            if self.settings.search.get("experience"):
                params["experience"] = self.settings.search.get("experience")
            if self.settings.search.get("schedule"):
                params["schedule"] = self.settings.search.get("schedule")

            t_page_start = time.monotonic()
            response = self._request(url, params=params)
            page_results, excluded_on_page, raw_cards_count = self._parse_search_page(
                response.text, source_query=query
            )
            page_elapsed = time.monotonic() - t_page_start

            logging.info(
                "Поиск: '%s' | страница %s | карточек=%s | отсеяно_заг=%s | оставлено=%s | %.2f сек",
                query,
                page,
                raw_cards_count,
                excluded_on_page,
                len(page_results),
                page_elapsed,
            )

            if raw_cards_count == 0:
                logging.info("Карточек больше нет на странице %s по запросу '%s'", page, query)
                break

            excluded_total += excluded_on_page
            results.extend(page_results)

            if page > 0 and raw_cards_count > 0 and (excluded_on_page / raw_cards_count) >= 0.75:
                self._last_early_stops += 1
                logging.info(
                    "Ранний стоп пагинации по запросу '%s' на странице %s: отсеяно %s/%s карточек.",
                    query,
                    page,
                    excluded_on_page,
                    raw_cards_count,
                )
                break

            if page < max_pages - 1:
                self._sleep()

        self._last_title_excluded += excluded_total
        return results

    def collect_queries(self) -> list[str]:
        if self.settings.queries:
            return list(self.settings.queries)
        search_queries = self.settings.search.get("queries")
        if isinstance(search_queries, list) and search_queries:
            return [self._clean_text(str(q)) for q in search_queries if self._clean_text(str(q))]
        seen: set[str] = set()
        ordered: list[str] = []
        for profile in self.settings.profiles:
            for q in profile.get("queries", []):
                q_clean = self._clean_text(str(q))
                if q_clean and q_clean.lower() not in seen:
                    seen.add(q_clean.lower())
                    ordered.append(q_clean)
        return ordered

    def _deduplicate_vacancies(self, vacancies: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        deduped: list[dict[str, Any]] = []
        key_to_idx: dict[str, int] = {}
        merged_count = 0

        for item in vacancies:
            key = self._normalize_dedup_key(item)
            if key not in key_to_idx:
                copy_item = {**item, "duplicate_ids": [], "duplicate_count": 0}
                key_to_idx[key] = len(deduped)
                deduped.append(copy_item)
            else:
                merged_count += 1
                target = deduped[key_to_idx[key]]
                dup_id = str(item.get("vacancy_id") or "")
                if dup_id and dup_id != str(target.get("vacancy_id") or ""):
                    dup_list = target.setdefault("duplicate_ids", [])
                    if dup_id not in dup_list:
                        dup_list.append(dup_id)
                target["duplicate_count"] = len(target.get("duplicate_ids", []))
                for q in item.get("source_queries", []):
                    if q not in target.setdefault("source_queries", []):
                        target["source_queries"].append(q)

        return deduped, merged_count

    def search_all_with_stats(
        self, skip_ids: set[str] | None = None
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        skip_ids = skip_ids or set()
        queries = self.collect_queries()
        if not queries:
            raise ValueError("Не найдено ни одного поискового запроса в профилях.")

        self._last_title_excluded = 0
        self._last_dedup_merged = 0
        self._last_early_stops = 0

        t_search_start = time.monotonic()
        vacancies_by_id: dict[str, dict[str, Any]] = {}

        for query in queries:
            found = self.search_query(query)
            for item in found:
                vid = item["vacancy_id"]
                if vid not in vacancies_by_id:
                    vacancies_by_id[vid] = item
                else:
                    existing_q = vacancies_by_id[vid].setdefault("source_queries", [])
                    if query not in existing_q:
                        existing_q.append(query)

        raw_unique = list(vacancies_by_id.values())
        vacancies, merged_count = self._deduplicate_vacancies(raw_unique)
        self._last_dedup_merged = merged_count
        search_elapsed = time.monotonic() - t_search_start

        logging.info(
            "Уникальных вакансий после предфильтра и дедупликации: %s (отсеяно по заголовку: %s, схлопнуто дублей: %s, ранних стопов: %s, %.1f сек)",
            len(vacancies),
            self._last_title_excluded,
            self._last_dedup_merged,
            self._last_early_stops,
            search_elapsed,
        )

        to_load = [v for v in vacancies if v["vacancy_id"] not in skip_ids]
        skipped_count = len(vacancies) - len(to_load)
        if skipped_count:
            logging.info("Пропущено уже загруженных ранее вакансий: %s", skipped_count)

        t_load_start = time.monotonic()
        loaded_vacancies: list[dict[str, Any]] = []
        total_to_load = len(to_load)
        for idx, vacancy in enumerate(to_load, start=1):
            t_card_start = time.monotonic()
            try:
                enriched = self._load_vacancy_details(vacancy)
                card_elapsed = time.monotonic() - t_card_start
                logging.info(
                    "Загрузка карточки %s/%s: %s | город=%s | %.2f сек",
                    idx,
                    total_to_load,
                    enriched.get("title", ""),
                    enriched.get("city") or enriched.get("area") or "не указан",
                    card_elapsed,
                )
                loaded_vacancies.append(enriched)
            except Exception:
                card_elapsed = time.monotonic() - t_card_start
                logging.exception("Ошибка при загрузке карточки %s (%.2f сек)", vacancy["url"], card_elapsed)
                loaded_vacancies.append(vacancy)
            if idx < total_to_load:
                self._sleep()
        load_elapsed = time.monotonic() - t_load_start

        stats = {
            "unique_total": len(vacancies),
            "title_excluded": self._last_title_excluded,
            "dedup_merged": self._last_dedup_merged,
            "early_stops": self._last_early_stops,
            "skipped_existing": skipped_count,
            "loaded_count": len(loaded_vacancies),
            "search_elapsed": search_elapsed,
            "load_elapsed": load_elapsed,
        }
        return loaded_vacancies, stats

    def search_all(self, skip_ids: set[str] | None = None) -> list[dict[str, Any]]:
        loaded, _ = self.search_all_with_stats(skip_ids=skip_ids)
        return loaded