# 이 컴퓨터(Windows)의 코드를 운영 VM으로 올리고 서버를 다시 띄운다. git 없이 배포할 때 쓴다.
#   .\deploy\upload.ps1 -Server ubuntu@<VM 공인 IP> -Key C:\keys\oracle.key
# 올리는 것: backend(app, pyproject.toml, uv.lock, Dockerfile, .dockerignore), db/schema.sql, deploy/
# 올리지 않는 것: .env(키), .venv, .models, 확장, 평가 데이터, 테스트. 키 파일은 처음 한 번만 따로 복사한다 (docs/deploy.md).
param(
  [Parameter(Mandatory = $true)][string]$Server,
  [Parameter(Mandatory = $true)][string]$Key,
  [string]$Dir = "scam-shield",
  [switch]$NoRestart,
  [switch]$SkipModelCheck
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$bundle = Join-Path $env:TEMP "scam-shield-upload.tgz"

# 모델 파일이 서버 것과 다르면, 올리기 전에 VM 컨테이너 안에서도 같은 확률이 나오는지 본다 (check_model.ps1)
$modelFile = Join-Path $root "backend\app\models\scam_clf\model.onnx"
if (-not (Test-Path $modelFile)) { throw "모델 파일이 없습니다: $modelFile (backend/app/models/scam_clf/README.md 참고)" }
$localHash = (Get-FileHash $modelFile -Algorithm SHA256).Hash.ToLower()
if (-not $SkipModelCheck) {
  $remoteHash = (ssh -i $Key $Server "sha256sum ~/$Dir/backend/app/models/scam_clf/model.onnx 2>/dev/null | cut -d' ' -f1")
  if ($localHash -ne $remoteHash) {
    Write-Host "모델이 바뀌었습니다. VM에서 확률을 비교합니다"
    & (Join-Path $PSScriptRoot "check_model.ps1") -Server $Server -Key $Key
  }
}

Push-Location $root
try {
  tar -czf $bundle `
    --exclude "__pycache__" --exclude "deploy/backups" --exclude "deploy/logs" --exclude "deploy/.env" `
    backend/app backend/pyproject.toml backend/uv.lock backend/Dockerfile backend/.dockerignore backend/.env.example `
    db/schema.sql deploy
  if ($LASTEXITCODE -ne 0) { throw "압축 실패" }
} finally { Pop-Location }

scp -i $Key $bundle "${Server}:/tmp/scam-shield-upload.tgz"
if ($LASTEXITCODE -ne 0) { throw "VM으로 복사 실패" }

# 압축을 풀 때 기존 .env, backups, logs는 그대로 둔다 (묶음에 없으므로 덮어쓰지 않음)
$remote = "mkdir -p ~/$Dir && tar -xzf /tmp/scam-shield-upload.tgz -C ~/$Dir && rm /tmp/scam-shield-upload.tgz"
if (-not $NoRestart) {
  $remote += " && sh ~/$Dir/deploy/jobs.sh up"
}
ssh -i $Key $Server $remote
if ($LASTEXITCODE -ne 0) { throw "VM에서 풀기/실행 실패" }
Remove-Item $bundle
Write-Host "올리기 끝: $Server ~/$Dir"
