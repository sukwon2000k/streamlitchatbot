"""1단계에서 사용할 고양이 말투 이스터에그.

사용자가 '야옹' 계열 메시지를 세 번 연속 입력하면 app.py가 고양이 모드를
활성화한다. 이 모듈은 명령 판별과 자연어 말투 변환만 담당한다.

SQL 코드·인라인 코드·Markdown 표·링크는 변형하지 않는다. 말투가 시험
데이터나 SQL 문법을 오염시키지 않도록 표현 계층과 데이터 계층을 분리한다.
"""

from __future__ import annotations

import re


CAT_TRIGGER_WORDS = {"야옹", "냐옹", "먀옹", "meow"}
CAT_DISABLE_PHRASES = {
    "고양이모드꺼줘",
    "고양이모드해제",
    "냥모드꺼줘",
    "냥모드해제",
    "집사모드로돌아가",
}


def normalize_command(text: str) -> str:
    """명령 비교를 위해 공백·문장부호를 제거하고 소문자로 바꾼다."""

    return re.sub(r"[^0-9a-zA-Z가-힣]", "", text).lower()


def is_cat_trigger(text: str) -> bool:
    """입력 전체가 고양이 모드 트리거 단어인지 확인한다."""

    return normalize_command(text) in CAT_TRIGGER_WORDS


def is_cat_disable_command(text: str) -> bool:
    """입력 전체가 고양이 모드 해제 명령인지 확인한다."""

    return normalize_command(text) in CAT_DISABLE_PHRASES


def _catify_plain_line(line: str) -> str:
    """Markdown 구조를 유지하면서 일반 자연어 한 줄만 냥체로 바꾼다."""

    stripped = line.strip()
    if not stripped:
        return line

    # 표·수평선·HTML은 구조가 깨질 수 있으므로 그대로 둔다.
    if (
        stripped.startswith("|")
        or re.fullmatch(r"[-*_]{3,}", stripped)
        or stripped.startswith("<")
        or stripped.endswith(">")
    ):
        return line

    # 제목은 어미를 억지로 바꾸지 않고 발바닥 표시만 붙인다.
    heading_match = re.match(r"^(\s*#{1,6}\s+)(.+)$", line)
    if heading_match:
        prefix, title = heading_match.groups()
        return line if title.endswith("🐾") else f"{prefix}{title} 🐾"

    # 인라인 코드와 Markdown 링크는 분리해 원문을 보존한다.
    tokens = re.split(r"(`[^`]+`|\[[^\]]+\]\([^\)]+\))", line)
    transformed: list[str] = []

    for index, token in enumerate(tokens):
        if index % 2 == 1:
            transformed.append(token)
            continue

        # 문장부호 직전에 냥을 붙이되, 이미 냥체면 중복하지 않는다.
        transformed.append(re.sub(r"(?<!냥)([.!?])(?=\s|$)", r"냥\1", token))

    result = "".join(transformed)
    result_stripped = result.rstrip()

    # 문장부호가 없는 설명 문장에는 마지막에 짧게 냥을 붙인다.
    if (
        result_stripped
        and not result_stripped.endswith(("냥", "냥.", "냥!", "냥?", ":", ";"))
        and re.search(r"[가-힣]", result_stripped)
    ):
        trailing = result[len(result_stripped) :]
        result = f"{result_stripped}냥{trailing}"

    return result


def catify_markdown(text: str) -> str:
    """코드 블록을 보존하면서 Markdown 자연어 부분만 고양이 말투로 바꾼다."""

    if not text:
        return text

    output: list[str] = []
    in_code_block = False

    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            in_code_block = not in_code_block
            output.append(line)
            continue

        output.append(line if in_code_block else _catify_plain_line(line))

    return "".join(output)
