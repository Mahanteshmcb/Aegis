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
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$Source = [System.IO.File]::ReadAllText($SourcePath)
Add-Type -TypeDefinition $Source `
    -ReferencedAssemblies @([System.Windows.Forms.Form].Assembly.Location, [System.Drawing.Font].Assembly.Location) `
    -OutputAssembly $ResolvedOutputPath `
    -OutputType WindowsApplication
Write-Output "Created $ResolvedOutputPath"
