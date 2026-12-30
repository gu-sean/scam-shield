# 운영 VM의 가장 최근 DB 백업을 이 컴퓨터로 내려받음. VM이 사라져도 되살릴 수 있게 가끔(일주일에 한 번쯤) 돌림
#   .\deploy\pull-backup.ps1 -Server ubuntu@<VM 공인 IP> -Key C:\keys\oracle.key
# 저장하는 곳: deploy\backups\vm\ (저장소에 올라가지 않음). 최근 -Keep개만 남김
# 백업에는 번호의 해시가 들어 있음. 다른 사람과 공유하는 폴더나 클라우드에 두지 않음
param(
  [Parameter(Mandatory = $true)][string]$Server,
  [Parameter(Mandatory = $true)][string]$Key,
  [string]$Dir = "scam-shield",
  [int]$Keep = 8
)
$ErrorActionPreference = "Stop"
$to = Join-Path $PSScriptRoot "backups\vm"
New-Item -ItemType Directory -Force $to | Out-Null

$found = ssh -i $Key $Server "cd ~/$Dir/deploy/backups && f=`$(ls -1t scam_shield-*.dump | head -1) && sha256sum `$f"
if ($LASTEXITCODE -ne 0 -or -not $found) { throw "VM에서 백업을 찾지 못했습니다" }
$hash, $name = -split "$found"
if ($name -notmatch '^scam_shield-\d{8}-\d{4}\.dump$') { throw "백업 이름이 이상합니다: $name" }
$day = [datetime]::ParseExact($name.Substring(12, 8), "yyyyMMdd", $null)
if ($day -lt (Get-Date).AddDays(-3)) { Write-Warning "가장 최근 백업이 $($day.ToString('yyyy-MM-dd')) 것입니다. VM의 deploy/logs/backup.log를 확인하세요" }

$file = Join-Path $to $name
if (-not (Test-Path $file)) {
  $part = "$file.part"
  scp -q -i $Key "${Server}:~/$Dir/deploy/backups/$name" $part
  if ($LASTEXITCODE -ne 0) { throw "내려받지 못했습니다" }
  # 끊긴 파일이 멀쩡한 백업처럼 남지 않게, 내용이 같은지 본 다음에 이름을 붙임
  if ((Get-FileHash $part -Algorithm SHA256).Hash -ne $hash) {
    Remove-Item $part
    throw "내려받은 파일이 VM의 것과 다릅니다. 다시 실행하세요"
  }
  Move-Item $part $file
}
Get-ChildItem $to -Filter "scam_shield-*.dump" | Sort-Object Name -Descending | Select-Object -Skip $Keep | Remove-Item
Write-Host "백업 보관: $file ($([math]::Round((Get-Item $file).Length / 1KB))KB, 모두 $((Get-ChildItem $to -Filter '*.dump').Count)개)"
