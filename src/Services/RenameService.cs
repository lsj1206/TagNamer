using System.Threading;
using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using TagNamer.Models;
using TagNamer.ViewModels;

namespace TagNamer.Services;

/// <summary>
/// 파일 및 폴더의 이름 변경 규칙을 처리하는 서비스입니다.
/// 배치 작업 시 발생하는 예외를 수집하여 통합 보고합니다.
/// </summary>
public class RenameService : IRenameService
{
    private readonly ISnackbarService _snackbarService;
    private readonly IFileService _fileService;
    private readonly ILanguageService _languageService;

    public RenameService(IFileService fileService, ISnackbarService snackbarService, ILanguageService languageService)
    {
        _snackbarService = snackbarService;
        _fileService = fileService;
        _languageService = languageService;
    }

    public void UpdatePreview(IEnumerable<FileItem> items, string ruleFormat, TagManagerViewModel tagManager)
    {
        if (string.IsNullOrEmpty(ruleFormat))
        {
            foreach (var item in items)
            {
                item.NewName = item.BaseName;
            }
            return;
        }

        var itemList = items.ToList();
        if (itemList.Count == 0) return;

        // 1. 변환 태그 플래그 확인 및 순수 포맷 추출
        bool isUpper = ruleFormat.IndexOf("[ToUpper]", StringComparison.OrdinalIgnoreCase) >= 0;
        bool isLower = ruleFormat.IndexOf("[ToLower]", StringComparison.OrdinalIgnoreCase) >= 0;
        bool isOnlyNumber = ruleFormat.IndexOf("[OnlyNumber]", StringComparison.OrdinalIgnoreCase) >= 0;
        bool isOnlyLetter = ruleFormat.IndexOf("[OnlyLetter]", StringComparison.OrdinalIgnoreCase) >= 0;

        string pureFormat = ruleFormat;
        pureFormat = pureFormat.Replace("[ToUpper]", "", StringComparison.OrdinalIgnoreCase);
        pureFormat = pureFormat.Replace("[ToLower]", "", StringComparison.OrdinalIgnoreCase);
        pureFormat = pureFormat.Replace("[OnlyNumber]", "", StringComparison.OrdinalIgnoreCase);
        pureFormat = pureFormat.Replace("[OnlyLetter]", "", StringComparison.OrdinalIgnoreCase);

        // 2. 다른 태그 없이 변환 태그만 있는 경우 [Name.origin]을 기본으로 사용
        if (string.IsNullOrWhiteSpace(pureFormat) && (isUpper || isLower || isOnlyNumber || isOnlyLetter))
        {
            pureFormat = "[Origin]";
        }

        // 3. 치환에 사용될 활성 태그 필터링 (순수 포맷 기준)
        var activeTags = tagManager.CreatedTags
            .Where(t => pureFormat.IndexOf(t.TagName, StringComparison.OrdinalIgnoreCase) >= 0)
            .ToList();

        // 날짜/시간 태그 계산 결과를 캐싱하여 반복적인 DateTime 포맷팅을 방지합니다.
        var dateCache = new Dictionary<string, string>();
        DateTime now = DateTime.Now;

        for (int i = 0; i < itemList.Count; i++)
        {
            var item = itemList[i];
            string newName = pureFormat;

            foreach (var tag in activeTags)
            {
                string replacement = "";
                switch (tag.Type)
                {
                    case TagType.NameOrigin:
                        replacement = item.OriginName;  // 원본 파일명 (고정)
                        break;
                    case TagType.NameCurrent:
                        replacement = item.BaseName;    // 현재 파일명 (갱신됨)
                        break;
                    case TagType.Number:
                        if (tag.Params is NumberTagParams numP)
                            replacement = (numP.StartValue + i).ToString().PadLeft(numP.Digits, '0');
                        break;
                    case TagType.AtoZ:
                        if (tag.Params is AtoZTagParams azP)
                        {
                            long startNum = AlphaToNum(azP.StartValue);
                            string alphaStr = NumToAlpha(startNum + i);
                            if (azP.LowerCount > 0)
                            {
                                if (azP.LowerCount >= alphaStr.Length) replacement = alphaStr.ToLower();
                                else replacement = alphaStr.Substring(0, alphaStr.Length - azP.LowerCount) +
                                                 alphaStr.Substring(alphaStr.Length - azP.LowerCount).ToLower();
                            }
                            else replacement = alphaStr;
                        }
                        break;
                    case TagType.Today:
                    case TagType.TimeNow:
                        if (tag.Params is DateTimeTagParams dtP)
                        {
                            if (!dateCache.TryGetValue(tag.TagName, out string? cachedDate))
                            {
                                cachedDate = FormatDateTime(dtP, now, tag.Type);
                                dateCache[tag.TagName] = cachedDate;
                            }
                            replacement = cachedDate;
                        }
                        break;
                    case TagType.NameTrim:
                        if (tag.Params is NameTrimTagParams splitP)
                        {
                            string name = item.BaseName;
                            int length = name.Length;
                            int start = Math.Max(1, splitP.StartCount);
                            int end = Math.Max(1, splitP.EndCount);
                            if (start > end) (start, end) = (end, start);

                            int startIndex, endIndex;
                            if (splitP.IsFromBack)
                            {
                                endIndex = length - start;
                                startIndex = length - end;
                            }
                            else
                            {
                                startIndex = start - 1;
                                endIndex = end - 1;
                            }

                            if (startIndex < 0) startIndex = 0;
                            if (endIndex >= length) endIndex = length - 1;

                            if (startIndex > endIndex || startIndex >= length || endIndex < 0)
                            {
                                // 선택된 범위가 유효하지 않으면:
                                // 삭제 모드 -> 아무것도 삭제 안 함 (원본 그대로)
                                // 남기기 모드 -> 아무것도 안 남김 (빈 문자열)
                                replacement = splitP.IsKeep ? "" : name;
                            }
                            else
                            {
                                if (splitP.IsKeep)
                                {
                                    int len = endIndex - startIndex + 1;
                                    replacement = name.Substring(startIndex, len);
                                }
                                else
                                {
                                    replacement = name.Remove(startIndex, endIndex - startIndex + 1);
                                }
                            }
                        }
                        break;
                }

                if (replacement != null)
                {
                    newName = newName.Replace(tag.TagName, replacement, StringComparison.OrdinalIgnoreCase);
                }
            }

            // 4. 변환 파이프라인 (Filtering -> Case 순서)
            if (isOnlyNumber) newName = new string(newName.Where(char.IsDigit).ToArray());
            else if (isOnlyLetter) newName = new string(newName.Where(char.IsLetter).ToArray());

            if (isUpper) newName = newName.ToUpper();
            else if (isLower) newName = newName.ToLower();

            item.NewName = newName;
        }
    }

    private sealed record RenameTarget(FileItem Item, string Source, string Stem, string Leaf, string Destination);
    private static readonly char[] InvalidChars = Path.GetInvalidFileNameChars();
    private static readonly Regex DeviceName = new(
        @"\A(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]) *(?:\.|\z)",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    private static (string Source, string Reason)? ValidateTargets(List<RenameTarget> targets)
    {
        var destinations = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var vacated = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var target in targets)
        {
            if (!Path.IsPathFullyQualified(target.Destination))
                return (target.Source, "Err_NoParent");
            var leaf = target.Leaf;
            if (string.IsNullOrWhiteSpace(target.Stem))
                return (target.Source, "Err_EmptyName");
            if (leaf.Length > 255 || leaf[^1] is ' ' or '.' || leaf.IndexOfAny(InvalidChars) >= 0)
                return (target.Source, "Err_InvalidName");
            if (DeviceName.IsMatch(leaf))
                return (target.Source, "Err_ReservedName");
            if (!destinations.Add(target.Destination))
                return (target.Source, "Err_DuplicateTarget");

            if (!StringComparer.OrdinalIgnoreCase.Equals(target.Source, target.Destination))
            {
                if (!vacated.Contains(target.Destination) && Path.Exists(target.Destination))
                    return (target.Source, "Err_TargetExists");
                vacated.Add(target.Source);
            }
        }
        return null;
    }

    private sealed record Move(FileItem Item, string Source, string Destination);
    public IReadOnlyList<RenameOutcome> LastOperation { get; private set; } = [];
    private List<Move> _pendingInApplyOrder = [];
    private int _running;

    public int PruneUndoHistory(IEnumerable<FileItem> items)
    {
        if (_pendingInApplyOrder.Count == 0) return 0;
        var live = items.ToHashSet();
        _pendingInApplyOrder.RemoveAll(move =>
        {
            if (live.Contains(move.Item) && move.Item.Path == move.Destination) return false;
            move.Item.PreviousPath = string.Empty;
            return true;
        });
        return _pendingInApplyOrder.Count;
    }

    public async Task ApplyRenameAsync(IEnumerable<FileItem> items, IProgress<int>? progress = null)
    {
        if (Interlocked.Exchange(ref _running, 1) != 0) return;
        try
        {
            var targets = items.Where(i => i.IsChanged).Select(item =>
            {
                string leaf = item.FinalName;
                return new RenameTarget(item, item.Path, item.NewName, leaf, Path.Combine(item.Directory, leaf));
            }).ToList();
            if (targets.Count == 0) return;

            var failure = await Task.Run(() => ValidateTargets(targets));
            if (failure is { } error)
            {
                var target = targets.First(t => t.Source == error.Source);
                LastOperation = [new RenameOutcome(error.Source, target.Destination, error.Source, error.Reason)];
                var name = Path.GetFileName(error.Source);
                var message = string.Format(_languageService.GetString(error.Reason), name.Length == 0 ? error.Source : name);
                _snackbarService.Show(message, SnackbarType.Error, 5000);
                return;
            }

            var moves = targets.Select(t => new Move(t.Item, t.Source, t.Destination)).ToList();
            await ExecuteRenameAsync(moves, false, progress);
        }
        finally
        {
            Volatile.Write(ref _running, 0);
        }
    }

    public async Task UndoRenameAsync(IEnumerable<FileItem> items, IProgress<int>? progress = null)
    {
        if (Interlocked.Exchange(ref _running, 1) != 0) return;
        try
        {
            if (PruneUndoHistory(items) == 0) return;
            var moves = _pendingInApplyOrder.AsEnumerable().Reverse()
                .Select(m => new Move(m.Item, m.Destination, m.Source)).ToList();
            await ExecuteRenameAsync(moves, true, progress);
        }
        finally
        {
            Volatile.Write(ref _running, 0);
        }
    }

    private async Task ExecuteRenameAsync(List<Move> moves, bool undo, IProgress<int>? progress)
    {
        var outcomes = new RenameOutcome[moves.Count];
        await Task.Run(() =>
        {
            for (int i = 0; i < moves.Count; i++)
            {
                var move = moves[i];
                outcomes[i] = TryMove(move.Source, move.Destination);
                if (i % 10 == 0 || i == moves.Count - 1) progress?.Report(i + 1);
            }
        });

        LastOperation = Array.AsReadOnly(outcomes);
        var pending = new List<Move>();
        for (int i = 0; i < moves.Count; i++)
        {
            var move = moves[i];
            move.Item.Path = outcomes[i].ActualPath;
            string original = undo ? move.Destination : move.Source;
            if (outcomes[i].ActualPath != original) pending.Add(new Move(move.Item, original, outcomes[i].ActualPath));
        }
        if (undo || pending.Count > 0)
        {
            if (undo) pending.Reverse();
            foreach (var old in _pendingInApplyOrder) old.Item.PreviousPath = string.Empty;
            foreach (var move in pending) move.Item.PreviousPath = move.Source;
            _pendingInApplyOrder = pending;
        }
        ShowRenameSnackbar(undo);
    }

    private RenameOutcome TryMove(string source, string destination)
    {
        string? temp = null;
        try
        {
            if (StringComparer.OrdinalIgnoreCase.Equals(source, destination))
            {
                string path = Path.Combine(Path.GetDirectoryName(source)!, Path.GetRandomFileName());
                _fileService.RenameFile(source, path);
                temp = path;
            }
            _fileService.RenameFile(temp ?? source, destination);
            return new RenameOutcome(source, destination, destination, null);
        }
        catch (Exception ex)
        {
            if (temp != null)
            {
                try
                {
                    _fileService.RenameFile(temp, source);
                }
                catch (Exception rollback)
                {
                    return new RenameOutcome(source, destination, temp, FailureReason(rollback, source));
                }
            }
            return new RenameOutcome(source, destination, source, FailureReason(ex, destination));
        }
    }

    private static string FailureReason(Exception error, string destination) => error switch
    {
        PathTooLongException or { HResult: unchecked((int)0x800700CE) or unchecked((int)0x8007007B) } => "Err_PathTooLong",
        FileNotFoundException or DirectoryNotFoundException => "Err_FileNotFound",
        UnauthorizedAccessException => "Err_Unauthorized",
        IOException { HResult: unchecked((int)0x80070020) or unchecked((int)0x80070021) } => "Err_InUse",
        IOException when Path.Exists(destination) => "Err_TargetExists",
        _ => "Err_MoveFailed"
    };

    private void ShowRenameSnackbar(bool undo)
    {
        var failures = LastOperation.Where(o => o.FailureReason != null).ToList();
        int successCount = LastOperation.Count - failures.Count;
        if (failures.Count == 0)
        {
            var format = _languageService.GetString(undo ? "Msg_UndoSuccess" : "Msg_RenameSuccess");
            _snackbarService.Show(string.Format(format, successCount), SnackbarType.Success);
            return;
        }

        var first = failures.Find(f => f.ActualPath != f.Source) ?? failures[0];
        var summary = successCount > 0
            ? string.Format(_languageService.GetString("Msg_PartialSuccess"), successCount, failures.Count)
            : string.Format(_languageService.GetString("Msg_RenameFailure"), failures.Count);
        var name = Path.GetFileName(first.Source);
        var reason = string.Format(_languageService.GetString(first.FailureReason!), name);
        if (first.FailureReason != "Err_TargetExists") reason = $"{name}  {reason}";
        if (first.ActualPath != first.Source)
            reason += Environment.NewLine + string.Format(_languageService.GetString("Err_RecoveryPath"), first.ActualPath);
        _snackbarService.Show(summary + Environment.NewLine + reason,
            successCount > 0 ? SnackbarType.Warning : SnackbarType.Error, first.ActualPath != first.Source ? 15000 : 6000);
    }

    private string FormatDateTime(DateTimeTagParams p, DateTime now, TagType type)
    {
        string v1 = GetPartValue(p.Part1, now, type);
        string v2 = GetPartValue(p.Part2, now, type);
        string v3 = GetPartValue(p.Part3, now, type);

        return $"{v1}{p.Sep1}{v2}{p.Sep2}{v3}";
    }

    private string GetPartValue(string part, DateTime now, TagType type)
    {
        return part switch
        {
            "YY" => now.ToString("yy"),
            "YYYY" => now.ToString("yyyy"),
            "MM" => type == TagType.TimeNow ? now.ToString("mm") : now.ToString("MM"),
            "DD" => now.ToString("dd"),
            "HH" => now.ToString("HH"),
            "SS" => now.ToString("ss"),
            "-" => string.Empty,
            _ => string.Empty
        };
    }

    private long AlphaToNum(string column)
    {
        long result = 0;
        foreach (char c in column) { result *= 26; result += c - 'A' + 1; }
        return result;
    }

    private string NumToAlpha(long number)
    {
        string column = "";
        while (number > 0)
        {
            long modulo = (number - 1) % 26;
            column = Convert.ToChar('A' + modulo) + column;
            number = (number - 1) / 26;
        }
        return column;
    }
}
