"""47Leads CLI — batch CSV filtering from the command line."""

import argparse
import sys
import os
from core import parse_csv, apply_filters, export_csv, FilterConfig, CHAIN_BLACKLIST, DIY_KEYWORDS


EXPORT_COLUMNS = ["name", "rating", "review_count", "phone", "website", "google_maps_link"]


def main():
    parser = argparse.ArgumentParser(
        prog="47leads",
        description="Filter leads exported from Instant Data Scraper.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    filter_parser = sub.add_parser("filter", help="Filter a CSV file")
    filter_parser.add_argument("input", help="Path to input CSV file")
    filter_parser.add_argument(
        "-o", "--output", default=None, help="Output CSV path (default: <input>_filtered.csv)"
    )
    filter_parser.add_argument(
        "--lead-type",
        choices=["no_website", "diy_website", "either"],
        default="no_website",
        help="Lead type filter (default: no_website)",
    )
    filter_parser.add_argument(
        "--min-rating", type=float, default=4.0, help="Minimum rating threshold (default: 4.0)"
    )
    filter_parser.add_argument(
        "--min-reviews", type=int, default=5, help="Minimum review count (default: 5)"
    )
    filter_parser.add_argument(
        "--no-chain-filter", action="store_true", help="Disable chain blacklist filter"
    )

    args = parser.parse_args()

    if args.command == "filter":
        if not os.path.exists(args.input):
            print(f"Error: File not found: {args.input}")
            sys.exit(1)

        if not args.input.lower().endswith(".csv"):
            print("Error: File must be a CSV.")
            sys.exit(1)

        rows, warnings, errors = parse_csv(args.input)

        for e in errors:
            print(f"ERROR: {e}")
        for w in warnings:
            print(f"WARNING: {w}")

        if errors:
            sys.exit(1)

        chain_blacklist = [] if args.no_chain_filter else CHAIN_BLACKLIST

        config = FilterConfig(
            lead_type=args.lead_type,
            chain_blacklist=chain_blacklist,
            min_rating=args.min_rating,
            min_reviews=args.min_reviews,
        )

        result = apply_filters(rows, config)

        print(f"\nLeads loaded:   {result.total}")
        print(f"Leads passed:   {result.passed}")
        print(f"Leads filtered: {result.filtered_out}")
        if result.removed_chain > 0:
            print(f"  - Chains:      {result.removed_chain}")
        if result.removed_lead_type > 0:
            print(f"  - Lead Type:   {result.removed_lead_type}")
        if result.removed_by_rating > 0:
            print(f"  - Min Rating:  {result.removed_by_rating}")
        if result.removed_by_reviews > 0:
            print(f"  - Min Reviews: {result.removed_by_reviews}")

        output_path = args.output
        if output_path is None:
            base, _ = os.path.splitext(args.input)
            output_path = f"{base}_filtered.csv"

        csv_out = export_csv(result.filtered_rows, EXPORT_COLUMNS)
        with open(output_path, "w", encoding="utf-8", newline="") as f:
            f.write(csv_out)

        print(f"\nOutput written to: {output_path}")


if __name__ == "__main__":
    main()
