& {
$m = "D:\Data\RimWorld\Mods"
$r = "$env:LOCALAPPDATA\RimSort\instances\Default"
$t = "D:\Data\RimWorld\rimsort_test"
foreach ($p in $m, "$r\steam\steamapps\workshop\content\294100") {
  try { [IO.File]::WriteAllText("$p\.temp_write_test", "x"); [IO.File]::Delete("$p\.temp_write_test"); "Write OK: $p" }
  catch { "Write FAILED: $p - $($_.Exception.InnerException.Message)" }
}
"SteamCMD in a new folder next to Mods:"
& "$r\steamcmd\steamcmd.exe" +force_install_dir $t +login anonymous +workshop_download_item 294100 2896548513 +quit | Select-String "Success|ERROR" | ForEach-Object { $_.Line }
if (Test-Path $t) { Remove-Item $t -Recurse -Force }
"Drive D: $((Get-Volume D).FileSystem), $((Get-Volume D).DriveType)"
"Owner: $((Get-Acl $m).Owner)"
icacls $m
Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction SilentlyContinue | ForEach-Object { "Antivirus: $($_.displayName)" }
"DONE"
}
