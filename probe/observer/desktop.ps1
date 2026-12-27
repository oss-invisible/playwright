# The desktop switches a program reads from Windows, one "name = value" line each. Reads only.
$ErrorActionPreference = "SilentlyContinue"
Add-Type -Namespace Invpw -Name Desk -MemberDefinition @'
[DllImport("user32.dll", EntryPoint = "SystemParametersInfo")] public static extern bool Flag(uint action, uint param, ref bool value, uint flags);
[DllImport("user32.dll", EntryPoint = "SystemParametersInfo")] public static extern bool Number(uint action, uint param, ref uint value, uint flags);
[DllImport("user32.dll", EntryPoint = "SystemParametersInfo")] public static extern bool Pair(uint action, uint param, int[] value, uint flags);
[DllImport("user32.dll")] public static extern int GetSystemMetrics(int index);
'@
$flags = [ordered]@{ ClientAreaAnimation = 0x1042; UIEffects = 0x103E; MenuAnimation = 0x1002; ComboBoxAnimation = 0x1004; ListBoxSmoothScrolling = 0x1006
  MenuFade = 0x1012; SelectionFade = 0x1014; TooltipAnimation = 0x1016; CursorShadow = 0x101A; DropShadow = 0x1024; FontSmoothing = 0x004A; DragFullWindows = 0x0026 }
foreach ($name in $flags.Keys) { $v = $false; $ok = [Invpw.Desk]::Flag($flags[$name], 0, [ref]$v, 0); "$name = $(if ($ok) { $v } else { 'n/a' })" }
foreach ($pair in @(@("FontSmoothingType", 0x200A), @("FontSmoothingContrast", 0x200C), @("WheelScrollLines", 0x0068))) { $n = [uint32]0; $ok = [Invpw.Desk]::Number($pair[1], 0, [ref]$n, 0); "$($pair[0]) = $(if ($ok) { $n } else { 'n/a' })" }
$info = [int[]](8, 0); [void][Invpw.Desk]::Pair(0x0048, 8, $info, 0); "MinimizeAnimation = $($info[1])"
foreach ($pair in @(@("RemoteSession", 0x1000), @("ScrollbarWidth", 2), @("Digitizer", 94), @("Monitors", 80))) { "$($pair[0]) = $([Invpw.Desk]::GetSystemMetrics($pair[1]))" }
$personalize = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
foreach ($name in "EnableTransparency", "AppsUseLightTheme", "SystemUsesLightTheme") { "$name = $((Get-ItemProperty $personalize).$name)" }
"VisualFXSetting = $((Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects').VisualFXSetting)"
"TextScaleFactor = $((Get-ItemProperty 'HKCU:\Software\Microsoft\Accessibility').TextScaleFactor)"
"PowerScheme = $((powercfg /getactivescheme) -replace '^.*\(', '' -replace '\)\s*$', '')"
"DefenderRealTime = $((Get-MpComputerStatus).RealTimeProtectionEnabled)"
"VideoController = $((Get-CimInstance Win32_VideoController | ForEach-Object Name) -join ', ')"
"Windows = $((Get-CimInstance Win32_OperatingSystem).Caption)"
"LogicalProcessors = $([Environment]::ProcessorCount)"
