"""Streamlit 화면 구성과 브라우저 보조 스크립트를 담당하는 모듈.

이 파일은 데이터 처리 로직을 포함하지 않는다. 사용자 말풍선, 수업 모드
카드, 문제 라디오, 검색 근거, 채점표, Tool 기록, 스크롤 버튼처럼
'보여 주는 기능'만 분리해 app.py를 단순하게 유지한다.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Callable

import streamlit as st
import streamlit.components.v1 as components

from .settings import CERT_CONFIG, STRICTNESS_CONFIG


def inject_css() -> None:
    """채팅·퀴즈·수업 모드 카드에 사용할 공통 CSS를 주입한다."""

    st.markdown(
        """
        <style>
        .block-container {
            max-width: 940px;
            padding-top: 1.5rem;
            padding-bottom: 8rem;
        }

        .app-subtitle {
            color: #6b7280;
            margin-top: -0.6rem;
            margin-bottom: 1.2rem;
            font-size: 0.92rem;
        }

        .user-chat-row {
            display: flex;
            justify-content: flex-end;
            align-items: flex-start;
            gap: 0.65rem;
            width: 100%;
            margin: 0.8rem 0 1rem 0;
        }

        .user-chat-bubble {
            max-width: 72%;
            padding: 0.8rem 1rem;
            background-color: #dbeafe;
            color: #172033;
            border: 1px solid #bfdbfe;
            border-radius: 18px 18px 5px 18px;
            font-size: 0.97rem;
            line-height: 1.6;
            text-align: left;
            word-break: break-word;
            overflow-wrap: anywhere;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
        }

        .user-chat-avatar {
            display: flex;
            justify-content: center;
            align-items: center;
            width: 2.5rem;
            height: 2.5rem;
            min-width: 2.5rem;
            background-color: #f3f4f6;
            border: 1px solid #d1d5db;
            border-radius: 50%;
            font-size: 1.15rem;
            line-height: 1;
        }

        div[data-testid="stChatMessage"] {
            margin-top: 0.5rem;
            margin-bottom: 0.9rem;
            padding: 0.75rem 0.9rem;
            background-color: rgba(127, 127, 127, 0.055);
            border: 1px solid rgba(127, 127, 127, 0.14);
            border-radius: 18px 18px 18px 5px;
        }

        .assistant-name {
            margin-bottom: 0.35rem;
            font-size: 0.93rem;
            font-weight: 750;
        }

        .strictness-card {
            padding: 0.85rem 0.9rem;
            margin: 0.45rem 0 0.8rem 0;
            background-color: var(--strict-background);
            border: 1px solid var(--strict-border);
            border-left: 5px solid var(--strict-color);
            border-radius: 10px;
        }

        .strictness-title {
            margin-bottom: 0.6rem;
            color: var(--strict-color);
            font-size: 0.95rem;
            font-weight: 750;
        }

        .strictness-rule {
            display: flex;
            align-items: flex-start;
            gap: 0.42rem;
            margin: 0.28rem 0;
            color: #374151;
            font-size: 0.84rem;
            line-height: 1.45;
        }

        .strictness-dot {
            color: var(--strict-color);
            font-weight: 800;
        }

        .status-pill {
            display: inline-block;
            padding: 0.22rem 0.55rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 650;
            background: #f3f4f6;
            border: 1px solid #e5e7eb;
            color: #374151;
            margin-bottom: 0.4rem;
        }

        .quiz-shell {
            margin-top: 1.1rem;
            margin-bottom: 1rem;
            padding: 1rem;
            border: 1px solid rgba(59, 130, 246, 0.22);
            border-radius: 16px;
            background: rgba(239, 246, 255, 0.48);
        }

        .quiz-title {
            font-size: 1.05rem;
            font-weight: 750;
            margin-bottom: 0.25rem;
        }

        .quiz-help {
            color: #64748b;
            font-size: 0.88rem;
            line-height: 1.5;
            margin-bottom: 0.65rem;
        }

        .quiz-question-meta {
            color: #64748b;
            font-size: 0.82rem;
            margin-bottom: 0.45rem;
        }

        .quiz-question-text {
            font-size: 0.98rem;
            line-height: 1.62;
            font-weight: 620;
            margin-bottom: 0.45rem;
        }

        .quiz-completed {
            padding: 0.62rem 0.75rem;
            margin-bottom: 0.75rem;
            border-radius: 10px;
            background: #ecfdf5;
            border: 1px solid #a7f3d0;
            color: #166534;
            font-size: 0.88rem;
        }

        .menu-return-row {
            margin-top: 0.4rem;
            margin-bottom: 0.5rem;
        }

        div[data-testid="stRadio"] label p {
            line-height: 1.45;
        }

        @media (max-width: 640px) {
            .block-container {
                padding-left: 1rem;
                padding-right: 1rem;
            }
            .user-chat-bubble {
                max-width: 82%;
            }
            .user-chat-avatar {
                width: 2.25rem;
                height: 2.25rem;
                min-width: 2.25rem;
            }
            .quiz-shell {
                padding: 0.75rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def get_teacher_avatar(cert_name: str, assets_dir: Path) -> str:
    """프로필 이미지 파일을 찾고, 없으면 자격증별 이모지를 반환한다."""

    config = CERT_CONFIG[cert_name]
    for extension in (".png", ".jpg", ".jpeg", ".webp"):
        candidate = assets_dir / f"{config['avatar_stem']}{extension}"
        if candidate.is_file():
            return str(candidate)
    return str(config["fallback_avatar"])


def render_user_message(content: str) -> None:
    """사용자 메시지를 오른쪽 정렬 말풍선으로 안전하게 출력한다."""

    safe_content = html.escape(content).replace("\n", "<br>")
    message_html = (
        '<div class="user-chat-row">'
        f'<div class="user-chat-bubble">{safe_content}</div>'
        '<div class="user-chat-avatar" aria-label="사용자 프로필">👤</div>'
        "</div>"
    )
    if hasattr(st, "html"):
        st.html(message_html)
    else:
        st.markdown(message_html, unsafe_allow_html=True)


def render_strictness_card(level: int) -> None:
    """선택된 단계의 규칙을 색상 카드로 표시한다."""

    config = STRICTNESS_CONFIG[level]
    rules_html = "".join(
        (
            '<div class="strictness-rule">'
            '<span class="strictness-dot">●</span>'
            f"<span>{html.escape(rule)}</span>"
            "</div>"
        )
        for rule in config["rules"]
    )
    card_html = f"""
    <div class="strictness-card"
         style="--strict-color:{config['color']};
                --strict-background:{config['background']};
                --strict-border:{config['border']};">
        <div class="strictness-title">{html.escape(config['title'])}</div>
        {rules_html}
    </div>
    """
    if hasattr(st, "html"):
        st.html(card_html)
    else:
        st.markdown(card_html, unsafe_allow_html=True)


def _compact_preview(text: str, limit: int = 520) -> str:
    """긴 검색 문서를 공개 화면에 알맞은 길이로 줄인다."""

    cleaned = " ".join(str(text).split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "…"


def render_retrieval_expander(
    results: list[dict[str, Any]],
    *,
    show_sources: bool = True,
    technical_details: bool = False,
) -> None:
    """검색 근거를 공개용 또는 기술 확인용 형식으로 표시한다.

    공개 화면에서는 사용자가 이해하기 쉬운 단원명과 핵심 내용만 보여 준다.
    과제 시연 모드에서는 검색 방식, record_id, source_id까지 표시한다.
    """

    if not results or not show_sources:
        return

    if technical_details:
        mode = results[0].get("retrieval_mode", "unknown")
        label = f"검색 근거 {len(results)}개 · {mode}"
    else:
        label = "📚 답변 근거 보기"

    with st.expander(label, expanded=False):
        if not technical_details:
            st.caption(
                "답변을 만들 때 참고한 SQLD 학습 단원입니다. "
                "자료의 핵심 내용만 간단히 표시합니다."
            )

        for index, result in enumerate(results, start=1):
            section = result.get("section_path") or result.get("topic", "SQLD 학습자료")
            if technical_details:
                st.markdown(f"**{index}. {section}**")
                st.write(result.get("text", ""))
                source_ids = ", ".join(result.get("source_ids", [])) or "없음"
                st.caption(
                    f"record_id={result.get('record_id', '-')} · "
                    f"DBMS={result.get('dbms', '공통')} · 출처 ID={source_ids}"
                )
            else:
                st.markdown(f"**관련 단원 {index}. {section}**")
                st.write(_compact_preview(str(result.get("text", ""))))
                dbms = str(result.get("dbms", "공통")).strip()
                if dbms and dbms not in {"공통", "all", "ALL"}:
                    st.caption(f"적용 범위: {dbms}")

            if index != len(results):
                st.divider()


def render_tool_trace(
    trace: list[dict[str, str]],
    *,
    visible: bool = False,
) -> None:
    """과제·개발 모드에서만 Agent와 Tool의 실행 기록을 표시한다."""

    if not visible or not trace:
        return
    with st.expander("Agent / Tool 실행 기록", expanded=False):
        for index, item in enumerate(trace, start=1):
            st.markdown(f"**{index}. `{item.get('tool', 'tool')}`**")
            if item.get("input"):
                st.code(item["input"], language="text")
            if item.get("output"):
                st.caption(item["output"])


def render_grade_expander(
    grade: dict[str, Any] | None,
    *,
    technical_details: bool = False,
) -> None:
    """문항별 정오·제출답·정답·해설을 상세 채점표로 표시한다."""

    if not grade:
        return
    with st.expander("상세 채점표", expanded=False):
        summary_cols = st.columns(3)
        summary_cols[0].metric("정답", f"{grade['correct_count']}/{grade['total_count']}")
        summary_cols[1].metric("정답률", f"{grade['accuracy'] * 100:.1f}%")
        official = grade.get("official_scale")
        if official:
            summary_cols[2].metric(
                "판정", "합격" if official.get("passed") else "불합격"
            )
        else:
            summary_cols[2].metric("오답", grade["total_count"] - grade["correct_count"])

        for index, detail in enumerate(grade.get("details", []), start=1):
            marker = "✅" if detail.get("correct") else "❌"
            st.markdown(
                f"### {marker} {index}번 · {detail.get('topic', 'SQLD')}"
            )
            st.write(detail.get("question", ""))
            st.caption(
                f"제출 {detail.get('submitted_answer')}번 · "
                f"정답 {detail.get('answer_index')}번"
            )
            st.write(detail.get("explanation", ""))
            refs = ", ".join(detail.get("knowledge_refs", []))
            if technical_details and refs:
                st.caption(f"관련 지식 레코드: {refs}")
            if index != len(grade.get("details", [])):
                st.divider()


def quiz_widget_key(session_id: str, question_id: str) -> str:
    """퀴즈 세션과 문항 ID를 결합한 안정적인 라디오 위젯 key다."""
    return f"quiz_answer_{session_id}_{question_id}"


def render_quiz_panel(
    quiz: dict[str, Any],
    *,
    on_answer_change: Callable[[int, str], None],
) -> None:
    """진행 중인 퀴즈만 라디오 선택식 문제 카드로 렌더링한다."""
    if not quiz or quiz.get("completed_at"):
        return

    questions = list(quiz.get("questions", []))
    question_ids = list(quiz.get("question_ids", []))
    answers = {
        str(question_id): int(answer)
        for question_id, answer in quiz.get("answers", {}).items()
    }
    session_id = str(quiz.get("session_id", "quiz"))
    completed = bool(quiz.get("completed_at"))
    total = len(question_ids)
    submitted = len(answers)

    with st.container(border=True):
        st.markdown('<div class="quiz-title">📝 현재 문제</div>', unsafe_allow_html=True)
        st.markdown(
            (
                '<div class="quiz-help">'
                "각 문항의 번호를 선택하면 즉시 저장됩니다. 선택은 채점 전까지 바꿀 수 있습니다. "
                "모두 선택한 뒤 채팅창에 <b>채점해줘</b>라고 입력하세요."
                "</div>"
            ),
            unsafe_allow_html=True,
        )
        st.progress(submitted / total if total else 0)
        st.caption(f"선택 완료 {submitted}/{total}")

        for number, question in enumerate(questions, start=1):
            question_id = str(question.get("question_id") or question_ids[number - 1])
            choices = list(question.get("choices", []))
            saved_answer = answers.get(question_id)
            widget_key = quiz_widget_key(session_id, question_id)
            if widget_key not in st.session_state:
                st.session_state[widget_key] = (
                    saved_answer if saved_answer in {1, 2, 3, 4} else None
                )

            with st.container(border=True):
                st.markdown(
                    (
                        '<div class="quiz-question-meta">'
                        f"{number}번 · {html.escape(str(question.get('topic', 'SQLD')))} · "
                        f"난이도 {html.escape(str(question.get('difficulty', '-')))}"
                        "</div>"
                    ),
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f'<div class="quiz-question-text">{html.escape(str(question.get("question", "")))}</div>',
                    unsafe_allow_html=True,
                )

                def format_choice(choice_number: int, choice_rows: list[str] = choices) -> str:
                    if 1 <= choice_number <= len(choice_rows):
                        return f"{choice_number}. {choice_rows[choice_number - 1]}"
                    return str(choice_number)

                st.radio(
                    label=f"{number}번 정답 선택",
                    options=[1, 2, 3, 4],
                    index=None,
                    format_func=format_choice,
                    key=widget_key,
                    on_change=on_answer_change,
                    args=(number, widget_key),
                    disabled=completed,
                    label_visibility="collapsed",
                    width="stretch",
                )


def render_scroll_anchor(anchor_id: str = "chat-bottom-anchor") -> None:
    st.markdown(
        f'<div id="{html.escape(anchor_id)}" style="height:1px;"></div>',
        unsafe_allow_html=True,
    )


def scroll_once_to_anchor(
    *,
    anchor_id: str = "chat-bottom-anchor",
    block: str = "end",
) -> None:
    """
    지정한 위치로 한 번만 이동한다.

    DOM 변화 감시기를 사용하지 않으므로 답변 스트리밍이 시작된 뒤에는
    사용자의 스크롤을 강제로 따라가지 않는다.
    """
    safe_anchor = json.dumps(anchor_id)
    safe_block = json.dumps(block if block in {"start", "center", "end", "nearest"} else "end")
    components.html(
        f"""
        <script>
        (() => {{
            const parentWindow = window.parent;
            const parentDoc = parentWindow.document;
            if (typeof parentWindow.__sqldAnswerReadyCleanup === 'function') {{
                parentWindow.__sqldAnswerReadyCleanup();
            }}
            const oldButton = parentDoc.getElementById('sqld-answer-ready-button');
            if (oldButton) oldButton.remove();
            const anchorId = {safe_anchor};
            const block = {safe_block};
            const scrollToAnchor = () => {{
                const anchor = parentDoc.getElementById(anchorId);
                if (anchor) {{
                    anchor.scrollIntoView({{ behavior: 'smooth', block }});
                }}
            }};
            setTimeout(scrollToAnchor, 40);
            setTimeout(scrollToAnchor, 180);
        }})();
        </script>
        """,
        height=0,
        scrolling=False,
    )


def render_answer_ready_button(
    *,
    anchor_id: str,
    response_id: str,
    label: str = "↓ 답변 완료",
) -> None:
    """
    답변 생성 완료 후 채팅 입력창 위에 작은 이동 버튼을 띄운다.

    버튼은 채팅 입력창의 실제 위치를 읽어 그 위에 배치한다. 사용자가 버튼을
    누르거나, 직접 스크롤해서 최신 답변 끝 또는 문서 하단에 도착하면 자동으로
    사라지고 해당 응답은 확인한 것으로 기록한다.
    """
    if not response_id:
        return

    safe_anchor = json.dumps(anchor_id)
    safe_response = json.dumps(response_id)
    safe_label = json.dumps(label)
    components.html(
        f"""
        <script>
        (() => {{
            const parentWindow = window.parent;
            const parentDoc = parentWindow.document;
            const anchorId = {safe_anchor};
            const responseId = {safe_response};
            const label = {safe_label};
            const buttonId = 'sqld-answer-ready-button';
            const seenKey = `sqld-answer-seen:${{responseId}}`;

            // 이전 rerun에서 남은 버튼, Observer, 이벤트 리스너를 먼저 정리한다.
            if (typeof parentWindow.__sqldAnswerReadyCleanup === 'function') {{
                parentWindow.__sqldAnswerReadyCleanup();
            }}

            const oldButton = parentDoc.getElementById(buttonId);
            if (oldButton) oldButton.remove();
            if (parentWindow.sessionStorage.getItem(seenKey) === '1') return;

            const anchor = parentDoc.getElementById(anchorId);
            if (!anchor) return;

            const findScrollContainer = (node) => {{
                let current = node.parentElement;
                while (current && current !== parentDoc.body) {{
                    const style = parentWindow.getComputedStyle(current);
                    const overflowY = style.overflowY || '';
                    const scrollable = /(auto|scroll|overlay)/.test(overflowY)
                        && current.scrollHeight > current.clientHeight + 2;
                    if (scrollable) return current;
                    current = current.parentElement;
                }}
                return parentDoc.scrollingElement || parentDoc.documentElement;
            }};

            const scrollContainer = findScrollContainer(anchor);
            const button = parentDoc.createElement('button');
            button.id = buttonId;
            button.type = 'button';
            button.textContent = label;
            button.setAttribute('aria-label', '완료된 답변 끝으로 이동');
            Object.assign(button.style, {{
                position: 'fixed',
                left: '50%',
                bottom: '8.5rem',
                transform: 'translateX(-50%)',
                zIndex: '999999',
                padding: '0.42rem 0.78rem',
                borderRadius: '999px',
                border: '1px solid rgba(100, 116, 139, 0.35)',
                background: 'rgba(255, 255, 255, 0.97)',
                color: '#334155',
                boxShadow: '0 4px 18px rgba(15, 23, 42, 0.15)',
                fontSize: '0.82rem',
                fontWeight: '650',
                cursor: 'pointer',
                backdropFilter: 'blur(8px)',
                whiteSpace: 'nowrap'
            }});

            let observer = null;
            let frameRequested = false;
            let disposed = false;

            const positionAboveChatInput = () => {{
                const chatInput = parentDoc.querySelector('[data-testid="stChatInput"]');
                if (!chatInput) {{
                    button.style.bottom = '8.5rem';
                    return;
                }}

                const inputRect = chatInput.getBoundingClientRect();
                const gap = 14;
                const requiredBottom = parentWindow.innerHeight - inputRect.top + gap;
                button.style.bottom = `${{Math.max(108, requiredBottom)}}px`;
            }};

            const isAtScrollEnd = () => {{
                if (!scrollContainer) return false;
                const remaining = scrollContainer.scrollHeight
                    - scrollContainer.scrollTop
                    - scrollContainer.clientHeight;
                return remaining <= 72;
            }};

            const isAnchorReached = () => {{
                const anchorRect = anchor.getBoundingClientRect();
                const chatInput = parentDoc.querySelector('[data-testid="stChatInput"]');
                const visibleBottom = chatInput
                    ? chatInput.getBoundingClientRect().top - 8
                    : parentWindow.innerHeight - 8;

                // 1px 앵커가 채팅 입력창 위의 실제 가시 영역에 들어온 경우
                return anchorRect.top <= visibleBottom && anchorRect.bottom >= 0;
            }};

            const cleanup = () => {{
                if (disposed) return;
                disposed = true;
                if (observer) observer.disconnect();
                if (scrollContainer) {{
                    scrollContainer.removeEventListener('scroll', scheduleCheck);
                }}
                parentWindow.removeEventListener('scroll', scheduleCheck, true);
                parentWindow.removeEventListener('resize', scheduleCheck);
                if (button.isConnected) button.remove();
                if (parentWindow.__sqldAnswerReadyCleanup === cleanup) {{
                    parentWindow.__sqldAnswerReadyCleanup = null;
                }}
            }};

            const dismiss = () => {{
                parentWindow.sessionStorage.setItem(seenKey, '1');
                cleanup();
            }};

            const checkPosition = () => {{
                frameRequested = false;
                if (disposed) return;
                positionAboveChatInput();
                if (isAnchorReached() || isAtScrollEnd()) dismiss();
            }};

            function scheduleCheck() {{
                if (frameRequested || disposed) return;
                frameRequested = true;
                parentWindow.requestAnimationFrame(checkPosition);
            }}

            button.addEventListener('click', () => {{
                anchor.scrollIntoView({{ behavior: 'smooth', block: 'end' }});
                dismiss();
            }});

            parentDoc.body.appendChild(button);
            parentWindow.__sqldAnswerReadyCleanup = cleanup;

            if (scrollContainer) {{
                scrollContainer.addEventListener('scroll', scheduleCheck, {{ passive: true }});
            }}
            // Streamlit 버전에 따라 실제 스크롤 컨테이너가 달라질 수 있어
            // 캡처 단계의 scroll 이벤트도 함께 감시한다.
            parentWindow.addEventListener('scroll', scheduleCheck, {{ passive: true, capture: true }});
            parentWindow.addEventListener('resize', scheduleCheck, {{ passive: true }});

            const ParentObserver = parentWindow.IntersectionObserver;
            if (ParentObserver) {{
                const observerRoot = (
                    scrollContainer === parentDoc.documentElement
                    || scrollContainer === parentDoc.body
                    || scrollContainer === parentDoc.scrollingElement
                ) ? null : scrollContainer;

                observer = new ParentObserver((entries) => {{
                    if (entries.some((entry) => entry.isIntersecting)) dismiss();
                }}, {{ root: observerRoot, threshold: 0 }});
                observer.observe(anchor);
            }}

            // 버튼을 붙인 직후 위치를 계산하고, 이미 맨 아래라면 표시하지 않는다.
            setTimeout(scheduleCheck, 0);
            setTimeout(scheduleCheck, 120);
            setTimeout(scheduleCheck, 420);
        }})();
        </script>
        """,
        height=0,
        scrolling=False,
    )
