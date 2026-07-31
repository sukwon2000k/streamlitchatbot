"""Streamlit Community Cloud 업로드 전 배포 설정을 점검한다.

실행:
    python scripts/cloud_preflight.py

실제 API 키 값은 출력하지 않고 존재 여부만 표시한다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.settings import Settings  # noqa: E402


def main() -> None:
    settings = Settings()
    required = [
        ROOT / "app.py",
        ROOT / "requirements.txt",
        ROOT / ".gitignore",
        ROOT / ".streamlit" / "config.toml",
        ROOT / ".streamlit" / "secrets.toml.example",
        settings.curriculum_path,
        settings.rag_path,
        settings.public_quiz_path,
        settings.private_answer_path,
    ]

    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    safety = {
        "env_is_ignored": ".env" in gitignore,
        "streamlit_secrets_is_ignored": ".streamlit/secrets.toml" in gitignore,
        "runtime_sessions_are_ignored": "runtime/sessions/" in gitignore,
        "vector_db_is_ignored": "vector_db/chroma_sqld/" in gitignore,
    }

    report = {
        "pass": all(path.exists() for path in required) and all(safety.values()),
        "required_files": {
            str(path.relative_to(ROOT)): path.exists() for path in required
        },
        "security": safety,
        "configuration": {
            "api_key_configured": bool(settings.openai_api_key),
            "deployment_mode": settings.deployment_mode,
            "multi_user_mode": settings.multi_user_mode,
            "auto_build_rag_index": settings.auto_build_rag_index,
            "admin_tools_available": settings.admin_tools_available,
            "max_llm_calls_per_session": settings.max_llm_calls_per_session,
            "show_debug_errors": settings.show_debug_errors,
            "public_mode": settings.public_mode,
            "show_tech_details": settings.show_tech_details,
            "show_answer_sources": settings.show_answer_sources,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))

    if not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
