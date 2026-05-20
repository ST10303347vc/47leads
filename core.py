"""
47Leads core module — CSV normalization, filtering, and lead processing.
All logic is shared between CLI and web UI.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Optional, Any


COLUMN_MAP = {
    0: "google_maps_link",
    1: "name",
    2: "rating",
    3: "review_count",
    4: "phone",
    5: "website",
}

CHAIN_BLACKLIST = [
    "walmart", "mcdonald's", "subway", "state farm", "7-eleven",
    "domino's", "burger king", "kfc", "taco bell", "pizza hut",
]

DIY_KEYWORDS = [
    "wordpress.com", "wixsite.com", "wix.com", "blogspot.com",
    "squarespace.com", "weebly.com", "google.com/aclk", "google.com/business",
    "site.google.com", "myshopify.com", "square.site", "godaddysites.com",
    "jimdo.com", "strikingly.com", "webflow.io", "tilda.ws", "ucoz.net",
    "yola.com", "facebook.com", "instagram.com", "linkedin.com/company",
]

HIGH_TICKET_NICHES = [
    "attorney", "lawyer", "dentist", "roofer", "med spa",
    "cosmetic dentist", "plastic surgeon", "chiropractor", "optometrist",
    "veterinarian", "accountant", "financial advisor", "realtor",
]

SOCIAL_DOMAINS = ["facebook.com", "instagram.com", "linkedin.com/company"]

WEBSITE_EMPTY_VALUES = {"none", "n/a", "no", "nil", "null", "undefined", "no website"}


def _clean_website(value: str) -> Optional[str]:
    """Return None for garbage website values, otherwise trimmed original."""
    if not value or not value.strip():
        return None
    v = value.strip().lower()
    if v in WEBSITE_EMPTY_VALUES:
        return None
    return value.strip()


def _is_diy_website(website: Optional[str], diy_keywords: list[str]) -> bool:
    if not website:
        return False
    w = website.lower()
    return any(k in w for k in diy_keywords)


def _is_social_url(website: Optional[str]) -> bool:
    if not website:
        return False
    w = website.lower()
    return any(d in w for d in SOCIAL_DOMAINS)


def get_website_label(website: Optional[str], diy_keywords: list[str] | None = None) -> Optional[str]:
    if not website:
        return None
    if diy_keywords is None:
        diy_keywords = list(DIY_KEYWORDS)
    w = website.lower()
    for d in SOCIAL_DOMAINS:
        if d in w:
            return f"Social ({d})"
    for kw in diy_keywords:
        if kw in w:
            return f"DIY ({kw})"
    return "Custom"


def score_lead(lead: dict[str, Any], diy_keywords: list[str] | None = None) -> int:
    if diy_keywords is None:
        diy_keywords = list(DIY_KEYWORDS)

    score = 0
    website = lead.get("website")

    if not website:
        score += 3
    elif _is_diy_website(website, diy_keywords) or _is_social_url(website):
        score += 2

    rating = lead.get("rating")
    if rating is not None and rating >= 4.5:
        score += 2

    reviews = lead.get("review_count")
    if reviews is not None and reviews > 20:
        score += 1

    name = (lead.get("name") or "").lower()
    if any(h in name for h in HIGH_TICKET_NICHES):
        score += 2

    return score


@dataclass
class FilterConfig:
    lead_type: str = "no_website"  # "no_website", "diy_website", or "either"
    chain_blacklist: list[str] = field(default_factory=lambda: list(CHAIN_BLACKLIST))
    diy_keywords: list[str] = field(default_factory=lambda: list(DIY_KEYWORDS))
    min_rating: Optional[float] = 4.0
    min_reviews: Optional[int] = 5


@dataclass
class ProcessResult:
    rows: list[dict[str, Any]]
    filtered_rows: list[dict[str, Any]]
    total: int
    passed: int
    filtered_out: int
    removed_chain: int
    removed_lead_type: int
    removed_by_rating: int
    removed_by_reviews: int
    warnings: list[str]
    errors: list[str]
    filter_config: FilterConfig


def _detect_encoding(raw: bytes) -> str:
    for enc in ["utf-8-sig", "utf-8", "latin-1"]:
        try:
            raw.decode(enc)
            return enc
        except (UnicodeDecodeError, LookupError):
            continue
    return "latin-1"


def _normalize_value(value: str, field: str) -> Any:
    if not value or not value.strip():
        return None
    v = value.strip()
    if field == "rating":
        try:
            return float(v)
        except ValueError:
            return None
    if field == "review_count":
        try:
            cleaned = re.sub(r"[^\d]", "", v)
            return int(cleaned) if cleaned else None
        except ValueError:
            return None
    if field == "website":
        return _clean_website(v)
    return v


def _normalize_row(raw_row: list[str], column_map: dict[int, str]) -> tuple[dict[str, Any], bool]:
    row: dict[str, Any] = {}
    for col_idx, field_name in column_map.items():
        raw_val = raw_row[col_idx] if col_idx < len(raw_row) else ""
        row[field_name] = _normalize_value(raw_val, field_name)
    row["_raw"] = raw_row
    is_empty = all(
        row.get(f) is None for f in column_map.values()
    )
    return row, is_empty


def preview_csv(filepath: str | io.BytesIO, max_rows: int = 10) -> dict:
    """
    Return raw column data for the mapping UI.
    Returns {columns: [{index, header, samples: [str, ...]}, ...], total_rows: int}
    """
    if isinstance(filepath, str):
        with open(filepath, "rb") as f:
            raw = f.read()
    else:
        raw = filepath.read()

    if not raw.strip():
        return {"columns": [], "total_rows": 0}

    encoding = _detect_encoding(raw)
    text = raw.decode(encoding, errors="replace")
    lines = text.splitlines()
    reader = csv.reader(lines)
    try:
        all_rows = list(reader)
    except csv.Error:
        return {"columns": [], "total_rows": 0}

    if len(all_rows) < 2:
        return {"columns": [], "total_rows": 0}

    header = all_rows[0]
    data = all_rows[1:]

    samples_per_col = max_rows
    columns = []
    for i, hdr in enumerate(header):
        samples = []
        for row in data[:samples_per_col]:
            val = row[i] if i < len(row) else ""
            if val.strip():
                samples.append(val.strip())
        # deduplicate while preserving order
        seen = set()
        unique = []
        for s in samples:
            if s not in seen:
                seen.add(s)
                unique.append(s)
        columns.append({
            "index": i,
            "header": hdr.strip() if hdr else f"Column {i+1}",
            "samples": unique[:samples_per_col],
        })

    return {"columns": columns, "total_rows": len(data)}


def parse_csv(
    filepath: str | io.BytesIO,
    column_map: dict[int, str] | None = None,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """
    Parse a CSV file, return (normalized_rows, warnings, errors).
    Handles encoding detection, malformed rows, empty files.
    Provide column_map to override COLUMN_MAP (e.g. from the custom-table UI).
    """
    warnings: list[str] = []
    errors: list[str] = []
    cmap = column_map or COLUMN_MAP

    if isinstance(filepath, str):
        with open(filepath, "rb") as f:
            raw = f.read()
    else:
        raw = filepath.read()

    if not raw.strip():
        errors.append("File is empty.")
        return [], warnings, errors

    encoding = _detect_encoding(raw)
    if encoding != "utf-8" and encoding != "utf-8-sig":
        warnings.append(f"Detected encoding: {encoding}. Using fallback.")

    text = raw.decode(encoding, errors="replace")
    lines: list[str] = text.splitlines()
    if not lines:
        errors.append("No lines found in file.")
        return [], warnings, errors

    reader = csv.reader(lines)
    try:
        raw_rows = list(reader)
    except csv.Error as e:
        errors.append(f"CSV parsing error: {e}")
        return [], warnings, errors

    if len(raw_rows) < 2:
        errors.append("File must contain a header row and at least one data row.")
        return [], warnings, errors

    header_row = raw_rows[0]
    data_rows = raw_rows[1:]

    expected_keys = max(cmap.keys()) + 1 if cmap else 0
    if len(header_row) < expected_keys:
        warnings.append(
            f"CSV has {len(header_row)} columns, expected at least {expected_keys}. "
            "Missing columns will be empty."
        )

    rows: list[dict[str, Any]] = []
    malformed_count = 0

    for i, raw_row in enumerate(data_rows, start=2):
        try:
            row, is_empty = _normalize_row(raw_row, cmap)
            if is_empty:
                continue
            rows.append(row)
        except Exception:
            malformed_count += 1

    if malformed_count > 0:
        warnings.append(f"Skipped {malformed_count} malformed row(s).")

    if not rows:
        warnings.append("No valid data rows found after parsing.")

    return rows, warnings, errors


def find_duplicates(rows: list[dict[str, Any]]) -> set[int]:
    """Return indices of rows that have duplicate names."""
    seen: dict[str, list[int]] = {}
    for i, row in enumerate(rows):
        name = (row.get("name") or "").strip().lower()
        if name:
            seen.setdefault(name, []).append(i)
    dup_indices: set[int] = set()
    for indices in seen.values():
        if len(indices) > 1:
            dup_indices.update(indices)
    return dup_indices


def apply_filters(
    rows: list[dict[str, Any]], config: FilterConfig
) -> ProcessResult:
    """
    4-stage filter pipeline + goldmine scoring.
    1. Exclude chains by name blacklist
    2. Lead Type (no_website / diy_website / either)
    3. Min rating threshold
    4. Min reviews threshold
    """
    warnings: list[str] = []
    errors: list[str] = []

    # --- Filter 1: Exclude chains ---
    chain_lower = [c.lower() for c in config.chain_blacklist]
    after_chains: list[dict[str, Any]] = []
    removed_chain = 0
    for row in rows:
        name = (row.get("name") or "").lower()
        if any(c in name for c in chain_lower):
            removed_chain += 1
        else:
            after_chains.append(row)

    # --- Filter 2: Lead Type ---
    after_type: list[dict[str, Any]] = []
    removed_lead_type = 0
    for row in after_chains:
        website = row.get("website")

        if config.lead_type == "no_website":
            keep = not website
        elif config.lead_type == "diy_website":
            keep = bool(website) and (
                _is_diy_website(website, config.diy_keywords) or _is_social_url(website)
            )
        else:  # "either" — keep all lead types
            keep = True

        if keep:
            after_type.append(row)
        else:
            removed_lead_type += 1

    # --- Filter 3: Min Rating ---
    after_rating: list[dict[str, Any]] = []
    removed_by_rating = 0
    if config.min_rating is not None:
        for row in after_type:
            rating = row.get("rating")
            if rating is not None and rating >= config.min_rating:
                after_rating.append(row)
            else:
                removed_by_rating += 1
    else:
        after_rating = after_type[:]

    # --- Filter 4: Min Reviews ---
    after_reviews: list[dict[str, Any]] = []
    removed_by_reviews = 0
    if config.min_reviews is not None:
        for row in after_rating:
            reviews = row.get("review_count")
            if reviews is not None and reviews >= config.min_reviews:
                after_reviews.append(row)
            else:
                removed_by_reviews += 1
    else:
        after_reviews = after_rating[:]

    filtered_out = (
        removed_chain
        + removed_lead_type
        + removed_by_rating
        + removed_by_reviews
    )

    return ProcessResult(
        rows=rows,
        filtered_rows=after_reviews,
        total=len(rows),
        passed=len(after_reviews),
        filtered_out=filtered_out,
        removed_chain=removed_chain,
        removed_lead_type=removed_lead_type,
        removed_by_rating=removed_by_rating,
        removed_by_reviews=removed_by_reviews,
        warnings=warnings,
        errors=errors,
        filter_config=config,
    )


def export_csv(rows: list[dict[str, Any]], columns: list[str]) -> str:
    """Export filtered rows to CSV string."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row.get(col, "") or "" for col in columns])
    return output.getvalue()
