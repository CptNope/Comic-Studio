# Comic studio: a small web server for this PC only (http://localhost:8790/). It shows the comics in ..\
# (comics\ next to this folder) and saves hand edits to <issue>\edits.json, which comic.py applies on every build.
# Rebuilds and new takes go to the ComfyUI queue (..\..\queue) as job files, like "Make comic.bat" does.
# Close the window to stop it.
param([string]$Issue = '')
$ErrorActionPreference = 'Stop'
$here   = Split-Path -Parent $MyInvocation.MyCommand.Path
$comics = [IO.Path]::GetFullPath((Join-Path $here '..')) + '\'
$queue  = [IO.Path]::GetFullPath((Join-Path $here '..\..\queue')) + '\'
$page   = [IO.Path]::GetFullPath((Join-Path $here 'studio.html'))
$types  = @{ '.html' = 'text/html; charset=utf-8'; '.png' = 'image/png'; '.jpg' = 'image/jpeg'; '.json' = 'application/json; charset=utf-8';
             '.txt' = 'text/plain; charset=utf-8'; '.ttf' = 'font/ttf'; '.otf' = 'font/otf' }
# a fresh key each run: only the studio page this server hands out can save or queue jobs
$token  = [Guid]::NewGuid().ToString('N')
$okName = '^[A-Za-z0-9_.-]+$'
$okId   = '^(cover|p\d{1,3}_\d{1,2})$'

try { Add-Type -AssemblyName System.Drawing } catch { }

function Under([string]$root, [string]$rel) {
  # a file path inside $root, or $null if it would leave it or isn't a file type the studio reads
  if ($rel -notmatch '^[A-Za-z0-9_./ -]+\.(png|jpg|json|txt|ttf|otf)$' -or $rel.Contains('..')) { return $null }
  $f = [IO.Path]::GetFullPath((Join-Path $root $rel))
  if ($f.StartsWith($root)) { return $f } else { return $null }
}
function Json($o) { return [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $o -Depth 6 -Compress)) }

function Get-Issues {
  $list = @()
  foreach ($d in Get-ChildItem -LiteralPath $comics -Directory) {
    if ($d.Name -notmatch $okName -or $d.Name.StartsWith('_') -or -not (Test-Path -LiteralPath (Join-Path $d.FullName 'issue.yaml'))) { continue }
    $lay = Join-Path $d.FullName 'out\layout.json'
    $panels = Join-Path $d.FullName 'panels'
    $n = 0; if (Test-Path -LiteralPath $panels) { $n = @(Get-ChildItem -LiteralPath $panels -Directory | Where-Object { $_.Name -match $okId }).Count }
    $list += [ordered]@{ id = $d.Name; built = (Test-Path -LiteralPath $lay); panels = $n;
                         when = $(if (Test-Path -LiteralPath $lay) { (Get-Item -LiteralPath $lay).LastWriteTime.ToString('yyyy-MM-dd HH:mm') } else { '' }) }
  }
  return ,$list
}

function Get-Takes([string]$iss, [string]$pid_) {
  $dir = Join-Path $comics "$iss\panels\$pid_"
  if (-not (Test-Path -LiteralPath $dir)) { return ,@() }
  return ,@(Get-ChildItem -LiteralPath $dir -File -Filter 'take-*.png' | Sort-Object Name | ForEach-Object { "panels/$pid_/" + $_.Name })
}

function Get-Thumb([string]$file) {
  # a small JPEG of a take for the take strip, cached in panels\_thumbs
  $src = Get-Item -LiteralPath $file
  $tdir = Join-Path $src.Directory.Parent.FullName '_thumbs'
  $tf = Join-Path $tdir ($src.Directory.Name + '-' + $src.BaseName + '.jpg')
  if ((Test-Path -LiteralPath $tf) -and (Get-Item -LiteralPath $tf).LastWriteTime -ge $src.LastWriteTime) { return [IO.File]::ReadAllBytes($tf) }
  try {
    [void][IO.Directory]::CreateDirectory($tdir)
    $img = [Drawing.Image]::FromFile($file)
    $k = [Math]::Min(1.0, 420.0 / [Math]::Max($img.Width, $img.Height))
    $bmp = New-Object Drawing.Bitmap ([int]($img.Width * $k)), ([int]($img.Height * $k))
    $g = [Drawing.Graphics]::FromImage($bmp); $g.InterpolationMode = 'HighQualityBicubic'
    $g.DrawImage($img, 0, 0, $bmp.Width, $bmp.Height); $g.Dispose(); $img.Dispose()
    $bmp.Save($tf, [Drawing.Imaging.ImageFormat]::Jpeg); $bmp.Dispose()
    return [IO.File]::ReadAllBytes($tf)
  } catch { return [IO.File]::ReadAllBytes($file) }
}

function Get-Status([string]$iss) {
  # the studio's queue jobs for this issue, newest first: waiting, running, done or failed, with the log's last lines
  $out = @()
  if (-not (Test-Path -LiteralPath $queue)) { return ,$out }
  $jobs = Get-ChildItem -LiteralPath $queue -File | Where-Object { $_.Name -like "studio-$iss-*" -and $_.Name -match '\.(job\.json|running|done|failed)$' } |
          Sort-Object LastWriteTime -Descending | Select-Object -First 8
  foreach ($j in $jobs) {
    $name = $j.Name -replace '\.(job\.json|running|done|failed)$', ''
    $state = switch -regex ($j.Name) { '\.job\.json$' { 'waiting' } '\.running$' { 'running' } '\.done$' { 'done' } default { 'failed' } }
    $log = Join-Path $queue "$name.log"; $tail = @()
    if (Test-Path -LiteralPath $log) { $tail = @(Get-Content -LiteralPath $log -Tail 4 -ErrorAction SilentlyContinue) }
    $out += [ordered]@{ name = $name; state = $state; when = $j.LastWriteTime.ToString('HH:mm:ss'); log = $tail }
  }
  return ,$out
}

function Add-Job([string]$iss, [string]$what, [string[]]$ids) {
  [void][IO.Directory]::CreateDirectory($queue)
  $o = [ordered]@{ cmd = 'pipeline'; config = "comics/$iss/issue.yaml" }
  if ($what -eq 'build') { $o.only = @('build') }
  elseif ($what -eq 'take') { $o.only = @($ids); $o.skip_finalize = $true }
  else { return $null }
  $name = "studio-$iss-$what-" + (Get-Date -Format 'yyyyMMdd-HHmmss')
  $json = $o | ConvertTo-Json -Compress
  [IO.File]::WriteAllText((Join-Path $queue "$name.job.json"), $json, (New-Object Text.UTF8Encoding $false))
  return $name
}

$listener = $null; $port = 0
foreach ($p in 8790..8799) {
  try { $l = New-Object Net.HttpListener; $l.Prefixes.Add("http://localhost:$p/"); $l.Start(); $listener = $l; $port = $p; break } catch { }
}
if (-not $listener) { Write-Host 'Could not open a local port (8790-8799). Is the studio already running?'; exit 1 }
$url = "http://localhost:$port/"
Write-Host ''
Write-Host "  Comic studio is running at $url"
Write-Host "  Comics: $comics"
Write-Host '  Edits are saved to each issue''s edits.json. Rebuilds and new takes go to the ComfyUI queue,'
Write-Host '  so ComfyUI must be open for them. Close this window to stop the studio.'
Write-Host ''
$start = $url; if ($Issue -match $okName) { $start += "#$Issue" }
Start-Process $start

while ($listener.IsListening) {
  $ctx = $listener.GetContext(); $req = $ctx.Request; $res = $ctx.Response
  try {
    $res.AddHeader('Cache-Control', 'no-store')
    $path = [Uri]::UnescapeDataString($req.Url.AbsolutePath)
    $method = $req.HttpMethod
    $bytes = $null; $type = $types['.json']
    $parts = $path.Trim('/').Split('/')
    $authed = ($req.Headers['X-Studio-Token'] -eq $token)
    if ($path -eq '/' -or $path -eq '/studio.html') {
      $bytes = [Text.Encoding]::UTF8.GetBytes(([IO.File]::ReadAllText($page)).Replace('__STUDIO_TOKEN__', $token)); $type = $types['.html']
    }
    elseif ($path -eq '/favicon.ico') { $res.StatusCode = 204 }
    elseif ($path -eq '/issues.json') { $bytes = Json (Get-Issues) }
    elseif ($path -eq '/cast.json') {
      # the series' reference sheets (comics\_cast\sheets) and what each one shows (comics\_cast\cast.json)
      $cj = Join-Path $comics '_cast\cast.json'; $sd = Join-Path $comics '_cast\sheets'
      $cast = '{}'; if (Test-Path -LiteralPath $cj) { $cast = [IO.File]::ReadAllText($cj) }
      $sheets = @(); if (Test-Path -LiteralPath $sd) { $sheets = @(Get-ChildItem -LiteralPath $sd -File | Where-Object { $_.Extension -match '^\.(png|jpg)$' } | Sort-Object Name | ForEach-Object { $_.Name }) }
      $bytes = [Text.Encoding]::UTF8.GetBytes('{"cast":' + $cast + ',"sheets":' + (ConvertTo-Json -InputObject $sheets -Compress) + '}')
    }
    elseif ($parts[0] -eq 'cast' -and $parts.Count -eq 2) {
      $f = Under (Join-Path $comics '_cast\sheets\') $parts[1]
      if ($f -and (Test-Path -LiteralPath $f -PathType Leaf)) {
        if ($req.Url.Query -match 'thumb') { $bytes = Get-Thumb $f; $type = $types['.jpg'] }
        else { $bytes = [IO.File]::ReadAllBytes($f); $type = $types[[IO.Path]::GetExtension($f).ToLower()] }
      }
    }
    elseif ($path -eq '/bible.md') {
      $bf = Join-Path $comics '_cast\comic-bible.md'
      if (Test-Path -LiteralPath $bf) { $bytes = [IO.File]::ReadAllBytes($bf) } else { $bytes = [Text.Encoding]::UTF8.GetBytes('') }
      $type = $types['.txt']
    }
    elseif ($parts[0] -eq 'fonts' -and $parts.Count -eq 2) {
      $f = Under (Join-Path $comics 'fonts\') $parts[1]
      if ($f -and (Test-Path -LiteralPath $f -PathType Leaf)) { $bytes = [IO.File]::ReadAllBytes($f); $type = $types[[IO.Path]::GetExtension($f).ToLower()] }
    }
    elseif ($parts.Count -ge 3 -and $parts[1] -match $okName -and $parts[0] -eq 'c') {
      # /c/<issue>/<file inside the issue folder>
      $f = Under ($comics + $parts[1] + '\') ([string]::Join('/', $parts[2..($parts.Count - 1)]))
      if ($f -and (Test-Path -LiteralPath $f -PathType Leaf)) {
        if ($req.Url.Query -match 'thumb') { $bytes = Get-Thumb $f; $type = $types['.jpg'] }
        else { $bytes = [IO.File]::ReadAllBytes($f); $type = $types[[IO.Path]::GetExtension($f).ToLower()] }
      }
      elseif ($f -and $parts.Count -eq 3 -and ($parts[2] -eq 'edits.json' -or $parts[2] -eq 'faces-scores.json')) { $bytes = [Text.Encoding]::UTF8.GetBytes('{}') }
    }
    elseif ($parts[0] -eq 'takes' -and $parts.Count -eq 3 -and $parts[1] -match $okName -and $parts[2] -match $okId) {
      $bytes = Json (Get-Takes $parts[1] $parts[2])
    }
    elseif ($parts[0] -eq 'status' -and $parts.Count -eq 2 -and $parts[1] -match $okName) { $bytes = Json (Get-Status $parts[1]) }
    elseif ($parts[0] -eq 'save' -and $parts.Count -eq 2 -and $parts[1] -match $okName -and $method -eq 'PUT') {
      $dir = $comics + $parts[1] + '\'
      if (-not $authed -or -not (Test-Path -LiteralPath (Join-Path $dir 'issue.yaml'))) { $res.StatusCode = 403 }
      else {
        $sr = New-Object IO.StreamReader($req.InputStream, [Text.Encoding]::UTF8); $body = $sr.ReadToEnd(); $sr.Close()
        $okJson = $false; try { $null = $body | ConvertFrom-Json; $okJson = $body.TrimStart().StartsWith('{') } catch { }
        if (-not $okJson -or $body.Length -gt 4MB) { $res.StatusCode = 400 }
        else {
          $ef = Join-Path $dir 'edits.json'
          if (Test-Path -LiteralPath $ef) { Copy-Item -LiteralPath $ef -Destination (Join-Path $dir 'edits.bak.json') -Force }
          [IO.File]::WriteAllText($ef, $body, (New-Object Text.UTF8Encoding $false))
          $bytes = Json ([ordered]@{ saved = $true; when = (Get-Date -Format 'HH:mm:ss') })
        }
      }
    }
    elseif ($parts[0] -eq 'queue' -and $parts.Count -eq 3 -and $parts[1] -match $okName -and $method -eq 'POST') {
      # /queue/<issue>/build  or  /queue/<issue>/take?ids=p02_1,p03_4
      $ids = @(); $q = $req.QueryString['ids']; if ($q) { $ids = @($q.Split(',') | Where-Object { $_ -match $okId }) }
      if (-not $authed -or -not (Test-Path -LiteralPath (Join-Path ($comics + $parts[1]) 'issue.yaml'))) { $res.StatusCode = 403 }
      elseif ($parts[2] -eq 'take' -and $ids.Count -eq 0) { $res.StatusCode = 400 }
      else {
        $name = Add-Job $parts[1] $parts[2] $ids
        if ($name) { $bytes = Json ([ordered]@{ queued = $name }) } else { $res.StatusCode = 400 }
      }
    }
    if ($res.StatusCode -ne 200) { }
    elseif ($bytes) { $res.ContentType = $type; $res.ContentLength64 = $bytes.Length; $res.OutputStream.Write($bytes, 0, $bytes.Length) }
    else { $res.StatusCode = 404 }
  } catch { try { $res.StatusCode = 500 } catch { } ; Write-Host ('  ! ' + $_.Exception.Message) }
  finally { try { $res.Close() } catch { } }
}
