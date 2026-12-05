# Run after az login; uv selects the workshop environment.
if ($args -contains '--run') {
    throw 'Use create_env.py directly for --run; this wrapper loads the current terminal.'
}

$projectRoot = Split-Path $PSScriptRoot -Parent
Get-Command uv -ErrorAction Stop | Out-Null
& uv run --locked --project $projectRoot python (Join-Path $PSScriptRoot 'create_env.py') @args
if ($LASTEXITCODE -ne 0) {
    throw 'Environment generation failed; no variables were loaded.'
}

$json = & uv run --locked --project $projectRoot python (Join-Path $PSScriptRoot 'load_env.py') --format json
if ($LASTEXITCODE -ne 0) {
    throw 'Environment parsing failed; no variables were loaded.'
}

$variables = $json | ConvertFrom-Json -ErrorAction Stop
foreach ($property in $variables.PSObject.Properties) {
    [Environment]::SetEnvironmentVariable($property.Name, $property.Value, 'Process')
}
Write-Host 'Workshop environment loaded into the current terminal.'
