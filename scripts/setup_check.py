"""필수 Python 모듈·데이터 파일·API 키 설정 여부를 점검한다.

실행:
    python scripts/setup_check.py
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.settings import Settings  # noqa: E402


MODULES = [
    "streamlit",
    "dotenv",
    "langchain",
    "langchain_openai",
    "langchain_chroma",
    "langchain_text_splitters",
    "langgraph",
    "chromadb",
]


def main() -> None:
    """환경 점검 결과를 JSON으로 보여 주고 필수 항목 누락 시 종료코드 1을 낸다."""

    settings = Settings()
    modules: dict[str, dict[str, object]] = {}

    for name in MODULES:
        try:
            module = importlib.import_module(name)
            modules[name] = {
                "installed": True,
                "version": getattr(module, "__version__", "unknown"),
            }
        except Exception as exc:
            modules[name] = {"installed": False, "error": str(exc)}

    required_paths = [
        settings.curriculum_path,
        settings.rag_path,
        settings.public_quiz_path,
        settings.private_answer_path,
    ]
    files = {
        str(path.relative_to(settings.root_dir)): path.exists()
        for path in required_paths
    }

    report = {
        "python": sys.version,
        "modules": modules,
        "files": files,
        "openai_api_key_set": bool(settings.openai_api_key),
        "deployment": {
            "mode": settings.deployment_mode,
            "multi_user_mode": settings.multi_user_mode,
            "auto_build_rag_index": settings.auto_build_rag_index,
            "max_llm_calls_per_session": settings.max_llm_calls_per_session,
            "admin_tools_available": settings.admin_tools_available,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))

    modules_ok = all(item["installed"] for item in modules.values())
    files_ok = all(files.values())
    if not modules_ok or not files_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
