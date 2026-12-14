using System.IO;
using TagNamer.Models;
using TagNamer.Services;
using Xunit;

namespace TagNamer.Tests;

public sealed class RenameTargetTests : IDisposable
{
    private readonly DirectoryInfo root = Directory.CreateTempSubdirectory("TagNamer-");
    private readonly FileService files = new();
    private readonly Messages messages = new();
    private readonly RenameService service;

    public RenameTargetTests() => service = new RenameService(files, messages, messages);

    private FileItem Add(string leaf, string edit)
    {
        string path = Path.Combine(root.FullName, "input", leaf);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, leaf);
        var item = Assert.IsType<FileItem>(files.CreateFileItem(path));
        item.NewName = edit;
        return item;
    }

    [Theory]
    [InlineData("")]
    [InlineData("\\")]
    public async Task DottedFolderMatchesPreviewAndUndoRestoresChild(string separator)
    {
        var source = root.CreateSubdirectory("photos.2025").FullName;
        byte[] data = [0, 42, 255];
        File.WriteAllBytes(Path.Combine(source, "child"), data);
        var item = Assert.IsType<FileItem>(files.CreateFileItem(source + separator));
        item.NewName = "archive";
        item.UpdateDisplay(true);
        Assert.Equal("archive", item.DisplayNewName);

        await service.ApplyRenameAsync([item]);

        var target = Path.Combine(root.FullName, "archive");
        Assert.Equal(data, File.ReadAllBytes(Path.Combine(target, "child")));
        Assert.Equal("photos.2025", item.OriginName);
        Assert.Empty(item.BaseExtension);
        Assert.Equal("archive", item.BaseName);
        Assert.False(Directory.Exists(source));

        await service.UndoRenameAsync([item]);

        Assert.Equal(data, File.ReadAllBytes(Path.Combine(source, "child")));
        Assert.False(Directory.Exists(target));
        Assert.Equal("photos.2025", item.BaseName);
    }

    [Theory]
    [InlineData(true, "manual.v2.gz")]
    [InlineData(false, "manual.v2")]
    public async Task ManualEditRetainsLastExtension(bool showExtension, string preview)
    {
        var item = Add("bundle.tar.gz", "manual.v2");
        item.UpdateDisplay(showExtension);
        Assert.Equal(preview, item.DisplayNewName);
        await service.ApplyRenameAsync([item]);
        Assert.Equal("bundle.tar.gz", File.ReadAllText(Path.Combine(item.Directory, "manual.v2.gz")));
        Assert.Equal("bundle.tar", item.OriginName);
        Assert.Equal("manual.v2", item.BaseName);
    }

    [Theory]
    [InlineData("", "Err_EmptyName")]
    [InlineData("  ", "Err_EmptyName")]
    [InlineData(@"..\escape", "Err_InvalidName")]
    [InlineData("sub/name", "Err_InvalidName")]
    [InlineData("bad?", "Err_InvalidName")]
    [InlineData("NUL", "Err_ReservedName")]
    [InlineData("com1.txt", "Err_ReservedName")]
    [InlineData("LPT²", "Err_ReservedName")]
    [InlineData("con .txt", "Err_ReservedName")]
    [InlineData(null, "Err_InvalidName")]
    public async Task InvalidEditBlocksEntireBatch(string? edit, string reason)
    {
        var bad = Add("second.txt", edit ?? Path.Combine(root.FullName, "outside"));
        await AssertRejected(bad, reason);
    }

    [Theory]
    [InlineData(".")]
    [InlineData("..")]
    [InlineData("end.")]
    [InlineData("end ")]
    public async Task InvalidLeafBlocksEntireBatch(string edit) =>
        await AssertRejected(Add("second", edit), "Err_InvalidName");

    [Fact]
    public async Task DuplicateTargetsIgnoreCase() =>
        await AssertRejected(Add("second.txt", "FIRST"), "Err_DuplicateTarget");

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task ExistingTargetBlocksEntireBatch(bool folder)
    {
        var item = Add("second.txt", "taken");
        string target = Path.Combine(item.Directory, "taken.txt");
        if (folder) Directory.CreateDirectory(target);
        else File.WriteAllText(target, "original");
        await AssertRejected(item, "Err_TargetExists");
        if (folder) Assert.True(Directory.Exists(target));
        else Assert.Equal("original", File.ReadAllText(target));
    }

    private async Task AssertRejected(FileItem bad, string reason)
    {
        var first = Add("good.txt", "first");
        string source = bad.Path;
        await service.ApplyRenameAsync([first, bad]);

        Assert.Empty(first.PreviousPath);
        Assert.Empty(bad.PreviousPath);
        Assert.Equal("good.txt", File.ReadAllText(Path.Combine(first.Directory, "good.txt")));
        Assert.Equal(Path.GetFileName(source), File.ReadAllText(source));
        Assert.Contains(reason, messages.Last);
        Assert.Contains(Path.GetFileName(source), messages.Last);
    }

    [Fact]
    public async Task CaseOnlyChangePreservesContent()
    {
        var item = Add("alpha.txt", "ALPHA");
        await service.ApplyRenameAsync([item]);
        var path = Assert.Single(Directory.GetFiles(item.Directory));
        Assert.Equal("ALPHA.txt", Path.GetFileName(path));
        Assert.Equal("alpha.txt", File.ReadAllText(path));
    }

    [Fact]
    public async Task EarlierMoveCanVacateNextTarget()
    {
        var b = Add("B", "C");
        var a = Add("A", "B");
        await service.ApplyRenameAsync([b, a]);
        Assert.Equal("B", File.ReadAllText(Path.Combine(b.Directory, "C")));
        Assert.Equal("A", File.ReadAllText(Path.Combine(a.Directory, "B")));
    }

    [Fact]
    public async Task DriveRootHasNoParentAndCannotBeMoved()
    {
        var moves = new RecordingFiles();
        var rename = new RenameService(moves, messages, messages);
        var drive = new FileItem { Path = @"X:\", NewName = "archive" };
        await rename.ApplyRenameAsync([drive]);
        Assert.False(moves.Attempted);
        Assert.Contains(@"X:\", messages.Last);
        Assert.Contains("Err_NoParent", messages.Last);
    }

    private sealed class RecordingFiles : IFileService
    {
        public bool Attempted { get; private set; }
        public void RenameFile(string sourcePath, string destPath) => Attempted = true;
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

    public void Dispose() => root.Delete(recursive: true);
}
