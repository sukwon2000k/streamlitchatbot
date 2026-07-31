"""SQLD 자격증 교사 챗봇의 Streamlit 진입 파일.

Streamlit은 사용자가 위젯을 누르거나 메시지를 보낼 때마다 이 파일을
위에서 아래로 다시 실행한다. 따라서 이 파일의 큰 흐름은 다음 순서다.

1. 페이지와 공통 서비스를 준비한다.
2. Session State를 초기화한다.
3. 사이드바와 기존 채팅 기록을 그린다.
4. 진행 중인 퀴즈를 라디오 버튼으로 표시한다.
5. 사용자 입력을 받는다.
6. Agent 또는 오프라인 라우터로 답변을 만든다.
7. 검색 근거·채점 결과·Tool 기록을 메시지에 저장한 뒤 다시 그린다.

세부 기능은 src 폴더의 Service 모듈로 분리했다. app.py는 각 서비스를
연결하고 화면 상태를 조정하는 '조정자(controller)' 역할만 담당한다.
"""

from __future__ import annotations

import hmac
import re
import time
from collections.abc import Iterator
from uuid import uuid4

import streamlit as st

from src.agent_service import build_agent, stream_agent
from src.cat_mode import catify_markdown, is_cat_disable_command, is_cat_trigger
from src.curriculum_service import CurriculumService
from src.memory_service import LearningMemory
from src.offline_router import OfflineRouter
from src.quiz_service import QuizService
from src.rag_service import RAGService
from src.settings import CERT_CONFIG, STRICTNESS_CONFIG, Settings
from src.ui import (
    get_teacher_avatar,
    inject_css,
    quiz_widget_key,
    render_answer_ready_button,
    render_grade_expander,
    render_quiz_panel,
    render_retrieval_expander,
    render_scroll_anchor,
    render_strictness_card,
    render_tool_trace,
    render_user_message,
    scroll_once_to_anchor,
)


# ==================================================
# 1. 페이지 설정과 공통 Service 준비
# ==================================================

st.set_page_config(
    page_title="자격증 학습 교실",
    page_icon="🎓",
    layout="centered",
)
inject_css()

SETTINGS = Settings()

# 공개용 화면 설정은 이전 버전의 settings.py와 섞여 배포되더라도
# 앱이 중단되지 않도록 getattr()으로 안전하게 읽는다.
# 최신 settings.py에서는 아래 속성이 모두 존재하지만, GitHub에 app.py만
# 먼저 올라간 경우에도 기본값으로 계속 실행할 수 있다.
PUBLIC_MODE = bool(getattr(SETTINGS, "public_mode", True))
SHOW_TECH_DETAILS = bool(
    getattr(
        SETTINGS,
        "technical_details_visible",
        getattr(SETTINGS, "show_tech_details", False),
    )
)
SHOW_ANSWER_SOURCES = bool(getattr(SETTINGS, "show_answer_sources", True))

ASSETS_DIR = SETTINGS.root_dir / "assets"


@st.cache_resource(show_spinner=False)
def load_services() -> tuple[
    CurriculumService,
    RAGService,
    QuizService,
    dict | None,
    str,
]:
    """공통 Service를 한 번만 만들고 선택적으로 RAG 인덱스를 준비한다.

    Community Cloud의 로컬 Chroma 파일은 서버 재시작 후 사라질 수 있다.
    ``AUTO_BUILD_RAG_INDEX=true``이면 캐시가 처음 생성될 때만 인덱스 존재를
    확인하고, 없거나 원본 자료와 맞지 않을 때 자동으로 다시 만든다.
    """

    settings = Settings()
    curriculum = CurriculumService(settings.curriculum_path)
    rag = RAGService(
        data_path=settings.rag_path,
        vector_db_dir=settings.vector_db_dir,
        collection_name=settings.collection_name,
        embedding_model=settings.embedding_model,
        api_key=settings.openai_api_key,
    )
    quiz = QuizService(settings.public_quiz_path, settings.private_answer_path)

    auto_report: dict | None = None
    auto_error = ""
    if settings.auto_build_rag_index and settings.llm_enabled:
        try:
            auto_report = rag.ensure_index(force=False)
        except Exception as exc:  # 키워드 검색 폴백은 계속 사용할 수 있다.
            print(f"[RAG 자동 생성 실패] {type(exc).__name__}: {exc}", flush=True)
            auto_error = (
                f"{type(exc).__name__}: {exc}"
                if settings.show_debug_errors
                else (
                    "일부 검색 기능을 준비하지 못했지만 기본 검색으로 계속 이용할 수 있어요."
                    if bool(getattr(settings, "public_mode", True))
                    else "자동 RAG 인덱스 생성에 실패해 키워드 검색으로 동작합니다."
                )
            )

    return curriculum, rag, quiz, auto_report, auto_error


with st.spinner("SQLD 학습자료를 준비하는 중입니다..."):
    (
        curriculum_service,
        rag_service,
        quiz_service,
        RAG_AUTO_BUILD_REPORT,
        RAG_AUTO_BUILD_ERROR,
    ) = load_services()


# ==================================================
# 2. Session State와 현재 학습 Memory
# ==================================================


def get_memory() -> LearningMemory:
    """현재 브라우저 세션이 사용하는 학습 Memory를 반환한다."""

    return st.session_state.learning_memory


def cat_mode_active() -> bool:
    """고양이 모드는 1단계에서만 활성 상태로 인정한다."""

    return bool(
        st.session_state.get("cat_mode_enabled", False)
        and int(st.session_state.get("strictness_ui", 2)) == 1
    )


def apply_teacher_voice(text: str) -> str:
    """고양이 모드가 켜졌다면 자연어 답변에만 냥체를 적용한다."""

    return catify_markdown(text) if cat_mode_active() else text


def create_teacher_menu_message(*, message_type: str = "welcome") -> dict:
    """첫 화면 또는 메뉴 재호출 때 사용할 선생님 메시지를 만든다."""

    return {
        "message_id": str(uuid4()),
        "role": "assistant",
        "content": apply_teacher_voice("무엇을 알려줄까?"),
        "message_type": message_type,
        "retrieval": [],
        "grade": None,
        "tool_trace": [],
        "cat_mode": cat_mode_active(),
    }


def clear_quiz_widget_state() -> None:
    """종료된 문제의 st.radio 선택값을 Session State에서 제거한다."""

    for key in list(st.session_state.keys()):
        if str(key).startswith("quiz_answer_"):
            del st.session_state[key]


def initialize_session_state() -> None:
    """브라우저 세션별 UI 상태와 학습 Memory를 처음 한 번 준비한다.

    공개 배포에서는 방문자별 ``visitor_id``를 먼저 만들고, 그 ID에 대응하는
    진행 파일을 사용한다. 따라서 여러 사람이 동시에 접속해도 현재 문제와
    점수가 같은 ``user_progress.json``에 섞이지 않는다.
    """

    if "visitor_id" not in st.session_state:
        st.session_state.visitor_id = str(uuid4())

    if "learning_memory" not in st.session_state:
        progress_path = SETTINGS.progress_path_for(st.session_state.visitor_id)
        st.session_state.learning_memory = LearningMemory(progress_path)

    memory = get_memory()

    defaults = {
        "selected_cert": "SQLD",
        "strictness_ui": memory.strictness,
        "thread_id": str(uuid4()),
        "pending_prompt": "",
        "agent_checkpointer": None,
        "scroll_to_bottom": False,
        "latest_completed_response_id": "",
        "cat_mode_enabled": False,
        "cat_trigger_streak": 0,
        "llm_call_count": 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

    if "messages" not in st.session_state:
        st.session_state.messages = [create_teacher_menu_message()]

    # 이전 실행에서 완료된 퀴즈가 파일에 남아 있어도 다시 표시하지 않는다.
    if memory.close_completed_quiz():
        clear_quiz_widget_state()


# ==================================================
# 3. 상태 변경용 Callback 함수
# ==================================================


def is_grade_request(text: str) -> bool:
    """사용자 문장이 채점 요청인지 간단한 키워드로 판별한다."""

    compact = "".join(text.lower().split())
    return any(token in compact for token in ("채점", "점수내", "정답확인"))


def sync_quiz_widget_answers() -> None:
    """채점 직전 화면의 최종 라디오 값을 파일 Memory와 동기화한다."""

    memory = get_memory()
    current = memory.current_quiz
    if not current:
        return

    session_id = str(current.get("session_id", "quiz"))
    answers_by_number: dict[int, int] = {}

    for question_no, question in enumerate(current.get("questions", []), start=1):
        question_id = str(question.get("question_id", question_no))
        selected = st.session_state.get(quiz_widget_key(session_id, question_id))
        if selected in {1, 2, 3, 4}:
            answers_by_number[question_no] = int(selected)

    if answers_by_number:
        memory.submit_answers(answers_by_number)


def request_scroll_to_bottom() -> None:
    """다음 rerun에서만 화면 하단으로 한 번 이동하도록 예약한다."""

    st.session_state.scroll_to_bottom = True


def append_teacher_notice(text: str, *, cat_voice: bool | None = None) -> str:
    """모드 변경 같은 짧은 안내를 채팅 기록에 추가한다."""

    message_id = str(uuid4())
    use_cat_voice = cat_mode_active() if cat_voice is None else cat_voice
    content = catify_markdown(text) if use_cat_voice else text

    st.session_state.messages.append(
        {
            "message_id": message_id,
            "role": "assistant",
            "content": content,
            "message_type": "notice",
            "retrieval": [],
            "grade": None,
            "tool_trace": [],
            "cat_mode": use_cat_voice,
        }
    )
    st.session_state.latest_completed_response_id = message_id
    return message_id


def disable_cat_mode(*, announce: bool = True) -> None:
    """고양이 모드를 끄고 연속 입력 횟수를 초기화한다."""

    was_enabled = bool(st.session_state.get("cat_mode_enabled", False))
    st.session_state.cat_mode_enabled = False
    st.session_state.cat_trigger_streak = 0

    if announce and was_enabled:
        append_teacher_notice(
            "고양이 모드를 해제했다냥. 이제 기본 선생님 말투로 돌아갈게.",
            cat_voice=True,
        )
        request_scroll_to_bottom()


def handle_cat_easter_egg(text: str) -> str | None:
    """1단계에서 '야옹'을 세 번 입력하면 고양이 모드를 켠다."""

    memory = get_memory()

    if cat_mode_active() and is_cat_disable_command(text):
        st.session_state.cat_mode_enabled = False
        st.session_state.cat_trigger_streak = 0
        return "고양이 모드를 해제했다냥. 다음 답변부터 기본 말투로 돌아갈게냥."

    if cat_mode_active():
        return None

    if memory.strictness != 1:
        st.session_state.cat_trigger_streak = 0
        return None

    if not is_cat_trigger(text):
        st.session_state.cat_trigger_streak = 0
        return None

    streak = int(st.session_state.get("cat_trigger_streak", 0)) + 1
    st.session_state.cat_trigger_streak = streak

    if streak == 1:
        return "어디선가 아주 작은 발소리가 들린 것 같아."
    if streak == 2:
        return "칠판 아래에서 꼬리가 한 번 흔들린 것 같은데…"

    st.session_state.cat_mode_enabled = True
    st.session_state.cat_trigger_streak = 0
    return "🐾 고양이 모드가 켜졌다냥! 정확성은 그대로 지키면서 냥냥하게 가르쳐줄게냥."


def reset_chat(*, clear_quiz: bool = True) -> None:
    """채팅과 Agent 문맥을 새로 시작하고 필요하면 퀴즈도 종료한다."""

    st.session_state.messages = [create_teacher_menu_message()]
    st.session_state.thread_id = str(uuid4())
    st.session_state.pending_prompt = ""
    st.session_state.agent_checkpointer = None
    st.session_state.cat_trigger_streak = 0
    st.session_state.latest_completed_response_id = ""

    if clear_quiz:
        get_memory().clear_quiz()
        clear_quiz_widget_state()

    request_scroll_to_bottom()


def on_cert_change() -> None:
    """자격증이 바뀌면 기존 대화·퀴즈·고양이 모드를 초기화한다."""

    disable_cat_mode(announce=False)
    reset_chat(clear_quiz=True)


def show_function_menu() -> None:
    """대화를 지우지 않고 기능 선택 버튼을 최신 위치에 다시 표시한다."""

    last_message = st.session_state.messages[-1] if st.session_state.messages else None
    if not last_message or last_message.get("message_type") not in {"welcome", "menu"}:
        st.session_state.messages.append(
            create_teacher_menu_message(message_type="menu")
        )
    request_scroll_to_bottom()


def queue_prompt(prompt: str) -> None:
    """기능 버튼의 문장을 다음 rerun에서 사용자 입력처럼 처리한다."""

    st.session_state.pending_prompt = prompt


def on_quiz_answer_change(question_number: int, widget_key: str) -> None:
    """라디오 버튼이 바뀌는 즉시 해당 답을 LearningMemory에 저장한다."""

    selected = st.session_state.get(widget_key)
    if selected in {1, 2, 3, 4}:
        get_memory().submit_answers({question_number: int(selected)})


def end_current_quiz() -> None:
    """현재 문제와 라디오 상태를 삭제하지만 누적 학습 통계는 유지한다."""

    get_memory().clear_quiz()
    clear_quiz_widget_state()
    request_scroll_to_bottom()


# ==================================================
# 4. 화면에 표시할 메뉴·선생님 정보
# ==================================================


def get_quick_actions(cert_name: str) -> list[tuple[str, str]]:
    """첫 화면의 기능 예시 버튼과 실제 전송 문장을 반환한다."""

    return [
        ("📚 전체 목차", f"{cert_name} 전체 목차와 학습 순서를 알려줘."),
        ("📝 모의고사", "모의고사 A에서 10문항 내줘."),
        ("🎲 랜덤 문제", "SQLD 전체 범위에서 랜덤 문제 5개 내줘."),
        ("🎯 단원별 문제", "정규화 문제 3개 내줘."),
        ("🔎 개념 설명", "윈도우 함수의 핵심을 예시와 함께 설명해줘."),
        ("📈 학습 현황", "내 학습 현황과 약한 단원을 알려줘."),
    ]


def render_quick_actions(cert_name: str, menu_id: str) -> None:
    """기능 예시 여섯 개를 3열 버튼으로 표시한다."""

    columns = st.columns(3)
    for index, (label, prompt) in enumerate(get_quick_actions(cert_name)):
        with columns[index % 3]:
            st.button(
                label,
                key=f"quick_action_{menu_id}_{index}_{cert_name}",
                use_container_width=True,
                on_click=queue_prompt,
                args=(prompt,),
            )


def current_teacher_context() -> dict:
    """현재 선택된 자격증과 고양이 모드를 합쳐 화면용 정보를 만든다."""

    selected_cert = st.session_state.selected_cert
    teacher_config = CERT_CONFIG[selected_cert]
    base_name = str(teacher_config["teacher_name"])
    display_name = f"{base_name} 🐾" if cat_mode_active() else base_name

    return {
        "selected_cert": selected_cert,
        "config": teacher_config,
        "base_name": base_name,
        "display_name": display_name,
        "avatar": get_teacher_avatar(selected_cert, ASSETS_DIR),
    }


# ==================================================
# 5. 사이드바와 채팅 기록 렌더링
# ==================================================


def render_sidebar() -> None:
    """자격증·수업 단계·학습 상태와 보호된 관리자 기능을 그린다."""

    memory = get_memory()

    with st.sidebar:
        st.header("학습 설정")

        st.selectbox(
            "선택 자격증",
            options=list(CERT_CONFIG.keys()),
            key="selected_cert",
            on_change=on_cert_change,
        )

        selected_cert_config = CERT_CONFIG[st.session_state.selected_cert]
        if selected_cert_config["ready"]:
            st.success("SQLD 학습 기능을 이용할 수 있어요.")
        else:
            st.warning("이 자격증은 아직 준비 중이에요. 현재는 SQLD만 이용할 수 있어요.")

        selected_level = st.select_slider(
            "수업 단계",
            options=[1, 2, 3, 4],
            key="strictness_ui",
            format_func=lambda level: STRICTNESS_CONFIG[level]["short_label"],
        )

        if selected_level != memory.strictness:
            memory.set_strictness(selected_level)

            if selected_level != 1 and st.session_state.cat_mode_enabled:
                st.session_state.cat_mode_enabled = False
                st.session_state.cat_trigger_streak = 0
                append_teacher_notice(
                    "수업 단계가 바뀌어서 고양이 모드를 종료했어. "
                    "고양이 모드는 1단계에서만 사용할 수 있어."
                )
                request_scroll_to_bottom()

        st.caption("단계별 수업 방식")
        render_strictness_card(memory.strictness)

        if cat_mode_active():
            st.success("🐾 고양이 모드 활성화")
            st.button(
                "고양이 모드 해제",
                key="disable_cat_mode_sidebar",
                use_container_width=True,
                on_click=disable_cat_mode,
            )

        st.divider()

        if SHOW_TECH_DETAILS:
            # 과제 발표나 개발 점검에서만 내부 실행 상태를 표시한다.
            st.subheader("기술 정보")
            mode_label = (
                "LangChain Agent + LLM"
                if SETTINGS.llm_enabled
                else "오프라인 데모 라우터"
            )
            st.markdown(f"**응답 모드:** {mode_label}")
            st.markdown(f"**검색 모드:** {rag_service.mode_label()}")
            st.caption(
                f"RAG 레코드 {rag_service.record_count}개 · "
                f"문제은행 {quiz_service.question_count}문항"
            )

            if SETTINGS.llm_enabled:
                st.caption(f"모델: {SETTINGS.chat_model}")
                remaining = SETTINGS.llm_calls_remaining(
                    int(st.session_state.get("llm_call_count", 0))
                )
                if remaining is None:
                    st.caption("현재 세션 LLM 호출: 제한 없음")
                else:
                    st.caption(f"현재 세션 LLM 호출 잔여: {remaining}회")
            else:
                st.info(
                    "API 키가 없어도 목차·키워드 검색·문제·채점은 동작합니다."
                )

            if rag_service.vector_index_ready():
                st.success("Chroma 인덱스 준비 완료")
            else:
                st.warning("Chroma 인덱스 미생성 · 현재 키워드 검색 사용")

            if RAG_AUTO_BUILD_ERROR and not rag_service.vector_index_ready():
                st.error(RAG_AUTO_BUILD_ERROR)
            elif (
                RAG_AUTO_BUILD_REPORT
                and RAG_AUTO_BUILD_REPORT.get("status") == "created"
                and rag_service.vector_index_ready()
            ):
                st.caption(
                    "서버 시작 시 RAG 인덱스를 자동 생성했습니다. "
                    f"저장 문서: {RAG_AUTO_BUILD_REPORT.get('stored_documents', 0)}개"
                )
        else:
            # 지인 공개 화면에서는 구현 용어 대신 사용할 수 있는 기능만 안내한다.
            st.subheader("이용 안내")
            st.caption("개념 설명 · 문제 풀이 · 채점 · 학습 현황을 이용할 수 있어요.")

            remaining = SETTINGS.llm_calls_remaining(
                int(st.session_state.get("llm_call_count", 0))
            )
            if SETTINGS.llm_enabled and remaining is not None:
                st.caption(f"이번 접속의 맞춤 설명: {remaining}회 남음")
            elif not SETTINGS.llm_enabled:
                st.info(
                    "현재 기본 학습 모드로 이용 중이에요. "
                    "목차, 문제 풀이, 채점 기능은 계속 사용할 수 있어요."
                )

            if RAG_AUTO_BUILD_ERROR and not rag_service.vector_index_ready():
                st.warning(
                    "일부 검색 기능을 준비 중이에요. "
                    "기본 검색으로 계속 이용할 수 있습니다."
                )

        # 공개 방문자가 인덱스 재생성 비용을 발생시키지 못하도록 관리자에게만 표시한다.
        if SETTINGS.enable_admin_tools:
            with st.expander("관리자 설정", expanded=False):
                if not SETTINGS.admin_password:
                    st.warning("관리자 비밀번호가 설정되지 않았습니다.")
                else:
                    entered_password = st.text_input(
                        "관리자 비밀번호",
                        type="password",
                        key="rag_admin_password",
                    )
                    authenticated = hmac.compare_digest(
                        entered_password, SETTINGS.admin_password
                    )

                    if entered_password and not authenticated:
                        st.error("관리자 비밀번호가 맞지 않습니다.")

                    if authenticated and st.button(
                        "학습자료 검색 인덱스 다시 만들기",
                        key="rebuild_rag_admin",
                        use_container_width=True,
                    ):
                        if not SETTINGS.openai_api_key:
                            st.error("서버의 API 설정을 먼저 확인하세요.")
                        else:
                            try:
                                with st.status(
                                    "학습자료 검색 기능을 준비하는 중입니다...",
                                    expanded=False,
                                ):
                                    report = rag_service.ensure_index(force=True)
                                st.success(
                                    f"완료: {report['stored_documents']}개 자료를 반영했습니다."
                                )
                                st.rerun()
                            except Exception as exc:
                                print(
                                    f"[관리자 RAG 재생성 실패] "
                                    f"{type(exc).__name__}: {exc}",
                                    flush=True,
                                )
                                message = (
                                    f"인덱스 생성 실패: {type(exc).__name__}: {exc}"
                                    if SETTINGS.show_debug_errors
                                    else "검색 기능을 다시 만드는 데 실패했습니다. 서버 로그를 확인하세요."
                                )
                                st.error(message)

        current_quiz = memory.current_quiz
        if current_quiz and not current_quiz.get("completed_at"):
            st.divider()
            st.subheader("현재 퀴즈")
            total = len(current_quiz["question_ids"])
            submitted = len(current_quiz.get("answers", {}))
            st.progress(submitted / total if total else 0)
            st.caption(f"답 선택 {submitted}/{total}")
            st.button(
                "현재 퀴즈 종료",
                key="end_current_quiz_sidebar",
                use_container_width=True,
                on_click=end_current_quiz,
            )

        st.divider()
        st.button(
            "🧭 기능 메뉴 다시 보기",
            key="show_menu_sidebar",
            use_container_width=True,
            on_click=show_function_menu,
        )
        st.button(
            "새 대화 시작",
            key="reset_chat_sidebar",
            use_container_width=True,
            on_click=reset_chat,
        )


def render_chat_history() -> None:
    """저장된 사용자·선생님 메시지와 부속 결과를 시간순으로 표시한다."""

    teacher = current_teacher_context()

    st.title("자격증 학습 교실")
    cat_status = " · 고양이 모드" if cat_mode_active() else ""
    mode_title = STRICTNESS_CONFIG[get_memory().strictness]["title"]
    st.markdown(
        (
            '<div class="app-subtitle">'
            f"현재 담당: {teacher['display_name']} · 수업 설정: {mode_title}{cat_status}"
            "</div>"
        ),
        unsafe_allow_html=True,
    )

    for message in st.session_state.messages:
        role = message["role"]

        if role == "user":
            render_user_message(message["content"])
            continue

        # 과거 메시지는 당시 고양이 모드 여부를 이름에 반영한다.
        message_teacher_name = (
            f"{teacher['base_name']} 🐾"
            if message.get("cat_mode")
            else teacher["base_name"]
        )

        with st.chat_message("assistant", avatar=teacher["avatar"]):
            st.markdown(
                f'<div class="assistant-name">{message_teacher_name}</div>',
                unsafe_allow_html=True,
            )
            st.markdown(message["content"])
            render_retrieval_expander(
                message.get("retrieval", []),
                show_sources=SHOW_ANSWER_SOURCES,
                technical_details=SHOW_TECH_DETAILS,
            )
            render_grade_expander(
                message.get("grade"),
                technical_details=SHOW_TECH_DETAILS,
            )
            render_tool_trace(
                message.get("tool_trace", []),
                visible=SHOW_TECH_DETAILS,
            )

            if message.get("message_type") in {"welcome", "menu"}:
                st.caption(
                    apply_teacher_voice(
                        "아래 기능을 누르거나 채팅창에 직접 질문하세요."
                    )
                )
                render_quick_actions(
                    teacher["selected_cert"],
                    str(message.get("message_id", uuid4())),
                )

        message_id = str(message.get("message_id", ""))
        if message_id and message_id == st.session_state.latest_completed_response_id:
            render_scroll_anchor(f"response-end-{message_id}")


def render_active_quiz_and_bottom_controls() -> None:
    """진행 중 퀴즈와 기능 메뉴 버튼, 답변 완료 이동 버튼을 표시한다."""

    memory = get_memory()
    active_quiz = memory.current_quiz

    if active_quiz and not active_quiz.get("completed_at"):
        render_quiz_panel(active_quiz, on_answer_change=on_quiz_answer_change)

    menu_columns = st.columns([1, 2])
    with menu_columns[0]:
        st.button(
            "🧭 기능 메뉴 다시 보기",
            key="show_menu_main",
            use_container_width=True,
            on_click=show_function_menu,
        )

    # 메뉴 재호출·초기화 때만 한 번 이동한다.
    # 스트리밍 중에는 사용자가 읽는 위치를 강제로 바꾸지 않는다.
    render_scroll_anchor()
    if st.session_state.scroll_to_bottom:
        scroll_once_to_anchor(anchor_id="chat-bottom-anchor", block="end")
        st.session_state.scroll_to_bottom = False

    latest_response_id = str(st.session_state.latest_completed_response_id or "")
    if latest_response_id:
        render_answer_ready_button(
            anchor_id=f"response-end-{latest_response_id}",
            response_id=latest_response_id,
            label="✓ 답변 완료 · 바로 내려가기 ↓",
        )


# ==================================================
# 6. 사용자 요청을 Agent·Tool로 처리
# ==================================================


def stream_text_chunks(text: str) -> Iterator[str]:
    """오프라인 답변도 생성 중인 것처럼 보이도록 작은 청크로 나눈다."""

    if not text:
        return

    pieces = re.findall(r"\S+\s*|\n", text)
    if not pieces:
        yield text
        return

    # 너무 길거나 짧지 않게 총 청크 수를 제한한다.
    target_chunks = min(110, max(25, len(text) // 12))
    group_size = max(1, len(pieces) // target_chunks)

    for start in range(0, len(pieces), group_size):
        yield "".join(pieces[start : start + group_size])
        time.sleep(0.012)


def typed_answer_attempt(text: str) -> bool:
    """현재 퀴즈가 있을 때 채팅으로 숫자 답안을 입력하려는지 감지한다."""

    memory = get_memory()
    current = memory.current_quiz
    if not current:
        return False
    return bool(quiz_service.parse_answers(text, len(current["question_ids"])))


def build_offline_router() -> OfflineRouter:
    """API 없이도 동작하는 규칙 기반 라우터를 생성한다."""

    return OfflineRouter(
        curriculum=curriculum_service,
        rag=rag_service,
        quiz=quiz_service,
        memory=get_memory(),
        public_mode=PUBLIC_MODE,
    )


def stream_assistant_response(user_prompt: str) -> tuple[str, list[dict[str, str]]]:
    """요청에 맞는 경로로 답변을 만들고 화면에 스트리밍한다.

    우선순위는 이스터에그 → 미지원 자격증 → 채팅 답안 감지 → Agent →
    오프라인 라우터 순서다. 반환값은 완성 답변과 Tool 실행 기록이다.
    """

    memory = get_memory()
    easter_egg_reply = handle_cat_easter_egg(user_prompt)

    # 이스터에그가 켜질 수 있으므로 이름을 이 시점에 다시 계산한다.
    teacher = current_teacher_context()
    assistant_text = ""
    trace: list[dict[str, str]] = []

    with st.chat_message("assistant", avatar=teacher["avatar"]):
        st.markdown(
            f'<div class="assistant-name">{teacher["display_name"]}</div>',
            unsafe_allow_html=True,
        )

        if easter_egg_reply is not None:
            assistant_text = easter_egg_reply
            trace = [
                {
                    "tool": "cat_mode_easter_egg",
                    "input": "1단계 비밀 동작",
                    "output": (
                        "고양이 모드 활성화"
                        if st.session_state.cat_mode_enabled
                        else "이스터에그 진행 또는 해제"
                    ),
                }
            ]
            st.write_stream(stream_text_chunks(assistant_text))
            return assistant_text, trace

        if not teacher["config"]["ready"]:
            assistant_text = apply_teacher_voice(
                f"{teacher['selected_cert']} 학습 기능은 아직 준비 중이야. "
                "현재는 SQLD를 선택해서 이용해줘."
            )
            st.write_stream(stream_text_chunks(assistant_text))
            return assistant_text, trace

        if typed_answer_attempt(user_prompt):
            assistant_text = apply_teacher_voice(
                "답안은 채팅으로 입력하지 않아도 돼. "
                "위의 **현재 문제** 카드에서 번호를 선택해. "
                "선택은 자동 저장되고 채점 전까지 바꿀 수 있어."
            )
            trace = [
                {
                    "tool": "quiz_answer_ui",
                    "input": user_prompt,
                    "output": "채팅 답안 대신 라디오 선택 안내",
                }
            ]
            st.write_stream(stream_text_chunks(assistant_text))
            return assistant_text, trace

        if SETTINGS.llm_enabled:
            used_calls = int(st.session_state.get("llm_call_count", 0))
            remaining = SETTINGS.llm_calls_remaining(used_calls)

            # 공개 앱의 API 비용을 제한한다. 한도에 도달해도 목차·문제·채점과
            # 키워드 기반 개념 검색은 오프라인 라우터로 계속 사용할 수 있다.
            if remaining == 0:
                fallback_text = build_offline_router().handle(user_prompt)
                assistant_text = apply_teacher_voice(
                    "이번 접속에서 맞춤 설명 이용 횟수를 모두 사용했어. "
                    "문제 풀이와 기본 학습자료 설명은 계속 이용할 수 있어.\n\n"
                    f"{fallback_text}"
                )
                trace = [
                    {
                        "tool": "session_llm_limit",
                        "input": user_prompt,
                        "output": "LLM 호출 없이 오프라인 라우터로 처리",
                    },
                    *memory.last_tool_trace,
                ]
                st.write_stream(stream_text_chunks(assistant_text))
                return assistant_text, trace

            # 실제 Agent 호출을 시도하는 턴만 세션 사용량에 포함한다.
            st.session_state.llm_call_count = used_calls + 1

            try:
                # 같은 thread_id에서는 Agent가 이전 대화 문맥을 기억한다.
                if st.session_state.agent_checkpointer is None:
                    from langgraph.checkpoint.memory import InMemorySaver

                    st.session_state.agent_checkpointer = InMemorySaver()

                agent = build_agent(
                    settings=SETTINGS,
                    curriculum=curriculum_service,
                    rag=rag_service,
                    quiz=quiz_service,
                    memory=memory,
                    checkpointer=st.session_state.agent_checkpointer,
                    cat_mode=cat_mode_active(),
                )
                stream, holder = stream_agent(
                    agent,
                    user_text=user_prompt,
                    thread_id=st.session_state.thread_id,
                )

                waiting = st.empty()
                waiting.caption(apply_teacher_voice("관련 학습자료를 살펴보고 있어요..."))

                def visible_stream() -> Iterator[str]:
                    first_chunk = True
                    for chunk in stream:
                        if first_chunk:
                            waiting.empty()
                            first_chunk = False
                        yield chunk

                assistant_text = str(st.write_stream(visible_stream()))
                trace = list(holder.get("trace", []))
                return assistant_text, trace

            except Exception as exc:
                # API·Agent 오류가 나도 시연이 중단되지 않도록 로컬 기능으로 폴백한다.
                print(
                    f"[Agent 실행 실패] {type(exc).__name__}: {exc}",
                    flush=True,
                )
                fallback_text = build_offline_router().handle(user_prompt)
                error_detail = (
                    f"\n\n`{type(exc).__name__}: {exc}`"
                    if SETTINGS.show_debug_errors
                    else ""
                )
                assistant_text = apply_teacher_voice(
                    "잠시 연결이 불안정해서 기본 학습자료로 "
                    f"답변했어.{error_detail}\n\n{fallback_text}"
                )
                trace = memory.last_tool_trace
                st.write_stream(stream_text_chunks(assistant_text))
                return assistant_text, trace

        # API 키가 없거나 APP_OFFLINE_ONLY=true인 경우
        assistant_text = apply_teacher_voice(build_offline_router().handle(user_prompt))
        trace = memory.last_tool_trace
        st.write_stream(stream_text_chunks(assistant_text))
        return assistant_text, trace


def process_user_prompt(user_prompt: str) -> None:
    """사용자 메시지를 저장하고 답변·부속 결과를 한 턴으로 완성한다."""

    memory = get_memory()

    # 채점 직전에는 화면에 보이는 라디오 값을 다시 한 번 확정 저장한다.
    if is_grade_request(user_prompt):
        sync_quiz_widget_answers()

    user_message_id = str(uuid4())
    st.session_state.messages.append(
        {
            "message_id": user_message_id,
            "role": "user",
            "content": user_prompt,
            "message_type": "normal",
        }
    )
    st.session_state.latest_completed_response_id = ""
    memory.clear_turn_artifacts()

    # 새 질문이 등록된 순간에만 그 위치로 한 번 이동한다.
    render_user_message(user_prompt)
    user_anchor_id = f"user-message-end-{user_message_id}"
    render_scroll_anchor(user_anchor_id)
    scroll_once_to_anchor(anchor_id=user_anchor_id, block="center")

    assistant_text, trace = stream_assistant_response(user_prompt)

    # 검색 결과·채점 결과·Tool 기록을 현재 메시지에 붙이기 위해 복사한다.
    memory.last_tool_trace = trace
    artifacts = memory.snapshot_turn_artifacts()

    # 채점이 끝났으면 결과는 메시지에 남기고 문제 패널만 닫는다.
    if artifacts["grade"] is not None and memory.close_completed_quiz():
        clear_quiz_widget_state()

    assistant_message_id = str(uuid4())
    st.session_state.messages.append(
        {
            "message_id": assistant_message_id,
            "role": "assistant",
            "content": assistant_text,
            "message_type": "normal",
            "retrieval": artifacts["retrieval"],
            "grade": artifacts["grade"],
            "tool_trace": artifacts["tool_trace"],
            "cat_mode": cat_mode_active(),
        }
    )
    st.session_state.latest_completed_response_id = assistant_message_id

    # 새 메시지를 채팅 기록의 정상 위치에 다시 그리기 위해 전체 화면을 rerun한다.
    st.rerun()


# ==================================================
# 7. 메인 실행 순서
# ==================================================


def main() -> None:
    """Streamlit 한 번의 실행에서 수행할 화면 흐름을 순서대로 호출한다."""

    initialize_session_state()
    render_sidebar()
    render_chat_history()
    render_active_quiz_and_bottom_controls()

    teacher = current_teacher_context()

    # 기능 버튼이 만든 문장이 있으면 채팅 입력보다 먼저 처리한다.
    queued_prompt = st.session_state.pending_prompt.strip()
    if queued_prompt:
        st.session_state.pending_prompt = ""

    chat_prompt = st.chat_input(
        f"{teacher['display_name']}에게 질문하세요.",
        disabled=not bool(teacher["config"]["ready"]),
    )
    user_prompt = queued_prompt or (chat_prompt.strip() if chat_prompt else "")

    if user_prompt:
        process_user_prompt(user_prompt)


if __name__ == "__main__":
    main()
