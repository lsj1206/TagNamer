using System.IO;
using TagNamer.Models;
using TagNamer.Services;
using TagNamer.ViewModels;
using Xunit;

namespace TagNamer.Tests;

public sealed class PreviewTests : IDisposable
{
    private readonly DirectoryInfo folder = Directory.CreateTempSubdirectory("TagNamer-");
    private readonly FileService files = new();
    private readonly RenameService service;
    private readonly TagManagerViewModel tags;
    private static readonly byte[] Content = [0, 255, 42, 10];

    public PreviewTests()
    {
        var language = new LanguageService();
        service = new RenameService(files, new SnackbarService(new SnackbarViewModel()), language);
        tags = new TagManagerViewModel(language);
        tags.RefreshLanguage();
    }

    private FileItem CreateFile(string name)
    {
        var path = Path.Combine(folder.FullName, name);
        File.WriteAllBytes(path, Content);
        var item = Assert.IsType<FileItem>(files.CreateFileItem(path));
        item.UpdateDisplay(showExtension: true);
        return item;
    }

    private void CreateNumberTag()
    {
        tags.SelectedTagType = "[Number]";
        tags.OptionStartValue = "1";
        tags.OptionDigits = "3";
        tags.CreateTagCommand.Execute(null);
    }

    [Fact]
    public void PrefixPreservesOriginalNameAndExtension()
    {
        var item = CreateFile("a.jpg");

        service.UpdatePreview([item], "검수_[Origin]", tags);

        Assert.Equal("검수_a.jpg", item.DisplayNewName);
    }

    [Fact]
    public void NumbersFollowNaturalNameOrder()
    {
        CreateNumberTag();
        var list = new FileListViewModel();
        list.AddItem(CreateFile("img10.jpg"));
        list.AddItem(CreateFile("img2.jpg"));

        list.Sorting(new SortingService(), new MainViewModel.SortOption { Type = MainViewModel.SortType.NameNumber }, ascending: true);
        service.UpdatePreview(list.Items, "[Number1]_[Origin]", tags);

        Assert.Equal("001_img2.jpg", list.Items[0].DisplayNewName);
        Assert.Equal("002_img10.jpg", list.Items[1].DisplayNewName);
    }

    [Fact]
    public void ReusedNumberTagRestartsAfterClearingList()
    {
        CreateNumberTag();
        var list = new FileListViewModel();
        list.AddItem(CreateFile("a.jpg"));
        list.AddItem(CreateFile("b.jpg"));
        service.UpdatePreview(list.Items, "봄촬영_[Number1]_[Origin]", tags);
        Assert.Equal("봄촬영_001_a.jpg", list.Items[0].DisplayNewName);
        Assert.Equal("봄촬영_002_b.jpg", list.Items[1].DisplayNewName);

        list.Clear();
        Assert.Empty(list.Items);
        list.AddItem(CreateFile("c.jpg"));
        list.AddItem(CreateFile("d.jpg"));
        service.UpdatePreview(list.Items, "여름촬영_[Number1]_[Origin]", tags);
        Assert.Equal("여름촬영_001_c.jpg", list.Items[0].DisplayNewName);
        Assert.Equal("여름촬영_002_d.jpg", list.Items[1].DisplayNewName);
    }

    [Fact]
    public async Task ApplyAndUndoMatchPreviewAndLeaveOtherFolderUntouched()
    {
        var item = CreateFile("a.jpg");
        var source = Path.Combine(folder.FullName, "a.jpg");
        var target = Path.Combine(folder.FullName, "검수_a.jpg");
        var other = Path.Combine(folder.CreateSubdirectory("other").FullName, "a.jpg");
        byte[] otherContent = [7, 8, 9];
        File.WriteAllBytes(other, otherContent);

        service.UpdatePreview([item], "검수_[Origin]", tags);
        Assert.Equal("검수_a.jpg", item.DisplayNewName);
        Assert.Equal(Content, File.ReadAllBytes(source));
        Assert.False(File.Exists(target));

        await service.ApplyRenameAsync([item]);
        Assert.Equal(target, item.Path);
        Assert.False(File.Exists(source));
        Assert.Equal(Content, File.ReadAllBytes(target));
        Assert.Equal(otherContent, File.ReadAllBytes(other));

        await service.UndoRenameAsync([item]);
        Assert.Equal(source, item.Path);
        Assert.False(File.Exists(target));
        Assert.Equal(Content, File.ReadAllBytes(source));
        Assert.Equal(otherContent, File.ReadAllBytes(other));
    }

    public void Dispose() => folder.Delete(recursive: true);
}
