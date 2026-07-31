# Streamlit Community Cloud 배포 가이드

이 프로젝트는 `.env`를 GitHub에 올리지 않고도 Streamlit Community Cloud의 **Secrets**에서 OpenAI API 키를 읽도록 정리되어 있다.

## 1. GitHub에 올릴 구조

압축을 푼 뒤, 바깥 폴더 자체가 아니라 아래 파일들이 GitHub 저장소 첫 화면에 바로 보이도록 업로드한다.

```text
저장소 루트/
├─ app.py
├─ requirements.txt
├─ README.md
├─ src/
├─ data/
├─ private/
├─ scripts/
├─ tests/
├─ assets/
├─ .streamlit/
│  ├─ config.toml
│  └─ secrets.toml.example
└─ .gitignore
```

`private/sqld_question_bank_private.jsonl`에는 정답과 해설이 있으므로 **GitHub 저장소는 Private을 권장**한다. 실제 앱 공개 여부는 Streamlit Cloud의 Sharing 설정에서 별도로 정한다.

## 2. GitHub에 올리지 않는 파일

```text
.env
.streamlit/secrets.toml
runtime/*.json
runtime/sessions/
vector_db/chroma_sqld/
```

이 항목들은 `.gitignore`에 이미 등록되어 있다.

## 3. Streamlit Cloud에서 앱 생성

1. Streamlit Community Cloud에 GitHub 계정으로 로그인한다.
2. `Create app`을 선택한다.
3. Repository에 업로드한 저장소를 선택한다.
4. Branch는 보통 `main`으로 설정한다.
5. Main file path는 `app.py`로 설정한다.
6. Advanced settings에서 Python 3.12를 선택한다.
7. 아래 Secrets를 입력한 뒤 Deploy를 누른다.

## 4. Secrets 입력

프로젝트의 `.streamlit/secrets.toml.example` 내용을 복사해 Cloud의 Secrets 입력창에 붙여 넣고, `OPENAI_API_KEY`만 실제 키로 변경한다.

```toml
OPENAI_API_KEY = "YOUR_OPENAI_API_KEY"
OPENAI_CHAT_MODEL = "gpt-4.1-mini"
OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"
OPENAI_TEMPERATURE = "0.2"
OPENAI_MAX_TOKENS = "1200"
RAG_TOP_K = "4"
APP_OFFLINE_ONLY = "false"

APP_DEPLOYMENT_MODE = "streamlit_cloud"
MULTI_USER_MODE = "true"
AUTO_BUILD_RAG_INDEX = "true"
MAX_LLM_CALLS_PER_SESSION = "30"
SHOW_DEBUG_ERRORS = "false"
PUBLIC_MODE = "true"
SHOW_TECH_DETAILS = "false"
SHOW_ANSWER_SOURCES = "true"

ENABLE_ADMIN_TOOLS = "false"
ADMIN_PASSWORD = ""
```

Secrets의 최상위 값은 환경변수로도 제공된다. 이 프로젝트는 환경변수와 `st.secrets`를 모두 확인하므로 `.env`가 없어도 같은 변수명으로 정상 작동한다.


## 지인에게 공개할 때의 화면 설정

현재 견본은 일반 사용자용 화면으로 설정되어 있다.

```toml
PUBLIC_MODE = "true"
SHOW_TECH_DETAILS = "false"
SHOW_ANSWER_SOURCES = "true"
```

이 상태에서는 다음 내부 정보가 화면에 나오지 않는다.

```text
Agent / Tool 실행 기록
Chroma 또는 키워드 검색 방식
임베딩 모델명
record_id와 source_id
RAG 자료 수와 내부 오류
```

대신 사용자는 `답변 근거 보기`에서 관련 SQLD 단원과 핵심 참고 내용만 확인한다.
과제 시연 화면이 다시 필요하면 `SHOW_TECH_DETAILS = "true"`로 변경하고 앱을 재부팅한다.
`답변 근거 보기` 자체를 숨기려면 `SHOW_ANSWER_SOURCES = "false"`로 변경한다.

## 5. 첫 실행 시 일어나는 일

`AUTO_BUILD_RAG_INDEX=true`이고 API 키가 있으면 서버의 첫 실행에서 다음 과정이 한 번 수행된다.

```text
sqld_all_public_rag.jsonl
→ LangChain Document
→ Text Splitter
→ OpenAI Embedding
→ Chroma Vector DB
→ 완료 마커 저장
```

Community Cloud의 실행 중 생성 파일은 영구 보존이 보장되지 않는다. 서버가 새로 만들어져 Chroma 파일이 사라지면 다음 첫 실행에서 자동으로 다시 생성된다. 자동 재생성에는 임베딩 API 비용이 발생할 수 있다.

## 6. 공개 사용자 보호 설정

### 사용자별 학습 상태 분리

`MULTI_USER_MODE=true`이면 각 브라우저 세션에 UUID를 만들고 다음처럼 별도 진행 파일을 사용한다.

```text
runtime/sessions/user_progress_<session-id>.json
```

따라서 동시에 접속한 사람들의 문제·답안·점수가 한 파일에 섞이지 않는다. 다만 Community Cloud 로컬 파일은 영구 저장소가 아니므로 서버 재시작 후 기록이 사라질 수 있다.

### 세션별 API 호출 제한

```toml
MAX_LLM_CALLS_PER_SESSION = "30"
```

한 브라우저 세션에서 Agent가 OpenAI API를 호출할 수 있는 횟수를 제한한다. 한도에 도달해도 다음 기능은 로컬 방식으로 계속 동작한다.

- 목차 안내
- 키워드 기반 개념 검색
- 문제 출제
- 라디오 답안 저장
- 채점과 해설
- 학습 현황

`0`으로 설정하면 제한이 없다. 공개 앱에서는 20~30 정도로 시작하는 편이 안전하다.

### RAG 재생성 버튼 보호

기본 설정에서는 공개 방문자에게 RAG 재생성 버튼이 표시되지 않는다.

관리자 버튼이 꼭 필요할 때만 Secrets를 다음처럼 설정한다.

```toml
ENABLE_ADMIN_TOOLS = "true"
ADMIN_PASSWORD = "충분히_긴_관리자_비밀번호"
```

관리자 비밀번호를 입력한 경우에만 `RAG 인덱스 강제 재생성` 버튼이 보인다.

## 7. 배포 전 로컬 점검

```bash
python -m pip install -r requirements.txt
python scripts/setup_check.py
python scripts/cloud_preflight.py
python scripts/smoke_test.py
python -m unittest discover -s tests -v
python -m streamlit run app.py
```

로컬에서 OpenAI Agent와 Chroma까지 시험하려면 `.env.example`을 `.env`로 복사하고 키를 입력한다.

## 8. 배포 후 확인 순서

```text
1. 사이드바 응답 모드가 LangChain Agent + LLM인지 확인
2. 검색 모드가 Chroma 벡터 RAG인지 확인
3. “제2정규형 설명해줘” 질문
4. 검색 근거에서 단원·출처 확인
5. “정규화 문제 3개 내줘” 요청
6. 라디오 선택 후 “채점해줘” 입력
7. 다른 브라우저나 시크릿 창에서 퀴즈 상태가 분리되는지 확인
```

## 9. 자주 생기는 오류

### API 키가 없다고 나오는 경우

- Cloud Secrets에서 `OPENAI_API_KEY`가 최상위 항목인지 확인한다.
- 따옴표와 TOML 문법을 확인한다.
- Secrets 저장 후 앱을 재부팅한다.

### `ModuleNotFoundError`

- `requirements.txt`가 `app.py`와 같은 저장소 루트에 있는지 확인한다.
- Cloud 로그에서 실패한 패키지명을 확인한다.

### Chroma가 계속 키워드 모드인 경우

- `AUTO_BUILD_RAG_INDEX = "true"`인지 확인한다.
- API 키와 Embedding 모델명을 확인한다.
- Cloud 로그에서 `[RAG 자동 생성 실패]` 메시지를 확인한다.
- 필요하면 관리자 도구를 잠시 켜고 강제 재생성한다.

### 여러 사람의 기록을 오래 보존하고 싶은 경우

현재 세션별 JSON은 공개 데모용이다. 장기 서비스에서는 Supabase, PostgreSQL 등의 외부 DB로 `LearningMemory`를 교체해야 한다.
