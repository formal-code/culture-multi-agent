param([string]$Stage = 'original')
$ErrorActionPreference = 'Stop'
$base = $PSScriptRoot
$alreadyRunning = @(Get-Process -Name POWERPNT -ErrorAction SilentlyContinue).Count -gt 0
$app = New-Object -ComObject PowerPoint.Application
$app.DisplayAlerts = 1
$names = if ($Stage -eq 'original') { @('target','source') } else { @('filled') }
try {
    foreach ($name in $names) {
        $path = Join-Path $base ($name + '.pptx')
        $directory = Join-Path $base ($name + '_render')
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
        $deck = $app.Presentations.Open($path, -1, 0, 0)
        try {
            $count = $deck.Slides.Count
            for ($i = 1; $i -le $count; $i++) {
                $image = Join-Path $directory ('slide_{0:D2}.png' -f $i)
                $deck.Slides.Item($i).Export($image, 'PNG', 1600, 900)
                Write-Output "$name slide $i/$count rendered"
            }
        } finally {
            $deck.Close()
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($deck)
        }
    }
} finally {
    if (-not $alreadyRunning) { $app.Quit() }
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
