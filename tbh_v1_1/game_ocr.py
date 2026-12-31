"""Offline Windows OCR worker. Only game window crops enter the stdin pipe."""
import base64
import os
import queue
import subprocess
import threading

import cv2

_SCRIPT = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Foundation,ContentType=WindowsRuntime]
$task=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1' })[0]
function Wait-Result($op,$type) {
  $task.MakeGenericMethod($type).Invoke($null,@($op)).GetAwaiter().GetResult()
}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('vi-VN'))
if (!$engine) { $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (!$engine) { exit 2 }
[Console]::WriteLine('ready')
while ($line=[Console]::ReadLine()) {
  $stream=[Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
  $bitmap=$null
  try {
    $bytes=[Convert]::FromBase64String($line)
    $dst=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForWrite($stream)
    $dst.Write($bytes,0,$bytes.Length)
    $dst.Flush()
    $stream.Seek(0)
    $decoder=Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap=Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result=Wait-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $json=ConvertTo-Json -Compress -InputObject @($result.Lines | ForEach-Object {
      [pscustomobject]@{text=$_.Text;x=($_.Words | Select-Object -First 1).BoundingRect.X;y=($_.Words | Select-Object -First 1).BoundingRect.Y}
    })
    [Console]::WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json)))
  } catch { [Console]::WriteLine('error') }
  finally { if ($bitmap) {$bitmap.Dispose()}; $stream.Dispose() }
}
"""


class WindowsOCR:
    def __init__(self):
        self.out=queue.Queue()
        exe=os.path.join(os.environ["SystemRoot"],"System32","WindowsPowerShell","v1.0","powershell.exe")
        self.proc=subprocess.Popen([exe,"-NoProfile","-NonInteractive","-Command",_SCRIPT],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._reader,daemon=True).start()
        try:
            if self._line()!=b"ready":
                raise RuntimeError("Thiếu gói OCR trong Windows.")
        except Exception:
            self.close()
            raise

    def _reader(self):
        for line in self.proc.stdout:
            self.out.put(line.strip())
        self.out.put(b"")

    def _line(self):
        try:
            return self.out.get(timeout=10)
        except queue.Empty:
            raise RuntimeError("Windows OCR không phản hồi.") from None

    def read(self,img):
        import json
        self.proc.stdin.write(base64.b64encode(cv2.imencode(".png",img)[1])+b"\n")
        self.proc.stdin.flush()
        value=self._line()
        if value in (b"",b"error"):
            raise RuntimeError("Không đọc được ảnh bằng Windows OCR.")
        return json.loads(base64.b64decode(value))

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()
