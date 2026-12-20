@echo off
setlocal EnableExtensions DisableDelayedExpansion
title NEXA AI Assistant
cd /d "%~dp0" || (
    echo ERROR: Could not open NEXA directory.
    pause
    exit /b 1
)

set "APP_DIR=%~dp0desktop-app"
set "ELECTRON=%APP_DIR%\node_modules\electron\dist\electron.exe"

REM Keep owner verification. TV-only audio previously scored 0.806;
REM this similarity is not secure identification.
set "NEXA_OWNER_ONLY=1"
set "NEXA_OWNER_THRESHOLD=0.65"
REM Safety: say "NEXA, open YouTube" (not just "Open YouTube").
set "NEXA_REQUIRE_WAKE_WORD=1"

set "NEXA_WHISPER_MODEL=small.en"
set "NEXA_ASR_MODE=smart"
REM Allow time to finish "open YouTube" before treating a pause as end.
set "NEXA_SILENCE=1.30"
set "NEXA_MAX_UTTERANCE=8"
set "NEXA_VAD_PAUSE_RATIO=0.52"
set "NEXA_ALLOW_APP_CHECKPOINTS=1"
set "NEXA_REJECT_UNENDED_AUDIO=1"
set "NEXA_VOICE_DEBUG=1"
set "NEXA_REPLY_SCRIPT=roman"
set "NEXA_MIC_DEVICE="

REM 0 is safer while TV false-acceptance issue is unresolved.
REM 1 keeps listening with the Electron window hidden/minimized.
set "NEXA_BACKGROUND_LISTEN=0"

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"

if not exist "%ELECTRON%" (
    echo ERROR: Electron missing - run npm install in desktop-app.
    pause
    exit /b 1
)
if not exist "%APP_DIR%\dist\index.html" (
    echo ERROR: React build missing - run npm run build in desktop-app.
    pause
    exit /b 1
)
if not exist "%~dp0voice\speaker_data\owner.npz" (
    echo ERROR: Owner profile missing - enroll your voice first.
    pause
    exit /b 1
)
if not exist "%~dp0voice\speaker_models\3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx" (
    echo ERROR: Speaker verification model missing.
    pause
    exit /b 1
)

echo Starting NEXA...
start "" /D "%APP_DIR%" "%ELECTRON%" "%APP_DIR%"
if errorlevel 1 (
    echo ERROR: Cannot start Electron.
    pause
    exit /b 1
)
exit /b 0
