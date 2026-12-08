$ErrorActionPreference = 'Stop'
$checker = Join-Path $PSScriptRoot '../checks/windows-smoke.ps1'
$fixtureDir = Join-Path ([IO.Path]::GetTempPath()) ('shared-ci-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $fixtureDir | Out-Null
try {
    $exe = Join-Path $fixtureDir 'Windows Fixture.exe'
    $csc = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    & $csc /nologo /target:winexe "/out:$exe" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll (Join-Path $PSScriptRoot 'fixtures/WindowFixture.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Failed to compile the GUI fixture' }

    & $checker -Executable $exe -TimeoutSeconds 20
    & $checker -Executable $exe -ArgumentList child -TimeoutSeconds 20

    function Assert-Rejected($mode, $pattern) {
        try {
            & $checker -Executable $exe -ArgumentList $mode -TimeoutSeconds 3
        } catch {
            if ($_.Exception.Message -match $pattern) { return }
            throw
        }
        throw "Expected '$mode' to be rejected"
    }

    Assert-Rejected exit 'exited before opening.*7'
    Assert-Rejected hidden 'No visible window'
    $remaining = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }
    if ($remaining) { throw 'GUI fixture was left running' }
    Write-Output 'Windows GUI smoke fixtures passed'
} finally {
    Remove-Item -LiteralPath $fixtureDir -Recurse -Force
}
