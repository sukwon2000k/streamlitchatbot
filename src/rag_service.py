"""SQLD RAG 자료의 로딩·인덱싱·검색을 담당하는 모듈.

검색 경로는 두 가지다.
- Chroma 벡터 검색: API 키와 유효한 임베딩 인덱스가 모두 있을 때 사용
- 로컬 키워드 검색: API 키·인덱스가 없거나 외부 검색이 실패했을 때 사용

Streamlit Community Cloud의 실행 중 생성 파일은 재시작 후 사라질 수 있다.
그래서 원본 JSONL의 해시와 임베딩 모델을 기록한 완료 마커를 두고, 필요하면
앱 시작 시 인덱스를 다시 만들 수 있도록 ``ensure_index``를 제공한다.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TOKEN_PATTERN = re.compile(r"[가-힣A-Za-z0-9_]+")
_INDEX_BUILD_LOCK = threading.Lock()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """JSONL 파일을 한 줄씩 읽고 행 번호가 포함된 오류를 제공한다."""

    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as file:
        for line_no, raw_line in enumerate(file, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL 오류: {path} {line_no}행") from exc
    return rows


def tokenize(text: str) -> list[str]:
    """키워드 폴백 검색에 사용할 한글·영문·숫자 토큰을 추출한다."""

    return [token.lower() for token in TOKEN_PATTERN.findall(text)]


def file_sha256(path: Path) -> str:
    """원본 자료가 바뀌었는지 확인할 SHA-256 해시를 반환한다."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now_iso() -> str:
    """인덱스 생성 시각을 UTC ISO 문자열로 반환한다."""

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def chroma_metadata(row: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Chroma가 저장할 수 있는 기본 타입으로 메타데이터를 정규화한다."""

    keep = {
        "record_id",
        "cert_id",
        "cert_name",
        "doc_type",
        "subject_id",
        "subject",
        "major_topic",
        "topic_id",
        "topic",
        "section_path",
        "difficulty",
        "dbms",
        "source_type",
        "source_tier",
        "copyright_status",
        "updated_at",
    }

    metadata: dict[str, str | int | float | bool] = {}
    for key in keep:
        value = row.get(key)
        if isinstance(value, (str, int, float, bool)):
            metadata[key] = value

    metadata["source_ids"] = ", ".join(str(x) for x in row.get("source_ids", []))
    metadata["keywords"] = ", ".join(str(x) for x in row.get("keywords", []))
    return metadata


class RAGService:
    """RAG JSONL과 Chroma Vector DB를 하나의 검색 인터페이스로 묶는다."""

    def __init__(
        self,
        *,
        data_path: Path,
        vector_db_dir: Path,
        collection_name: str,
        embedding_model: str,
        api_key: str,
    ) -> None:
        self.data_path = Path(data_path)
        self.vector_db_dir = Path(vector_db_dir)
        self.collection_name = collection_name
        self.embedding_model = embedding_model
        self.api_key = api_key
        self.index_meta_path = self.vector_db_dir / ".sqld_index_meta.json"

        self.records = load_jsonl(self.data_path)
        self._record_by_id: dict[str, dict[str, Any]] = {}
        self._local_index: list[dict[str, Any]] = []
        self._rebuild_memory_indexes()

    @property
    def record_count(self) -> int:
        """현재 로딩된 RAG 레코드 수를 반환한다."""

        return len(self.records)

    def refresh_records(self) -> None:
        """원본 JSONL을 다시 읽어 로컬 검색 자료를 갱신한다."""

        self.records = load_jsonl(self.data_path)
        self._rebuild_memory_indexes()

    def _rebuild_memory_indexes(self) -> None:
        """record_id 조회표와 API 없는 키워드 검색표를 다시 만든다."""

        self._record_by_id = {
            str(row.get("record_id")): row
            for row in self.records
            if row.get("record_id")
        }
        self._local_index = self._build_local_index()

    def _build_local_index(self) -> list[dict[str, Any]]:
        """API 없이 사용할 간단한 단어 빈도 인덱스를 메모리에 만든다."""

        index: list[dict[str, Any]] = []
        for row in self.records:
            text = str(row.get("embedding_text") or row.get("text") or "")
            index.append(
                {
                    "row": row,
                    "tokens": Counter(tokenize(text)),
                    "normalized": text.lower(),
                }
            )
        return index

    # --------------------------------------------------
    # 인덱스 상태 확인
    # --------------------------------------------------

    def _expected_index_metadata(self) -> dict[str, Any]:
        """현재 원본 자료와 설정에서 기대되는 인덱스 정보를 만든다."""

        return {
            "source_sha256": file_sha256(self.data_path),
            "embedding_model": self.embedding_model,
            "collection": self.collection_name,
        }

    def index_metadata(self) -> dict[str, Any]:
        """완료 마커를 읽고 손상됐으면 빈 dict를 반환한다."""

        if not self.index_meta_path.is_file():
            return {}
        try:
            loaded = json.loads(self.index_meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return loaded if isinstance(loaded, dict) else {}

    def vector_index_ready(self) -> bool:
        """현재 자료·모델과 일치하는 Chroma 인덱스가 완성됐는지 확인한다."""

        if not self.vector_db_dir.exists() or not self.index_meta_path.is_file():
            return False

        # 완료 마커 외에 실제 Chroma 파일이 하나 이상 있어야 한다.
        data_files = [
            path
            for path in self.vector_db_dir.rglob("*")
            if path.is_file() and path != self.index_meta_path
        ]
        if not data_files:
            return False

        actual = self.index_metadata()
        expected = self._expected_index_metadata()
        return all(actual.get(key) == value for key, value in expected.items())

    def mode_label(self) -> str:
        """현재 실제로 사용할 검색 방식의 화면 표시명을 반환한다."""

        if self.vector_index_ready() and self.api_key:
            return "Chroma 벡터 RAG"
        return "로컬 키워드 검색(데모 폴백)"

    # --------------------------------------------------
    # Vector DB 인덱스 생성
    # --------------------------------------------------

    def ensure_index(self, *, force: bool = False) -> dict[str, Any]:
        """유효한 인덱스가 없을 때만 생성하고 결과를 반환한다."""

        if self.vector_index_ready() and not force:
            meta = self.index_metadata()
            return {
                "status": "already_ready",
                "original_records": self.record_count,
                "stored_documents": int(meta.get("stored_documents", 0)),
                "path": str(self.vector_db_dir),
                "collection": self.collection_name,
                "embedding_model": self.embedding_model,
            }
        return self.build_index(reset=True)

    def build_index(self, *, reset: bool = True) -> dict[str, Any]:
        """RAG 문서를 임베딩해 로컬 Chroma 폴더에 저장한다.

        처리 순서:
        JSONL 재로딩 → LangChain Document → Text Splitter → Embedding
        → Chroma 저장 → 완료 마커 저장 → 생성 결과 반환
        """

        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY가 없어 임베딩을 생성할 수 없습니다.")

        try:
            from langchain_chroma import Chroma
            from langchain_core.documents import Document
            from langchain_openai import OpenAIEmbeddings
            from langchain_text_splitters import RecursiveCharacterTextSplitter
        except ImportError as exc:
            raise RuntimeError(
                "LangChain·Chroma 모듈이 없습니다. requirements.txt를 설치하세요."
            ) from exc

        # 같은 서버에서 여러 사용자가 동시에 첫 접속을 해도 중복 생성을 줄인다.
        with _INDEX_BUILD_LOCK:
            if self.vector_index_ready() and not reset:
                return self.ensure_index(force=False)

            self.refresh_records()
            documents = [
                Document(
                    page_content=str(row.get("embedding_text") or row.get("text", "")),
                    metadata=chroma_metadata(row),
                )
                for row in self.records
            ]

            splitter = RecursiveCharacterTextSplitter(
                chunk_size=900,
                chunk_overlap=120,
                separators=["\n\n", "\n", ". ", " ", ""],
            )
            split_documents = splitter.split_documents(documents)

            if reset and self.vector_db_dir.exists():
                shutil.rmtree(self.vector_db_dir)
            self.vector_db_dir.mkdir(parents=True, exist_ok=True)

            # API 키를 객체에 명시적으로 전달하므로 .env와 Cloud Secrets 모두 동일하다.
            embeddings = OpenAIEmbeddings(
                model=self.embedding_model,
                api_key=self.api_key,
            )
            store = Chroma(
                collection_name=self.collection_name,
                embedding_function=embeddings,
                persist_directory=str(self.vector_db_dir),
            )

            ids: list[str] = []
            seen: Counter[str] = Counter()
            for index, document in enumerate(split_documents):
                base = str(document.metadata.get("record_id", f"row-{index}"))
                part = seen[base]
                seen[base] += 1
                ids.append(base if part == 0 else f"{base}::part-{part}")

            batch_size = 100
            for start in range(0, len(split_documents), batch_size):
                end = start + batch_size
                store.add_documents(
                    documents=split_documents[start:end],
                    ids=ids[start:end],
                )

            # 구버전 Chroma에서 persist 메서드가 있으면 명시적으로 호출한다.
            persist = getattr(store, "persist", None)
            if callable(persist):
                persist()

            metadata = {
                **self._expected_index_metadata(),
                "created_at": utc_now_iso(),
                "original_records": len(documents),
                "stored_documents": len(split_documents),
            }
            self.index_meta_path.write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            return {
                "status": "created",
                "original_records": len(documents),
                "stored_documents": len(split_documents),
                "path": str(self.vector_db_dir),
                "collection": self.collection_name,
                "embedding_model": self.embedding_model,
            }

    # --------------------------------------------------
    # 검색 구현
    # --------------------------------------------------

    def _search_local(self, query: str, k: int) -> list[dict[str, Any]]:
        """질문과 직접 겹치는 단어를 기준으로 자료를 정렬한다."""

        query_tokens = Counter(tokenize(query))
        normalized_query = query.lower().strip()
        scored: list[tuple[float, dict[str, Any]]] = []

        for item in self._local_index:
            row = item["row"]
            doc_tokens: Counter[str] = item["tokens"]
            score = 0.0

            for token, query_count in query_tokens.items():
                if token in doc_tokens:
                    score += min(doc_tokens[token], 3) * (1.0 + 0.2 * query_count)

            topic = str(row.get("topic", "")).lower()
            section = str(row.get("section_path", "")).lower()
            keywords = " ".join(str(x).lower() for x in row.get("keywords", []))

            if normalized_query and normalized_query in item["normalized"]:
                score += 8.0
            if any(token in topic for token in query_tokens):
                score += 4.0
            if any(token in section for token in query_tokens):
                score += 2.0
            if any(token in keywords for token in query_tokens):
                score += 2.0

            if score > 0:
                scored.append((score, row))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        if not scored:
            scored = [(0.0, row) for row in self.records[:k]]

        return [
            {
                "record_id": row.get("record_id", ""),
                "topic_id": row.get("topic_id", ""),
                "topic": row.get("topic", ""),
                "subject": row.get("subject", ""),
                "section_path": row.get("section_path", ""),
                "text": row.get("text", ""),
                "source_ids": row.get("source_ids", []),
                "dbms": row.get("dbms", "공통"),
                "score": round(score, 3),
                "retrieval_mode": "keyword_fallback",
            }
            for score, row in scored[:k]
        ]

    def _search_chroma(self, query: str, k: int) -> list[dict[str, Any]]:
        """사용자 질문을 임베딩하고 의미가 가까운 Chroma 문서를 찾는다."""

        try:
            from langchain_chroma import Chroma
            from langchain_openai import OpenAIEmbeddings
        except ImportError as exc:
            raise RuntimeError("LangChain·Chroma 모듈을 불러오지 못했습니다.") from exc

        embeddings = OpenAIEmbeddings(
            model=self.embedding_model,
            api_key=self.api_key,
        )
        store = Chroma(
            collection_name=self.collection_name,
            embedding_function=embeddings,
            persist_directory=str(self.vector_db_dir),
        )

        # 가능하면 0~1 관련도 점수까지 받고, 버전 차이가 있으면 문서만 받는다.
        scored_documents: list[tuple[Any, float | None]] = []
        try:
            pairs = store.similarity_search_with_relevance_scores(query, k=k)
            scored_documents = [(document, float(score)) for document, score in pairs]
        except Exception:
            scored_documents = [
                (document, None) for document in store.similarity_search(query, k=k)
            ]

        results: list[dict[str, Any]] = []
        for document, relevance in scored_documents:
            metadata = document.metadata
            record_id = str(metadata.get("record_id", ""))
            original = self._record_by_id.get(record_id, {})
            source_ids = [
                item.strip()
                for item in str(metadata.get("source_ids", "")).split(",")
                if item.strip()
            ]
            results.append(
                {
                    "record_id": record_id,
                    "topic_id": metadata.get("topic_id", ""),
                    "topic": metadata.get("topic", ""),
                    "subject": metadata.get("subject", ""),
                    "section_path": metadata.get("section_path", ""),
                    "text": original.get("text") or document.page_content,
                    "source_ids": source_ids or original.get("source_ids", []),
                    "dbms": metadata.get("dbms", "공통"),
                    "score": None if relevance is None else round(relevance, 4),
                    "retrieval_mode": "chroma_vector",
                }
            )
        return results

    def search(self, query: str, *, k: int = 4) -> list[dict[str, Any]]:
        """사용 가능한 최선의 검색 방식을 선택해 결과를 반환한다."""

        if not query.strip():
            raise ValueError("검색어가 비어 있습니다.")
        k = min(max(int(k), 1), 8)

        if self.vector_index_ready() and self.api_key:
            try:
                return self._search_chroma(query, k)
            except Exception:
                # API·DB 오류가 발생해도 앱 전체가 멈추지 않도록 폴백한다.
                return self._search_local(query, k)

        return self._search_local(query, k)

    @staticmethod
    def format_context(results: list[dict[str, Any]]) -> str:
        """검색 결과를 LLM이 읽기 쉬운 근거 문맥으로 변환한다."""

        if not results:
            return "관련 자료를 찾지 못했습니다."

        chunks: list[str] = []
        for index, result in enumerate(results, start=1):
            sources = ", ".join(result.get("source_ids", [])) or "출처 ID 없음"
            chunks.append(
                "\n".join(
                    [
                        f"[검색 자료 {index}]",
                        f"단원: {result.get('section_path') or result.get('topic')}",
                        f"DBMS: {result.get('dbms', '공통')}",
                        f"내용: {result.get('text', '')}",
                        f"출처 ID: {sources}",
                    ]
                )
            )
        return "\n\n".join(chunks)
