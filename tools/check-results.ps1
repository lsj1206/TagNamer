param([Parameter(Mandatory)][string]$Path)

$ErrorActionPreference = 'Stop'
$required = @(
    'TagNamer.Tests.RenameTests.ApplyPreservesContent'
    'TagNamer.Tests.RenameTests.UndoRestoresOriginal'
    'TagNamer.Tests.RenameTests.ExistingTargetIsPreserved'
    'TagNamer.Tests.PreviewTests.PrefixPreservesOriginalNameAndExtension'
    'TagNamer.Tests.PreviewTests.NumbersFollowNaturalNameOrder'
    'TagNamer.Tests.PreviewTests.ReusedNumberTagRestartsAfterClearingList'
    'TagNamer.Tests.PreviewTests.ApplyAndUndoMatchPreviewAndLeaveOtherFolderUntouched'
)

if (!(Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing TRX file: $Path" }
$content = Get-Content -LiteralPath $Path -Raw
if ([string]::IsNullOrWhiteSpace($content)) { throw "Empty TRX file: $Path" }
try {
    [xml]$report = $content
} catch {
    throw "Invalid TRX XML: $Path. $_"
}

$ns = [System.Xml.XmlNamespaceManager]::new($report.NameTable)
$ns.AddNamespace('t', 'http://microsoft.com/schemas/VisualStudio/TeamTest/2010')
$results = $report.SelectSingleNode('/t:TestRun/t:Results', $ns)
if (!$results) { throw "Invalid TRX: expected TestRun/Results in $Path" }
$rows = $results.SelectNodes('t:UnitTestResult', $ns)
if (!$rows.Count) { throw "Empty TRX results: $Path" }

foreach ($name in $required) {
    $found = @($rows | Where-Object { $name.Equals($_.GetAttribute('testName')) })
    if (!$found.Count) { throw "Missing required test: $name" }
    if ($found.Count -gt 1) { throw "Duplicate required test: $name" }
    $outcome = $found[0].GetAttribute('outcome')
    if ($outcome -cne 'Passed') { throw "Required test $name expected Passed, got '$outcome'" }
}
Write-Host "Verified $($required.Count) required tests in $($rows.Count) TRX results."
