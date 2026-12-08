<#
.SYNOPSIS
    Optional Windows helper to configure Ethernet for stock Jio firmware (VLAN 960 + 192.168.33.2)
    or restore standard untagged DHCP defaults (VLAN 0 + DHCP).

.DESCRIPTION
    Run as Administrator on Windows.
    Note: Permanent Bank-2 OpenWrt does NOT require VLAN 960 on your PC. Only use -Mode Vlan960
    if you need to reach unmodified Stock Bank-1 firmware (or a pre-configured VLAN-tagged port).

.EXAMPLE
    .\set-windows-vlan.ps1 -AdapterName "Ethernet" -Mode DhcpDefault
.EXAMPLE
    .\set-windows-vlan.ps1 -AdapterName "Ethernet" -Mode Vlan960
#>
param(
    [Parameter(Mandatory = $false)]
    [string]$AdapterName = "Ethernet",

    [Parameter(Mandatory = $true)]
    [ValidateSet("Vlan960", "DhcpDefault")]
    [string]$Mode
)

$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Write-Error "Run this script from an elevated (Administrator) PowerShell window."
    exit 1
}

$adapter = Get-NetAdapter -Name $AdapterName -ErrorAction Stop
$ifIndex = $adapter.ifIndex

if ($Mode -eq "Vlan960") {
    Write-Host "Setting '$AdapterName' (ifIndex $ifIndex) VLAN ID -> 960 and static IP 192.168.33.2/24..."
    Set-NetAdapterAdvancedProperty -Name $AdapterName -DisplayName "VLAN ID" -DisplayValue "960" -NoRestart
    Start-Sleep -Seconds 3
    Remove-NetIPAddress -InterfaceIndex $ifIndex -AddressFamily IPv4 -Confirm:$false -ErrorAction SilentlyContinue
    Remove-NetRoute -InterfaceIndex $ifIndex -AddressFamily IPv4 -Confirm:$false -ErrorAction SilentlyContinue
    New-NetIPAddress -InterfaceIndex $ifIndex -IPAddress "192.168.33.2" -PrefixLength 24 -DefaultGateway "192.168.33.1" | Out-Null
}
else {
    Write-Host "Restoring '$AdapterName' (ifIndex $ifIndex) VLAN ID -> 0 and DHCP..."
    Reset-NetAdapterAdvancedProperty -Name $AdapterName -DisplayName "VLAN ID" -ErrorAction SilentlyContinue
    Reset-NetAdapterAdvancedProperty -Name $AdapterName -DisplayName "Power Saving Mode" -ErrorAction SilentlyContinue
    Remove-NetIPAddress -InterfaceIndex $ifIndex -AddressFamily IPv4 -Confirm:$false -ErrorAction SilentlyContinue
    Remove-NetRoute -InterfaceIndex $ifIndex -AddressFamily IPv4 -Confirm:$false -ErrorAction SilentlyContinue
    Set-NetIPInterface -InterfaceIndex $ifIndex -Dhcp Enabled
    Set-DnsClientServerAddress -InterfaceIndex $ifIndex -ResetServerAddresses
    Start-Sleep -Seconds 3
    ipconfig /release $AdapterName | Out-Null
    Start-Sleep -Seconds 1
    ipconfig /renew $AdapterName | Out-Null
}

Get-NetIPConfiguration -InterfaceIndex $ifIndex | Format-List InterfaceAlias, IPv4Address, IPv4DefaultGateway, DNSServer
