$Out = "d:\Data\WealthManagement\AudioDiagnostics\Deep-Audio-Check.txt"

"========== DEEP AUDIO & SYSTEM CHECK ==========" | Out-File $Out -Encoding utf8
Get-Date -Format "yyyy-MM-dd HH:mm:ss zzz" | Out-File $Out -Append -Encoding utf8

"========== BATTERY & POWER SOURCE ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue |
    Select-Object Name, Status, BatteryStatus, EstimatedChargeRemaining |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

"========== PROCESSOR POWER SETTINGS (ACTIVE SCHEME) ==========" | Out-File $Out -Append -Encoding utf8
powercfg /q SCHEME_CURRENT SUB_PROCESSOR | Select-String -Pattern "Power Setting GUID|Current AC|Current DC|Minimum processor|Maximum processor|Processor performance boost" -Context 0,3 |
    Out-String | Out-File $Out -Append -Encoding utf8

"========== USB & PCIe POWER SETTINGS ==========" | Out-File $Out -Append -Encoding utf8
powercfg /q SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 | Out-String | Out-File $Out -Append -Encoding utf8
powercfg /q SCHEME_CURRENT 501a4d13-42af-4429-9fd1-a8218c268e20 | Out-String | Out-File $Out -Append -Encoding utf8

"========== SYSTEM EVENTS (NON-THROTTLE ERRORS/WARNINGS, 14 DAYS) ==========" | Out-File $Out -Append -Encoding utf8
Get-WinEvent -FilterHashtable @{
    LogName = 'System'
    StartTime = (Get-Date).AddDays(-14)
} -MaxEvents 2000 -ErrorAction SilentlyContinue |
    Where-Object {
        $_.Level -le 3 -and
        $_.ProviderName -ne 'Microsoft-Windows-Kernel-Processor-Power'
    } |
    Select-Object -First 40 TimeCreated, ProviderName, Id, LevelDisplayName, Message |
    Format-List | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8

"========== KERNEL-PROCESSOR-POWER SUMMARY (14 DAYS) ==========" | Out-File $Out -Append -Encoding utf8
Get-WinEvent -FilterHashtable @{
    LogName = 'System'
    ProviderName = 'Microsoft-Windows-Kernel-Processor-Power'
    StartTime = (Get-Date).AddDays(-14)
} -MaxEvents 200 -ErrorAction SilentlyContinue |
    Group-Object Id |
    Select-Object Count, Name |
    Format-Table -AutoSize | Out-String | Out-File $Out -Append -Encoding utf8

"========== WINDOWS AUDIO OPERATIONAL LOGS (14 DAYS) ==========" | Out-File $Out -Append -Encoding utf8
foreach ($log in @('Microsoft-Windows-Audio/Operational', 'Microsoft-Windows-Audio/PlaybackManager', 'Microsoft-Windows-Audio/CaptureMonitor')) {
    "--- $log ---" | Out-File $Out -Append -Encoding utf8
    Get-WinEvent -FilterHashtable @{
        LogName = $log
        StartTime = (Get-Date).AddDays(-14)
    } -MaxEvents 30 -ErrorAction SilentlyContinue |
        Where-Object { $_.Level -le 3 -or $_.Message -match 'glitch|underrun|drop|error|fail|timeout|reset|stall' } |
        Select-Object -First 20 TimeCreated, Id, LevelDisplayName, Message |
        Format-List | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8
}

"========== AUDIODG.EXE LOADED MODULES (APOs / DLLs) ==========" | Out-File $Out -Append -Encoding utf8
$audiodg = Get-Process -Name audiodg -ErrorAction SilentlyContinue
if ($audiodg) {
    $audiodg | Select-Object Id, CPU, WorkingSet64, PrivateMemorySize64, HandleCount, @{N='ThreadCount';E={$_.Threads.Count}}, PriorityClass, StartTime |
        Format-List | Out-String | Out-File $Out -Append -Encoding utf8
    try {
        $audiodg.Modules |
            Where-Object { $_.FileName -notmatch '\\Windows\\System32\\' -or $_.ModuleName -match 'Nahimic|Realtek|Rtk|Elevoc|Intel|VoiceClarity|APO|Dolby|Waves|Nahimic' } |
            Select-Object ModuleName, FileName, @{N='Version';E={$_.FileVersionInfo.FileVersion}} |
            Format-Table -AutoSize | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8
    } catch {
        "Could not enumerate audiodg modules (requires elevation): $_" | Out-File $Out -Append -Encoding utf8
    }
}

"========== MMCSS SYSTEM PROFILE REGISTRY ==========" | Out-File $Out -Append -Encoding utf8
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile" -ErrorAction SilentlyContinue |
    Out-String | Out-File $Out -Append -Encoding utf8
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Audio" -ErrorAction SilentlyContinue |
    Out-String | Out-File $Out -Append -Encoding utf8
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Pro Audio" -ErrorAction SilentlyContinue |
    Out-String | Out-File $Out -Append -Encoding utf8

"========== AUDIO ENDPOINTS & APOs (ACTIVE RENDER) ==========" | Out-File $Out -Append -Encoding utf8
$renderPath = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
if (Test-Path $renderPath) {
    Get-ChildItem $renderPath | ForEach-Object {
        $props = Get-ItemProperty "$($_.PSPath)\Properties" -ErrorAction SilentlyContinue
        $fx = Get-ItemProperty "$($_.PSPath)\FxProperties" -ErrorAction SilentlyContinue
        $state = (Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue).DeviceState
        if ($state -eq 1) {
            "Active Endpoint: $($_.PSChildName) (DeviceState=$state)" | Out-File $Out -Append -Encoding utf8
            if ($props) {
                $props.PSObject.Properties | Where-Object { $_.Name -match 'b3f8fa53|a45c254e' } | ForEach-Object {
                    "  Prop $($_.Name): $($_.Value)" | Out-File $Out -Append -Encoding utf8
                }
            }
            if ($fx) {
                $fx.PSObject.Properties | Where-Object { $_.Name -notmatch '^PS' } | ForEach-Object {
                    "  FxProp $($_.Name): $($_.Value)" | Out-File $Out -Append -Encoding utf8
                }
            }
        }
    }
}

"========== THERMAL / HARDWARE ERRORS (WHEA) ==========" | Out-File $Out -Append -Encoding utf8
Get-WinEvent -FilterHashtable @{
    LogName = 'System'
    ProviderName = 'Microsoft-Windows-WHEA-Logger'
    StartTime = (Get-Date).AddDays(-30)
} -MaxEvents 20 -ErrorAction SilentlyContinue |
    Select-Object TimeCreated, Id, LevelDisplayName, Message |
    Format-List | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8

Write-Host "Deep check complete: $Out"
