# Prompt for a secret with hidden input and save it as a User-scope environment variable.
# The value is never printed or written anywhere else.
#   .\scripts\set-secret.ps1 ANTHROPIC_API_KEY
#   .\scripts\set-secret.ps1 GITHUB_TOKEN
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('ANTHROPIC_API_KEY', 'GITHUB_TOKEN')]
    [string]$Name
)

$secure = Read-Host "Paste $Name (hidden), then press Enter" -AsSecureString
$plain = [Net.NetworkCredential]::new('', $secure).Password
if ([string]::IsNullOrWhiteSpace($plain)) {
    Write-Host "Nothing entered; $Name was not changed."
    return
}
[Environment]::SetEnvironmentVariable($Name, $plain.Trim(), 'User')
$plain = $null
Write-Host "$Name saved for your Windows user. New terminals will see it; cifix reads it right away."
