"""Write the workbench OpenAPI schema for frontend type generation."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pydantic import SecretStr  # noqa: E402

from akiforensics.workbench.app import create_app  # noqa: E402
from akiforensics.workbench.models import WorkbenchSettings  # noqa: E402


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    out = Path(argv[0]) if argv else Path("web/openapi.json")
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(WorkbenchSettings(
            data_dir=Path(tmp), session_token=SecretStr("export")))
        spec = app.openapi()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
