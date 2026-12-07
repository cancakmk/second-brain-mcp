<#
.SYNOPSIS
    Connects Antigravity, VS Code, and OpenCode on Windows to your Second Brain MCP server.
.EXAMPLE
    .\clients\connect.ps1 -Mode stdio -InstallLocalSkills
    .\clients\connect.ps1 -Mode http -Url "http://raspberrypi.local:8765/mcp" -Token "YOUR_TOKEN"
#>
param(
    [ValidateSet("stdio", "http")]
    [string]$Mode = "stdio",

    [string]$Url = "",
    [string]$Token = "",

    [switch]$DryRun,
    [switch]$InstallLocalSkills
)

$ErrorActionPreference = "Stop"

if ($Mode -eq "http" -and (-not $Url -or -not $Token)) {
    throw "When -Mode http is used, both -Url and -Token are required."
}

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$brainExe = Join-Path $projectRoot ".venv\Scripts\brain.exe"
$vaultDir = Join-Path $projectRoot "vault"
$dbPath = Join-Path $projectRoot "data\brain.db"
$skillsDir = Join-Path $projectRoot "skills"

if ($Mode -eq "stdio" -and -not (Test-Path $brainExe)) {
    throw "brain.exe not found at $brainExe. Run 'uv sync' first."
}

function Set-JsonProperty {
    param(
        [Parameter(Mandatory = $true)]$Obj,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)]$Value
    )
    $Obj | Add-Member -NotePropertyName $Name -NotePropertyValue $Value -Force
}

function Update-JsonConfig {
    param(
        [string]$Path,
        [string]$RootKey,
        [string]$ServerKey,
        [psobject]$ServerEntry
    )

    $dir = Split-Path -Parent $Path
    if (-not (Test-Path $dir)) {
        if ($DryRun) {
            Write-Host "[DryRun] Would create directory: $dir"
        } else {
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
        }
    }

    $data = New-Object PSObject
    if (Test-Path $Path) {
        $raw = Get-Content -Path $Path -Raw -Encoding UTF8
        if ($raw.Trim()) {
            $parsed = $raw | ConvertFrom-Json
            if ($null -ne $parsed) {
                $data = $parsed
            }
        }
        if (-not $DryRun) {
            Copy-Item -Path $Path -Destination "$Path.bak" -Force
        }
    }

    $rootProp = $data.PSObject.Properties[$RootKey]
    if ($null -eq $rootProp -or $null -eq $rootProp.Value) {
        Set-JsonProperty -Obj $data -Name $RootKey -Value (New-Object PSObject)
    }
    Set-JsonProperty -Obj $data.$RootKey -Name $ServerKey -Value $ServerEntry

    $json = $data | ConvertTo-Json -Depth 12
    if ($DryRun) {
        Write-Host "[DryRun] Would update $Path"
    } else {
        [System.IO.File]::WriteAllText($Path, $json + "`n", (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "Updated: $Path (backup: $Path.bak)"
    }
}

$envObj = [pscustomobject]@{
    BRAIN_VAULT_DIR  = $vaultDir
    BRAIN_DB_PATH    = $dbPath
    BRAIN_SKILLS_DIR = $skillsDir
}

if ($Mode -eq "stdio") {
    $agEntry = [pscustomobject]@{
        command = $brainExe
        args    = @("serve", "--stdio")
        env     = $envObj
        tools   = [pscustomobject]@{
            get_project_context = [pscustomobject]@{ eager = $true }
            recall              = [pscustomobject]@{ eager = $true }
            read_memory         = [pscustomobject]@{ eager = $true }
            remember            = [pscustomobject]@{ eager = $true }
        }
    }
    $vsEntry = [pscustomobject]@{
        type    = "stdio"
        command = $brainExe
        args    = @("serve", "--stdio")
        tools   = @("*")
        env     = $envObj
    }
    $ocEntry = [pscustomobject]@{
        type        = "local"
        command     = @($brainExe, "serve", "--stdio")
        environment = $envObj
        enabled     = $true
    }
} else {
    $agEntry = [pscustomobject]@{
        serverUrl = $Url
        headers   = [pscustomobject]@{ Authorization = "Bearer $Token" }
        tools     = [pscustomobject]@{
            get_project_context = [pscustomobject]@{ eager = $true }
            recall              = [pscustomobject]@{ eager = $true }
            read_memory         = [pscustomobject]@{ eager = $true }
            remember            = [pscustomobject]@{ eager = $true }
        }
    }
    $vsEntry = [pscustomobject]@{
        type    = "http"
        url     = $Url
        tools   = @("*")
        headers = [pscustomobject]@{ Authorization = "Bearer $Token" }
    }
    $ocEntry = [pscustomobject]@{
        type    = "remote"
        url     = $Url
        enabled = $true
        headers = [pscustomobject]@{ Authorization = "Bearer $Token" }
    }
}

$antigravityPath = Join-Path $env:USERPROFILE ".gemini\config\mcp_config.json"
Update-JsonConfig -Path $antigravityPath -RootKey "mcpServers" -ServerKey "second-brain" -ServerEntry $agEntry

$vscodePath = Join-Path $env:USERPROFILE ".copilot\mcp-config.json"
Update-JsonConfig -Path $vscodePath -RootKey "mcpServers" -ServerKey "second-brain" -ServerEntry $vsEntry

$opencodePath = Join-Path $env:USERPROFILE ".config\opencode\opencode.json"
Update-JsonConfig -Path $opencodePath -RootKey "mcp" -ServerKey "second-brain" -ServerEntry $ocEntry

if ($InstallLocalSkills) {
    $skillSrc = Join-Path $PSScriptRoot "local-skill\SKILL.md"
    $targets = @(
        (Join-Path $env:USERPROFILE ".gemini\config\skills\second-brain\SKILL.md"),
        (Join-Path $env:USERPROFILE ".agents\skills\second-brain\SKILL.md")
    )
    foreach ($t in $targets) {
        if ($DryRun) {
            Write-Host "[DryRun] Would copy $skillSrc -> $t"
        } else {
            New-Item -ItemType Directory -Path (Split-Path -Parent $t) -Force | Out-Null
            Copy-Item -Path $skillSrc -Destination $t -Force
            Write-Host "Installed local skill wrapper: $t"
        }
    }
}
