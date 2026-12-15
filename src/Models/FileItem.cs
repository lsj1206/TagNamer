// 파일/폴더 정보 Model

using CommunityToolkit.Mvvm.ComponentModel;
using System.Windows.Media;

namespace TagNamer.Models;

public partial class FileItem(bool isFolder = false) : ObservableObject
{
    [ObservableProperty]
    private ImageSource? icon;

    // 파일명이 포함된 전체 경로
    private string _path = default!;
    public required string Path
    {
        get => _path;
        set
        {
            bool initial = _path == null;
            if (SetProperty(ref _path, IsFolder ? System.IO.Path.TrimEndingDirectorySeparator(value) : value))
            {
                ParsePathInfo(initial);
            }
        }
    }

    // 기본 데이터
    public string Directory { get; private set; } = string.Empty;
    public string BaseName { get; private set; } = string.Empty;
    public string OriginName { get; private set; } = string.Empty;  // [Origin] 태그가 참조할 원본 파일명
    public string BaseExtension { get; private set; } = string.Empty;
    public long Size { get; set; }
    public DateTime? CreatedDate { get; set; }
    public DateTime? ModifiedDate { get; set; }

    // 변경 데이터
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsChanged))]
    private string newName = string.Empty;

    // 표시용 번호/이름/확장자/크기
    [ObservableProperty]
    private int? addIndex;
    [ObservableProperty]
    private string displayBaseName = string.Empty;
    [ObservableProperty]
    private string displayNewName = string.Empty;
    public string DisplaySize { get; set; } = string.Empty;

    // 파일/폴더 구분
    public bool IsFolder { get; } = isFolder;

    // Undo를 위한 변경전 정보
    public string PreviousPath { get; set; } = string.Empty;

    // 변경 여부
    public bool IsChanged => BaseName != NewName;
    public string FinalName => NewName + BaseExtension;

    private bool _lastShowExtension;
    partial void OnNewNameChanged(string value) => UpdateDisplay(_lastShowExtension);

    private void ParsePathInfo(bool initial)
    {
        Directory = System.IO.Path.GetDirectoryName(_path) ?? string.Empty;
        BaseName = IsFolder ? System.IO.Path.GetFileName(_path) : System.IO.Path.GetFileNameWithoutExtension(_path);
        BaseExtension = IsFolder ? string.Empty : System.IO.Path.GetExtension(_path);

        if (initial)
        {
            OriginName = BaseName;
            NewName = BaseName;
        }

        UpdateDisplay(_lastShowExtension);
    }

    public void UpdateDisplay(bool showExtension)
    {
        _lastShowExtension = showExtension;
        DisplayBaseName = showExtension ? BaseName + BaseExtension : BaseName;
        DisplayNewName = showExtension ? FinalName : NewName;
    }
}
