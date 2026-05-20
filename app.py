"""47Leads Flask web UI — upload, map columns, filter, and export leads."""

import io
import os
import webbrowser
import threading
import time
from flask import Flask, render_template, request, jsonify, Response

from core import (
    preview_csv,
    parse_csv,
    apply_filters,
    export_csv,
    find_duplicates,
    score_lead,
    get_website_label,
    FilterConfig,
    ProcessResult,
    CHAIN_BLACKLIST,
    DIY_KEYWORDS,
)

app = Flask(__name__)
app.secret_key = "47leads-local-dev-key"

_store: dict = {
    "raw_bytes": b"",
    "rows": [],
    "filtered_rows": [],
    "warnings": [],
    "errors": [],
    "duplicates": [],
    "column_map": {},
    "config": FilterConfig(),
}


def _serialize_rows(rows, diy_keywords=None):
    result = []
    for r in rows:
        website = r.get("website")
        result.append({
            "name": r.get("name"),
            "rating": r.get("rating"),
            "review_count": r.get("review_count"),
            "phone": r.get("phone"),
            "website": website,
            "website_label": get_website_label(website, diy_keywords),
            "google_maps_link": r.get("google_maps_link"),
            "score": score_lead(r, diy_keywords),
        })
    result.sort(key=lambda x: x["score"], reverse=True)
    return result


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/upload", methods=["POST"])
def upload():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"error": "No file provided."}), 400

    if not f.filename.lower().endswith(".csv"):
        return jsonify({"error": "File must be a CSV."}), 400

    raw = f.read()
    preview = preview_csv(io.BytesIO(raw))

    if not preview["columns"]:
        return jsonify({"error": "Could not parse CSV columns."}), 400

    _store["raw_bytes"] = raw
    _store["rows"] = []
    _store["filtered_rows"] = []
    _store["warnings"] = []
    _store["errors"] = []
    _store["duplicates"] = []
    _store["config"] = FilterConfig()

    return jsonify({
        "columns": preview["columns"],
        "total_rows": preview["total_rows"],
    })


@app.route("/api/map", methods=["POST"])
def map_columns():
    data = request.get_json() or {}
    col_mapping = data.get("column_map", {})

    if not col_mapping:
        return jsonify({"error": "No column mapping provided."}), 400

    column_map = {}
    for idx_str, field_name in col_mapping.items():
        idx = int(idx_str)
        if field_name != "ignore":
            column_map[idx] = field_name

    _store["column_map"] = column_map

    raw = _store.get("raw_bytes", b"")
    if not raw:
        return jsonify({"error": "No data uploaded. Please upload a CSV first."}), 400

    rows, warnings, errors = parse_csv(io.BytesIO(raw), column_map)

    if errors:
        return jsonify({"error": "; ".join(errors), "warnings": warnings}), 400

    dups = list(find_duplicates(rows))

    _store["rows"] = rows
    _store["warnings"] = warnings
    _store["errors"] = errors
    _store["duplicates"] = dups

    result = apply_filters(rows, _store["config"])
    _store["filtered_rows"] = result.filtered_rows

    dup_warning = ""
    if dups:
        dup_warning = f"Found {len(dups)} duplicate lead(s) — highlighted in table."

    config = _store["config"]
    return jsonify({
        "rows": _serialize_rows(rows, config.diy_keywords),
        "filtered_rows": _serialize_rows(result.filtered_rows, config.diy_keywords),
        "total": result.total,
        "passed": result.passed,
        "filtered_out": result.filtered_out,
        "removed_chain": result.removed_chain,
        "removed_lead_type": result.removed_lead_type,
        "removed_by_rating": result.removed_by_rating,
        "removed_by_reviews": result.removed_by_reviews,
        "warnings": warnings + ([dup_warning] if dup_warning else []),
        "config": {
            "lead_type": config.lead_type,
            "chain_blacklist": config.chain_blacklist,
            "diy_keywords": config.diy_keywords,
            "min_rating": config.min_rating,
            "min_reviews": config.min_reviews,
        },
    })


@app.route("/api/filter", methods=["POST"])
def filter_leads():
    data = request.get_json() or {}

    lead_type = data.get("lead_type", "no_website")

    raw_rating = data.get("min_rating")
    try:
        min_rating = float(raw_rating) if raw_rating not in (None, "") else 4.0
    except (ValueError, TypeError):
        min_rating = 4.0

    raw_reviews = data.get("min_reviews")
    try:
        min_reviews = int(raw_reviews) if raw_reviews not in (None, "") else 5
    except (ValueError, TypeError):
        min_reviews = 5

    config = FilterConfig(
        lead_type=lead_type,
        chain_blacklist=data.get("chain_blacklist", CHAIN_BLACKLIST),
        diy_keywords=data.get("diy_keywords", DIY_KEYWORDS),
        min_rating=min_rating,
        min_reviews=min_reviews,
    )
    _store["config"] = config

    result = apply_filters(_store["rows"], config)
    _store["filtered_rows"] = result.filtered_rows

    return jsonify({
        "filtered_rows": _serialize_rows(result.filtered_rows, config.diy_keywords),
        "passed": result.passed,
        "filtered_out": result.filtered_out,
        "removed_chain": result.removed_chain,
        "removed_lead_type": result.removed_lead_type,
        "removed_by_rating": result.removed_by_rating,
        "removed_by_reviews": result.removed_by_reviews,
    })


@app.route("/api/export")
def export_leads():
    rows = _store.get("filtered_rows", [])
    if not rows:
        return jsonify({"error": "No data to export."}), 400

    columns = ["name", "rating", "review_count", "phone", "website", "google_maps_link"]
    csv_data = export_csv(rows, columns)

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=leads_filtered.csv",
        },
    )


def open_browser():
    time.sleep(0.5)
    webbrowser.open("http://localhost:5000")


def find_port(start=5000, max_attempts=3):
    import socket
    for port in range(start, start + max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return None


if __name__ == "__main__":
    port = find_port()
    if port is None:
        print("Error: Could not find an available port (tried 5000-5002).")
        os._exit(1)

    if port != 5000:
        print(f"Port 5000 in use, using port {port}.")

    url = f"http://localhost:{port}"
    print(f"47Leads running at {url}")
    print("Open your browser to the address above if it doesn't open automatically.")

    try:
        threading.Thread(target=open_browser, daemon=True).start()
    except Exception:
        pass

    app.run(host="127.0.0.1", port=port, debug=False)
