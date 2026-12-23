"""Turn Wi-Fi and Bluetooth on or off through the Windows radio API.

Windows PowerShell 5.1 can load the Windows Runtime radio types; PowerShell 7
cannot, so the script runs in powershell.exe. Names are passed as environment
variables, never pasted into the script text.
"""

import base64
import os
import subprocess

RADIO_KINDS = {"wifi": "WiFi", "bluetooth": "Bluetooth"}

_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
Function Await($WinRtTask, $ResultType) { $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(-1) | Out-Null; $netTask.Result }
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioState,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
$null = Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus])
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$kind = $env:NEXA_RADIO_KIND
$want = $env:NEXA_RADIO_STATE
$radio = $radios | Where-Object { ([string]$_.Kind) -eq $kind } | Select-Object -First 1
if (-not $radio) { 'NOT_FOUND'; exit 0 }
$status = Await ($radio.SetStateAsync([Windows.Devices.Radios.RadioState]::$want)) ([Windows.Devices.Radios.RadioAccessStatus])
Start-Sleep -Milliseconds 800
$radios2 = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$after = $radios2 | Where-Object { ([string]$_.Kind) -eq $kind } | Select-Object -First 1
"STATUS:$status STATE:$($after.State)"
"""


def set_radio(kind: str, on: bool) -> str:
    """Turn 'wifi' or 'bluetooth' on or off and return a short message for NEXA."""
    if kind not in RADIO_KINDS:
        return "I can only turn Wi-Fi or Bluetooth on or off."
    label = "Wi-Fi" if kind == "wifi" else "Bluetooth"
    wanted = "On" if on else "Off"
    env = dict(os.environ, NEXA_RADIO_KIND=RADIO_KINDS[kind], NEXA_RADIO_STATE=wanted)
    encoded = base64.b64encode(_SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True,
            text=True,
            timeout=40,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print("[RADIO ERROR]", repr(exc), flush=True)
        return f"I could not change {label} right now."

    output = (proc.stdout or "").strip()
    print("[RADIO]", label, wanted, "->", output or proc.stderr.strip(), flush=True)
    if "NOT_FOUND" in output:
        return f"I could not find a {label} adapter on this PC."
    if "STATUS:Allowed" in output:
        state = "On" if "STATE:On" in output else ("Off" if "STATE:Off" in output else wanted)
        if state == wanted:
            return f"{label} is {wanted.lower()}."
        return f"I asked Windows to turn {label} {wanted.lower()}, but it still shows {state.lower()}."
    return f"Windows did not allow changing {label}."
