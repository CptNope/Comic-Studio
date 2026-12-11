# Comic studio: a small web server for this PC only (http://localhost:8790/). It shows the comics in ..\
# (comics\ next to this folder) and saves hand edits to <issue>\edits.json, which comic.py applies on every build.
# Rebuilds, new takes and new reference sheets go to the ComfyUI queue (..\..\queue) as job files.
# Projects: comics\ itself ("_") and every series folder comics\<name>\ with a project.yaml or a _cast folder.
# Issues of a series folder are called <project>~<issue> in the studio's addresses.
# Same endpoints as serve.py. Close the window to stop it.
param([string]$Issue = '')
$ErrorActionPreference = 'Stop'
$here   = Split-Path -Parent $MyInvocation.MyCommand.Path
$comics = [IO.Path]::GetFullPath((Join-Path $here '..')) + '\'
$root   = [IO.Path]::GetFullPath((Join-Path $here '..\..')) + '\'
$queue  = [IO.Path]::GetFullPath((Join-Path $here '..\..\queue')) + '\'
$page   = [IO.Path]::GetFullPath((Join-Path $here 'studio.html'))
$types  = @{ '.html' = 'text/html; charset=utf-8'; '.png' = 'image/png'; '.jpg' = 'image/jpeg'; '.jpeg' = 'image/jpeg'; '.json' = 'application/json; charset=utf-8';
             '.txt' = 'text/plain; charset=utf-8'; '.ttf' = 'font/ttf'; '.otf' = 'font/otf' }
# a fresh key each run: only the studio page this server hands out can save or queue jobs
$token   = [Guid]::NewGuid().ToString('N')
$okName  = '^[A-Za-z0-9_.-]+$'
$okIssue = '^([A-Za-z0-9_.-]+~)?[A-Za-z0-9_.-]+$'
$okSheet = '^[A-Za-z0-9_-]{1,60}$'
$okId    = '^(cover|p\d{1,3}_\d{1,2})$'
$kinds   = @('character', 'creature', 'prop', 'place')
$utf8    = New-Object Text.UTF8Encoding $false

try { Add-Type -AssemblyName System.Drawing } catch { }

function Under([string]$base, [string]$rel) {
  # a file path inside $base, or $null if it would leave it or isn't a file type the studio reads
  if ($rel -notmatch '^[A-Za-z0-9_./ -]+\.(png|jpg|jpeg|json|txt|ttf|otf)$' -or $rel.Contains('..')) { return $null }
  if (-not $base.EndsWith('\')) { $base += '\' }
  $f = [IO.Path]::GetFullPath((Join-Path $base $rel))
  if ($f.StartsWith($base)) { return $f } else { return $null }
}
function Json($o) { return [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $o -Depth 8 -Compress)) }
function Read-Json([string]$f) {
  if (-not (Test-Path -LiteralPath $f)) { return $null }
  try { return ([IO.File]::ReadAllText($f) | ConvertFrom-Json) } catch { return $null }
}
function Write-Text([string]$f, [string]$text) { [IO.File]::WriteAllText($f, $text, $utf8) }
function Set-Prop($obj, [string]$name, $value) {
  # (Add-Member -NotePropertyName refuses names like "1" that look like a member type)
  $p = $obj.PSObject.Properties[$name]
  if ($p) { $p.Value = $value } else { $obj.PSObject.Properties.Add((New-Object Management.Automation.PSNoteProperty($name, $value))) }
}

# ---------------------------------------------------------------- projects
function Test-Project([string]$dir) {
  return (-not (Test-Path -LiteralPath (Join-Path $dir 'issue.yaml'))) -and
         ((Test-Path -LiteralPath (Join-Path $dir 'project.yaml')) -or (Test-Path -LiteralPath (Join-Path $dir '_cast') -PathType Container))
}
function Project-Dir([string]$pid_) {
  if ($pid_ -eq '_') { return $comics }
  if ($pid_ -notmatch $okName -or $pid_.StartsWith('_') -or $pid_ -eq 'studio' -or $pid_ -eq 'fonts') { return $null }
  $d = $comics + $pid_ + '\'
  if ((Test-Path -LiteralPath $d -PathType Container) -and (Test-Project $d)) { return $d }
  return $null
}
function Issue-Dir([string]$iid) {
  if ($iid -notmatch $okIssue) { return $null }
  if ($iid.Contains('~')) { $pp = $iid.Split('~', 2); $base = Project-Dir $pp[0]; $name = $pp[1] }
  else { $base = $comics; $name = $iid }
  if (-not $base) { return $null }
  $d = $base + $name + '\'
  if (Test-Path -LiteralPath (Join-Path $d 'issue.yaml')) { return $d }
  return $null
}
function Project-Name([string]$pid_, [string]$dir) {
  $n = Yaml-Line (Join-Path $dir 'project.yaml') 'name'
  if ($n) { return $n }
  if ($pid_ -eq '_') { return 'Main' }
  return (Get-Culture).TextInfo.ToTitleCase($pid_.Replace('-', ' '))
}
function Get-IssuesIn([string]$pid_) {
  $dir = Project-Dir $pid_
  $list = @()
  foreach ($d in Get-ChildItem -LiteralPath $dir -Directory | Sort-Object Name) {
    if ($d.Name -notmatch $okName -or $d.Name.StartsWith('_') -or -not (Test-Path -LiteralPath (Join-Path $d.FullName 'issue.yaml'))) { continue }
    $lay = Join-Path $d.FullName 'out\layout.json'
    $panels = Join-Path $d.FullName 'panels'
    $n = 0; if (Test-Path -LiteralPath $panels) { $n = @(Get-ChildItem -LiteralPath $panels -Directory | Where-Object { $_.Name -match $okId }).Count }
    $iid = $d.Name; if ($pid_ -ne '_') { $iid = "$pid_~" + $d.Name }
    $list += [ordered]@{ id = $iid; name = $d.Name; project = $pid_; built = (Test-Path -LiteralPath $lay); panels = $n;
                         when = $(if (Test-Path -LiteralPath $lay) { (Get-Item -LiteralPath $lay).LastWriteTime.ToString('yyyy-MM-dd HH:mm') } else { '' }) }
  }
  return ,$list
}
function Yaml-Line([string]$f, [string]$key) {
  # a top-level "key: value" line of a YAML file, unquoted (enough for name and style)
  if (-not (Test-Path -LiteralPath $f)) { return '' }
  foreach ($line in [IO.File]::ReadAllLines($f)) {
    if ($line -match ('^' + $key + ':\s*(.+?)\s*$')) {
      $v = $Matches[1]
      if ($v.StartsWith('"')) { try { return [string]($v | ConvertFrom-Json) } catch { return $v.Trim('"') } }
      return $v.Trim("'")
    }
  }
  return ''
}
function Project-Style([string]$pid_) {
  $dir = Project-Dir $pid_
  $s = Yaml-Line (Join-Path $dir 'project.yaml') 'style'
  if ($s) { return $s }
  foreach ($f in (Get-ChildItem -LiteralPath $dir -Directory | ForEach-Object { Join-Path $_.FullName 'issue.yaml' } | Where-Object { Test-Path -LiteralPath $_ } |
                  Sort-Object { (Get-Item -LiteralPath $_).LastWriteTime } -Descending)) {
    $s = Yaml-Line $f 'style'; if ($s) { return $s }
  }
  return ''
}
function Q([string]$s) { return (ConvertTo-Json -InputObject $s -Compress) }
function New-Project([string]$name, [string]$style, [bool]$issue) {
  # comics\<slug>\ with project.yaml, an empty _cast\ and, if asked, issue 1 from the template
  $name = ($name -replace '\s+', ' ').Trim(); if ($name.Length -gt 60) { $name = $name.Substring(0, 60) }
  $id = ($name.ToLower() -replace '[^a-z0-9]+', '-').Trim('-'); if ($id.Length -gt 40) { $id = $id.Substring(0, 40).Trim('-') }
  if (-not $name -or -not $id -or $id -eq 'studio' -or $id -eq 'fonts' -or (Test-Path -LiteralPath ($comics + $id))) { return $null }
  $style = ($style -replace '\s+', ' ').Trim(); if ($style.Length -gt 2000) { $style = $style.Substring(0, 2000) }
  $d = $comics + $id
  [void][IO.Directory]::CreateDirectory((Join-Path $d '_cast\sheets'))
  $py = "# One comic series: its issues are the folders next to this file; its reference sheets,`n# cast.json and series bible are in _cast/. Made by the comic studio.`nname: $(Q $name)`n"
  if ($style) { $py += "style: $(Q $style)`n" }
  Write-Text (Join-Path $d 'project.yaml') $py
  Write-Text (Join-Path $d '_cast\cast.json') "{}`n"
  Write-Text (Join-Path $d '_cast\comic-bible.md') "# $name`n`nThe series bible: what the story is, who is in it, where it happens and how it looks.`nThe studio shows this under Bible.`n`n## The series`n`n## Cast`n`n## Places`n`n## Look`n"
  $tpl = Join-Path $comics '_template\issue.yaml'
  if ($issue -and (Test-Path -LiteralPath $tpl)) {
    $lines = foreach ($line in [IO.File]::ReadAllLines($tpl)) {
      if ($line -match '^series: ') { 'series: ' + (Q $name.ToUpper()) }
      elseif ($line -match '^  tagline: ') { '  tagline: ' + (Q "A $name story") }
      elseif ($style -and $line -match '^style: ') { 'style: ' + (Q $style) }
      else { $line }
    }
    [void][IO.Directory]::CreateDirectory((Join-Path $d "$id-01"))
    Write-Text (Join-Path $d "$id-01\issue.yaml") (($lines -join "`n") + "`n")
  }
  return $id
}
function Get-Projects {
  $ids = @('_')
  foreach ($d in Get-ChildItem -LiteralPath $comics -Directory | Sort-Object Name) { if (Project-Dir $d.Name) { $ids += $d.Name } }
  $out = @()
  foreach ($p in $ids) {
    $dir = Project-Dir $p
    $iss = Get-IssuesIn $p
    $sd = Join-Path $dir '_cast\sheets'
    $n = 0; if (Test-Path -LiteralPath $sd) { $n = @(Get-ChildItem -LiteralPath $sd -File | Where-Object { $_.Extension -match '^\.(png|jpg|jpeg)$' }).Count }
    if ($p -eq '_' -and $iss.Count -eq 0 -and $n -eq 0 -and $ids.Count -gt 1) { continue }
    $out += [ordered]@{ id = $p; name = (Project-Name $p $dir); issues = $iss; sheets = $n; style = (Project-Style $p) }
  }
  return ,$out
}

function Get-Takes([string]$idir, [string]$pid_) {
  $dir = Join-Path $idir "panels\$pid_"
  if (-not (Test-Path -LiteralPath $dir)) { return ,@() }
  return ,@(Get-ChildItem -LiteralPath $dir -File -Filter 'take-*.png' | Sort-Object Name | ForEach-Object { "panels/$pid_/" + $_.Name })
}

function Get-Thumb([string]$file) {
  # a small JPEG for the take strips, cached in a _thumbs folder next to the picture's folder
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

function Get-Status([string]$prefix) {
  # queue jobs whose names start with $prefix, newest first: waiting, running, done or failed, with the log's last lines
  $out = @()
  if (-not (Test-Path -LiteralPath $queue)) { return ,$out }
  $jobs = Get-ChildItem -LiteralPath $queue -File | Where-Object { $_.Name.StartsWith($prefix) -and $_.Name -match '\.(job\.json|running|done|failed)$' } |
          Sort-Object LastWriteTime -Descending | Select-Object -First 8
  foreach ($j in $jobs) {
    $name = $j.Name -replace '\.(job\.json|running|done|failed)$', ''
    $state = switch -regex ($j.Name) { '\.job\.json$' { 'waiting' } '\.running$' { 'running' } '\.done$' { 'done' } default { 'failed' } }
    $log = Join-Path $queue "$name.log"; $tail = @()
    # plain strings: lines from Get-Content carry PSPath and other notes that ConvertTo-Json would expand
    if (Test-Path -LiteralPath $log) { $tail = @(Get-Content -LiteralPath $log -Tail 4 -ErrorAction SilentlyContinue | ForEach-Object { [string]$_ }) }
    $out += [ordered]@{ name = [string]$name; state = [string]$state; when = $j.LastWriteTime.ToString('HH:mm:ss'); log = [string[]]$tail }
  }
  return ,$out
}

function Add-Job([string]$name, $o) {
  [void][IO.Directory]::CreateDirectory($queue)
  Write-Text (Join-Path $queue "$name.job.json") ($o | ConvertTo-Json -Compress)
  return $name
}
function Rel([string]$full) {
  # a path relative to the folder that holds comic.py, with forward slashes (for queue jobs)
  return $full.Substring($root.Length).TrimEnd('\').Replace('\', '/')
}

# ---------------------------------------------------------------- reference sheets
function Sheet-Log([string]$pdir, [string]$sid) {
  $l = Read-Json (Join-Path $pdir "_cast\sheet-takes\$sid\takes.json")
  if (-not $l) { $l = New-Object PSObject }
  return $l
}
function Save-SheetLog([string]$pdir, [string]$sid, $log) {
  $td = Join-Path $pdir "_cast\sheet-takes\$sid"
  [void][IO.Directory]::CreateDirectory($td)
  Write-Text (Join-Path $td 'takes.json') ($log | ConvertTo-Json -Depth 8)
}
function Default-Kind([string]$sid) { if ($sid.StartsWith('place_')) { return 'place' } return 'character' }
function Get-Cast([string]$pdir) {
  $cast = Read-Json (Join-Path $pdir '_cast\cast.json'); if (-not $cast) { $cast = New-Object PSObject }
  $sd = Join-Path $pdir '_cast\sheets'
  $files = @(); if (Test-Path -LiteralPath $sd) { $files = @(Get-ChildItem -LiteralPath $sd -File | Where-Object { $_.Extension -match '^\.(png|jpg|jpeg)$' } | Sort-Object Name) }
  $ids = @($cast.PSObject.Properties | ForEach-Object { $_.Name }) + @($files | ForEach-Object { $_.BaseName })
  $info = [ordered]@{}
  foreach ($sid in ($ids | Where-Object { $_ -match $okSheet } | Sort-Object -Unique)) {
    $f = $files | Where-Object { $_.BaseName -eq $sid } | Select-Object -First 1
    $log = Sheet-Log $pdir $sid
    $kind = $log.kind; if (-not $kind) { $kind = Default-Kind $sid }
    $td = Join-Path $pdir "_cast\sheet-takes\$sid"
    $n = 0; if (Test-Path -LiteralPath $td) { $n = @(Get-ChildItem -LiteralPath $td -File -Filter 'take-*.png').Count }
    $stamp = 0; if ($f) { $stamp = [int64](($f.LastWriteTimeUtc - [DateTime]'1970-01-01').TotalSeconds) }
    $info[$sid] = [ordered]@{ file = $(if ($f) { $f.Name } else { $null }); stamp = $stamp; kind = $kind; takes = $n }
  }
  return [ordered]@{ cast = $cast; sheets = @($files | ForEach-Object { $_.Name }); info = $info }
}
function Get-Sheet([string]$pdir, [string]$sid) {
  $c = Get-Cast $pdir
  $log = Sheet-Log $pdir $sid
  $td = Join-Path $pdir "_cast\sheet-takes\$sid"
  $takes = @()
  if (Test-Path -LiteralPath $td) {
    $fs = Get-ChildItem -LiteralPath $td -File -Filter 'take-*.png' | Sort-Object { [int]($_.BaseName -replace '\D', '') }
    foreach ($f in $fs) {
      $n = [int]($f.BaseName -replace '\D', '')
      $t = [ordered]@{ n = $n; file = "sheet-takes/$sid/" + $f.Name; stamp = [int64](($f.LastWriteTimeUtc - [DateTime]'1970-01-01').TotalSeconds) }
      if ($log.takes -and $log.takes.PSObject.Properties["$n"]) {
        $e = $log.takes.PSObject.Properties["$n"].Value
        foreach ($k in @('how', 'change', 'made', 'name')) { if ($e.PSObject.Properties[$k]) { $t[$k] = $e.$k } }
      }
      $takes += $t
    }
  }
  $i = $c.info[$sid]
  $kind = $log.kind; if (-not $kind) { $kind = Default-Kind $sid }
  $desc = ''; if ($c.cast.PSObject.Properties[$sid]) { $desc = $c.cast.$sid }
  return [ordered]@{ id = $sid; desc = $desc; kind = $kind;
                     file = $(if ($i -and $i.file) { 'sheets/' + $i.file } else { $null }); stamp = $(if ($i) { $i.stamp } else { 0 });
                     takes = $takes; used = $(if ($log.PSObject.Properties['used']) { $log.used } else { $null }) }
}
function Use-Take([string]$pdir, [string]$sid, [int]$n) {
  $cd = Join-Path $pdir '_cast'
  $src = Join-Path $cd ("sheet-takes\$sid\take-{0:D2}.png" -f $n)
  if (-not (Test-Path -LiteralPath $src)) { return $false }
  $sd = Join-Path $cd 'sheets'; [void][IO.Directory]::CreateDirectory($sd)
  foreach ($ext in @('.png', '.jpg', '.jpeg')) {
    $old = Join-Path $sd ($sid + $ext)
    if (Test-Path -LiteralPath $old) {
      $keep = Join-Path $cd 'sheets-old'; [void][IO.Directory]::CreateDirectory($keep)
      $stamp = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 4)
      Move-Item -LiteralPath $old -Destination (Join-Path $keep "$sid-$stamp$ext")
    }
  }
  Copy-Item -LiteralPath $src -Destination (Join-Path $sd "$sid.png")
  $log = Sheet-Log $pdir $sid; Set-Prop $log 'used' $n; Save-SheetLog $pdir $sid $log
  return $true
}
function Next-Take([string]$pdir, [string]$sid) {
  $td = Join-Path $pdir "_cast\sheet-takes\$sid"
  $used = @(); if (Test-Path -LiteralPath $td) { $used = @(Get-ChildItem -LiteralPath $td -File -Filter 'take-*.png' | ForEach-Object { [int]($_.BaseName -replace '\D', '') }) }
  $n = 1; while ($used -contains $n) { $n++ }
  return $n
}
function Read-Body($req, [int64]$limit) {
  if ($req.ContentLength64 -gt $limit) { throw 'too big' }
  $ms = New-Object IO.MemoryStream; $req.InputStream.CopyTo($ms); $b = $ms.ToArray(); $ms.Dispose()
  if ($b.Length -gt $limit) { throw 'too big' }
  return ,$b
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
Write-Host '  Edits are saved to each issue''s edits.json. Rebuilds, new takes and new sheets go to the ComfyUI'
Write-Host '  queue, so ComfyUI must be open for them. Close this window to stop the studio.'
Write-Host ''
$start = $url; if ($Issue -match $okIssue) { $start += "#$Issue" }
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
    elseif ($path -eq '/projects.json') { $bytes = Json (Get-Projects) }
    elseif ($path -eq '/projects' -and $method -eq 'POST') {
      # {"name", "style", "issue": true}: a new comic series
      if (-not $authed) { $res.StatusCode = 403 }
      else {
        $r2 = [Text.Encoding]::UTF8.GetString((Read-Body $req 1MB)) | ConvertFrom-Json
        $id = New-Project ([string]$r2.name) ([string]$r2.style) ([bool]$r2.issue)
        if ($id) { $bytes = Json ([ordered]@{ id = $id }) }
        else { $res.StatusCode = 409; $bytes = Json ([ordered]@{ error = 'That name is empty or already used.' }) }
      }
    }
    elseif ($path -eq '/issues.json') { $all = @(); foreach ($p in (Get-Projects)) { $all += $p.issues }; $bytes = Json $all }
    elseif ($parts[0] -eq 'p' -and $parts.Count -ge 3 -and (Project-Dir $parts[1])) {
      # /p/<project>/...: a project's reference sheets, bible and sheet jobs
      $pid_ = $parts[1]; $pdir = Project-Dir $pid_; $what = $parts[2]; $cd = Join-Path $pdir '_cast'
      $sid = $(if ($parts.Count -eq 4 -and $parts[3] -match $okSheet) { $parts[3] } else { $null })
      if ($method -eq 'GET' -and $what -eq 'cast.json' -and $parts.Count -eq 3) { $bytes = Json (Get-Cast $pdir) }
      elseif ($method -eq 'GET' -and $what -eq 'bible.md' -and $parts.Count -eq 3) {
        $bf = Join-Path $cd 'comic-bible.md'
        if (Test-Path -LiteralPath $bf) { $bytes = [IO.File]::ReadAllBytes($bf) } else { $bytes = [Text.Encoding]::UTF8.GetBytes(' ') }
        $type = $types['.txt']
      }
      elseif ($method -eq 'GET' -and $what -eq 'f' -and $parts.Count -ge 4) {
        $f = Under $cd ([string]::Join('/', $parts[3..($parts.Count - 1)]))
        if ($f -and (Test-Path -LiteralPath $f -PathType Leaf)) {
          if ($req.Url.Query -match 'thumb') { $bytes = Get-Thumb $f; $type = $types['.jpg'] }
          else { $bytes = [IO.File]::ReadAllBytes($f); $type = $types[[IO.Path]::GetExtension($f).ToLower()] }
        }
      }
      elseif ($method -eq 'GET' -and $what -eq 'sheet' -and $sid) { $bytes = Json (Get-Sheet $pdir $sid) }
      elseif ($method -eq 'GET' -and $what -eq 'status' -and $parts.Count -eq 3) { $bytes = Json (Get-Status "studio-sheet-$pid_-") }
      elseif (-not $sid -or -not $authed) { $res.StatusCode = 403 }
      elseif ($method -eq 'PUT' -and $what -eq 'cast') {
        # {"desc": "...", "kind": "character"}: a sheet's description (cast.json) and kind
        $req2 = [Text.Encoding]::UTF8.GetString((Read-Body $req 1MB)) | ConvertFrom-Json
        [void][IO.Directory]::CreateDirectory($cd)
        if ($req2.PSObject.Properties['desc']) {
          $cj = Join-Path $cd 'cast.json'
          $cast = Read-Json $cj; if (-not $cast) { $cast = New-Object PSObject }
          Set-Prop $cast $sid (([string]$req2.desc) -replace '\s+', ' ').Trim()
          if (Test-Path -LiteralPath $cj) { Copy-Item -LiteralPath $cj -Destination (Join-Path $cd 'cast.bak.json') -Force }
          Write-Text $cj ($cast | ConvertTo-Json -Depth 4)
        }
        if ($kinds -contains $req2.kind) { $log = Sheet-Log $pdir $sid; Set-Prop $log 'kind' $req2.kind; Save-SheetLog $pdir $sid $log }
        $bytes = Json (Get-Sheet $pdir $sid)
      }
      elseif ($method -eq 'PUT' -and $what -eq 'upload') {
        # a picture of your own: kept as a new version and made the sheet right away
        $raw = Read-Body $req 40MB
        $ms = New-Object IO.MemoryStream (,$raw)
        $img = $null; try { $img = [Drawing.Image]::FromStream($ms) } catch { }
        if (-not $img) { $res.StatusCode = 400 }
        else {
          $n = Next-Take $pdir $sid
          $td = Join-Path $cd "sheet-takes\$sid"; [void][IO.Directory]::CreateDirectory($td)
          $img.Save((Join-Path $td ('take-{0:D2}.png' -f $n)), [Drawing.Imaging.ImageFormat]::Png); $img.Dispose(); $ms.Dispose()
          $log = Sheet-Log $pdir $sid
          if (-not $log.PSObject.Properties['takes']) { Set-Prop $log 'takes' (New-Object PSObject) }
          $fname = [Uri]::UnescapeDataString([string]$req.Headers['X-File-Name']); if ($fname.Length -gt 80) { $fname = $fname.Substring(0, 80) }
          Set-Prop $log.takes "$n" ([ordered]@{ how = 'uploaded'; name = $fname; made = (Get-Date -Format 'yyyy-MM-dd HH:mm') })
          Save-SheetLog $pdir $sid $log
          [void](Use-Take $pdir $sid $n)
          $bytes = Json (Get-Sheet $pdir $sid)
        }
      }
      elseif ($method -eq 'POST' -and $what -eq 'use') {
        $n = $req.QueryString['take']
        if ($n -match '^\d+$' -and (Use-Take $pdir $sid ([int]$n))) { $bytes = Json (Get-Sheet $pdir $sid) } else { $res.StatusCode = 400 }
      }
      elseif ($method -eq 'POST' -and $what -eq 'paint') {
        # {"mode": "paint"|"edit", "text": "...", "takes": 3, "kind": "...", "from": "current"|n|"sheet:<id>"}: queue new versions
        $r2 = [Text.Encoding]::UTF8.GetString((Read-Body $req 1MB)) | ConvertFrom-Json
        $mode = 'paint'; if ($r2.mode -eq 'edit') { $mode = 'edit' }
        $text = (([string]$r2.text) -replace '\s+', ' ').Trim(); if ($text.Length -gt 1500) { $text = $text.Substring(0, 1500) }
        $other = ''; if (([string]$r2.from) -match '^sheet:([A-Za-z0-9_-]{1,60})$') { $other = $Matches[1] }
        if ($mode -eq 'edit' -and -not $text -and -not $other) { $res.StatusCode = 400 }
        else {
          $nt = 1; try { $nt = [Math]::Max(1, [Math]::Min(6, [int]$r2.takes)) } catch { }
          $item = [ordered]@{ id = $sid; mode = $mode; text = $text; takes = $nt }
          if ($kinds -contains $r2.kind) { $item.kind = $r2.kind }
          if ($mode -eq 'edit' -and ([string]$r2.from) -match '^\d+$') { $item.from = [int]$r2.from }
          if ($mode -eq 'edit' -and $other) { $item.from_sheet = $other }
          $name = "studio-sheet-$pid_-$sid-$mode-" + (Get-Date -Format 'yyyyMMdd-HHmmss')
          $jd = Join-Path $cd 'jobs'; [void][IO.Directory]::CreateDirectory($jd)
          $prel = Rel $pdir
          Write-Text (Join-Path $jd "$name.sheets.json") (ConvertTo-Json -InputObject ([ordered]@{ project = $prel; items = @($item) }) -Depth 5)
          $bytes = Json ([ordered]@{ queued = (Add-Job $name ([ordered]@{ cmd = 'pipeline'; config = "$prel/_cast/jobs/$name.sheets.json" })) })
        }
      }
      else { $res.StatusCode = 404 }
    }
    elseif ($parts[0] -eq 'fonts' -and $parts.Count -eq 2) {
      $f = Under (Join-Path $comics 'fonts\') $parts[1]
      if ($f -and (Test-Path -LiteralPath $f -PathType Leaf)) { $bytes = [IO.File]::ReadAllBytes($f); $type = $types[[IO.Path]::GetExtension($f).ToLower()] }
    }
    elseif ($parts.Count -ge 3 -and $parts[0] -eq 'c' -and (Issue-Dir $parts[1])) {
      # /c/<issue>/<file inside the issue folder>
      $f = Under (Issue-Dir $parts[1]) ([string]::Join('/', $parts[2..($parts.Count - 1)]))
      if ($f -and (Test-Path -LiteralPath $f -PathType Leaf)) {
        if ($req.Url.Query -match 'thumb') { $bytes = Get-Thumb $f; $type = $types['.jpg'] }
        else { $bytes = [IO.File]::ReadAllBytes($f); $type = $types[[IO.Path]::GetExtension($f).ToLower()] }
      }
      elseif ($f -and $parts.Count -eq 3 -and @('edits.json', 'faces-scores.json', 'takes-source.json') -contains $parts[2]) { $bytes = [Text.Encoding]::UTF8.GetBytes('{}') }
    }
    elseif ($parts[0] -eq 'takes' -and $parts.Count -eq 3 -and (Issue-Dir $parts[1]) -and $parts[2] -match $okId) {
      $bytes = Json (Get-Takes (Issue-Dir $parts[1]) $parts[2])
    }
    elseif ($parts[0] -eq 'status' -and $parts.Count -eq 2 -and $parts[1] -match $okIssue) { $bytes = Json (Get-Status "studio-$($parts[1])-") }
    elseif ($parts[0] -eq 'save' -and $parts.Count -eq 2 -and $method -eq 'PUT') {
      $dir = Issue-Dir $parts[1]
      if (-not $authed -or -not $dir) { $res.StatusCode = 403 }
      else {
        $sr = New-Object IO.StreamReader($req.InputStream, [Text.Encoding]::UTF8); $body = $sr.ReadToEnd(); $sr.Close()
        $okJson = $false; try { $null = $body | ConvertFrom-Json; $okJson = $body.TrimStart().StartsWith('{') } catch { }
        if (-not $okJson -or $body.Length -gt 4MB) { $res.StatusCode = 400 }
        else {
          $ef = Join-Path $dir 'edits.json'
          if (Test-Path -LiteralPath $ef) { Copy-Item -LiteralPath $ef -Destination (Join-Path $dir 'edits.bak.json') -Force }
          Write-Text $ef $body
          $bytes = Json ([ordered]@{ saved = $true; when = (Get-Date -Format 'HH:mm:ss') })
        }
      }
    }
    elseif ($parts[0] -eq 'queue' -and $parts.Count -eq 3 -and $method -eq 'POST') {
      # /queue/<issue>/build  or  /queue/<issue>/take?ids=p02_1,p03_4
      $dir = Issue-Dir $parts[1]
      $ids = @(); $q = $req.QueryString['ids']; if ($q) { $ids = @($q.Split(',') | Where-Object { $_ -match $okId }) }
      if (-not $authed -or -not $dir) { $res.StatusCode = 403 }
      elseif (($parts[2] -eq 'take' -and $ids.Count -eq 0) -or @('take', 'build') -notcontains $parts[2]) { $res.StatusCode = 400 }
      else {
        $o = [ordered]@{ cmd = 'pipeline'; config = (Rel $dir) + '/issue.yaml' }
        if ($parts[2] -eq 'build') { $o.only = @('build') } else { $o.only = @($ids); $o.skip_finalize = $true }
        $name = "studio-$($parts[1])-$($parts[2])-" + (Get-Date -Format 'yyyyMMdd-HHmmss')
        $bytes = Json ([ordered]@{ queued = (Add-Job $name $o) })
      }
    }
    if ($bytes) { $res.ContentType = $type; $res.ContentLength64 = $bytes.Length; $res.OutputStream.Write($bytes, 0, $bytes.Length) }
    elseif ($res.StatusCode -eq 200) { $res.StatusCode = 404 }
  } catch { try { $res.StatusCode = 500 } catch { } ; Write-Host ('  ! ' + $req.HttpMethod + ' ' + $req.Url.PathAndQuery + ': ' + $_.Exception.Message + ' (line ' + $_.InvocationInfo.ScriptLineNumber + ')') }
  finally { try { $res.Close() } catch { } }
}
