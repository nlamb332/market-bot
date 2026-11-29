"""Build the robot response index from the Lessons workbook using only the standard library."""

import argparse
import hashlib
import json
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WORKBOOK = ROOT / "docs/Market_Bot_Lessons_and_Buckets.xlsx"
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

DEFAULT_TRIGGERS = {
    "marketing": [
        "marketing",
        "marketing basics",
        "marketing fundamentals",
        "what is marketing",
        "marketing mix",
        "seven ts",
        "seven t s",
    ],
    "strategy": ["strategy", "strategic", "strategic planning", "marketing plan"],
    "goals": ["goals", "goal", "goal setting", "objectives", "objective", "issue tree"],
    "growth": ["growth", "penetration", "usage", "market size", "TAM", "SOM"],
    "value": ["value", "customer value", "perceived value", "value creation", "jobs to be done"],
    "segmentation": ["segmentation", "segment", "segments", "customer segments", "market segments"],
    "targeting": ["targeting", "target market", "target customer", "core target"],
    "positioning": [
        "positioning",
        "positioning statement",
        "position",
        "frame of reference",
        "value proposition",
        "reasons to believe",
        "benefit ladder",
        "made framework",
    ],
    "research": ["research", "customer insights", "market research", "qualitative", "quantitative"],
    "marketing_math": [
        "marketing math",
        "contribution margin",
        "operating margin",
        "break even",
        "breakeven",
        "cannibalization",
        "markup",
    ],
    "pricing": ["pricing", "price", "prices", "price strategy", "willingness to pay"],
    "branding": [
        "branding",
        "brand",
        "brand equity",
        "brand identity",
        "brand architecture",
        "brand extension",
    ],
    "advertising": ["advertising", "ad", "ads", "creative brief", "ADPLAN", "ad plan"],
    "customer_experience": [
        "customer experience",
        "experience",
        "service",
        "customer journey",
        "satisfaction",
        "service recovery",
    ],
    "customer_lifetime_value": [
        "customer lifetime value",
        "lifetime value",
        "CLV",
        "c l v",
        "retention",
        "customer retention",
    ],
}


def read_lessons(path):
    """Read IDs, Value, and Keys; preserve wording and many-to-many memberships."""
    with zipfile.ZipFile(path) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = [
                "".join(item.itertext())
                for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))
            ]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheet = next((s for s in workbook.find("s:sheets", NS) if s.get("name") == "Lessons"), None)
        if sheet is None:
            raise ValueError("Workbook must contain a Lessons tab")
        relationships = {
            r.get("Id"): r.get("Target")
            for r in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        }
        target = relationships[sheet.get(f"{{{REL}}}id")]
        target = target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
        tree = ET.fromstring(archive.read(posixpath.normpath(target)))
        rows = []
        for row in tree.findall("s:sheetData/s:row", NS):
            cells = {}
            for cell in row:
                column = re.match(r"[A-Z]+", cell.get("r")).group()
                if cell.find("s:f", NS) is not None:
                    raise ValueError("Lesson cells must contain text, not formulas")
                value = cell.find("s:v", NS)
                if cell.get("t") == "s":
                    text = shared[int(value.text)]
                elif cell.get("t") == "inlineStr":
                    text = "".join(cell.find("s:is", NS).itertext())
                else:
                    text = value.text if value is not None else ""
                cells[column] = text
            rows.append(cells)
    columns = None
    lessons, identifiers = [], set()
    for row in rows:
        if columns is None:
            fields = {}
            for column, text in row.items():
                text = text.strip().casefold()
                if text == "lesson id":
                    fields["id"] = column
                elif text.startswith("value"):
                    fields["value"] = column
                elif text.startswith("keys"):
                    fields["keys"] = column
            if len(fields) == 3:
                columns = fields
            continue
        values = {name: row.get(column, "").strip() for name, column in columns.items()}
        if not any(values.values()):
            continue
        if not all(values.values()):
            raise ValueError(f"Incomplete lesson row: {values['id']!r}")
        if values["id"] in identifiers:
            raise ValueError(f"Duplicate lesson ID: {values['id']}")
        identifiers.add(values["id"])
        keys = [key.strip() for key in values["keys"].splitlines() if key.strip()]
        if not keys or len(keys) != len(set(keys)):
            raise ValueError(f"Empty or duplicate keys for {values['id']}")
        lessons.append({"id": values["id"], "value": values["value"], "keys": keys})
    if not lessons:
        raise ValueError("No lessons found under Lesson ID, Value, and Keys headers")
    counts = Counter(key for lesson in lessons for key in lesson["keys"])
    too_small = {key: count for key, count in counts.items() if count < 3}
    if too_small:
        raise ValueError(f"Every bucket needs at least three lessons: {too_small}")
    return lessons


def build_catalog(workbook, previous):
    lessons = read_lessons(workbook)
    keys = {key for lesson in lessons for key in lesson["keys"]}
    existing = {c["id"]: c["triggers"] for c in previous.get("categories", [])}
    # Preserve custom aliases on later imports, after the example bank is replaced.
    aliases = existing if "lessons" in previous else {}
    order = [key for key in DEFAULT_TRIGGERS if key in keys] + sorted(
        keys - DEFAULT_TRIGGERS.keys()
    )
    return {
        "schema_version": 2,
        "content_note": "Noah's condensed, reviewed lessons. Values and bucket keys are imported verbatim from the Lessons tab.",
        "source_document": {
            "path": "docs/" + workbook.name,
            "sha256": hashlib.sha256(workbook.read_bytes()).hexdigest(),
            "sheet": "Lessons",
        },
        "identity_triggers": previous["identity_triggers"],
        "identity_response": previous["identity_response"],
        "fallback_response": "I didn't catch a topic I know. Try strategy, positioning, growth, pricing, branding, or customer experience.",
        "lessons": lessons,
        "categories": [
            {
                "id": key,
                "triggers": aliases.get(key, DEFAULT_TRIGGERS.get(key, [key.replace("_", " ")])),
            }
            for key in order
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--output", type=Path, default=ROOT / "data/responses.json")
    parser.add_argument("--check", action="store_true", help="Check that JSON matches the workbook")
    args = parser.parse_args()
    existing = json.loads(args.output.read_text(encoding="utf-8"))
    catalog = build_catalog(args.workbook, existing)
    if args.check:
        if catalog != existing:
            print("Response data is out of sync; run scripts/import_lessons.py", file=sys.stderr)
            return 1
    else:
        args.output.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(
        f"{'Checked' if args.check else 'Imported'} {len(catalog['lessons'])} lessons in {len(catalog['categories'])} buckets"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
