"""명령행에서 SQLD RAG 자료를 Chroma Vector DB로 색인한다.

실행:
    python scripts/ingest_chroma.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# scripts 폴더에서 실행해도 src 패키지를 찾을 수 있게 프로젝트 루트를 추가한다.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.rag_service import RAGService  # noqa: E402
from src.settings import Settings  # noqa: E402


def main() -> None:
    """환경설정을 읽고 RAGService.build_index() 결과를 JSON으로 출력한다."""

    settings = Settings()
    service = RAGService(
        data_path=settings.rag_path,
        vector_db_dir=settings.vector_db_dir,
        collection_name=settings.collection_name,
        embedding_model=settings.embedding_model,
        api_key=settings.openai_api_key,
    )
    report = service.build_index(reset=True)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
