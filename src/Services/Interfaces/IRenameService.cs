using System.Collections.Generic;
using System.Threading.Tasks;
using TagNamer.Models;
using TagNamer.ViewModels;

namespace TagNamer.Services;

public sealed record RenameOutcome(string Source, string Destination, string ActualPath, string? FailureReason);

/// <summary>
/// 이름 변경 규칙을 정의하고 실행하는 서비스 인터페이스입니다.
/// </summary>
public interface IRenameService
{
    IReadOnlyList<RenameOutcome> LastOperation { get; }

    /// <summary>
    /// 규칙을 적용하여 모든 아이템의 미리보기 이름을 업데이트합니다.
    /// </summary>
    void UpdatePreview(IEnumerable<FileItem> items, string ruleFormat, TagManagerViewModel tagManager);

    /// <summary>
    /// 미리보기 상태의 이름을 실제 파일 시스템에 적용합니다.
    /// </summary>
    Task ApplyRenameAsync(IEnumerable<FileItem> items, System.IProgress<int>? progress = null);

    /// <summary>
    /// 변경된 이름을 이전 상태로 되돌립니다.
    /// </summary>
    Task UndoRenameAsync(IEnumerable<FileItem> items, System.IProgress<int>? progress = null);

    /// <summary>목록에서 빠지거나 경로가 바뀐 항목을 제외하고 남은 취소 건수를 반환합니다.</summary>
    int PruneUndoHistory(IEnumerable<FileItem> items);
}
