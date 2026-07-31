# LangChain 구성 설명

## 1. Chain 구조

```text
사용자 입력
  ↓
Streamlit app.py
  ↓
LangChain create_agent()
  ↓ 요청 의도 판단
  ├─ get_sqld_curriculum
  ├─ search_sqld_knowledge
  ├─ start_sqld_quiz
  ├─ get_sqld_quiz_hint
  ├─ grade_sqld_quiz
  ├─ get_learning_progress
  └─ get_current_quiz_status
  ↓
Tool 결과 또는 RAG Context
  ↓
ChatOpenAI
  ↓
커스텀 스트림 Output Parser
  ↓
최종 답변 + Tool 실행 기록
  ↓
Streamlit 화면
```

API 키가 없으면 `OfflineRouter`가 같은 Service를 규칙 기반으로 호출한다. 이는 데모 폴백이며 제출 시 핵심 경로는 LangChain Agent와 Chroma RAG다.

## 2. Prompt

- `build_system_prompt()`가 Persona, Tool 선택 규칙, 금지사항, 출력 형식, 현재 수업 단계를 조합한다.
- 사용자 질문은 `{"messages": [{"role": "user", "content": user_text}]}` 형식으로 Agent에 전달한다.
- 각 `@tool` 함수의 docstring이 Agent의 Tool 선택 기준이 된다.

## 3. Retriever

### 입력 파일

```text
data/rag/sqld_all_public_rag.jsonl
```

### 인덱스 생성

```text
load_jsonl()
→ LangChain Document
→ RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120)
→ OpenAIEmbeddings
→ Chroma Vector DB
```

### 검색

`RAGService.search()`는 API 키와 Chroma 인덱스가 모두 있으면 의미 유사도 검색을 사용하고, 없으면 로컬 키워드 검색으로 전환한다.

```python
results = rag.search(query, k=top_k)
memory.last_retrieval = results
context = rag.format_context(results)
```

`format_context()`는 단원, DBMS, 내용, 출처 ID를 LLM이 읽을 수 있는 근거 Context로 만든다.

## 4. Output Parser

Agent는 자연어 토큰과 Tool 이벤트를 동시에 스트리밍하므로 단순 `StrOutputParser` 대신 커스텀 스트림 파서를 사용한다.

| 함수 | 역할 |
|---|---|
| `_content_to_text()` | 여러 content 형식을 문자열로 정규화 |
| `_token_text()` | Tool 호출 청크를 제외하고 자연어 토큰만 추출 |
| `_inspect_update_messages()` | Tool 이름·입력·결과와 최종 메시지 분리 |
| `stream_agent()` | `messages`와 `updates`를 조립해 답변과 trace 반환 |

```text
messages 이벤트 → st.write_stream()으로 자연어 출력
updates 이벤트 → Agent / Tool 실행 기록에 저장
```

이 커스텀 처리 계층이 프로젝트의 Output Parser 역할을 한다.

## 5. Memory

- **대화 Memory:** LangGraph `InMemorySaver`, 같은 `thread_id`의 문맥 유지
- **학습 Memory:** `LearningMemory`, 현재 문제·라디오 답안·점수·약점 단원을 JSON에 저장

## 6. Tool 구성

| Tool | 기능 |
|---|---|
| `get_sqld_curriculum` | 시험 구조와 목차 조회 |
| `search_sqld_knowledge` | RAG 개념 검색 |
| `start_sqld_quiz` | 조건별 문제 출제 |
| `get_sqld_quiz_hint` | 단계 제한을 적용한 힌트 |
| `grade_sqld_quiz` | 비공개 정답으로 채점 |
| `get_learning_progress` | 누적 정답률과 약점 조회 |
| `get_current_quiz_status` | 현재 퀴즈 상태 조회 |

## 7. 설계 판단

- 개념 설명은 의미 검색이 필요한 RAG로 처리한다.
- 문제 출제는 단원·난이도 필터와 무작위 선택이 핵심이므로 JSONL 문제은행으로 처리한다.
- 정답은 RAG Context에 넣지 않고 채점 Tool만 접근한다.
- 라디오 UI와 Memory를 연결해 자연어 답안 파싱 오류를 줄인다.
