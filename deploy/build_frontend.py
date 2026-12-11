import json
import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "frontend"
OUTPUT = ROOT / "dist"


def main() -> None:
    api_base_url = os.environ.get("CAMPUSBITE_API_BASE_URL", "").strip().rstrip("/")
    parsed = urlsplit(api_base_url)
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not parsed.path.rstrip("/").endswith("/api/v1")
    ):
        raise SystemExit(
            "Set CAMPUSBITE_API_BASE_URL to the HTTPS backend URL ending in /api/v1."
        )

    shutil.copytree(SOURCE, OUTPUT, dirs_exist_ok=True)
    config = (
        "window.CAMPUSBITE_CONFIG = Object.freeze({apiBaseUrl: "
        + json.dumps(api_base_url)
        + "});\n"
    )
    (OUTPUT / "js" / "config.js").write_text(config, encoding="utf-8")


if __name__ == "__main__":
    main()
