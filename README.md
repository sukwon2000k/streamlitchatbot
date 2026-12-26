# SQLD AI Tutor

**방금 읽은 SQL 개념을 문제로 풀면**

[전체 프로젝트](https://github.com/sukwon2000k/developer-portfolio)　·　[채점 코드](https://github.com/sukwon2000k/streamlitchatbot/blob/main/src/quiz_service.py)　·　[PDF 29쪽](https://sukwon-dev.broaddeer.chatgpt.site/assets/sukwon-portfolio.pdf#page=29)

| 개인 | LangChain · Chroma |
| --- | --- |
| **담당** | 학습 자료 선별과 RAG 검색·출제·채점 설계 |
| **검증 기록** | 정답 ID 190쌍을 대조하고 실제 OpenAI API 호출을 제외한 단위 테스트 22개를 통과했습니다. |

SQLD를 준비하던 중 수업에서 AI 챗봇 과제가 나왔습니다. 개념을 읽을 때는 알 것 같다가도 문제로 만나면 헷갈려서, 공부한 자리에서 바로 문제를 풀 수 있게 만들었습니다.

<img src="https://raw.githubusercontent.com/sukwon2000k/developer-portfolio/main/screens/tutor.webp" width="825" alt="질문과 연습문제 선택">

## 사용 순서

1. 학습할 단원을 고릅니다. 예를 들어 COUNT(*)와 COUNT(열)의 차이를 물어본 다음 같은 주제로 문제를 요청합니다.
2. 라디오 버튼으로 답하고 채점합니다. 틀린 문제의 해설과 누적 정답률을 확인합니다.

## 학습 자료를 고르면서

시험공부와 수업 과제를 함께 하면서 설명을 읽고 문제를 따로 찾던 시간을 줄이고 싶었습니다.

공식 기출 자료를 충분히 확보하기 어려워 블로그와 카페 등의 학습 자료를 검토했습니다. 연습문제는 공식 기출과 구분합니다. 자료를 열람했다는 사실만으로 재배포 권한이 생기지 않아 원문을 이 안내에 싣지 않았습니다.

### 예시 질문

> 값이 10, NULL, 10인 세 행에서 COUNT(*), COUNT(열), COUNT(DISTINCT 열)은 각각 얼마야?

행 전체를 세면 3, NULL을 제외하면 2, 중복까지 제외하면 1입니다. 같은 열로 조건을 하나씩 바꿔 가며 차이를 볼 수 있습니다.

## 같은 질문을 두 가지 방식으로 풀어 보기

개념 설명에서 COUNT의 차이를 물어보면 관련 학습 자료를 찾아 설명합니다. 단원별 문제에서 답을 고르면 문항 ID에 저장된 답과 대조합니다. 채점 후 학습 현황에서 단원별 기록을 다시 볼 수 있습니다.

| 상황 | 처리 방식 |
| --- | --- |
| 질문과 개념 설명 | Chroma에서 관련 문단 검색 |
| 벡터 검색이 어려울 때 | 키워드로 문단 검색 |
| 정답 확인 | 문항 ID로 저장된 정답 조회 |

## AI 활용 · 검색과 채점 분리

LangChain으로 질문에 맞는 도구를 고르고 Chroma에서 설명 근거를 찾습니다. 채점할 때는 모델이 정답을 추측하지 않도록 문항 ID로 저장된 답을 불러옵니다.

## 사용 기술

| 구분 | 도구와 기술 | 어디에 썼는지 |
| --- | --- | --- |
| 화면 | Python · Streamlit | 개념을 물어본 자리에서 문제를 풀고 채점과 해설을 봅니다. |
| 질문 처리 | LangChain · Agent / Tool | 질문에 따라 자료 검색, 출제, 채점 도구를 호출합니다. |
| 벡터 DB | Chroma · RAG | 선별한 학습 자료에서 질문과 관련된 부분을 찾습니다. |
| AI와 예외 처리 | OpenAI API · 키워드 검색 | 답변을 생성하고 벡터 검색이 어려울 때는 키워드로 자료를 찾습니다. |
| 학습 기록 | 세션 상태 · 학습 이력 | 답안을 기록해 누적 정답률과 약한 단원을 보여 줍니다. |

## 코드와 자료

[검색과 대체 경로](src/rag_service.py) · [문제와 채점](src/quiz_service.py) · [학습 기록](src/memory_service.py) · [자료 정책](docs/%EC%9B%90%EC%9E%90%EB%A3%8C_%EC%A0%80%EC%9E%91%EA%B6%8C_%EB%B0%8F_%EA%B0%B1%EC%8B%A0%EC%A0%95%EC%B1%85.md)

## 실행하기

가상환경에서 `python -m pip install -r requirements.txt` 후 `python -m streamlit run app.py`를 실행합니다. AI 기능에 필요한 키와 인덱스 설정은 아래 기존 문서에 정리했습니다.

---

<details>
<summary>기존 버전별 개발 기록과 실행 참고 자료</summary>

# SQLD 자격증 교사 챗봇

SQLD 학습자료를 검색하고, 조건에 맞는 연습문제를 출제하며, 라디오 선택 답안을 채점·기록하는 Streamlit 기반 교사형 챗봇이다. 이 버전은 **지인 공개용 화면**을 기본값으로 사용한다. 일반 사용자에게는 Agent·Tool·Chroma 같은 내부 구현 용어를 숨기고, 학습 기능과 간단한 답변 근거만 보여 준다.

## 주요 기능

- SQLD 전체 목차와 과목별 학습 순서 안내
- SQLD 개념·SQL 예제·오답 포인트 RAG 검색
- Chroma 벡터 검색과 API 장애 시 키워드 폴백
- 단원·난이도·모의고사 조건별 문제 출제
- 문제별 라디오 답안 선택과 자동 저장
- 비공개 정답 파일을 이용한 채점과 상세 해설
- 누적 정답률과 약점 단원 Memory
- LangChain Agent와 Tool 연동. 실행 기록은 기술 확인 모드에서만 표시
- 답변 스트리밍과 답변 완료 이동 버튼
- 1~4단계 수업 모드
- 1단계 고양이 말투 이스터에그
- 브라우저 세션별 학습 상태 분리
- 공개 API 비용을 줄이는 세션별 LLM 호출 제한
- 관리자만 사용할 수 있는 RAG 강제 재생성 기능


## 지인 공개용 화면

기본 Secrets 설정은 다음과 같다.

```toml
PUBLIC_MODE = "true"
SHOW_TECH_DETAILS = "false"
SHOW_ANSWER_SOURCES = "true"
```

공개 화면에서는 다음처럼 표시된다.

- 로딩 문구: `관련 학습자료를 살펴보고 있어요...`
- 검색 결과: `답변 근거 보기`에서 관련 단원과 핵심 내용만 표시
- 숨김: Agent 이름, Tool 이름, Chroma, 임베딩, record_id, source_id, 모델명
- 숨김: `Agent / Tool 실행 기록`, RAG 레코드 수, 검색 방식
- 유지: 개념 설명, 문제 출제, 라디오 선택, 채점, 학습 현황, 고양이 모드

과제 발표 화면으로 되돌리려면 Secrets에서 다음 한 줄만 바꾼다.

```toml
SHOW_TECH_DETAILS = "true"
```

그러면 Tool 실행 기록, 검색 방식, 내부 문서 ID가 다시 표시된다.

## 빠른 로컬 실행

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

OpenAI Agent를 사용하려면 `.env.example`을 `.env`로 복사하고 키를 입력한다.

```env
OPENAI_API_KEY=본인의_API_KEY
APP_DEPLOYMENT_MODE=local
MULTI_USER_MODE=false
AUTO_BUILD_RAG_INDEX=false
```

로컬에서 Chroma를 직접 생성하려면 다음을 실행한다.

```bash
python scripts/ingest_chroma.py
```

## Streamlit Community Cloud 배포

상세 절차는 다음 문서를 따른다.

```text
STREAMLIT_CLOUD_배포가이드.md
```

핵심은 다음 세 단계다.

```text
1. GitHub Private 저장소에 프로젝트 파일 업로드
2. Streamlit Cloud에서 app.py 선택
3. 앱 Secrets에 .streamlit/secrets.toml.example 내용을 입력
```

실제 `.env`와 `.streamlit/secrets.toml`은 GitHub에 올리지 않는다.

## 설정값을 읽는 방식

```text
운영체제 환경변수
→ Streamlit Secrets
→ 코드 기본값
```

로컬의 `.env`와 Cloud의 Secrets가 같은 변수명을 사용하므로 코드 교체가 필요 없다. `ChatOpenAI`와 `OpenAIEmbeddings`에도 읽은 API 키를 명시적으로 전달한다.

## Streamlit Cloud용 주요 설정

```toml
APP_DEPLOYMENT_MODE = "streamlit_cloud"
MULTI_USER_MODE = "true"
AUTO_BUILD_RAG_INDEX = "true"
MAX_LLM_CALLS_PER_SESSION = "30"
ENABLE_ADMIN_TOOLS = "false"
SHOW_DEBUG_ERRORS = "false"
PUBLIC_MODE = "true"
SHOW_TECH_DETAILS = "false"
SHOW_ANSWER_SOURCES = "true"
```

- `PUBLIC_MODE`: 일반 사용자용 표현과 오류 안내 사용
- `SHOW_TECH_DETAILS`: Agent·Tool·Chroma·내부 ID 표시 여부
- `SHOW_ANSWER_SOURCES`: 사용자용 `답변 근거 보기` 표시 여부
- `MULTI_USER_MODE`: 방문자별 문제·답안·점수 분리
- `AUTO_BUILD_RAG_INDEX`: Cloud 재시작 후 Chroma가 없으면 자동 생성
- `MAX_LLM_CALLS_PER_SESSION`: 세션별 OpenAI Agent 호출 상한
- `ENABLE_ADMIN_TOOLS`: 공개 사용자의 임베딩 재생성 방지
- `SHOW_DEBUG_ERRORS`: 내부 오류 세부정보를 사용자 화면에서 숨김

## 프로젝트 구조

```text
├─ app.py                         # Streamlit 전체 실행 흐름
├─ requirements.txt              # Cloud가 설치할 Python 패키지
├─ .env.example                  # 로컬 환경변수 견본
├─ .streamlit/
│  ├─ config.toml                # 테마·서버 설정
│  └─ secrets.toml.example       # Cloud Secrets 복사용 견본
│
├─ src/
│  ├─ settings.py                # .env·Secrets·배포·모델 설정
│  ├─ curriculum_service.py      # SQLD 목차 조회
│  ├─ rag_service.py             # JSONL·Embedding·Chroma·Retriever
│  ├─ quiz_service.py            # 문제 출제·비공개 채점
│  ├─ memory_service.py          # 답안·점수·약점 저장
│  ├─ offline_router.py          # API 없는 규칙 기반 처리
│  ├─ agent_service.py           # System Prompt·Agent·Tool·스트리밍
│  ├─ ui.py                      # 채팅·문제·스크롤 UI
│  └─ cat_mode.py                # 고양이 모드
│
├─ data/
│  ├─ curriculum/                # SQLD 시험 목차
│  ├─ rag/                       # 공개 RAG 지식자료
│  └─ quiz/                      # 정답 없는 공개 문제은행
├─ private/                      # 정답·해설 파일
├─ runtime/                      # 세션별 임시 학습 기록
├─ vector_db/                    # 실행 중 Chroma 생성 위치
├─ scripts/                      # 점검·인덱싱 스크립트
└─ tests/                        # 단위 테스트
```

## 데이터 경계

| 기능 | 파일 | Chroma 저장 |
|---|---|---|
| 개념 설명 | `data/rag/sqld_all_public_rag.jsonl` | 저장 |
| 문제 출제 | `data/quiz/sqld_question_bank_prompt.jsonl` | 저장하지 않음 |
| 정답·해설 | `private/sqld_question_bank_private.jsonl` | 저장하지 않음 |
| 학습 상태 | `runtime/sessions/*.json` | 저장하지 않음 |

정답 파일은 Agent Prompt, RAG Vector DB, 브라우저 프론트엔드에 넣지 않는다. `QuizService.grade()`만 채점 순간에 읽는다.

## 점검 명령

```bash
python scripts/setup_check.py
python scripts/cloud_preflight.py
python scripts/smoke_test.py
python -m unittest discover -s tests -v
```

## 데이터 규모

- RAG 레코드: 396개
- SQLD 세부 단원: 30개
- 공개 문제: 190문항
- 비공개 정답·해설: 190문항

문제은행에는 독자 제작 연습문제와 사용자 제공 비공식 복원·정리 자료에서 이미지 의존·정답 논란 문항을 제외해 선별한 문제가 포함된다. 공식 공개 기출문제로 표현하지 않는다.

## 공개 배포의 한계

- Community Cloud의 실행 중 생성 파일은 영구 보존이 보장되지 않는다.
- 세션별 JSON 기록은 서버 재시작 후 사라질 수 있다.
- 자동 인덱스 재생성에는 Embedding API 비용이 발생할 수 있다.
- 세션별 호출 제한은 브라우저를 새로 열면 초기화될 수 있으므로 완전한 비용 통제 장치는 아니다.
- 장기 운영은 외부 Vector DB와 사용자 DB를 연결해야 한다.

</details>
