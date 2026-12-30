$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
$speaker.Rate = 1
$scenes = Get-Content scripts/walkthrough.json -Raw -Encoding UTF8 | ConvertFrom-Json
New-Item -ItemType Directory -Force tmp | Out-Null
try {
  for ($i=0; $i -lt $scenes.Count; $i++) {
    $speaker.SetOutputToWaveFile("$PWD\tmp\scene$i.wav")
    $speaker.Speak($scenes[$i][2])
    $speaker.SetOutputToNull()
  }
} finally { $speaker.Dispose() }
