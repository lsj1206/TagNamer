# TagNamer

## 작업 절차

- 최신 `develop`에서 `<유형>/<요약>` 브랜치를 만든 후 이슈를 등록한다. 첫 push 전에 `<유형>/<이슈번호>-<요약>`으로 확정한다.
- 유형과 라벨은 fix → bug, perf → performance, ux → UX, feat → enhancement, infra → infrastructure로 매핑한다.
- 작업 PR은 `develop`을 대상으로 하고 본문에 `Refs #번호`를 쓴다. 작업 커밋에는 종료 키워드를 넣지 않는다. 최신 Codex 리뷰와 windows-verify, 대화 해결을 확인하고 squash merge한다.
- 여러 작업을 develop에 쌓는다. 작업 하나를 병합할 때마다 main 반영 PR을 만들지 않는다. 사용자가 묶음 반영을 요청할 때만 아래 절차를 시작한다.
- 두 브랜치 모두 PR 필수, 필수 타인 승인 0명, 관리자 예외 없음. 직접 push, 강제 push, 보호 규칙 해제 금지.

## 묶음 반영

1. develop 병합을 잠시 멈추고 main과의 차이, 작업 PR과 종료 대상 이슈를 정리한다. 빈 묶음은 반영하지 않는다.
2. 최신 저장소에서 인증된 GitHub CLI와 Python 3로 `python tools/release.py prepare --dry-run`을 확인한 뒤 `python tools/release.py prepare`를 실행한다. 기본 patch, 명시한 경우만 prepare 뒤에 minor 또는 major를 붙인다. 이 명령은 원격 release/vX.Y.Z와 버전 전용 develop 대상 PR을 만든다. 이미 버전이 올라갔다면 다시 실행하지 않는다. 생성한 PR을 채팅에 연결한다. 준비가 중단되면 같은 증가 유형으로 `--dry-run`을 실행한다. 기존 브랜치와 PR을 확인하고 안내된 단계부터 이어 간다. 후보가 바뀌면 차이를 다시 검토한다.
3. 버전 PR의 검사와 리뷰를 확인하고 제목을 유지해 squash merge한다. src/TagNamer.csproj의 Version이 앱 표시와 EXE의 기준이다. 검수 후보 SHA를 고정한다. 파일 처리, 규칙 호환, 사용자 조작, 배포물이나 권한이 바뀌면 사람이 통합본을 검수한다. 생략 사유도 기록한다.
4. 같은 저장소의 develop → main PR 하나를 열고 포함된 작업 PR과 각 `Closes #번호`, 검수 SHA를 적는다. 후보가 바뀌면 검수와 목록 확인을 다시 한다. 일반 작업이 여러 건이거나 핵심 경로를 건드리면 통합 리뷰를 확인한다. 충돌 해결 등 추가 검토가 필요하면 integration-review 라벨을 붙인다.
5. main-release와 windows-verify 성공 후 merge commit으로 병합한다. Release 워크플로가 두 번째 부모인 검수본과 파일을 대조하고 vX.Y.Z 태그를 만든다. 기존 태그는 이동하지 않는다. 실패 시 원인을 확인하고 동일 실행을 재시도한다. GitHub Release 게시 및 EXE 업로드는 별도 작업이다.
6. 원격을 갱신하고 다음 작업을 병합하기 전에 `git diff --exit-code origin/develop origin/main`, 앱 버전, 태그 대상, 이슈 종료를 확인한다. 양쪽 SHA를 각각 기록한다. 다음 묶음을 개발하는 동안에는 두 브랜치의 내용이 달라도 된다.

## 검증

- Windows와 .NET 10 SDK에서 `dotnet build src/TagNamer.sln -c Release`와 `dotnet test tests/TagNamer.Tests -c Release`를 실행한다. 리뷰 정책과 버전 복구 절차는 `python -B tests/ci/run_policy.py`로 함께 검증한다.
- 파일 작업은 임시 복사본으로 검증한다. 공개 자료에서 개인 경로와 파일명을 제거하고 실제 확인한 항목과 미확인을 구분한다.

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

## Code Review Rules

- 작업 PR은 개별 변경의 정확성과 회귀를 우선한다. main 반영 PR은 작업 간 상호작용, 이전 버전 호환성, 검수 후보와 반영 결과의 일치를 우선한다.
- 기존 파일 덮어쓰기, 부모 경로 이탈, 취소 중 원본 유실, 미리보기와 실제 이름의 불일치를 우선 확인한다.
- 정렬 순서와 번호, 수동 편집값, 원본명과 현재명, 한·영 표시 및 기존 프리셋 호환성을 변경 범위에 맞게 확인한다.
- 반복 작업에서는 목록 교체와 재시작 후에 유지되는 값과 다시 입력해야 하는 값을 구분한다.
- 재현 가능한 입력, 예상 결과와 실제 영향, 관련 파일 및 줄을 제시한다.
