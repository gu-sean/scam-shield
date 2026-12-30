# 모델이 운영 VM 컨테이너 안에서도 개발 PC와 같은 확률을 내는지 봄. 다르면 실패(throw).
#   .\deploy\check_model.ps1 -Server ubuntu@<VM IP> -Key C:\keys\oracle.key [-ModelDir backend\app\models\scam_clf]
# int8 양자화 모델은 CPU에 따라 값이 틀어질 수 있음. upload.ps1이 모델이 바뀌었을 때 부름
# 지금 떠 있는 api 컨테이너의 파이썬·onnxruntime으로 새 모델 파일을 읽어 봄 (서버 모델을 바꾸지 않음).
param(
  [Parameter(Mandatory = $true)][string]$Server,
  [Parameter(Mandatory = $true)][string]$Key,
  [string]$ModelDir = "backend\app\models\scam_clf",
  [double]$MaxDiff = 0.02
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$model = Resolve-Path (Join-Path $root $ModelDir)
$backend = Join-Path $root "backend"
$texts = Join-Path $backend "ml\fresh_test.tsv"
$script = Join-Path $backend "ml\compare_probs.py"

Push-Location $backend
try {
  $local = @(uv run python ml/compare_probs.py $model $texts)
  if ($LASTEXITCODE -ne 0) { throw "개발 PC에서 확률 계산 실패" }
} finally { Pop-Location }

$tmp = "/tmp/scam-shield-modelcheck"
ssh -i $Key $Server "rm -rf $tmp && mkdir -p $tmp/model"
if ($LASTEXITCODE -ne 0) { throw "VM 연결 실패" }
$files = @("model.onnx", "tokenizer.json", "config.json") | ForEach-Object { Join-Path $model $_ } | Where-Object { Test-Path $_ }
scp -q -i $Key $files "${Server}:$tmp/model/"
scp -q -i $Key $script $texts "${Server}:$tmp/"
if ($LASTEXITCODE -ne 0) { throw "VM으로 복사 실패" }

scp -q -i $Key (Join-Path $PSScriptRoot "model_check.sh") "${Server}:$tmp/"
$vm = @(ssh -i $Key $Server "sh $tmp/model_check.sh $tmp")
if ($vm -contains "NO_API") {
  Write-Warning "api 컨테이너가 떠 있지 않아 VM 확률 비교를 건너뜁니다 (처음 배포)"
  return
}
if ($vm.Count -ne $local.Count -or $local.Count -eq 0) { throw "확률 개수가 다름: PC $($local.Count), VM $($vm.Count)" }

$worst = 0.0
$flips = 0
for ($i = 0; $i -lt $local.Count; $i++) {
  $a = [double]$local[$i]; $b = [double]$vm[$i]
  $worst = [Math]::Max($worst, [Math]::Abs($a - $b))
  if (($a -ge 0.9) -ne ($b -ge 0.9)) { $flips++ }
}
Write-Host ("모델 확인: 문장 {0}개, PC와 VM 확률 차이 최대 {1:N4}, 0.9 기준이 바뀐 문장 {2}개" -f $local.Count, $worst, $flips)
if ($worst -gt $MaxDiff -or $flips -gt 0) { throw "VM에서 모델 확률이 다릅니다. 배포하지 않습니다 (양자화 설정 확인: docs/model.md)" }
