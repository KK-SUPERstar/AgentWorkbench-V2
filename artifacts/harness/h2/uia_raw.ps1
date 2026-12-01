Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$pidTarget = [int]$args[0]
$outPath = $args[1]

$root = [System.Windows.Automation.AutomationElement]::RootElement
$cond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ProcessIdProperty, $pidTarget)
$win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
if ($null -eq $win) { "WINDOW_NOT_FOUND" | Set-Content -Encoding UTF8 $outPath; exit 1 }

$lines = New-Object System.Collections.Generic.List[string]
$script:lines = $lines
$walker = [System.Windows.Automation.TreeWalker]::RawViewWalker

function Walk($el, $depth) {
    if ($depth -gt 10) { return }
    $r = $el.Current.BoundingRectangle
    $rect = "{0:N0},{1:N0},{2:N0}x{3:N0}" -f $r.X, $r.Y, $r.Width, $r.Height
    $script:lines.Add(("  " * $depth) + $el.Current.ControlType.ProgrammaticName + " name=[" + $el.Current.Name + "] rect=$rect")
    $child = $walker.GetFirstChild($el)
    while ($null -ne $child) {
        Walk $child ($depth + 1)
        $child = $walker.GetNextSibling($child)
    }
}

Walk $win 0
$lines -join "`n" | Set-Content -Encoding UTF8 $outPath
"COUNT=" + $lines.Count
