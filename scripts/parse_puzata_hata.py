from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.parsers.puzata_hata import DEFAULT_URL, PuzataHataParser


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Standalone Puzata Hata (ChoiceQR) menu parser."
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="ChoiceQR takeaway URL")
    parser.add_argument(
        "--out", default="docs/data/puzata_hata.json", help="Output JSON path"
    )
    args = parser.parse_args()

    data = asyncio.run(PuzataHataParser().fetch_menu(url=args.url))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(out_path)

    with_kcal = sum(1 for x in data["items"] if x.get("kcal_100g"))
    with_img = sum(1 for x in data["items"] if x.get("image_url"))
    print(
        f"Puzata Hata saved to {out_path} | "
        f"place={data['place_name']} | "
        f"categories={len(data['categories'])} | "
        f"items={data['total_items']} | "
        f"kcal={with_kcal} | images={with_img}"
    )


if __name__ == "__main__":
    main()
