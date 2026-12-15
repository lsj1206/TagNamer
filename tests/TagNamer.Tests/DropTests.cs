using System.IO;
using System.Windows.Media;
using TagNamer.Services;
using TagNamer.ViewModels;
using Xunit;

namespace TagNamer.Tests;

public sealed class DropTests : IDisposable
{
    private readonly DirectoryInfo folder = Directory.CreateTempSubdirectory("TagNamer-");
    private readonly Ui ui = new();
    private readonly MainViewModel main;

    public DropTests()
    {
        var files = new FileService();
        main = new MainViewModel(null!, ui, ui, files, new RenameService(files, ui, ui),
            new SortingService(), ui, new FileProcessingService(files, ui),
            new SnackbarViewModel(), new RenameViewModel(new TagManagerViewModel(ui)));
    }

    private async Task Drop(params string[] paths)
    {
        var finished = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        main.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(main.IsBusy) && !main.IsBusy) finished.TrySetResult();
        };
        main.DropFiles(paths);
        await finished.Task.WaitAsync(TimeSpan.FromSeconds(5));
        Assert.False(main.IsBusy);
    }

    private string CreateFile()
    {
        var path = Path.Combine(folder.FullName, "sample.txt");
        File.WriteAllText(path, "sample");
        return path;
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task CancelSkipsEntireDropBeforeProgress(bool mixed)
    {
        ui.Option = FolderAddOption.Cancel;
        await Drop(mixed ? [CreateFile(), folder.FullName] : [folder.FullName]);

        Assert.Empty(main.FileList.Items);
        Assert.False(ui.ProgressStarted);
        Assert.Null(ui.Message);
    }

    [Fact]
    public async Task EmptyFolderEndsProgressAndNextFileCanBeAdded()
    {
        await Drop(folder.FullName);
        Assert.Empty(main.FileList.Items);
        Assert.Equal("Msg_NoFilesToAdd", ui.Message);
        Assert.True(ui.Duration > 0);

        var file = CreateFile();
        await Drop(file);
        Assert.Equal(file, Assert.Single(main.FileList.Items).Path);
        Assert.Equal("Msg_AddFile", ui.Message);
    }

    [Theory]
    [InlineData(FolderAddOption.Files)]
    [InlineData(FolderAddOption.Folder)]
    public async Task FolderChoiceAddsContentsOrFolder(FolderAddOption option)
    {
        ui.Option = option;
        var file = CreateFile();
        await Drop(folder.FullName);
        Assert.Equal(option == FolderAddOption.Files ? file : folder.FullName,
            Assert.Single(main.FileList.Items).Path);
        Assert.Equal("Msg_AddFile", ui.Message);
    }

    [Fact]
    public async Task ProcessingFailureEndsProgressWithError()
    {
        ui.FailIcon = true;
        await Drop(CreateFile());
        Assert.Empty(main.FileList.Items);
        Assert.Equal("Msg_FileAddError", ui.Message);
        Assert.True(ui.Duration > 0);
    }

    private sealed class Ui : IDialogService, ISnackbarService, ILanguageService, IIconService
    {
        public FolderAddOption Option = FolderAddOption.Files;
        public bool FailIcon;
        public bool ProgressStarted;
        public string? Message;
        public int Duration;

        public Task<FolderAddOption> ShowFolderAddOptionAsync(string firstFolderName, int count) => Task.FromResult(Option);
        public Task<bool> ShowConfirmationAsync(string message, string title) => throw new NotSupportedException();
        public Task<string?> ShowManualEditAsync(string currentName) => throw new NotSupportedException();
        public ImageSource? GetIcon(string path, bool isFolder) => FailIcon ? throw new IOException() : null;
        public void Show(string message, SnackbarType type, int durationMs) => (Message, Duration) = (message, durationMs);
        public void ShowProgress(string message) => ProgressStarted = true;
        public void UpdateProgress(string message) { }
        public string GetString(string key) => key;
        public void ChangeLanguage(string culture) { }
        public string GetSystemLanguage() => "en-US";
    }

    public void Dispose() => folder.Delete(recursive: true);
}
