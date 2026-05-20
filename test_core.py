"""Unit tests for core.py — normalization, filtering, edge cases."""

import io
import pytest
from core import (
    parse_csv,
    apply_filters,
    find_duplicates,
    export_csv,
    score_lead,
    FilterConfig,
    ProcessResult,
    COLUMN_MAP,
    CHAIN_BLACKLIST,
    DIY_KEYWORDS,
    HIGH_TICKET_NICHES,
)


@pytest.fixture
def sample_rows():
    return [
        {"name": "Acme Co", "rating": 4.5, "review_count": 42, "phone": "555-0101", "website": "https://acme.com", "_raw": []},
        {"name": "City Bakers", "rating": 4.0, "review_count": 128, "phone": "555-0102", "website": None, "_raw": []},
        {"name": "Digital Pro", "rating": 4.2, "review_count": 17, "phone": "555-0103", "website": "https://dpro.wordpress.com", "_raw": []},
        {"name": "Green Gardens", "rating": 3.9, "review_count": 8, "phone": "555-0104", "website": "https://green.com", "_raw": []},
        {"name": "Wix Site", "rating": 4.1, "review_count": 55, "phone": "555-0105", "website": "https://mysite.wix.com", "_raw": []},
        {"name": "Metro SEO", "rating": None, "review_count": 89, "phone": "555-0106", "website": None, "_raw": []},
        {"name": "McDonald's Downtown", "rating": 3.5, "review_count": 200, "phone": "555-0200", "website": "https://mcdonalds.com", "_raw": []},
        {"name": "Smith Law Firm", "rating": 4.8, "review_count": 34, "phone": "555-0300", "website": "https://smithlaw.squarespace.com", "_raw": []},
    ]


class TestParseCSV:
    def test_basic_parse(self):
        csv_data = "GMap,Name,Rating,Reviews,Phone,Website\n"
        csv_data += "https://maps.google.com,Acme Co,4.5,42,555-0101,https://acme.com\n"
        csv_data += "https://maps.google.com,City Bakers,4.0,128,555-0102,\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert len(errors) == 0
        assert len(rows) == 2
        assert rows[0]["name"] == "Acme Co"
        assert rows[0]["rating"] == 4.5
        assert rows[0]["review_count"] == 42
        assert rows[0]["phone"] == "555-0101"
        assert rows[0]["website"] == "https://acme.com"
        assert rows[1]["website"] is None

    def test_empty_file(self):
        rows, warnings, errors = parse_csv(io.BytesIO(b""))
        assert len(errors) > 0
        assert len(rows) == 0

    def test_no_data_rows(self):
        csv_data = "Name,Rating,Reviews,Phone,Website\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert len(errors) > 0
        assert len(rows) == 0

    def test_missing_columns(self):
        csv_data = "GMap,Name\n"
        csv_data += "https://maps.google.com,Acme Co\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert len(rows) == 1
        assert rows[0]["name"] == "Acme Co"
        assert rows[0]["website"] is None

    def test_extra_columns_ignored(self):
        csv_data = "GMap,Name,Rating,Reviews,Phone,Website,Extra1,Extra2\n"
        csv_data += "https://maps.google.com,Acme Co,4.5,42,555-0101,https://acme.com,ignored,also-ignored\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert len(rows) == 1
        assert rows[0]["name"] == "Acme Co"

    def test_non_numeric_rating(self):
        csv_data = "GMap,Name,Rating,Reviews,Phone,Website\n"
        csv_data += "https://maps.google.com,Fusion Corp,invalid,31,555-0112,https://fusion.com\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert rows[0]["rating"] is None

    def test_latin1_encoding(self):
        csv_data = "GMap,Name,Rating,Reviews,Phone,Website\n"
        csv_data += "https://maps.google.com,Caf\xe9 Paris,4.5,10,555-0101,https://cafe.com\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("latin-1")))
        assert len(rows) == 1
        assert rows[0]["name"] == "Café Paris"

    def test_empty_rows_skipped(self):
        csv_data = "Name,Rating,Reviews,Phone,Website\n"
        csv_data += ",,,,\n"
        csv_data += "Acme Co,4.5,42,555-0101,https://acme.com\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert len(rows) == 1

    def test_column_warning(self):
        csv_data = "Name,Rating\n"
        csv_data += "Acme Co,4.5\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert any("columns" in w.lower() for w in warnings)

    def test_website_cleanup_garbage(self):
        csv_data = "Name,Rating,Reviews,Phone,Website\n"
        csv_data += "Fake Co,4.0,10,555-0101,n/a\n"
        csv_data += "Null Co,4.0,10,555-0102,null\n"
        csv_data += "None Co,4.0,10,555-0103,None\n"
        rows, warnings, errors = parse_csv(io.BytesIO(csv_data.encode("utf-8")))
        assert all(r["website"] is None for r in rows)


class TestApplyFilters:
    # --- Filter 1: Chain exclusion ---
    def test_chain_exclusion(self, sample_rows):
        config = FilterConfig(lead_type="either", min_rating=None, min_reviews=None)
        result = apply_filters(sample_rows, config)
        passed_names = {r["name"] for r in result.filtered_rows}
        assert "McDonald's Downtown" not in passed_names
        assert result.removed_chain == 1

    def test_custom_chain_blacklist(self, sample_rows):
        config = FilterConfig(
            lead_type="either",
            min_rating=None,
            min_reviews=None,
            chain_blacklist=["acme"],
        )
        result = apply_filters(sample_rows, config)
        passed_names = {r["name"] for r in result.filtered_rows}
        assert "Acme Co" not in passed_names
        assert result.removed_chain == 1

    # --- Filter 2: Lead Type ---
    def test_lead_type_no_website(self, sample_rows):
        config = FilterConfig(lead_type="no_website", min_rating=None, min_reviews=None)
        result = apply_filters(sample_rows, config)
        passed_names = {r["name"] for r in result.filtered_rows}
        assert "City Bakers" in passed_names
        assert "Metro SEO" in passed_names
        assert "Acme Co" not in passed_names
        assert result.removed_lead_type == 5  # 4 custom sites + McDonald's (chain) but Mc removed by chain first, so 4 lead type

    def test_lead_type_diy_website(self, sample_rows):
        config = FilterConfig(lead_type="diy_website", min_rating=None, min_reviews=None)
        result = apply_filters(sample_rows, config)
        passed_names = {r["name"] for r in result.filtered_rows}
        # Digital Pro (wordpress.com), Wix Site (wix.com), Smith Law Firm (squarespace.com)
        assert "Digital Pro" in passed_names
        assert "Wix Site" in passed_names
        assert "Smith Law Firm" in passed_names
        # City Bakers and Metro SEO have no website -> excluded from diy
        assert "City Bakers" not in passed_names
        # Acme Co, Green Gardens are custom sites -> excluded
        assert "Acme Co" not in passed_names

    def test_lead_type_either(self, sample_rows):
        config = FilterConfig(lead_type="either", min_rating=None, min_reviews=None)
        result = apply_filters(sample_rows, config)
        passed_names = {r["name"] for r in result.filtered_rows}
        # "either" keeps ALL leads regardless of website type
        assert "City Bakers" in passed_names  # no website
        assert "Metro SEO" in passed_names  # no website
        assert "Digital Pro" in passed_names  # DIY
        assert "Wix Site" in passed_names  # DIY
        assert "Smith Law Firm" in passed_names  # DIY
        assert "Acme Co" in passed_names  # custom site
        assert "Green Gardens" in passed_names  # custom site
        # Chain removed first
        assert "McDonald's Downtown" not in passed_names

    # --- Filter 3: Min Rating ---
    def test_min_rating_filter(self, sample_rows):
        config = FilterConfig(
            lead_type="either",
            min_rating=4.0,
            min_reviews=None,
        )
        result = apply_filters(sample_rows, config)
        passed_names = {r["name"] for r in result.filtered_rows}
        assert "Green Gardens" not in passed_names  # 3.9
        assert "City Bakers" in passed_names  # 4.0
        assert "Metro SEO" not in passed_names  # None
        assert result.removed_by_rating >= 1

    # --- Filter 4: Min Reviews ---
    def test_min_reviews_filter(self, sample_rows):
        config = FilterConfig(
            lead_type="either",
            min_rating=None,
            min_reviews=20,
        )
        result = apply_filters(sample_rows, config)
        passed_names = {r["name"] for r in result.filtered_rows}
        # After chain (McDonald's removed) + lead type (Acme, Green Gardens removed)
        # Remaining: City Bakers(128), Metro SEO(89), Digital Pro(17), Wix Site(55), Smith(34)
        assert "Digital Pro" not in passed_names  # 17 < 20
        assert "Wix Site" in passed_names  # 55 >= 20

    # --- Pipeline order ---
    def test_pipeline_order(self, sample_rows):
        """Chains removed first so they never reach lead_type."""
        config = FilterConfig(
            lead_type="no_website",
            min_rating=None,
            min_reviews=None,
        )
        result = apply_filters(sample_rows, config)
        # McDonald's is a chain with a website → removed by chain filter, not counted as lead_type
        assert result.removed_chain == 1
        # lead_type (no_website) removes remaining leads with websites: Acme, Digital Pro, Green Gardens, Wix Site, Smith Law Firm = 5
        assert result.removed_lead_type == 5

    # --- Edge cases ---
    def test_all_passthrough(self, sample_rows):
        config = FilterConfig(
            lead_type="either",
            chain_blacklist=[],
            min_rating=None,
            min_reviews=None,
        )
        result = apply_filters(sample_rows, config)
        # "either" keeps ALL leads (no website + DIY + custom), empty blacklist removes none
        assert result.passed == 8
        assert result.removed_chain == 0
        assert result.removed_lead_type == 0

    def test_empty_rows(self):
        result = apply_filters([], FilterConfig())
        assert result.total == 0
        assert result.passed == 0

    def test_default_config(self):
        config = FilterConfig()
        assert config.lead_type == "no_website"
        assert config.chain_blacklist == CHAIN_BLACKLIST
        assert config.diy_keywords == DIY_KEYWORDS
        assert config.min_rating == 4.0
        assert config.min_reviews == 5


class TestFindDuplicates:
    def test_no_duplicates(self, sample_rows):
        dups = find_duplicates(sample_rows)
        assert len(dups) == 0

    def test_duplicates_found(self):
        rows = [
            {"name": "Acme Co", "website": "https://a.com", "_raw": []},
            {"name": "ACME CO", "website": "https://b.com", "_raw": []},
            {"name": "Unique Co", "website": "https://c.com", "_raw": []},
        ]
        dups = find_duplicates(rows)
        assert dups == {0, 1}

    def test_empty_names(self):
        rows = [
            {"name": None, "website": "https://a.com", "_raw": []},
            {"name": "", "website": "https://b.com", "_raw": []},
        ]
        dups = find_duplicates(rows)
        assert len(dups) == 0


class TestExportCSV:
    def test_basic_export(self):
        rows = [
            {"name": "Acme Co", "website": "https://acme.com"},
            {"name": "Green Gardens", "website": "https://green.com"},
        ]
        output = export_csv(rows, ["name", "website"])
        assert "Acme Co" in output
        assert "https://acme.com" in output

    def test_missing_fields(self):
        rows = [
            {"name": "Acme Co"},
        ]
        output = export_csv(rows, ["name", "website"])
        assert ",," not in output[-4:]


class TestScoreLead:
    def test_no_website(self):
        lead = {"name": "A", "website": None, "rating": 3.0, "review_count": 5}
        assert score_lead(lead) == 3  # +3 no website

    def test_diy_website(self):
        lead = {"name": "B", "website": "https://dpro.wordpress.com", "rating": 3.0, "review_count": 5}
        assert score_lead(lead) == 2  # +2 DIY website (wordpress.com in diy_keywords)

    def test_social_website(self):
        lead = {"name": "C", "website": "https://facebook.com/mybusiness", "rating": 3.0, "review_count": 5}
        assert score_lead(lead) == 2  # +2 social URL

    def test_high_rating(self):
        lead = {"name": "D", "website": "https://custom.com", "rating": 4.5, "review_count": 5}
        assert score_lead(lead) == 2  # +2 rating >= 4.5 (not DIY so no +2 there)

    def test_many_reviews(self):
        lead = {"name": "E", "website": "https://custom.com", "rating": 3.0, "review_count": 21}
        assert score_lead(lead) == 1  # +1 reviews > 20

    def test_high_ticket_niche(self):
        lead = {"name": "Downtown Dentist", "website": None, "rating": 3.0, "review_count": 5}
        assert score_lead(lead) == 5  # +3 no website +2 high-ticket (dentist in name)

    def test_high_ticket_in_name_not_category(self):
        lead = {"name": "Elite Attorney Group", "website": None, "rating": 3.0, "review_count": 5}
        assert score_lead(lead) == 5  # +3 no website +2 high-ticket (attorney in name)

    def test_max_score(self):
        lead = {"name": "Gold Mine Dentist", "website": None, "rating": 5.0, "review_count": 100, "phone": "555-0101"}
        assert score_lead(lead) == 8  # 3(no website) + 2(rating) + 1(reviews) + 2(high-ticket: dentist)

    def test_zero_score(self):
        lead = {"name": "H", "website": "https://custom.com", "rating": 2.0, "review_count": 10}
        assert score_lead(lead) == 0

    def test_missing_fields(self):
        lead = {"name": "I"}
        assert score_lead(lead) == 3  # only no website applies
