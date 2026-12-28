$ErrorActionPreference = 'Stop'
$path = Join-Path $PSScriptRoot '..\..\.env'
if (Test-Path -LiteralPath $path) {
    Write-Output 'Keeping existing .env'
    return
}
function New-BidPilotPassword {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}
$appPassword = New-BidPilotPassword
$lines = @(
    "BIDPILOT_ADMIN_PASSWORD=$(New-BidPilotPassword)"
    "BIDPILOT_APP_PASSWORD=$appPassword"
    "DATABASE_URL=postgresql+psycopg://bidpilot_app:${appPassword}@127.0.0.1:15432/bidpilot"
)
New-Item -Path $path -ItemType File -Value (($lines -join "`n") + "`n") -ErrorAction Stop | Out-Null
Write-Output 'Created project-local .env'
