$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot 'desktop')
try {
    go run github.com/tc-hib/go-winres@v0.3.3 make --in winres/winres.json --arch amd64 --out rsrc
    if ($LASTEXITCODE -ne 0) { throw 'Windows resources could not be generated.' }
    $env:GOOS = 'windows'
    $env:GOARCH = 'amd64'
    $env:CGO_ENABLED = '0'
    go build -buildvcs=false -trimpath -ldflags '-H=windowsgui -s -w' -o ../Twitch_AI_Clipper.exe .
    if ($LASTEXITCODE -ne 0) { throw 'The Windows executable could not be built.' }
} finally {
    Pop-Location
}
