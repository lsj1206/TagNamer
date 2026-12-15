using System.IO;
using TagNamer.Models;
using TagNamer.Services;
using TagNamer.ViewModels;
using Xunit;

namespace TagNamer.Tests;

public sealed class PathIndexTests : IDisposable
{
    private readonly DirectoryInfo folder = Directory.CreateTempSubdirectory("TagNamer-");
    private readonly FileListViewModel list = new();
    private readonly RenameService service;

    public PathIndexTests()
    {
        var messages = new Messages();
        service = new RenameService(new FileService(), messages, messages);
    }

    private FileItem Row(string name) => new() { Path = Path.Combine(folder.FullName, name) };

    private FileItem Create(string name, string content)
    {
        var item = Row(name);
        using var writer = new StreamWriter(File.Open(item.Path, FileMode.CreateNew));
        writer.Write(content);
        return item;
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ApplyRejectsDestinationAndAcceptsReplacementAtSource(bool bulk)
    {
        var original = Create("A", "original");
        original.NewName = "X";
        Assert.True(list.AddItem(original));
        await service.ApplyRenameAsync(list.Items);

        var replacement = Create("A", "replacement");
        if (bulk)
            Assert.Equal(1, list.AddRange([Row("x"), replacement, Row("A")]));
        else
        {
            Assert.False(list.AddItem(Row("x")));
            Assert.True(list.AddItem(replacement));
        }

        Assert.Same(replacement, list.Items[1]);
        Assert.Equal(1, original.AddIndex);
        Assert.Equal(2, replacement.AddIndex);
        Assert.Equal("original", File.ReadAllText(original.Path));
        Assert.Equal("replacement", File.ReadAllText(replacement.Path));
    }

    [Fact]
    public async Task ChainUndoAfterSortingKeepsSharedPathAndReleasesDestination()
    {
        var b = Create("B", "second");
        var a = Create("A", "first");
        b.NewName = "C";
        a.NewName = "B";
        list.AddRange([b, a]);
        await service.ApplyRenameAsync(list.Items);
        list.Sorting(new SortingService(), new() { Type = MainViewModel.SortType.AddIndex }, false);
        Assert.Same(a, list.Items[0]);
        Assert.Equal(0, list.AddRange([Row("B"), Row("C")]));

        await service.UndoRenameAsync(list.Items);
        Assert.Equal("first", File.ReadAllText(Row("A").Path));
        Assert.Equal("second", File.ReadAllText(Row("B").Path));
        Assert.False(list.AddItem(Row("A")));
        Assert.False(list.AddItem(Row("B")));
        Assert.True(list.AddItem(Create("C", "third")));
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task PartialMoveAndRetryTrackOnlyActualPaths(bool undo)
    {
        var a = Create("A", "first");
        var b = Create("B", "second");
        a.NewName = "X";
        b.NewName = "Y";
        list.AddRange([a, b]);
        if (undo)
        {
            await service.ApplyRenameAsync(list.Items);
            list.Sorting(new SortingService(), new() { Type = MainViewModel.SortType.AddIndex }, false);
        }

        Task Move() => undo ? service.UndoRenameAsync(list.Items) : service.ApplyRenameAsync(list.Items);
        using (File.Open(b.Path, FileMode.Open, FileAccess.Read, FileShare.Read))
            await Move();

        Assert.Contains(service.LastOperation, result => result.FailureReason == "Err_InUse");
        Assert.Equal(0, list.AddRange([Row(undo ? "A" : "X"), Row(undo ? "Y" : "B")]));
        await Move();
        Assert.False(list.AddItem(Row(undo ? "B" : "Y")));
        Assert.True(list.AddItem(Create(undo ? "Y" : "B", "replacement")));
        Assert.Equal("first", File.ReadAllText(a.Path));
        Assert.Equal("second", File.ReadAllText(b.Path));
    }

    [Fact]
    public async Task RemoveAndClearReleasePathsAndClearResetsNumbering()
    {
        var a = Create("A", "first");
        a.NewName = "X";
        list.AddItem(a);
        await service.ApplyRenameAsync(list.Items);
        list.RemoveItems([a]);
        Assert.Equal(2, list.AddRange([Create("A", "replacement"), a]));
        Assert.Equal(3, a.AddIndex);

        a.NewName = "Z";
        await service.ApplyRenameAsync(list.Items);
        list.Clear();
        Assert.True(list.AddItem(a));
        Assert.Equal(1, a.AddIndex);
    }

    private sealed class Messages : ISnackbarService, ILanguageService
    {
        public void Show(string message, SnackbarType type, int durationMs) { }
        public string GetString(string key) => key + " {0}";
        public void ChangeLanguage(string culture) { }
        public string GetSystemLanguage() => "en-US";
        public void ShowProgress(string message) { }
        public void UpdateProgress(string message) { }
    }

    public void Dispose() => folder.Delete(recursive: true);
}
