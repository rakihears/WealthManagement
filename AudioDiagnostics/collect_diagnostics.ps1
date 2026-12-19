$Out = "d:\Data\WealthManagement\AudioDiagnostics\Audio-Diagnostic.txt"

"========== DIAGNOSTIC TIMESTAMP ==========" | Out-File $Out -Encoding utf8
Get-Date -Format "yyyy-MM-dd HH:mm:ss zzz" | Out-File $Out -Append -Encoding utf8

"========== SYSTEM INFORMATION ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_ComputerSystem |
    Select-Object Manufacturer, Model, TotalPhysicalMemory, NumberOfProcessors, NumberOfLogicalProcessors |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

Get-CimInstance Win32_BIOS |
    Select-Object Manufacturer, SMBIOSBIOSVersion, ReleaseDate |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

Get-CimInstance Win32_OperatingSystem |
    Select-Object Caption, Version, BuildNumber, OSArchitecture, LastBootUpTime |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

"========== PROCESSOR ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_Processor |
    Select-Object Name, NumberOfCores, NumberOfLogicalProcessors, MaxClockSpeed, CurrentClockSpeed, LoadPercentage, PowerManagementSupported |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

"========== MEMORY & PAGEFILE ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_OperatingSystem |
    Select-Object TotalVisibleMemorySize, FreePhysicalMemory, TotalVirtualMemorySize, FreeVirtualMemory |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

Get-CimInstance Win32_PageFileUsage |
    Select-Object Name, AllocatedBaseSize, CurrentUsage, PeakUsage |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

"========== DISK SPACE & HEALTH ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" |
    Select-Object DeviceID, VolumeName, @{N='SizeGB';E={[math]::Round($_.Size/1GB,2)}}, @{N='FreeGB';E={[math]::Round($_.FreeSpace/1GB,2)}}, @{N='FreePct';E={[math]::Round(($_.FreeSpace/$_.Size)*100,1)}} |
    Format-Table -AutoSize | Out-String | Out-File $Out -Append -Encoding utf8

"========== GPU ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_VideoController |
    Select-Object Name, DriverVersion, DriverDate, VideoProcessor, Status, AdapterRAM |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

"========== AUDIO DEVICES ==========" | Out-File $Out -Append -Encoding utf8
Get-PnpDevice -Class Media,AudioEndpoint -ErrorAction SilentlyContinue |
    Select-Object Status, Class, FriendlyName, InstanceId |
    Format-Table -AutoSize | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8

"========== AUDIO DRIVER DETAILS ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_PnPSignedDriver |
    Where-Object { $_.DeviceClass -in @("MEDIA","AUDIOENDPOINT") } |
    Select-Object DeviceName, Manufacturer, DriverVersion, DriverDate, InfName, IsSigned |
    Format-List | Out-String | Out-File $Out -Append -Encoding utf8

"========== NETWORK / BLUETOOTH / USB / STORAGE DRIVERS (DPC SUSPECTS) ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_PnPSignedDriver |
    Where-Object { $_.DeviceClass -in @("NET","BLUETOOTH","USB","HDC","SCSIADAPTER","DISPLAY") -and $_.DeviceName } |
    Select-Object DeviceClass, DeviceName, Manufacturer, DriverVersion, DriverDate, InfName |
    Sort-Object DeviceClass, DeviceName |
    Format-Table -AutoSize | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8

"========== MOST RECENTLY UPDATED DRIVERS (TOP 25) ==========" | Out-File $Out -Append -Encoding utf8
Get-CimInstance Win32_PnPSignedDriver |
    Where-Object { $_.DriverDate -and $_.DeviceName } |
    Sort-Object DriverDate -Descending |
    Select-Object -First 25 DriverDate, DeviceClass, DeviceName, DriverVersion, InfName |
    Format-Table -AutoSize | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8

"========== TOP CPU PROCESSES ==========" | Out-File $Out -Append -Encoding utf8
Get-Process |
    Sort-Object CPU -Descending |
    Select-Object -First 25 Name, Id, @{N='CPU_s';E={[math]::Round($_.CPU,2)}}, @{N='RAM_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}}, Handles, @{N='Threads';E={$_.Threads.Count}}, PriorityClass |
    Format-Table -AutoSize | Out-String -Width 200 | Out-File $Out -Append -Encoding utf8

"========== TOP MEMORY PROCESSES ==========" | Out-File $Out -Append -Encoding utf8
Get-Process |
    Sort-Object WorkingSet64 -Descending |
    Select-Object -First 25 Name, Id, @{N='RAM_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}}, @{N='Private_MB';E={[math]::Round($_.PrivateMemorySize64/1MB,1)}}, @{N='CPU_s';E={[math]::Round($_.CPU,2)}} |
    Format-Table -AutoSize | Out-String -Width 200 | Out-File $Out -Append -Encoding utf8

"========== AUDIO & MULTIMEDIA SERVICES ==========" | Out-File $Out -Append -Encoding utf8
Get-Service |
    Where-Object { $_.Name -match "Audio|MMCSS|Bth|Bluetooth|Realtek|Rtk|Nahimic|Dolby|Waves" -or $_.DisplayName -match "Audio|Bluetooth|Multimedia" } |
    Format-Table Name, DisplayName, Status, StartType -AutoSize | Out-String -Width 200 | Out-File $Out -Append -Encoding utf8

"========== POWER CONFIGURATION ==========" | Out-File $Out -Append -Encoding utf8
powercfg /getactivescheme | Out-File $Out -Append -Encoding utf8
powercfg /a | Out-File $Out -Append -Encoding utf8

"========== RECENT WINDOWS UPDATES ==========" | Out-File $Out -Append -Encoding utf8
Get-HotFix |
    Sort-Object InstalledOn -Descending |
    Select-Object -First 15 HotFixID, InstalledOn, Description |
    Format-Table -AutoSize | Out-String | Out-File $Out -Append -Encoding utf8

"========== RECENT SYSTEM ERRORS & WARNINGS (14 DAYS) ==========" | Out-File $Out -Append -Encoding utf8
Get-WinEvent -FilterHashtable @{
    LogName = 'System'
    StartTime = (Get-Date).AddDays(-14)
} -MaxEvents 1000 -ErrorAction SilentlyContinue |
    Where-Object {
        $_.Level -le 3 -and
        $_.ProviderName -match 'Audio|Kernel-PnP|Kernel-Power|Kernel-Processor-Power|Display|WHEA|DriverFrameworks|storahci|nvme|disk|ACPI|BTH|Realtek|ndis|Netwtw|e1d|igfx|nvlddmkm|amdkmdag|Win32k|Service Control Manager'
    } |
    Select-Object -First 60 TimeCreated, ProviderName, Id, LevelDisplayName, Message |
    Format-List | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8

"========== RECENT APPLICATION AUDIO/MEDIA CRASHES (14 DAYS) ==========" | Out-File $Out -Append -Encoding utf8
Get-WinEvent -FilterHashtable @{
    LogName = 'Application'
    StartTime = (Get-Date).AddDays(-14)
} -MaxEvents 500 -ErrorAction SilentlyContinue |
    Where-Object {
        $_.Level -le 2 -and
        ($_.Message -match 'audio|audiodg|sound|realtek|chrome|edge|teams|zoom|meet|discord|vlc|media' -or $_.ProviderName -match 'Application Error|Windows Error Reporting')
    } |
    Select-Object -First 30 TimeCreated, ProviderName, Id, LevelDisplayName, Message |
    Format-List | Out-String -Width 250 | Out-File $Out -Append -Encoding utf8

"========== LIVE PERFORMANCE SNAPSHOT (5s) ==========" | Out-File $Out -Append -Encoding utf8
Get-Counter '\Processor(_Total)\% Processor Time','\Processor(_Total)\% DPC Time','\Processor(_Total)\% Interrupt Time','\Memory\Available MBytes','\Memory\Pages/sec','\PhysicalDisk(_Total)\Avg. Disk Queue Length' -SampleInterval 1 -MaxSamples 5 -ErrorAction SilentlyContinue |
    ForEach-Object { $_.CounterSamples } |
    Select-Object Path, CookedValue |
    Format-Table -AutoSize | Out-String -Width 200 | Out-File $Out -Append -Encoding utf8

Write-Host "Diagnostic report created: $Out"
