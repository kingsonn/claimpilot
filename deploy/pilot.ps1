# Run once from an authorized Azure CLI session. No secret values in arguments.
param([Parameter(Mandatory)][string]$Subscription,
      [string]$PublicKey,
      [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9-]{3,50}[a-z0-9]$')][string]$DnsLabel,
      [switch]$PreflightOnly)
$ErrorActionPreference = 'Stop'
$group = 'rg-claimpilot'
$region = 'centralindia'
$size = 'Standard_D2as_v7'
$zone = '1'
function Invoke-PilotAzure {
    & az @args --subscription $Subscription --only-show-errors
    if ($LASTEXITCODE) { throw "Azure operation failed. Review partial resources before retrying." }
}
if (!$PreflightOnly -and (!$PublicKey -or !(Test-Path -LiteralPath $PublicKey -PathType Leaf) -or
    !(Get-Content -LiteralPath $PublicKey -First 1).StartsWith('ssh-rsa '))) { throw 'Supply an RSA public key file.' }
$sku = Invoke-PilotAzure vm list-skus -l $region --size $size --all -o json | ConvertFrom-Json |
    ForEach-Object { $_ } | Where-Object { $_.name -eq $size -and $_.resourceType -eq 'virtualMachines' }
if (!$sku -or $zone -notin $sku.locationInfo.zones -or ($sku.restrictions | Where-Object {
    $_.type -eq 'Location' -or $zone -in $_.restrictionInfo.zones
})) { throw 'SKU unavailable in the selected zone.' }
$usage = Invoke-PilotAzure vm list-usage -l $region -o json | ConvertFrom-Json
foreach ($family in @('cores', $sku.family)) {
    $row = $usage | Where-Object { $_.name.value -eq $family }
    if (!$row -or ($row.limit - $row.currentValue) -lt 2) { throw "Check quota for $family." }
}
Write-Output "Quota and SKU checks passed for $size in $region zone $zone."
if ((Invoke-PilotAzure group show -n $group --query location -o tsv) -ne $region) { throw 'Check the pilot group region.' }
if ((Invoke-PilotAzure resource list -g $group -o json | ConvertFrom-Json)) { throw 'Expected an empty pilot group.' }
if ($PreflightOnly) { return }
$common = @('-g',$group,'-l',$region,'--tags','project=ClaimPilot','environment=pilot','-o','none')
Invoke-PilotAzure network nsg create @common -n cp-firewall
Invoke-PilotAzure network nsg rule create -g $group --nsg-name cp-firewall -n Web --priority 200 --protocol Tcp --destination-port-ranges 80 443 --access Allow --direction Inbound -o none
Invoke-PilotAzure network vnet create @common -n cp-net --address-prefixes 10.87.0.0/16 --subnet-name app --subnet-prefixes 10.87.1.0/24
Invoke-PilotAzure network public-ip create @common -n cp-ip --sku Standard --zone $zone --allocation-method Static --dns-name $DnsLabel
Invoke-PilotAzure network nic create @common -n cp-nic --vnet-name cp-net --subnet app --network-security-group cp-firewall --public-ip-address cp-ip
Invoke-PilotAzure vm create @common -n cp-pilot --nics cp-nic --size $size --zone $zone --disk-controller-type NVMe --image Canonical:ubuntu-24_04-lts:server:latest --admin-username cpops --authentication-type ssh --ssh-key-values $PublicKey --storage-sku StandardSSD_LRS --os-disk-size-gb 32 --data-disk-sizes-gb 128
Invoke-PilotAzure network public-ip show -g $group -n cp-ip --query dnsSettings.fqdn -o tsv
