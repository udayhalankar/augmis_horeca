$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$environmentFile = Join-Path $projectRoot '.env'
if (-not (Test-Path -LiteralPath $environmentFile)) {
    $signingSecret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(48)).ToLowerInvariant()
    $adminPassword = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(16)).ToLowerInvariant() + '!Nx7'
    $environmentLines = @(
        'ENVIRONMENT=development'
        'DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/horecanexa'
        'TEST_DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/horecanexa_step1_test'
        "JWT_SECRET=$signingSecret"
        'JWT_ISSUER=nexahoreca'
        'JWT_AUDIENCE=nexahoreca-clients'
        'ACCESS_TOKEN_MINUTES=15'
        'REFRESH_TOKEN_DAYS=14'
        'BOOTSTRAP_ADMIN_EMAIL=owner@nexahoreca.com'
        "BOOTSTRAP_ADMIN_PASSWORD=$adminPassword"
        'BOOTSTRAP_COMPANY_NAME=NexaHORECA'
    )
    $environmentLines | Set-Content -LiteralPath $environmentFile -Encoding utf8
    Write-Output 'Created .env with generated local credentials. View it locally to get the owner password.'
} else {
    Write-Output 'Existing .env preserved.'
}
$environmentText = Get-Content -LiteralPath $environmentFile -Raw
if ($environmentText -notmatch '(?m)^DATA_ENCRYPTION_KEY=') {
    $bankEncryptionKey = [Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).Replace('+', '-').Replace('/', '_')
    Add-Content -LiteralPath $environmentFile -Value "`nDATA_ENCRYPTION_KEY=$bankEncryptionKey" -Encoding utf8
    Write-Output 'Added a local supplier-bank encryption key. Back up .env securely; keep this key when restoring the database.'
}
$webEnvironment = Join-Path $projectRoot 'apps/web/.env.local'
if (-not (Test-Path -LiteralPath $webEnvironment)) {
    'API_URL=http://127.0.0.1:9001' | Set-Content -LiteralPath $webEnvironment -Encoding utf8
}
Write-Output 'Next: configure your local PostgreSQL credentials in .env, then run migrations and seed as documented in README.md.'
