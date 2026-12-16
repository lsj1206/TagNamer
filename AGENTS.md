# TagNamer

Git 작업을 수행할 때만 첫 Git 명령 전에 [GIT_CONVENTION.md](./GIT_CONVENTION.md)를 읽고 따른다. 해당 작업에 연결된 GitHub 이슈·PR·릴리스 처리에도 같은 문서를 적용한다.

## 검증

- Windows와 .NET 10 SDK에서 `dotnet build src/TagNamer.sln -c Release`와 `dotnet test tests/TagNamer.Tests -c Release`를 실행한다. 리뷰 정책과 버전 복구 절차는 `python -B tests/ci/run_policy.py`로 함께 검증한다.
- 파일 작업은 임시 복사본으로 검증한다. 공개 자료에서 개인 경로와 파일명을 제거하고 실제 확인한 항목과 미확인을 구분한다.

## Code Review Rules

- 작업 PR은 개별 변경의 정확성과 회귀를 우선한다. main 반영 PR은 작업 간 상호작용, 이전 버전 호환성, 검수 후보와 반영 결과의 일치를 우선한다.
- 기존 파일 덮어쓰기, 부모 경로 이탈, 취소 중 원본 유실, 미리보기와 실제 이름의 불일치를 우선 확인한다.
- 정렬 순서와 번호, 수동 편집값, 원본명과 현재명, 한·영 표시 및 기존 프리셋 호환성을 변경 범위에 맞게 확인한다.
- 반복 작업에서는 목록 교체와 재시작 후에 유지되는 값과 다시 입력해야 하는 값을 구분한다.
- 재현 가능한 입력, 예상 결과와 실제 영향, 관련 파일 및 줄을 제시한다.
