param([string]$bild, [int]$faktor = 1)
# Texterkennung mit Windows-Bordmitteln (Windows.Media.Ocr, WinRT; kein Download). Liest ein Bild (BMP/PNG) und gibt
# je Zeile {"text", "x", "y", "b", "h"} als JSON aus (Pixel im Bild). Aufgerufen von fl_mcp/windows/menue.py.
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Warte($op, [Type]$typ) { $t = $asTask.MakeGenericMethod($typ).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
$datei = Warte ([Windows.Storage.StorageFile]::GetFileFromPathAsync($bild)) ([Windows.Storage.StorageFile])
$strom = Warte ($datei.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Warte ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($strom)) ([Windows.Graphics.Imaging.BitmapDecoder])
# Kleine Schrift (FLs Titelleiste) erkennt die Texterkennung erst vergrößert; die Rahmen werden zurückgerechnet.
$tf = New-Object Windows.Graphics.Imaging.BitmapTransform
$tf.ScaledWidth = $dec.PixelWidth * $faktor; $tf.ScaledHeight = $dec.PixelHeight * $faktor
$tf.InterpolationMode = [Windows.Graphics.Imaging.BitmapInterpolationMode]::Cubic
$bmp = Warte ($dec.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
    [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied, $tf,
    [Windows.Graphics.Imaging.ExifOrientationMode]::IgnoreExifOrientation,
    [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$erg = Warte ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$zeilen = @()
foreach ($z in $erg.Lines) {
    $x0 = 1e9; $y0 = 1e9; $x1 = 0; $y1 = 0
    $woerter = @()
    foreach ($w in $z.Words) {
        $r = $w.BoundingRect
        $x0 = [Math]::Min($x0, $r.X); $y0 = [Math]::Min($y0, $r.Y)
        $x1 = [Math]::Max($x1, $r.X + $r.Width); $y1 = [Math]::Max($y1, $r.Y + $r.Height)
        $woerter += [pscustomobject]@{ text = $w.Text; x = [int]($r.X / $faktor); b = [int]($r.Width / $faktor) }
    }
    $zeilen += [pscustomobject]@{ text = $z.Text; x = [int]($x0 / $faktor); y = [int]($y0 / $faktor);
                                  b = [int](($x1 - $x0) / $faktor); h = [int](($y1 - $y0) / $faktor);
                                  woerter = @($woerter) }
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
ConvertTo-Json -InputObject @($zeilen) -Compress -Depth 5
