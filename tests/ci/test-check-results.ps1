param([Parameter(Mandatory)][string]$Path)

$ErrorActionPreference = 'Stop'
$checker = Join-Path $PSScriptRoot '../../tools/check-results.ps1'
$source = Get-Content -LiteralPath $Path -Raw
$target = 'TagNamer.Tests.RenameTests.ApplyPreservesContent'
$temp = Join-Path ([IO.Path]::GetTempPath()) "$([guid]::NewGuid()).trx"

function Assert-Rejected([string]$Reason) {
    try {
        & $checker $temp
    } catch {
        if (!$_.Exception.Message.Contains($Reason)) { throw }
        return
    }
    throw "Expected rejection: $Reason"
}

try {
    & $checker $Path
    Assert-Rejected 'Missing TRX file'
    [IO.File]::WriteAllText($temp, '')
    Assert-Rejected 'Empty TRX file'
    [IO.File]::WriteAllText($temp, '<broken')
    Assert-Rejected 'Invalid TRX XML'

    [xml]$copy = $source
    $results = $copy.TestRun.Results
    $row = $results.UnitTestResult | Where-Object testName -CEQ $target
    $null = $results.RemoveChild($row)
    $copy.Save($temp)
    Assert-Rejected "Missing required test: $target"

    foreach ($suffix in @('(value: 1)', '(value: 2)')) {
        $extra = $row.CloneNode($true)
        $extra.testName = "$target$suffix"
        $null = $results.AppendChild($extra)
    }
    $copy.Save($temp)
    Assert-Rejected "Missing required test: $target"
    $null = $results.AppendChild($row)
    $copy.Save($temp)
    & $checker $temp

    $row.testName = $target.ToLowerInvariant()
    $copy.Save($temp)
    Assert-Rejected "Missing required test: $target"
    $row.testName = $target
    foreach ($outcome in 'NotExecuted', 'Failed') {
        $row.outcome = $outcome
        $copy.Save($temp)
        Assert-Rejected "$target expected Passed, got '$outcome'"
    }
    $row.outcome = 'Passed'
    $null = $results.AppendChild($row.CloneNode($true))
    $copy.Save($temp)
    Assert-Rejected "Duplicate required test: $target"

    $results.RemoveAll()
    $copy.Save($temp)
    Assert-Rejected 'Empty TRX results'
} finally {
    [IO.File]::Delete($temp)
}
