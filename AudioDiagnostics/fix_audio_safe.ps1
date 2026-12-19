# Safe, Reversible Audio & Power Latency Remediation Script
# Run in an elevated (Administrator) PowerShell terminal:
#   powershell -ExecutionPolicy Bypass -File "d:\Data\WealthManagement\AudioDiagnostics\fix_audio_safe.ps1"

$ErrorActionPreference = "Stop"

Write-Host "=== 1. Checking audiodg.exe BEFORE remediation ===" -ForegroundColor Cyan
Get-Process -Name audiodg -ErrorAction SilentlyContinue |
    Select-Object Id, @{N='CPU_s';E={[math]::Round($_.CPU,2)}}, @{N='Private_MB';E={[math]::Round($_.PrivateMemorySize64/1MB,1)}}, HandleCount, @{N='Threads';E={$_.Threads.Count}} |
    Format-Table -AutoSize

Write-Host "=== 2. Disabling PCIe ASPM & USB Selective Suspend on AC Power ===" -ForegroundColor Cyan
# PCI Express -> Link State Power Management (ASPM) -> 0 (Off) on AC
powercfg /setacvalueindex SCHEME_CURRENT SUB_PCIEXPRESS ASPM 0
# USB Settings -> USB selective suspend setting -> 0 (Disabled) on AC
powercfg /setacvalueindex SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0
# Apply active scheme
powercfg /setactive SCHEME_CURRENT
Write-Host "Power settings updated and applied." -ForegroundColor Green

Write-Host "=== 3. Restarting Windows Audio Services (clears leaked audiodg.exe) ===" -ForegroundColor Cyan
Restart-Service -Name Audiosrv -Force
Start-Sleep -Seconds 2

Write-Host "=== 4. Checking audiodg.exe AFTER remediation ===" -ForegroundColor Cyan
Get-Process -Name audiodg -ErrorAction SilentlyContinue |
    Select-Object Id, @{N='CPU_s';E={[math]::Round($_.CPU,2)}}, @{N='Private_MB';E={[math]::Round($_.PrivateMemorySize64/1MB,1)}}, HandleCount, @{N='Threads';E={$_.Threads.Count}} |
    Format-Table -AutoSize

Write-Host "Done. Next: disable 'Enable audio enhancements' in mmsys.cpl (Speakers & Microphone) and perform a full Windows Restart." -ForegroundColor Yellow
