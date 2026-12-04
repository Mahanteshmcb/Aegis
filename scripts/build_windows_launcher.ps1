#requires -Version 5.1
param(
    [string]$OutputPath = (Join-Path $PSScriptRoot '..\release\Aegis.exe')
)

$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -ne 'Desktop') {
    throw 'Build the Windows launcher with Windows PowerShell 5.1 (powershell.exe).'
}

$SourcePath = Join-Path (Split-Path -Parent $PSScriptRoot) 'customer_package\launcher\Program.cs'
if (-not (Test-Path -LiteralPath $SourcePath)) {
    throw "Launcher source is missing: $SourcePath"
}

$ResolvedOutputPath = [System.IO.Path]::GetFullPath($OutputPath)
$OutputDirectory = Split-Path -Parent $ResolvedOutputPath
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$Source = [System.IO.File]::ReadAllText($SourcePath)
Add-Type -TypeDefinition $Source -OutputAssembly $ResolvedOutputPath -OutputType ConsoleApplication
Write-Output "Created $ResolvedOutputPath"
