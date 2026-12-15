using System.IO;
using TagNamer.Models;
using TagNamer.Services;
using Xunit;

namespace TagNamer.Tests;

public sealed class BatchUndoTests : IDisposable
{
    private readonly DirectoryInfo folder = Directory.CreateTempSubdirectory("TagNamer-");
    private readonly Moves files = new();
    private readonly Messages messages = new();
    private readonly RenameService service;

    public BatchUndoTests() => service = new(files, messages, messages);

    private FileItem Add(string name, string next)
    {
        var path = Path.Combine(folder.FullName, name);
        File.WriteAllText(path, name);
        return new FileItem { Path = path, NewName = next };
    }

    [Fact]
    public async Task ChainUndoesInReverseMoveOrderAfterSorting()
    {
        var b = Add("B", "C");
        var a = Add("A", "B");
        var d = Add("D", "E");
        await service.ApplyRenameAsync([b, a, d]);
        await service.UndoRenameAsync([d, b, a]);

        Assert.Equal("A", File.ReadAllText(Path.Combine(folder.FullName, "A")));
        Assert.Equal("B", File.ReadAllText(Path.Combine(folder.FullName, "B")));
        Assert.Equal("D", File.ReadAllText(Path.Combine(folder.FullName, "D")));
        Assert.False(File.Exists(Path.Combine(folder.FullName, "C")));
    }

    [Fact]
    public async Task OnlySuccessfulMovesInLatestEffectiveBatchAreUndone()
    {
        var a = Add("A", "X");
        var b = Add("B", "Y");
        await service.ApplyRenameAsync([a, b]);
        a.NewName = "P";
        b.NewName = "Q";
        files.Fail.Add(4);
        await service.ApplyRenameAsync([a, b]);

        Assert.Contains("Y", messages.Last);
        Assert.Contains("Err_Unauthorized", messages.Last);
        Assert.Empty(b.PreviousPath);
        await service.UndoRenameAsync([a, b]);
        await service.UndoRenameAsync([a, b]);
        Assert.Equal(5, files.Count);
        Assert.Equal("A", File.ReadAllText(Path.Combine(folder.FullName, "X")));
        Assert.Equal("B", File.ReadAllText(Path.Combine(folder.FullName, "Y")));
    }

    [Fact]
    public async Task NoOpInvalidAndFullyFailedApplyPreserveUndo()
    {
        var a = Add("A", "B");
        await service.ApplyRenameAsync([a]);
        await service.ApplyRenameAsync([a]);
        a.NewName = "CON";
        await service.ApplyRenameAsync([a]);
        a.NewName = "C";
        files.Fail.Add(2);
        await service.ApplyRenameAsync([a]);
        await service.UndoRenameAsync([a]);
        Assert.Equal("A", File.ReadAllText(Path.Combine(folder.FullName, "A")));
    }

    [Fact]
    public async Task RetryOnlyFailedMovesWithoutOverwritingAnOccupiedSource()
    {
        var a = Add("A", "X");
        var b = Add("B", "Y");
        var c = Add("C", "Z");
        await service.ApplyRenameAsync([a, b, c]);
        var occupied = Add("A", "unused");
        File.WriteAllText(occupied.Path, "other");
        files.Fail.Add(5);
        await service.UndoRenameAsync([a, b, c]);
        Assert.Equal("other", File.ReadAllText(occupied.Path));
        Assert.Equal("C", c.BaseName);
        File.Delete(occupied.Path);
        await service.UndoRenameAsync([a, b, c]);
        Assert.Equal(8, files.Count);
        Assert.Equal("A", a.BaseName);
        Assert.Equal("B", b.BaseName);
    }

    [Fact]
    public async Task ReaddedAndRetargetedRowsAreNotMoved()
    {
        var a = Add("A", "X");
        var b = Add("B", "Y");
        await service.ApplyRenameAsync([a, b]);
        var replacement = new FileItem { Path = a.Path };
        b.Path = Add("other", "unused").Path;
        await service.UndoRenameAsync([replacement, b]);
        Assert.Equal(2, files.Count);
        Assert.Equal("other", File.ReadAllText(b.Path));
    }

    [Theory]
    [InlineData(false, false)]
    [InlineData(false, true)]
    [InlineData(true, false)]
    [InlineData(true, true)]
    public async Task CaseChangeFailureTracksActualPathAndAllowsRecovery(bool undo, bool rollbackFails)
    {
        var a = Add("alpha.txt", "ALPHA");
        if (undo) await service.ApplyRenameAsync([a]);
        string before = a.Path;
        files.Fail.Add(files.Count + 2);
        if (rollbackFails) files.Fail.Add(files.Count + 3);
        if (undo) await service.UndoRenameAsync([a]);
        else await service.ApplyRenameAsync([a]);

        Assert.Equal(Assert.Single(Directory.GetFiles(folder.FullName)), a.Path);
        if (rollbackFails)
        {
            Assert.NotEqual(before, a.Path);
            Assert.Contains(a.Path, messages.Last);
        }
        else Assert.Equal(before, a.Path);

        await service.UndoRenameAsync([a]);
        Assert.Equal("alpha.txt", Path.GetFileName(Assert.Single(Directory.GetFiles(folder.FullName))));
        Assert.Equal("alpha.txt", File.ReadAllText(a.Path));
        Assert.Empty(a.PreviousPath);
    }

    [Fact]
    public async Task RemovedRowsStayForgottenWhenReadded()
    {
        var a = Add("A", "X");
        var b = Add("B", "Y");
        await service.ApplyRenameAsync([a, b]);
        Assert.Equal(1, service.PruneUndoHistory([b]));
        Assert.Empty(a.PreviousPath);
        Assert.Equal(0, service.PruneUndoHistory([]));
        await service.UndoRenameAsync([a, b]);
        Assert.Equal(2, files.Count);
    }

    [Fact]
    public async Task StrandedPathTakesPriorityOverEarlierFailure()
    {
        var a = Add("A", "X");
        var b = Add("beta.txt", "BETA");
        var c = Add("C", "Z");
        string original = b.Path;
        files.Fail.UnionWith([1, 3, 4]);
        await service.ApplyRenameAsync([a, b, c]);
        Assert.Equal(3, service.LastOperation.Count);
        Assert.Equal("Err_Unauthorized", service.LastOperation[0].FailureReason);
        Assert.Equal(new RenameOutcome(original, Path.Combine(folder.FullName, "BETA.txt"),
            b.Path, "Err_Unauthorized"), service.LastOperation[1]);
        Assert.Null(service.LastOperation[2].FailureReason);
        Assert.Contains(b.Path, messages.Last);
        Assert.Equal(2, service.PruneUndoHistory([a, b, c]));
        await service.UndoRenameAsync([a, b, c]);
        Assert.Equal("beta.txt", Path.GetFileName(b.Path));
        Assert.Equal("beta.txt", File.ReadAllText(b.Path));
    }

    [Fact]
    public async Task ConcurrentUndoCannotReplayAnActiveMove()
    {
        var a = Add("A", "X");
        await service.ApplyRenameAsync([a]);
        Task? overlap = null;
        files.BeforeNextMove = () => overlap = service.UndoRenameAsync([a]);
        await service.UndoRenameAsync([a]);
        Assert.NotNull(overlap);
        await overlap;
        Assert.Equal(2, files.Count);
        Assert.Equal("A", File.ReadAllText(a.Path));
    }

    [Fact]
    public async Task LockedFileReportsSharingViolation()
    {
        var a = Add("A", "X");
        using var held = File.Open(a.Path, FileMode.Open, FileAccess.Read, FileShare.Read);
        await service.ApplyRenameAsync([a]);
        Assert.Equal("Err_InUse", Assert.Single(service.LastOperation).FailureReason);
        Assert.Contains("Err_InUse", messages.Last);
    }

    private sealed class Moves : IFileService
    {
        private readonly FileService inner = new();
        public Action? BeforeNextMove { get; set; }
        public HashSet<int> Fail { get; } = [];
        public int Count { get; private set; }
        public void RenameFile(string sourcePath, string destPath)
        {
            var before = BeforeNextMove;
            BeforeNextMove = null;
            before?.Invoke();
            if (Fail.Contains(++Count)) throw new UnauthorizedAccessException();
            inner.RenameFile(sourcePath, destPath);
        }
        public FileItem? CreateFileItem(string path) => throw new NotSupportedException();
        public IEnumerable<string> GetFilesInFolder(string folderPath) => throw new NotSupportedException();
    }

    private sealed class Messages : ISnackbarService, ILanguageService
    {
        public string Last { get; private set; } = "";
        public void Show(string message, SnackbarType type, int durationMs) => Last = message;
        public string GetString(string key) => key + " {0}";
        public void ChangeLanguage(string culture) { }
        public string GetSystemLanguage() => "en-US";
        public void ShowProgress(string message) { }
        public void UpdateProgress(string message) { }
    }

    public void Dispose() => folder.Delete(recursive: true);
}
