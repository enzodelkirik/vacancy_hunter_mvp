from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator


SCORING_VERSION: str = "mvp-5resumes-v7.2"


class _AttrDict(dict[str, Any]):
    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'") from exc

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value


class _ProfilesCollection(dict[int, _AttrDict]):
    def __iter__(self) -> Iterator[_AttrDict]:
        for key in sorted(self.keys()):
            yield self[key]


def _to_attr_dict(data: dict[str, Any]) -> _AttrDict:
    result = _AttrDict()
    for k, v in data.items():
        if isinstance(v, dict):
            result[k] = _to_attr_dict(v)
        else:
            result[k] = v
    return result


DEFAULT_CONFIG: dict[str, Any] = {
    "scoring_version": SCORING_VERSION,
    "search": {
        "area_id": "113",
        "pages": 2,
        "pages_per_query": 2,
        "per_page": 50,
        "experience": "",
        "schedule": "",
        "min_salary_hard_floor": 150000,
        "min_salary_net": 200000,
        "min_salary_moscow_mo": 200000,
        "min_salary_regions_rf": 350000,
        "min_salary_cis": 500000,
        "request_delay_min": 0.35,
        "request_delay_max": 0.85,
        "connect_timeout": 4.0,
        "read_timeout": 10.0,
        "max_retries": 2,
        "queries": [],
    },
    "scoring": {
        "min_score_to_export": 45,
        "priority_high": 65,
        "priority_medium": 40,
        "below_floor_penalty": 12.0,
        "moscow_below_threshold_penalty": 14.0,
        "region_below_threshold_penalty": 28.0,
        "cis_below_threshold_penalty": 20.0,
        "missing_salary_penalty": 8.0,
        "region_no_remote_reloc_penalty": 10.0,
        "bank_fx_compliance_penalty": 14.0,
        "sport_retail_penalty": 16.0,
        "barrier_penalty": 14.0,
        "junior_sales_penalty": 12.0,
        "mgmt_coord_bonus_cap": 14.0,
    },
    "paths": {
        "db_path": "data/vacancies_mvp.db",
        "excel_path": "output/vacancies_mvp.xlsx",
        "report_path": "output/report_mvp.md",
        "stopwords_path": "config/stopwords.txt",
        "logs_dir": "logs",
    },
    "queries": [],
    "global_title_penalties": [],
    "global_body_penalties": [],
    "profiles": {},
}


@dataclass
class Settings:
    scoring_version: str
    search: _AttrDict
    scoring: _AttrDict
    paths: _AttrDict
    queries: list[str]
    profiles: _ProfilesCollection
    global_title_penalties: list[tuple[str, float]] = field(default_factory=list)
    global_body_penalties: list[tuple[str, float]] = field(default_factory=list)

    @classmethod
    def load(cls, config_path: str | Path = "config.json") -> Settings:
        return load_settings(config_path)


AppConfig = Settings


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def _parse_profile_id(key: Any, index: int) -> int:
    if isinstance(key, int):
        return key
    s = str(key).strip()
    if s.isdigit():
        return int(s)
    m = re.search(r"(\d+)$", s)
    if m:
        return int(m.group(1))
    return index


def _collect_queries(
    search_cfg: dict[str, Any],
    profiles: _ProfilesCollection,
    top_level_queries: Any,
) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []

    sources: list[Any] = []
    if isinstance(search_cfg.get("queries"), list):
        sources.append(search_cfg["queries"])
    if isinstance(top_level_queries, list):
        sources.append(top_level_queries)
    for p in profiles:
        if isinstance(p.get("queries"), list):
            sources.append(p["queries"])

    for src in sources:
        for q in src:
            clean = " ".join(str(q).split()).strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                ordered.append(clean)
    return ordered


def load_settings(config_path: str | Path = "config.json") -> Settings:
    global SCORING_VERSION

    raw = dict(DEFAULT_CONFIG)
    path = Path(config_path)
    if path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = _deep_merge(raw, loaded)

    version = str(raw.get("scoring_version", SCORING_VERSION))
    SCORING_VERSION = version

    search_raw = dict(raw.get("search", {}))
    if "pages" not in search_raw and "pages_per_query" in search_raw:
        search_raw["pages"] = search_raw["pages_per_query"]
    if "request_delay_min" not in search_raw and "request_delay_sec" in search_raw:
        search_raw["request_delay_min"] = search_raw["request_delay_sec"]
    if "request_delay_max" not in search_raw and "card_delay_sec" in search_raw:
        search_raw["request_delay_max"] = search_raw["card_delay_sec"]

    profiles_raw = raw.get("profiles", {})
    profiles = _ProfilesCollection()
    if isinstance(profiles_raw, dict):
        for idx, (k, v) in enumerate(profiles_raw.items(), start=1):
            pid = _parse_profile_id(k, idx)
            while pid in profiles:
                pid += 100
            p_dict = _to_attr_dict(v) if isinstance(v, dict) else _AttrDict()
            p_dict.setdefault("id", pid)
            p_dict.setdefault("code", str(k) if not str(k).isdigit() else f"P{pid}")
            default_label = p_dict.get("name") or p_dict.get("title") or f"Профиль {pid}"
            p_dict.setdefault("title", default_label)
            p_dict.setdefault("name", default_label)
            p_dict.setdefault("queries", [])
            profiles[pid] = p_dict

    return Settings(
        scoring_version=version,
        search=_to_attr_dict(search_raw),
        scoring=_to_attr_dict(dict(raw.get("scoring", {}))),
        paths=_to_attr_dict(dict(raw.get("paths", {}))),
        queries=_collect_queries(search_raw, profiles, raw.get("queries", [])),
        profiles=profiles,
        global_title_penalties=[tuple(x) for x in raw.get("global_title_penalties", [])],
        global_body_penalties=[tuple(x) for x in raw.get("global_body_penalties", [])],
    )


load_config = load_settings