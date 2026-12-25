<#
.SYNOPSIS
    Apply pure-software VBIOS override and official NVIDIA RM registry keys for ASUS CMP 40HX (10DE:1F0B).

.DESCRIPTION
    Auto-discovers the HKLM Display Class subkey matching PCI\VEN_10DE&DEV_1F0B, writes the
    user-supplied patched VBIOS as `vbios` (REG_BINARY), and sets the verified official NVIDIA
    RM DWORDs that:
      - Enable WDDM display mode without MsHybrid laptop offload
      - Safely skip GSP-Lite ACR timeout (`RmDisableGspLoad=1` -- NEVER sets `RmDisableGsp=1`!)
      - Keep `RMEnableIMP=0` (re-confirmed mandatory in Boot 40 even for DP; `1` triggers Code 43)
      - Fix the nvlddmkm.sys 0x0000e808 TMDS Padlink PLL power-down bug
        (`RMDisableOptimalPowerForPadlinkPll=1`)
      - Fix the nvlddmkm.sys I2C3 port-validation block (`RMI2cValidatedPortMask=0x3FF`,
        `RMI2cRevalidateDdcPortWAR=1`) so real monitor EDID works natively on J5 HDMI 2.0b
        (alongside V19 native DisplayPort 1.4a support on J1).

    Does NOT flash SPI VBIOS, does NOT patch nvlddmkm.sys, does NOT load unsigned drivers.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory = $true)]
    [string]$VbiosPath,

    [switch]$ForceConnectJ5
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $VbiosPath)) {
    throw "VBIOS file not found: $VbiosPath"
}
$vbiosBytes = [System.IO.File]::ReadAllBytes((Resolve-Path -LiteralPath $VbiosPath))
if ($vbiosBytes.Length -lt 65536 -or $vbiosBytes[0] -ne 0x55 -or $vbiosBytes[1] -ne 0xAA) {
    throw "Invalid VBIOS image (size=$($vbiosBytes.Length), missing 0x55AA signature)."
}

$classRoot = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
$targets = Get-ChildItem -Path $classRoot -ErrorAction Stop | Where-Object {
    $_.PSChildName -match '^\d{4}$'
} | Where-Object {
    $mid = (Get-ItemProperty -Path $_.PSPath -Name MatchingDeviceId -ErrorAction SilentlyContinue).MatchingDeviceId
    $mid -like '*ven_10de&dev_1f0b*'
}

if (-not $targets) {
    throw "No display class key matching PCI\VEN_10DE&DEV_1F0B found under $classRoot"
}
if (@($targets).Count -gt 1) {
    throw "Multiple CMP 40HX keys found; inspect $classRoot manually before applying."
}

$regPath = $targets.PSPath
Write-Host "Target CMP 40HX registry key: $($targets.Name)" -ForegroundColor Cyan

# Never allow hazardous RmDisableGsp (causes BSOD 0x3B) or RmDisableDisplay
foreach ($hazard in @('RmDisableGsp', 'RmDisableDisplay', 'EdidLock')) {
    if ($null -ne (Get-ItemProperty -Path $regPath -Name $hazard -ErrorAction SilentlyContinue)) {
        Remove-ItemProperty -Path $regPath -Name $hazard -Force
        Write-Host "Removed unsafe/obsolete key: $hazard" -ForegroundColor Yellow
    }
}

$dwords = [ordered]@{
    # WDDM Display Mode & GSP-Lite / HDCP / IMP / Mux compatibility
    'AdapterType'                          = 1
    'EnableMsHybrid'                       = 0
    'EnableGpuFirmware'                    = 0
    'RmDisableGspLoad'                     = 1
    'RmDpuHdcpOffload'                     = 0
    'RmDisableHdcp22'                      = 1
    'RMHdcpOffload'                        = 0
    'RMDisableDispNotifyCfgCmd'            = 1
    'RMEnableIMP'                          = 0
    'RmDisableDisplayMux'                  = 17

    # Fix 1: nvlddmkm.sys 0x0000e808 TMDS Padlink PLL power-down black-screen bug
    'RMDisableOptimalPowerForPadlinkPll'   = 1
    'RMDisableDispClkDisablement'          = 1
    'RmDispLowPowerFeatures'               = 0
    'RmDispInitLatencyDispclkOptimization' = 0

    # Fix 2: nvlddmkm.sys I2C3 port-validation block (enables native hardware EDID + 4K@60Hz)
    'RMI2cValidatedPortMask'               = 0x3FF
    'RMI2cRevalidateDdcPortWAR'            = 1
}

Set-ItemProperty -Path $regPath -Name 'vbios' -Value $vbiosBytes -Type Binary
$sha = [System.BitConverter]::ToString([System.Security.Cryptography.SHA256]::Create().ComputeHash($vbiosBytes)).Replace('-', '')
Write-Host "Wrote vbios ($($vbiosBytes.Length) B, SHA256=$sha)" -ForegroundColor Green

foreach ($kv in $dwords.GetEnumerator()) {
    Set-ItemProperty -Path $regPath -Name $kv.Key -Value $kv.Value -Type DWord
    Write-Host ("  {0,-40} = {1} (0x{1:X})" -f $kv.Key, $kv.Value)
}

if ($ForceConnectJ5) {
    Set-ItemProperty -Path $regPath -Name 'DevicesConnected' -Value 0x100 -Type DWord
    Write-Host "  DevicesConnected                         = 256 (0x100) [DDC-less fallback]" -ForegroundColor Yellow
} else {
    Remove-ItemProperty -Path $regPath -Name 'DevicesConnected' -ErrorAction SilentlyContinue
}

Write-Host "`nDone. Restart the CMP 40HX device (if PDISP is already unlocked) or reboot via your 7-gate UEFI unlocker." -ForegroundColor Cyan
