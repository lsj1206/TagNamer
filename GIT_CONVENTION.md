# TagNamer Git 작업 규칙

## 커밋 메시지

작업 커밋과 작업 PR의 제목은 `<type>#<이슈번호>: <한국어 요약>`으로 쓴다. 범위 표기와 PR 번호는 붙이지 않는다. 제목 아래 한 줄을 비우고 변경 사항을 하나씩 `- `로 시작하는 한 줄에 적는다. 실제로 변경한 내용만 쓰고 같은 내용을 반복하지 않는다.

```text
fix#24: 혼합 드롭 취소 및 빈 결과 처리

- 파일과 폴더를 함께 놓고 취소하면 기존 목록 유지
- 빈 폴더에 추가할 파일이 없으면 안내 표시 후 자동 닫기
- 혼합 입력 취소와 빈 폴더 처리 회귀 테스트 추가
```

주된 목적에 맞는 유형 하나를 고른다. 버그 수정에 딸린 테스트는 본문에 적는다. 브랜치 유형과 이슈 라벨은 아래 작업 절차의 분류를 따른다.

| 유형 | 기준 |
| --- | --- |
| `feat` | 새 기능 추가 |
| `fix` | 잘못된 동작 수정 |
| `perf` | 처리 시간이나 자원 사용량 개선 |
| `ui` | 화면 배치와 시각적 표현 변경 |
| `ux` | 조작 방식과 작업 흐름 개선 |
| `refactor` | 동작을 유지한 내부 구조 변경 |
| `style` | 들여쓰기 등 코드 서식 변경 |
| `test` | 테스트 추가 또는 수정 |
| `docs` | 문서 변경 |
| `build` | 빌드 설정과 의존성 변경 |
| `ci` | 자동 검사와 배포 절차 변경 |
| `chore` | 그 밖의 유지보수 |
| `revert` | 이전 변경 되돌리기 |

- 작업 PR 본문에는 `Refs #이슈번호`를 별도로 적는다. squash 병합 시 최종 제목과 본문을 직접 지정해 PR 번호가 덧붙거나 변경 요약이 빠지지 않도록 한다.
- 버전 전용 커밋과 제품 릴리스 병합 제목은 `release: vX.Y.Z`로 쓴다. 여러 작업을 묶을 때는 본문에 각 변경을 한 줄씩 요약하고 종료할 이슈는 main PR 본문에 적는다.

## 작업 절차

- 최신 `develop`에서 `<유형>/<요약>` 브랜치를 만든 후 이슈를 등록한다. 첫 push 전에 `<유형>/<이슈번호>-<요약>`으로 확정한다.
- 유형과 라벨은 fix → bug, perf → performance, ux → UX, feat → enhancement, infra → infrastructure로 매핑한다.
- 작업 PR은 `develop`을 대상으로 하고 본문에 `Refs #번호`를 쓴다. 작업 커밋에는 종료 키워드를 넣지 않는다. 최신 Codex 리뷰와 windows-verify, 대화 해결을 확인하고 squash merge한다.
- 여러 작업을 develop에 쌓는다. 작업 하나를 병합할 때마다 main 반영 PR을 만들지 않는다. 사용자가 묶음 반영을 요청할 때만 아래 절차를 시작한다.
- 두 브랜치 모두 PR 필수, 필수 타인 승인 0명, 관리자 예외 없음. 직접 push, 강제 push, 보호 규칙 해제 금지.

## 묶음 반영

1. develop 병합을 잠시 멈추고 main과의 차이, 작업 PR과 종료 대상 이슈를 정리한다. 빈 묶음은 반영하지 않는다.
2. 최신 저장소에서 인증된 GitHub CLI와 Python 3로 `python tools/release.py prepare --dry-run`을 확인한다. 루트의 `README.md`와 `AGENTS.md` 중 하나 또는 둘만 바뀌어 버전 유지로 판정되면 버전 PR과 태그 생성을 건너뛰고 기존 태그를 유지한다. 그 외에는 `python tools/release.py prepare`를 실행한다. 기본 patch, 명시한 경우만 prepare 뒤에 minor 또는 major를 붙인다. 이 명령은 원격 release/vX.Y.Z와 버전 전용 develop 대상 PR을 만든다. 이미 버전이 올라갔다면 다시 실행하지 않는다. 생성한 PR을 채팅에 연결한다. 준비가 중단되면 같은 증가 유형으로 `--dry-run`을 실행한다. 기존 브랜치와 PR을 확인하고 안내된 단계부터 이어 간다. 후보가 바뀌면 차이를 다시 검토한다.
3. 버전 PR의 검사와 리뷰를 확인하고 제목을 유지해 squash merge한다. src/TagNamer.csproj의 Version이 앱 표시와 EXE의 기준이다. 검수 후보 SHA를 고정한다. 파일 처리, 규칙 호환, 사용자 조작, 배포물이나 권한이 바뀌면 사람이 통합본을 검수한다. 생략 사유도 기록한다.
4. 같은 저장소의 develop → main PR 하나를 열고 포함된 작업 PR과 각 `Closes #번호`, 검수 SHA를 적는다. 후보가 바뀌면 검수와 목록 확인을 다시 한다. 일반 작업이 여러 건이거나 핵심 경로를 건드리면 통합 리뷰를 확인한다. 충돌 해결 등 추가 검토가 필요하면 integration-review 라벨을 붙인다.
5. main-release와 windows-verify 성공 후 merge commit으로 병합한다. Release 워크플로가 두 번째 부모인 검수본과 파일을 대조하고 버전이 바뀌었을 때만 vX.Y.Z 태그를 만든다. 기존 태그는 이동하지 않는다. 실패 시 원인을 확인하고 동일 실행을 재시도한다. GitHub Release 게시 및 EXE 업로드는 별도 작업이다.
6. 원격을 갱신하고 다음 작업을 병합하기 전에 `git diff --exit-code origin/develop origin/main`, 앱 버전, 태그 대상, 이슈 종료를 확인한다. 양쪽 SHA를 각각 기록한다. 다음 묶음을 개발하는 동안에는 두 브랜치의 내용이 달라도 된다.

## Codex 리뷰 판정

- `develop` 대상 PR은 모두 리뷰한다. `main` 대상은 일반 작업이 두 건 이상이거나 핵심 경로가 바뀌거나 `integration-review` 라벨이 있으면 통합 리뷰를 받는다. 라벨 없이 문서 한 건과 버전 전용 커밋만 반영할 때는 생략할 수 있다.
- 첫 번째 부모와 비교해 커밋별로 일반 작업 수와 변경 경로를 확인한다. 제목이 `release: vX.Y.Z`이고 `src/TagNamer.csproj`의 `Version`만 해당 값으로 바꾼 커밋은 양쪽에서 제외한다. 제목 끝의 PR 번호는 허용한다.
- 핵심 경로는 `.github/workflows/`, `tools/`, `src/Services/`, `src/Models/`, `src/ViewModels/`, `src/Views/`, `src/App.xaml.cs`, `src/TagNamer.csproj`다.
- 현재 head SHA에 대한 Codex 봇의 최신 요약이 `completed`이고 `has_unresolved_findings`가 `false`인지 확인한다. 검사 실패 시 아래 조치 후 다시 실행한다.

| 상태 | 조치 |
| --- | --- |
| `MISSING`, `STALE` | 요약이 없거나 다른 SHA만 있으면 PR에서 `@codex review`를 요청한다. |
| `RUNNING` | 진행 중인 리뷰가 끝날 때까지 기다린다. |
| `FINDINGS` | 지적을 해결하고 최신 커밋의 완료 요약을 확인한다. |
| `MALFORMED` | 봇 요약 원문을 확인한다. 형식이 바뀌면 `tools/review.py`와 테스트를 함께 갱신한다. |
| `API_ERROR` | GitHub API 접근 권한과 호출 한도를 확인하고 조회가 복구될 때까지 기다린다. |
