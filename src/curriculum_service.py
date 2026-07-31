"""SQLD 공식 출제범위·목차 데이터를 읽고 화면용 문자열로 만드는 모듈."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CurriculumService:
    """sqld_curriculum.json을 읽어 시험 구조와 단원 목록을 제공한다."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = json.loads(
            self.path.read_text(encoding="utf-8")
        )

    def format_outline(self, detail_level: str = "summary") -> str:
        """시험 개요와 과목별 단원을 Markdown 문자열로 반환한다.

        detail_level='summary'이면 단원명만 보여 주고,
        detail_level='detailed'이면 각 단원의 요약 설명까지 붙인다.
        """

        exam = self.data.get("exam_format", {})
        lines = [
            "## SQLD 시험 구조",
            f"- 시험 형식: {exam.get('type', '필기 객관식')}",
            f"- 총 문항: {exam.get('total_questions', 50)}문항",
            f"- 시험 시간: {exam.get('minutes', 90)}분",
            f"- 합격 기준: {exam.get('pass_score', 60)}점 이상",
            "",
        ]

        for subject in self.data.get("subjects", []):
            lines.append(
                f"### {subject.get('subject_id')} · {subject.get('subject')} "
                f"({subject.get('official_question_count', '-')}문항)"
            )

            for major in subject.get("majors", []):
                lines.append(f"**{major.get('major_topic', '')}**")

                for topic in major.get("topics", []):
                    if detail_level == "detailed":
                        lines.append(
                            f"- `{topic.get('topic_id')}` {topic.get('topic')}: "
                            f"{topic.get('summary', '')}"
                        )
                    else:
                        lines.append(
                            f"- `{topic.get('topic_id')}` {topic.get('topic')}"
                        )
                lines.append("")

        lines.append(
            "원하는 단원을 말하면 개념 설명이나 단원별 문제를 시작할 수 있습니다."
        )
        return "\n".join(lines)

    def topic_name_map(self) -> dict[str, str]:
        """topic_id와 사람이 읽는 단원명을 연결한 사전을 반환한다."""

        result: dict[str, str] = {}
        for subject in self.data.get("subjects", []):
            for major in subject.get("majors", []):
                for topic in major.get("topics", []):
                    result[str(topic.get("topic_id"))] = str(topic.get("topic"))
        return result

    def exam_summary(self) -> dict[str, Any]:
        """테스트와 상태 화면에서 쓸 최소 시험 통계를 반환한다."""

        return {
            "cert_name": self.data.get("cert_name"),
            "exam_format": self.data.get("exam_format", {}),
            "subject_count": len(self.data.get("subjects", [])),
            "topic_count": len(self.topic_name_map()),
        }
