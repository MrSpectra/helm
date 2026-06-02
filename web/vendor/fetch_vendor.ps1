# Скачивает React / ReactDOM / Babel-standalone / Tailwind (Play CDN build) локально.
# Запускается один раз при установке или если в vendor/ чего-то нет.
# Если скачать не удалось — это не фатально: index.html упадёт на CDN.

$ErrorActionPreference = 'Stop'
$VendorDir = Split-Path -Parent $MyInvocation.MyCommand.Definition

$targets = @(
  @{ name='react.production.min.js';       url='https://unpkg.com/react@18.3.1/umd/react.production.min.js' },
  @{ name='react-dom.production.min.js';   url='https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js' },
  @{ name='babel.min.js';                  url='https://unpkg.com/@babel/standalone@7.24.7/babel.min.js' },
  @{ name='tailwind.js';                   url='https://cdn.tailwindcss.com/3.4.3' }
)

Write-Host "[vendor] downloading React + Babel + Tailwind into $VendorDir ..."

$ok = 0
$fail = 0
foreach ($t in $targets) {
  $out = Join-Path $VendorDir $t.name
  if ((Test-Path $out) -and ((Get-Item $out).Length -gt 1024)) {
    Write-Host ("[vendor] skip {0} (already exists)" -f $t.name)
    $ok++
    continue
  }
  try {
    Write-Host ("[vendor] fetching {0} ..." -f $t.name)
    Invoke-WebRequest -Uri $t.url -OutFile $out -UseBasicParsing -TimeoutSec 30
    if ((Get-Item $out).Length -lt 1024) { throw "file too small" }
    $ok++
    Write-Host ("[vendor]  -> OK {0} bytes" -f (Get-Item $out).Length)
  } catch {
    Write-Host ("[vendor]  !! FAIL: {0}" -f $_.Exception.Message) -ForegroundColor Yellow
    if (Test-Path $out) { Remove-Item $out -Force }
    $fail++
  }
}

Write-Host ""
Write-Host ("[vendor] done: ok={0} fail={1}" -f $ok, $fail)
if ($fail -gt 0) {
  Write-Host "[vendor] some files not downloaded — index.html will fall back to CDN for them." -ForegroundColor Yellow
}
