import io
import re
from typing import Any, Dict, List, Tuple
from urllib.parse import quote, urljoin, urlparse
import httpx
import pandas as pd

from app.mcp.security import validate_safe_host

MAX_WEB_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MB safety cap
MAX_WEB_REDIRECTS = 5

_HEADERS = {"User-Agent": "DataLensAI-WebCollector/1.0 (+https://github.com/nandakumar-123/DataLens-AI)"}

# Smart Column Matching aliases across multiple web sources
_COLUMN_ALIASES = {
    "company_name": "company",
    "organization": "company",
    "firm": "company",
    "nation": "country",
    "country_territory": "country",
    "country_or_territory": "country",
    "gdp_nominal": "gdp_usd",
    "nominal_gdp": "gdp_usd",
    "pop": "population",
    "total_population": "population",
}


def _clean_col(col: Any) -> str:
    s = re.sub(r"\[[^\]]*\]", "", str(col or "")).strip()
    s = re.sub(r"[^A-Za-z0-9_ ]+", "_", s)
    s = re.sub(r"\s+", "_", s).strip("_").lower()
    s = _COLUMN_ALIASES.get(s, s)
    return s[:64] or "column"


def _make_unique_cols(cols: List[Any]) -> List[str]:
    """Cleans column names and guarantees uniqueness so pd.concat never raises InvalidIndexError."""
    seen: Dict[str, int] = {}
    out: List[str] = []
    for c in cols:
        base = _clean_col(c)
        count = seen.get(base, 0)
        seen[base] = count + 1
        out.append(base if count == 0 else f"{base}_{count + 1}")
    return out


def _fetch_safe_get(url: str, params: Dict[str, Any] | None = None, timeout: float = 12.0) -> httpx.Response:
    """Fetches an external HTTP/HTTPS resource with per-hop SSRF validation and bounded body size."""
    current_url = url
    current_params = params
    with httpx.Client(timeout=timeout, headers=_HEADERS, follow_redirects=False) as client:
        for _ in range(MAX_WEB_REDIRECTS + 1):
            parsed = urlparse(current_url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise ValueError("Only valid HTTP/HTTPS URLs are permitted.")
            validate_safe_host(parsed.hostname, allow_private=False)

            with client.stream("GET", current_url, params=current_params) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location")
                    if not location:
                        raise ValueError("Redirect response missing Location header.")
                    next_url = urljoin(current_url, location)
                    next_parsed = urlparse(next_url)
                    if next_parsed.scheme not in ("http", "https") or not next_parsed.hostname:
                        raise ValueError("Redirect target must use HTTP/HTTPS.")
                    validate_safe_host(next_parsed.hostname, allow_private=False)
                    current_url = next_url
                    current_params = None
                    continue

                resp.raise_for_status()
                chunks: List[bytes] = []
                total = 0
                for chunk in resp.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > MAX_WEB_RESPONSE_BYTES:
                        raise ValueError("Remote response exceeded maximum allowed size (5 MB).")
                    chunks.append(chunk)
                clean_headers = {
                    k: v
                    for k, v in resp.headers.items()
                    if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")
                }
                return httpx.Response(
                    status_code=resp.status_code,
                    headers=clean_headers,
                    content=b"".join(chunks),
                    request=resp.request,
                )
    raise ValueError("Too many HTTP redirects while fetching remote resource.")


def _search_wikipedia_tables(topic: str, limit_pages: int = 3) -> List[Tuple[str, str, pd.DataFrame]]:
    search_resp = _fetch_safe_get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": topic,
            "srlimit": 5,
            "format": "json",
        },
    ).json()
    hits = search_resp.get("query", {}).get("search", [])
    results: List[Tuple[str, str, pd.DataFrame]] = []
    for hit in hits:
        if len(results) >= limit_pages:
            break
        title = hit.get("title")
        if not title:
            continue
        page_url = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'), safe='()')}"
        try:
            html_resp = _fetch_safe_get(page_url, timeout=12.0)
            tables = pd.read_html(io.StringIO(html_resp.text))
        except Exception:
            continue
        for tbl in tables:
            if isinstance(tbl.columns, pd.MultiIndex):
                tbl.columns = ["_".join(str(x) for x in tup if str(x) != "nan") for tup in tbl.columns]
            tbl.columns = _make_unique_cols(list(tbl.columns))
            tbl = tbl.dropna(how="all").dropna(axis=1, how="all")
            if len(tbl) >= 3 and len(tbl.columns) >= 2:
                results.append((title, page_url, tbl))
                break
    return results


def _collect_from_worldbank(topic: str, max_rows: int, historical: bool = False) -> Tuple[str, pd.DataFrame, List[str]]:
    lower = topic.lower()
    indicator = "NY.GDP.MKTP.CD"
    metric_name = "gdp_usd"
    if "population" in lower:
        indicator = "SP.POP.TOTL"
        metric_name = "population"
    elif "inflation" in lower or "cpi" in lower:
        indicator = "FP.CPI.TOTL.ZG"
        metric_name = "inflation_pct"
    elif "unemployment" in lower:
        indicator = "SL.UEM.TOTL.ZS"
        metric_name = "unemployment_pct"

    url = f"https://api.worldbank.org/v2/country/all/indicator/{indicator}"
    params: Dict[str, Any] = {"format": "json", "per_page": 120}
    if historical:
        params["date"] = "2019:2024"
    else:
        params["mrv"] = 1

    resp = _fetch_safe_get(url, params=params).json()
    if not isinstance(resp, list) or len(resp) < 2 or not isinstance(resp[1], list):
        return "", pd.DataFrame(), []

    rows = []
    for item in resp[1]:
        val = item.get("value")
        if val is None:
            continue
        rows.append({
            "country": (item.get("country") or {}).get("value"),
            "country_code": item.get("countryiso3code"),
            "year": item.get("date"),
            metric_name: val,
            "source_url": "https://data.worldbank.org/",
        })
        if len(rows) >= max_rows:
            break
    return f"World Bank ({metric_name})", pd.DataFrame(rows), ["https://data.worldbank.org/"] if rows else []


def preview_web_collection_plan(topic: str, historical: bool = False) -> Dict[str, Any]:
    """
    Pre-search confirmation step: inspects candidate web sources and tells the user
    the proposed table name, column headings, and whether tabular data is available.
    """
    clean_topic = (topic or "").strip()
    if len(clean_topic) < 2:
        return {
            "found": False,
            "warning": "Please enter a valid dataset topic before searching.",
            "table_name": "",
            "proposed_columns": [],
            "sources_preview": [],
        }

    wiki_hits = _search_wikipedia_tables(clean_topic, limit_pages=2)
    if wiki_hits:
        title, url, tbl = wiki_hits[0]
        cols = [str(c) for c in tbl.columns.tolist()[:10]] + ["source_url"]
        return {
            "found": True,
            "table_name": title,
            "proposed_columns": cols,
            "sources_preview": [u for _, u, _ in wiki_hits],
            "historical_supported": historical,
            "message": f"Tabular data found! We will collect up to 50 real rows from {len(wiki_hits)} source(s).",
        }

    if any(k in clean_topic.lower() for k in ("gdp", "population", "inflation", "unemployment", "country", "economic")):
        wb_name, wb_df, wb_urls = _collect_from_worldbank(clean_topic, 10, historical=historical)
        if not wb_df.empty:
            return {
                "found": True,
                "table_name": wb_name,
                "proposed_columns": [str(c) for c in wb_df.columns.tolist()],
                "sources_preview": wb_urls,
                "historical_supported": True,
                "message": "World Bank tabular data found! Ready to collect up to 50 real rows.",
            }

    return {
        "found": False,
        "warning": (
            f"Sorry, we could not find reliable tabular web data for '{clean_topic}'. "
            "Please try a clearer tabular topic (for example: 'List of countries by GDP' or 'S&P 500 companies')."
        ),
        "table_name": "",
        "proposed_columns": [],
        "sources_preview": [],
    }


def collect_real_web_dataset(topic: str, max_rows: int = 50, historical: bool = False) -> Dict[str, Any]:
    """
    Multi-source real-data collector (max 50 rows) with smart column matching,
    duplicate removal, data quality checks, and full source_url provenance.
    """
    clean_topic = (topic or "").strip()
    if len(clean_topic) < 2:
        raise ValueError("Please enter a dataset topic to search.")

    cap = max(1, min(int(max_rows or 50), 50))
    frames: List[pd.DataFrame] = []
    sources: List[str] = []

    wiki_hits = _search_wikipedia_tables(clean_topic, limit_pages=3)
    for _, url, tbl in wiki_hits:
        part = tbl.head(cap).copy()
        part["source_url"] = url
        frames.append(part)
        sources.append(url)

    if (not frames or historical) and any(
        k in clean_topic.lower() for k in ("gdp", "population", "inflation", "unemployment", "country", "economic")
    ):
        _, wb_df, wb_urls = _collect_from_worldbank(clean_topic, cap, historical=historical)
        if not wb_df.empty:
            frames.append(wb_df)
            sources.extend(wb_urls)

    if not frames:
        raise ValueError(
            f"Sorry, we could not find reliable tabular web data for '{clean_topic}'. "
            "Please try a clearer tabular topic like 'List of countries by GDP' or 'S&P 500 companies'."
        )

    combined = pd.concat(frames, ignore_index=True, sort=False)
    raw_count = int(len(combined))
    combined = combined.dropna(how="all")
    rejected_empty = raw_count - int(len(combined))

    before_dedup = int(len(combined))
    dedup_subset = [c for c in combined.columns if c != "source_url"]
    if dedup_subset:
        combined = combined.drop_duplicates(subset=dedup_subset)
    duplicates_removed = before_dedup - int(len(combined))

    combined = combined.head(cap)
    missing_cells = int(combined.isna().sum().sum())
    total_cells = max(int(combined.shape[0] * combined.shape[1]), 1)
    quality_score = round(max(0.0, 100.0 - (missing_cells / total_cells) * 100.0), 1)

    combined = combined.fillna("")
    return {
        "df": combined,
        "rows": int(len(combined)),
        "columns": [str(c) for c in combined.columns.tolist()],
        "source_urls": list(dict.fromkeys(sources)),
        "preview": combined.head(10).to_dict(orient="records"),
        "progress": {
            "sources_found": len(set(sources)),
            "records_collected": int(len(combined)),
            "duplicates_removed": duplicates_removed,
            "records_rejected": rejected_empty,
        },
        "quality": {
            "quality_score": quality_score,
            "missing_cells": missing_cells,
        },
    }
