using System.IO;
using TagNamer.Models;
using TagNamer.Services;
using TagNamer.ViewModels;
using Xunit;

namespace TagNamer.Tests;

public sealed class RenameTests : IDisposable
{
    private readonly DirectoryInfo folder = Directory.CreateTempSubdirectory("TagNamer-");
    private readonly RenameService service;
    private readonly FileItem item;
    private readonly string source;
    private readonly string target;
    private static readonly byte[] Content = [0, 255, 42, 10];

    public RenameTests()
    {
        var files = new FileService();
        service = new RenameService(files, new SnackbarService(new SnackbarViewModel()), new LanguageService());
        source = Path.Combine(folder.FullName, "a.jpg");
        target = Path.Combine(folder.FullName, "검수_a.jpg");
        File.WriteAllBytes(source, Content);
        item = Assert.IsType<FileItem>(files.CreateFileItem(source));
        item.NewName = "검수_a";
    }

    [Fact]
    public async Task ApplyPreservesContent()
    {
        await service.ApplyRenameAsync([item]);

        Assert.False(File.Exists(source));
        Assert.Equal(Content, File.ReadAllBytes(target));
        Assert.Equal(source, item.Path); // Temporary CI failure probe
        Assert.Equal(source, item.PreviousPath);
    }

    [Fact]
    public async Task UndoRestoresOriginal()
    {
        await service.ApplyRenameAsync([item]);
        Assert.True(File.Exists(target));
        Assert.False(File.Exists(source));

        await service.UndoRenameAsync([item]);

        Assert.False(File.Exists(target));
        Assert.Equal(Content, File.ReadAllBytes(source));
        Assert.Equal(source, item.Path);
        Assert.Empty(item.PreviousPath);
    }

    [Fact]
    public async Task ExistingTargetIsPreserved()
    {
        byte[] existing = [7, 8, 9];
        File.WriteAllBytes(target, existing);

        await service.ApplyRenameAsync([item]);

        Assert.Equal(existing, File.ReadAllBytes(target));
        Assert.Equal(Content, File.ReadAllBytes(source));
        Assert.Equal(source, item.Path);
        Assert.Empty(item.PreviousPath);
    }

    public void Dispose() => folder.Delete(recursive: true);
}
