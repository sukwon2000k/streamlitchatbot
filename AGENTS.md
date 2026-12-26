# SQLD AI Tutor 작업 안내

“방금 공부한 개념을 문제로 풀 수 있을까”라는 고민에서 출발한 사용 흐름을 유지한다.

기술은 Python · Streamlit · LangChain · Agent / Tool · Chroma · RAG · OpenAI API · 키워드 검색 · 세션 상태 · 학습 이력를 사용한다.

실제 화면만 연결하고 팀 기여와 AI 활용 범위를 구분한다. 개인 정보, 비밀 키, 비공개 링크를 올리지 않는다. 문서 변경 시 기존 실행 절차와 테스트 기록을 보존한다.

## 실행과 확인

가상환경에서 `python -m pip install -r requirements.txt` 후 `python -m streamlit run app.py`를 실행합니다. AI 기능에 필요한 키와 인덱스 설정은 아래 기존 문서에 정리했습니다.

`python -m unittest discover -s tests`로 테스트를 탐색한다.

## 사용 안내 관리

README.md의 사용 순서, AI 활용 및 같은 질문을 두 가지 방식으로 풀어 보기 항목을 실제 동작과 맞춘다. 원본 화면은 공개 developer-portfolio 저장소의 screens 경로를 사용한다.

## 포트폴리오 문서 2.2
첫 표에서 담당 업무와 검증 조건을 실제 기록과 일치시킨다. 배포 링크, 코드 또는 검증 자료와 제출 PDF의 사례 쪽을 함께 확인한다. 기존 화면과 실행 방법을 보존하고, AI가 작성한 부분과 제작자가 검수한 범위를 구분한다.
