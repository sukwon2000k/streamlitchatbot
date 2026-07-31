"""프로젝트 전역 설정 모듈.

로컬 실행과 Streamlit Community Cloud 배포에서 같은 코드를 사용하도록
설정값을 다음 우선순위로 읽는다.

1. 운영체제 환경변수
2. Streamlit Community Cloud의 ``st.secrets`` 최상위 항목
3. 코드에 정의된 기본값

로컬에서는 프로젝트 루트의 ``.env``가 환경변수 역할을 한다. Cloud에서는
``.env``를 업로드하지 않고 앱 설정의 Secrets에 같은 변수명을 입력한다.
실제 API 키는 코드·GitHub·ZIP에 포함하지 않는다.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]

# 로컬 개발용 설정. 파일이 없어도 오류가 나지 않는다.
load_dotenv(ROOT_DIR / ".env", override=False)


def _streamlit_secret(name: str) -> Any | None:
    """Streamlit 실행 중이면 최상위 Secret을 읽고, 아니면 None을 반환한다.

    명령행 테스트나 일반 Python 실행에서는 secrets.toml이 없을 수 있으므로
    예외를 외부로 내보내지 않는다. Streamlit Cloud의 최상위 Secrets는 원래
    환경변수로도 주입되지만, 이 함수는 배포 환경 차이에 대비한 보조 경로다.
    """

    try:
        import streamlit as st

        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        return None
    return None


def get_setting(name: str, default: Any = "") -> Any:
    """환경변수 → Streamlit Secrets → 기본값 순서로 설정을 반환한다."""

    env_value = os.getenv(name)
    if env_value is not None:
        return env_value

    secret_value = _streamlit_secret(name)
    if secret_value is not None:
        return secret_value

    return default


def as_bool(value: Any, default: bool = False) -> bool:
    """문자열·숫자·불리언 값을 안전하게 bool로 변환한다."""

    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on", "y"}


def as_int(value: Any, default: int, *, minimum: int | None = None) -> int:
    """설정값을 정수로 변환하고 필요하면 최솟값을 적용한다."""

    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        parsed = default
    if minimum is not None:
        parsed = max(minimum, parsed)
    return parsed


def as_float(value: Any, default: float) -> float:
    """설정값을 실수로 변환한다."""

    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    """애플리케이션 경로와 실행 옵션을 읽기 전용으로 보관한다."""

    # ---------- 프로젝트 파일 경로 ----------
    root_dir: Path = ROOT_DIR
    curriculum_path: Path = ROOT_DIR / "data" / "curriculum" / "sqld_curriculum.json"
    rag_path: Path = ROOT_DIR / "data" / "rag" / "sqld_all_public_rag.jsonl"
    public_quiz_path: Path = (
        ROOT_DIR / "data" / "quiz" / "sqld_question_bank_prompt.jsonl"
    )
    private_answer_path: Path = (
        ROOT_DIR / "private" / "sqld_question_bank_private.jsonl"
    )
    vector_db_dir: Path = ROOT_DIR / "vector_db" / "chroma_sqld"
    progress_path: Path = ROOT_DIR / "runtime" / "user_progress.json"
    session_progress_dir: Path = field(
        default_factory=lambda: Path(
            str(get_setting("SESSION_PROGRESS_DIR", ROOT_DIR / "runtime" / "sessions"))
        )
    )

    # ---------- 배포·보안 설정 ----------
    deployment_mode: str = field(
        default_factory=lambda: str(get_setting("APP_DEPLOYMENT_MODE", "local"))
        .strip()
        .lower()
    )
    multi_user_mode: bool = field(
        default_factory=lambda: as_bool(get_setting("MULTI_USER_MODE", "true"), True)
    )
    max_llm_calls_per_session: int = field(
        default_factory=lambda: as_int(
            get_setting("MAX_LLM_CALLS_PER_SESSION", "30"), 30, minimum=0
        )
    )
    show_debug_errors: bool = field(
        default_factory=lambda: as_bool(get_setting("SHOW_DEBUG_ERRORS", "false"))
    )

    # ---------- 공개 화면 표시 설정 ----------
    # PUBLIC_MODE=true이면 일반 사용자에게 Agent, Tool, Chroma 같은 내부 용어를
    # 숨기고 학습 기능 중심의 문구만 표시한다.
    public_mode: bool = field(
        default_factory=lambda: as_bool(get_setting("PUBLIC_MODE", "true"), True)
    )
    # 과제 시연이나 개발 점검 때만 true로 바꾸면 Tool 호출 기록, 검색 방식,
    # record_id 같은 기술 정보를 다시 확인할 수 있다.
    show_tech_details: bool = field(
        default_factory=lambda: as_bool(get_setting("SHOW_TECH_DETAILS", "false"))
    )
    # 공개 화면에서도 사용자가 답변의 기반이 된 관련 단원을 확인할 수 있도록
    # 간단한 '답변 근거 보기' 영역은 기본적으로 유지한다.
    show_answer_sources: bool = field(
        default_factory=lambda: as_bool(
            get_setting("SHOW_ANSWER_SOURCES", "true"), True
        )
    )

    # RAG 인덱스는 Cloud 재시작 시 사라질 수 있어 자동 생성 옵션을 제공한다.
    auto_build_rag_index: bool = field(
        default_factory=lambda: as_bool(get_setting("AUTO_BUILD_RAG_INDEX", "false"))
    )
    enable_admin_tools: bool = field(
        default_factory=lambda: as_bool(get_setting("ENABLE_ADMIN_TOOLS", "false"))
    )
    admin_password: str = field(
        default_factory=lambda: str(get_setting("ADMIN_PASSWORD", "")).strip()
    )

    # ---------- LLM·RAG 실행 설정 ----------
    collection_name: str = "sqld_public_knowledge"
    chat_model: str = field(
        default_factory=lambda: str(
            get_setting("OPENAI_CHAT_MODEL", "gpt-4.1-mini")
        ).strip()
    )
    embedding_model: str = field(
        default_factory=lambda: str(
            get_setting("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
        ).strip()
    )
    temperature: float = field(
        default_factory=lambda: as_float(get_setting("OPENAI_TEMPERATURE", "0.2"), 0.2)
    )
    max_tokens: int = field(
        default_factory=lambda: as_int(
            get_setting("OPENAI_MAX_TOKENS", "1200"), 1200, minimum=1
        )
    )
    retrieval_k: int = field(
        default_factory=lambda: min(
            8,
            as_int(get_setting("RAG_TOP_K", "4"), 4, minimum=1),
        )
    )
    openai_api_key: str = field(
        default_factory=lambda: str(get_setting("OPENAI_API_KEY", "")).strip()
    )
    offline_only: bool = field(
        default_factory=lambda: as_bool(get_setting("APP_OFFLINE_ONLY", "false"))
    )

    @property
    def llm_enabled(self) -> bool:
        """API 키가 있고 강제 오프라인 설정이 아닐 때 Agent를 활성화한다."""

        return bool(self.openai_api_key) and not self.offline_only

    @property
    def is_streamlit_cloud(self) -> bool:
        """명시적으로 Streamlit Cloud 배포 모드인지 반환한다."""

        return self.deployment_mode in {"streamlit_cloud", "streamlit-cloud", "cloud"}

    @property
    def admin_tools_available(self) -> bool:
        """관리자 기능이 켜져 있고 비밀번호도 설정됐는지 확인한다."""

        return self.enable_admin_tools and bool(self.admin_password)

    @property
    def technical_details_visible(self) -> bool:
        """화면에 개발·과제 확인용 기술 정보를 표시할지 반환한다."""

        return self.show_tech_details

    def progress_path_for(self, session_id: str) -> Path:
        """접속 세션별 학습기록 경로를 반환한다.

        공개 앱에서 모든 방문자가 한 파일을 공유하면 답안과 점수가 섞일 수
        있다. MULTI_USER_MODE=true일 때는 브라우저 세션 UUID별 JSON 파일을
        사용한다. Community Cloud의 로컬 파일은 영구 저장소가 아니므로,
        장기 보존이 필요하면 외부 DB로 교체해야 한다.
        """

        if not self.multi_user_mode:
            return self.progress_path

        safe_id = re.sub(r"[^A-Za-z0-9_-]", "", str(session_id))[:80]
        if not safe_id:
            safe_id = "anonymous"
        return self.session_progress_dir / f"user_progress_{safe_id}.json"

    def llm_calls_remaining(self, used: int) -> int | None:
        """세션별 LLM 호출 잔여량을 반환한다. 0 설정은 무제한이다."""

        if self.max_llm_calls_per_session == 0:
            return None
        return max(0, self.max_llm_calls_per_session - max(0, int(used)))


# 자격증 선택창은 향후 확장을 보여 주기 위해 네 종목을 노출한다.
# 현재 실제 데이터와 기능이 연결된 종목은 SQLD뿐이다.
CERT_CONFIG = {
    "SQLD": {
        "cert_id": "sqld",
        "teacher_name": "SQLD 선생님",
        "avatar_stem": "sqld_teacher",
        "fallback_avatar": "🧮",
        "ready": True,
    },
    "리눅스마스터 2급": {
        "cert_id": "linux_master_2",
        "teacher_name": "리눅스 선생님",
        "avatar_stem": "linux_teacher",
        "fallback_avatar": "🐧",
        "ready": False,
    },
    "정보처리기사": {
        "cert_id": "information_processing_engineer",
        "teacher_name": "정보처리 선생님",
        "avatar_stem": "information_teacher",
        "fallback_avatar": "💻",
        "ready": False,
    },
    "컴퓨터활용능력 2급": {
        "cert_id": "computer_literacy_2",
        "teacher_name": "컴활 선생님",
        "avatar_stem": "computer_teacher",
        "fallback_avatar": "📊",
        "ready": False,
    },
}


# 수업 모드별 실제 제한 규칙.
# hint_limit=None은 힌트 횟수 제한이 없다는 뜻이다.
STRICTNESS_CONFIG = {
    1: {
        "short_label": "1단계",
        "title": "1단계 · 친절한 학습",
        "color": "#15803d",
        "background": "#f0fdf4",
        "border": "#bbf7d0",
        "hint_limit": None,
        "rules": [
            "힌트를 횟수 제한 없이 제공",
            "같은 개념을 여러 방식으로 다시 설명",
            "답 선택은 채점 전까지 자유롭게 변경",
            "격려 중심으로 오답을 교정",
        ],
    },
    2: {
        "short_label": "2단계",
        "title": "2단계 · 기본 학습",
        "color": "#2563eb",
        "background": "#eff6ff",
        "border": "#bfdbfe",
        "hint_limit": 2,
        "rules": [
            "문제당 힌트를 최대 2회 제공",
            "모든 답안을 선택한 뒤 채점",
            "오답 원인과 관련 개념을 함께 설명",
            "설명과 문제 풀이를 균형 있게 진행",
        ],
    },
    3: {
        "short_label": "3단계",
        "title": "3단계 · 집중 훈련",
        "color": "#d97706",
        "background": "#fffbeb",
        "border": "#fde68a",
        "hint_limit": 1,
        "rules": [
            "문제당 힌트를 최대 1회 제공",
            "모든 문제를 풀기 전에는 정답 비공개",
            "답안 입력과 풀이 순서를 엄격하게 확인",
            "반복 오답을 약점 단원으로 기록",
        ],
    },
    4: {
        "short_label": "4단계",
        "title": "4단계 · 실전 시험",
        "color": "#dc2626",
        "background": "#fef2f2",
        "border": "#fecaca",
        "hint_limit": 0,
        "rules": [
            "힌트를 제공하지 않음",
            "시험 종료 전 중간 정답 확인 금지",
            "모든 답안 제출 전 채점 금지",
            "점수와 과락 여부를 객관적으로 판정",
        ],
    },
}
