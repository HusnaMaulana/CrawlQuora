"""
Utils/json_utils.py
Shared JSON helpers — mirrors the same utils used in the Reddit crawler.
"""

import json
import os
from pathlib import Path


def load_existing_ids(output_file: str, id_field: str = "id") -> set:
    """
    Load already-collected IDs from an existing JSON output file.
    Returns an empty set if the file doesn't exist or is malformed.
    """
    path = Path(output_file)
    if not path.exists():
        return set()
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
        # Support both a bare list and {"posts": [...]} envelope
        if isinstance(data, list):
            records = data
        elif isinstance(data, dict):
            # Try common envelope keys
            records = data.get("posts") or data.get("items") or data.get("data") or []
        else:
            records = []
        return {r[id_field] for r in records if id_field in r}
    except Exception:
        return set()


def append_json(output_file: str, new_records: list[dict]) -> None:
    """
    Append `new_records` to `output_file`.
    - Creates the file if it doesn't exist.
    - Keeps existing records intact.
    - Writes a bare JSON array (same format as Reddit crawler).
    """
    if not new_records:
        return

    path = Path(output_file)
    os.makedirs(path.parent, exist_ok=True)

    existing: list[dict] = []
    if path.exists():
        try:
            with path.open(encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                existing = data
            elif isinstance(data, dict):
                existing = (
                    data.get("posts") or data.get("items") or data.get("data") or []
                )
        except Exception:
            existing = []

    combined = existing + new_records

    with path.open("w", encoding="utf-8") as f:
        json.dump(combined, f, ensure_ascii=False, indent=2)
