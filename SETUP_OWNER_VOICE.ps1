$ErrorActionPreference = "Stop"

$root = "D:\NEXA"
$python = "$root\voice\.venv\Scripts\python.exe"
$folder = "$root\voice\speaker_models"
$model = "$folder\3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"

$url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"

Write-Host "Setting up NEXA Owner Voice..."

if (-not (Test-Path $python)) {
    throw "NEXA Python environment not found."
}

Write-Host "Installing speaker recognition..."
& $python -m pip install sherpa-onnx

if ($LASTEXITCODE -ne 0) {
    throw "Installation failed."
}

New-Item -ItemType Directory -Force -Path $folder | Out-Null

if (-not (Test-Path $model)) {
    Write-Host "Downloading voice recognition model..."
    Invoke-WebRequest -Uri $url -OutFile $model
}

Write-Host "Checking downloaded model..."

if ((Get-Item $model).Length -lt 1000000) {
    throw "Model download is incomplete."
}

Write-Host "SUCCESS! NEXA speaker model is ready."
Write-Host "Model: $model"
