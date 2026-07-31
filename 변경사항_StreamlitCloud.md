# Streamlit Cloud 배포판 변경사항

기존 SQLD 교사 챗봇 최종 제출본을 공개 배포용으로 정리하면서 다음을 변경했다.

## 추가

- `.streamlit/secrets.toml.example`
- `STREAMLIT_CLOUD_배포가이드.md`
- `scripts/cloud_preflight.py`
- `tests/test_cloud_deployment.py`
- 브라우저 세션별 학습기록 경로
- 세션별 LLM 호출 제한
- RAG 자동 생성 옵션
- 관리자 비밀번호로 보호된 RAG 강제 재생성
- RAG 완료 마커와 원본 JSONL 해시 검증

## 수정

- 설정을 환경변수와 Streamlit Secrets 양쪽에서 읽도록 변경
- `ChatOpenAI`와 `OpenAIEmbeddings`에 API 키를 명시적으로 전달
- 공개 사용자별 퀴즈·점수 상태를 분리
- 공개 화면에서 내부 예외 상세정보를 기본적으로 숨김
- Community Cloud 재시작 후 Chroma가 사라질 때 자동 복구 가능
- API 한도 도달 후에도 오프라인 학습 기능 유지

## 보호 정책

- `.env`와 실제 `secrets.toml`은 GitHub 제외
- 정답 파일은 RAG와 브라우저에 전달하지 않음
- 공개 방문자에게 RAG 재생성 버튼을 기본적으로 숨김
- API 사용량은 브라우저 세션별로 제한 가능
