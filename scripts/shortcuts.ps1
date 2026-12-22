# Жұмыс үстеліне «JARVIS» жарлығын жасайды және қаласаңыз Windows қосылғанда автоматты іске қосады.
$root = Split-Path -Parent $PSScriptRoot
$sh = New-Object -ComObject WScript.Shell
function Make($path) {
  $l = $sh.CreateShortcut($path)
  $l.TargetPath = Join-Path $root ".venv\Scripts\pythonw.exe"
  $l.Arguments = "-m jarvis"
  $l.WorkingDirectory = $root
  $l.IconLocation = "%SystemRoot%\System32\shell32.dll,138"
  $l.Description = "JARVIS voice assistant"
  $l.Save()
}
Make (Join-Path ([Environment]::GetFolderPath("Desktop")) "JARVIS.lnk")
Write-Host "Жұмыс үстеліне JARVIS жарлығы жасалды."
$a = Read-Host "Windows қосылғанда Джарвис өзі іске қосылсын ба? (y/n)"
if ($a -eq "y") {
  Make (Join-Path ([Environment]::GetFolderPath("Startup")) "JARVIS.lnk")
  Write-Host "Автоіске қосу қосылды. Өшіру үшін: Win+R -> shell:startup -> JARVIS жарлығын жойыңыз."
}
