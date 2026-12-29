$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$env:PYTHONPATH = "$PSScriptRoot\.deps"
$node = (Get-Command node.exe).Source
python -m PyInstaller --noconfirm --clean --onefile --windowed --name MP3Down `
  --icon mp3down.ico --version-file version.txt --add-data 'index.html:.' --add-binary "${node};." `
  --collect-all imageio_ffmpeg --collect-all yt_dlp_ejs `
  --additional-hooks-dir .deps/webview/__pyinstaller `
  --additional-hooks-dir .deps/yt_dlp/__pyinstaller app.pyw
exit $LASTEXITCODE
