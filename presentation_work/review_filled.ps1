param([string]$DeckName = 'filled')
$ErrorActionPreference = 'Stop'
$base = $PSScriptRoot
$alreadyRunning = @(Get-Process -Name POWERPNT -ErrorAction SilentlyContinue).Count -gt 0
$app = New-Object -ComObject PowerPoint.Application
$app.DisplayAlerts = 1
$directory = Join-Path $base 'resume_preview'
New-Item -ItemType Directory -Path $directory -Force | Out-Null
$rows = [System.Collections.Generic.List[object]]::new()
function Read-Shape($shape, $slideNumber, $parentName) {
    if ($shape.Type -eq 6) {
        for ($j = 1; $j -le $shape.GroupItems.Count; $j++) {
            Read-Shape $shape.GroupItems.Item($j) $slideNumber $shape.Name
        }
    }
    if ($shape.HasTextFrame -eq -1 -and $shape.TextFrame.HasText -eq -1) {
        $tf = $shape.TextFrame2
        $tr = $tf.TextRange
        $rows.Add([pscustomobject]@{
            slide=$slideNumber; id=$shape.Id; parent=$parentName; text=$tr.Text
            x=[double]$shape.Left; y=[double]$shape.Top
            width=[double]$shape.Width; height=[double]$shape.Height
            bound_x=[double]$tr.BoundLeft; bound_y=[double]$tr.BoundTop
            bound_width=[double]$tr.BoundWidth; bound_height=[double]$tr.BoundHeight
            font_size=[double]$tr.Font.Size
        })
    }
}
try {
    $deck = $app.Presentations.Open((Join-Path $base ($DeckName + '.pptx')), -1, 0, 0)
    try {
        foreach ($i in @(15)) {
            $slide = $deck.Slides.Item($i)
            for ($j = 1; $j -le $slide.Shapes.Count; $j++) {
                Read-Shape $slide.Shapes.Item($j) $i ''
            }
            $slide.Export((Join-Path $directory ('slide_{0:D2}.jpg' -f $i)), 'JPG', 1100, 619)
            Write-Output "Preview $i/$($deck.Slides.Count)"
        }
        $rows | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $base 'resume_text_fit.json') -Encoding utf8
    } finally {
        $deck.Close()
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($deck)
    }
} finally {
    if (-not $alreadyRunning) { $app.Quit() }
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
