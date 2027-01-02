"""Read a captured client area using the installed Windows OCR engine."""
import json
import os
from pathlib import Path
import subprocess

from core import Halt, require


SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapAlphaMode, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime]
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and
  $_.GetGenericArguments().Length -eq 1 -and $_.GetParameters().Length -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Await($operation,$type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null,@($operation))
  $task.GetAwaiter().GetResult()
}
$locale = [Windows.Globalization.Language]::new('zh-Hans-CN')
$ocr = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($locale)
if ($null -eq $ocr) { [Console]::WriteLine('{"error":"language"}'); exit }
$png = New-Object IO.MemoryStream
[Console]::OpenStandardInput().CopyTo($png)
$stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($stream)
$writer.WriteBytes($png.ToArray())
$null = Await ($writer.StoreAsync()) ([uint32])
$null = $writer.DetachStream()
$stream.Seek(0)
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$format = [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8
$alpha = [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore
$bitmap = Await ($decoder.GetSoftwareBitmapAsync($format,$alpha)) ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Await ($ocr.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$lines = @()
foreach ($line in $result.Lines) {
  $words = @()
  foreach ($word in $line.Words) {
    $r=$word.BoundingRect
    $words += @{text=$word.Text; box=@([int][Math]::Floor($r.X),[int][Math]::Floor($r.Y),
                [int][Math]::Ceiling($r.X+$r.Width),[int][Math]::Ceiling($r.Y+$r.Height))}
  }
  $lines += @{words=$words}
}
[Console]::WriteLine((@{lines=$lines} | ConvertTo-Json -Depth 7 -Compress))
"""


def read(frame,target=None,timeout=8):
    """Return OCR lines with client-relative boxes; no network or disk image."""
    powershell=Path(os.environ['SystemRoot'])/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    width,height=frame.rect[2:]
    ox,oy=0,0
    if target is not None:
        frame.pos(target)
        x,y,right,bottom=target
        pixels=b''.join(frame.rgb[(r*width+x)*3:(r*width+right)*3] for r in range(y,bottom))
        frame=type(frame)(frame.fid,(0,0,right-x,bottom-y),pixels,frame.stamp)
        ox,oy=x,y
    try:
        result=subprocess.run([str(powershell),'-NoProfile','-NonInteractive','-Command',SCRIPT],
                              input=frame.png(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        require(result.returncode==0,'Windows OCR 读取失败')
        raw=json.loads(result.stdout.decode('utf-8-sig'))
        require(raw.get('error')!='language','Windows 未安装简体中文 OCR 识别语言')
        lines=[]
        for row in raw['lines']:
            words=tuple((word['text'],tuple(v+(ox if i%2==0 else oy)
                         for i,v in enumerate(word['box']))) for word in row['words'])
            if words:
                lines.append(words)
        return lines
    except subprocess.TimeoutExpired as exc:
        raise Halt('Windows 本地文字识别超时') from exc
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise Halt('未能读取 Windows 本地 OCR 结果') from exc
