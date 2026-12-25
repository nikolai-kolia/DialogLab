#requires -Version 5.1
<#
Локальный стенд DialogLab. Никаких публичных портов, чтения QC или сброса томов.
LinuxTest нужен только автоматической проверке этого же сценария в Linux.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('start','stop','backup','diagnose','access')]
    [string]$Action,
    [switch]$NoBrowser,
    [switch]$NoInvite,
    [switch]$LinuxTest
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$base = [System.IO.Path]::GetFullPath($PSScriptRoot)
$onWindows = ($env:OS -eq 'Windows_NT')
$root = if ($onWindows) { Join-Path $env:LOCALAPPDATA 'DialogLab\LocalTest' } else { Join-Path $base 'private' }
$hash = [System.Security.Cryptography.SHA256]::Create()
try {
    $id = [BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($base.ToLowerInvariant()))).Replace('-','').Substring(0,12).ToLowerInvariant()
} finally { $hash.Dispose() }
$project = "dl-s2tech-$id"
$work = Join-Path $root $project
$origin = 'http://127.0.0.1:8789'
$stamp = [datetime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,6)
$report = [ordered]@{
    schema = 'dialoglab-tech-diagnostic-1'
    utc = [DateTime]::UtcNow.ToString('o')
    action = $Action
    platform = if ($onWindows) { 'Windows' } else { 'LinuxTest' }
    powershell = $PSVersionTable.PSVersion.ToString()
    desktopPresent = $false
    docker = $false
    engine = ''
    compose = ''
    port = 'unknown'
    config = $false
    distribution = 'repository'
    running = $false
    ready = $false
    fixture = $false
    backupChecked = $false
    phase = 'directory'
    ok = $false
}
$script:dockerExe = ''
$script:prefix = @()
$script:compose = @()
$script:guide = 'Проверьте доступ на запись в личную папку диагностики.'
$script:container = ''
function Set-DialogStep([string]$Phase,[string]$Tip) {
    $report.phase = $Phase
    $script:guide = $Tip
}
function Require-DialogCheck([bool]$Condition) {
    if (-not $Condition) { throw 'safety-check' }
}
function Invoke-DialogDocker {
    param([string[]]$Arguments,[switch]$Soft)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $lead = $script:prefix
        $lines = @(& $script:dockerExe @lead @Arguments 2>$null)
        $result = $LASTEXITCODE
    } finally { $ErrorActionPreference = $prev }
    if ($result -ne 0) {
        if ($Soft) { return '' }
        throw 'docker-failed'
    }
    return (($lines -join "`n").Trim())
}
function Invoke-DialogCompose([string[]]$Arguments) {
    return Invoke-DialogDocker -Arguments ($script:compose + $Arguments)
}
function Save-DialogDiagnostic {
    $path = Join-Path $work ("diagnose-" + $stamp + '.json')
    $report | ConvertTo-Json -Depth 4 | Out-File -LiteralPath $path -Encoding utf8 -NoClobber
    Write-Host "Диагностика сохранена в $path"
}
function Get-DialogVersion([string]$Version) {
    if ($Version -match '^v?(\d+\.\d+\.\d+)') { return [version]$Matches[1] }
    throw 'version'
}
function Test-DialogPort {
    $socket = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,8789)
    try {
        $socket.Server.ExclusiveAddressUse = $true
        $socket.Start()
        return $true
    } catch { return $false }
    finally { $socket.Stop() }
}
function Test-DialogReady {
    try {
        $request = [System.Net.WebRequest]::Create("$origin/api/health")
        $request.Proxy = $null
        $request.Timeout = 2000
        $request.AllowAutoRedirect = $false
        $response = $request.GetResponse()
        try {
            $reader = [System.IO.StreamReader]::new($response.GetResponseStream())
            try { $obj = $reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() }
            return ($obj.service -eq 'dialoglab-portal' -and $obj.ready -eq $true -and $obj.technical -eq $true)
        } finally { $response.Dispose() }
    } catch { return $false }
}
function Test-DialogDistribution {
    $sums = Join-Path $base 'SHA256SUMS.txt'
    if (-not ((Test-Path -LiteralPath (Join-Path $base 'runtime')) -or
              (Test-Path -LiteralPath (Join-Path $base 'SOURCE.json')) -or
              (Test-Path -LiteralPath $sums))) { return }
    $report.distribution = 'unverified'
    Set-DialogStep 'integrity' 'Состав распакованного архива изменился. Сохраните имеющиеся материалы. Сверьте исходный ZIP и распакуйте в новую папку.'
    $index = @{}
    foreach ($line in (Get-Content -LiteralPath $sums -Encoding ASCII)) {
        Require-DialogCheck ($line -cmatch '^([0-9a-f]{64})  ((?:runtime/(?:portal/(?:static/)?)?)?[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)$')
        $expected = $Matches[1]
        $rel = $Matches[2]
        Require-DialogCheck (-not $index.ContainsKey($rel))
        $index[$rel] = $expected
        $candidate = $base
        foreach ($part in $rel.Split('/')) {
            $candidate = Join-Path $candidate $part
            $item = Get-Item -LiteralPath $candidate -Force
            Require-DialogCheck (-not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))
        }
        Require-DialogCheck ((Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash.ToLowerInvariant() -ceq $expected)
    }
    Require-DialogCheck ($index.Count -eq 30 -and $index.ContainsKey('local.ps1') -and $index.ContainsKey('runtime/portal/compose.technical.yaml') -and $index.ContainsKey('SOURCE.json'))
    $report.distribution = 'verified'
}
function Initialize-DialogEngine {
    Set-DialogStep 'desktop' 'Нужен Docker Desktop с Linux-контейнерами и локальным контекстом desktop-linux или default. Проверьте Docker Desktop вручную.'
    if ($onWindows) {
        Require-DialogCheck (-not $LinuxTest)
        $places = @((Join-Path $env:ProgramFiles 'Docker\Docker'), (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop'))
        $location = $places | Where-Object { Test-Path -LiteralPath (Join-Path $_ 'Docker Desktop.exe') -PathType Leaf } | Select-Object -First 1
        Require-DialogCheck ([bool]$location)
        $report.desktopPresent = $true
        $script:dockerExe = Join-Path $location 'resources\bin\docker.exe'
        Require-DialogCheck (Test-Path -LiteralPath $script:dockerExe -PathType Leaf)
        Require-DialogCheck (-not $env:DOCKER_HOST -and -not $env:DOCKER_TLS_VERIFY -and -not $env:DOCKER_CERT_PATH)
        $context = Invoke-DialogDocker -Arguments @('context','show')
        Require-DialogCheck ($context -in @('desktop-linux','default'))
        $script:prefix = @('--context',$context)
        $info = (Invoke-DialogDocker -Arguments @('context','inspect',$context)) | ConvertFrom-Json
        $endpoint = @($info)[0].Endpoints.docker.Host
        Require-DialogCheck ($endpoint -in @('npipe:////./pipe/dockerDesktopLinuxEngine','npipe:////./pipe/docker_engine'))
    } else {
        Require-DialogCheck ($LinuxTest -and $NoBrowser)
        $script:dockerExe = (Get-Command docker -CommandType Application | Select-Object -First 1).Source
        $script:prefix = @('--host=unix:///var/run/docker.sock')
    }
    $report.docker = $true
    Set-DialogStep 'engine' 'Проверьте доступность Docker Engine 28+ в режиме Linux. Если Desktop запускается впервые, откройте его и дождитесь готовности.'
    $engineArgs = @('version','--format','{{.Server.Version}}/{{.Server.Os}}')
    $engine = Invoke-DialogDocker -Arguments $engineArgs -Soft
    if (-not $engine -and $onWindows -and $Action -eq 'start') {
        Write-Host 'Ожидаю запуска Docker Desktop. Первичная настройка выполняется отдельно.'
        Start-Process -FilePath (Join-Path $location 'Docker Desktop.exe')
        $end = [DateTime]::UtcNow.AddSeconds(150)
        do {
            Start-Sleep -Seconds 3
            $engine = Invoke-DialogDocker -Arguments $engineArgs -Soft
        } until ($engine -or [DateTime]::UtcNow -gt $end)
    }
    Require-DialogCheck ($engine -match '/linux$')
    $engineVersion = Get-DialogVersion ($engine.Split('/')[0])
    $report.engine = $engineVersion.ToString()
    Require-DialogCheck ($engineVersion -ge [version]'28.0.0')
    Set-DialogStep 'compose' 'Нужен Docker Compose v2.24.4 или новее из Docker Desktop.'
    $cv = Get-DialogVersion (Invoke-DialogDocker -Arguments @('compose','version','--short'))
    $report.compose = $cv.ToString()
    Require-DialogCheck ($cv -ge [version]'2.24.4')
}
function Test-DialogCompose {
    Set-DialogStep 'configuration' 'Остановлено из-за несовместимой конфигурации. Извлеките проверенный комплект в отдельную новую папку.'
    $folder = Join-Path $base 'runtime/portal'
    if (-not (Test-Path -LiteralPath $folder -PathType Container)) { $folder = Split-Path $base -Parent }
    $file = Join-Path $folder 'compose.technical.yaml'
    $empty = Join-Path $base 'empty.env'
    Require-DialogCheck ((Test-Path -LiteralPath $file -PathType Leaf) -and (Test-Path -LiteralPath $empty -PathType Leaf))
    $script:compose = @('compose','--project-name',$project,'--env-file',$empty,'--file',$file)
    $cfg = (Invoke-DialogCompose @('config','--format','json')) | ConvertFrom-Json
    $app = $cfg.services.app
    Require-DialogCheck ($cfg.name -eq $project -and @($cfg.services.PSObject.Properties).Count -eq 1)
    Require-DialogCheck ($app.environment.PORTAL_FIXTURE -eq '1' -and $app.environment.PORTAL_DEPLOYMENT -eq 'local' -and $app.environment.PORTAL_SITE -eq 'windows-tech-v1' -and $app.environment.PORTAL_ORIGIN -eq $origin)
    Require-DialogCheck ($app.read_only -and $app.restart -eq 'no' -and $app.labels.'org.dialoglab.mode' -eq 'windows-tech-v1')
    Require-DialogCheck ($app.ports.Count -eq 1 -and $app.ports[0].host_ip -eq '127.0.0.1' -and $app.ports[0].published -eq '8789' -and $app.ports[0].target -eq 8780)
    Require-DialogCheck ($app.volumes.Count -eq 2 -and @($cfg.volumes.PSObject.Properties).Count -eq 2)
    Require-DialogCheck ($app.build.dockerfile.Replace('\','/') -eq 'portal/Dockerfile')
    Require-DialogCheck ([IO.Path]::GetFullPath($app.build.context) -eq [IO.Path]::GetFullPath((Split-Path $folder -Parent)))
    foreach ($volume in $app.volumes) {
        $name = $volume.source
        Require-DialogCheck ($volume.type -eq 'volume' -and $name -in @('technical','transfer') -and $cfg.volumes.$name.name -eq "${project}_$name")
        Require-DialogCheck ($volume.target -eq $(if ($name -eq 'technical') { '/srv/dialoglab' } else { '/srv/transfer' }))
    }
    $report.config = $true
}

function Test-DialogOwnership {
    Set-DialogStep 'ownership' 'Обнаружен другой проект, контейнер или том. Не меняйте существующие данные. Для нового стенда используйте отдельную папку.'
    $ids = Invoke-DialogDocker -Arguments @('ps','-a','--no-trunc','-q','--filter',"label=com.docker.compose.project=$project")
    $script:container = ''
    $report.running = $false
    if ($ids) {
        Require-DialogCheck ($ids -match '^[0-9a-f]{64}$')
        $details = (Invoke-DialogDocker -Arguments @('inspect',$ids)) | ConvertFrom-Json
        $c = @($details)[0]
        Require-DialogCheck ($c.Config.Labels.'org.dialoglab.mode' -eq 'windows-tech-v1' -and $c.Config.Labels.'com.docker.compose.service' -eq 'app')
        Require-DialogCheck ($c.Config.Env -contains 'PORTAL_FIXTURE=1' -and $c.Config.Env -contains 'PORTAL_SITE=windows-tech-v1')
        Require-DialogCheck ($c.HostConfig.ReadonlyRootfs -and -not $c.HostConfig.Privileged -and $c.HostConfig.NetworkMode -ne 'host')
        Require-DialogCheck ($c.Config.Env -contains 'PORTAL_DEPLOYMENT=local' -and $c.Config.Env -contains "PORTAL_ORIGIN=$origin")
        Require-DialogCheck ($c.Mounts.Count -eq 2)
        foreach ($mount in $c.Mounts) {
            Require-DialogCheck ($mount.Type -eq 'volume')
            $suffix = if ($mount.Destination -eq '/srv/dialoglab') { 'technical' } elseif ($mount.Destination -eq '/srv/transfer') { 'transfer' } else { throw 'mount' }
            Require-DialogCheck ($mount.Name -eq ("{0}_{1}" -f $project, $suffix))
        }
        $ports = $c.HostConfig.PortBindings
        Require-DialogCheck (@($ports.PSObject.Properties).Count -eq 1 -and $ports.'8780/tcp'.Count -eq 1 -and $ports.'8780/tcp'[0].HostIp -eq '127.0.0.1' -and $ports.'8780/tcp'[0].HostPort -eq '8789')
        $script:container = $ids
        $report.running = [bool]$c.State.Running
    }
    foreach ($suffix in @('technical','transfer')) {
        $volume = $project + '_' + $suffix
        $actual = Invoke-DialogDocker -Arguments @('volume','ls','--format','{{.Name}}','--filter',"name=^$volume`$")
        if ($actual) {
            Require-DialogCheck ($actual -eq $volume)
            $v = (Invoke-DialogDocker -Arguments @('volume','inspect',$actual)) | ConvertFrom-Json
            Require-DialogCheck (@($v)[0].Labels.'org.dialoglab.mode' -eq 'windows-tech-v1' -and @($v)[0].Labels.'com.docker.compose.project' -eq $project)
        }
    }
    if ($report.running) {
        $report.port = 'this-project'
        Require-DialogCheck ((Invoke-DialogCompose @('port','app','8780')) -eq '127.0.0.1:8789')
    } elseif (Test-DialogPort) {
        $report.port = 'free'
    } else {
        $report.port = 'busy'
    }
}
function Start-DialogStand {
    if (-not $report.running) {
        Set-DialogStep 'port' 'Порт 8789 занят. Не закрывайте неизвестные процессы. Остановите только свою предыдущую тестовую установку через её stop.bat.'
        Require-DialogCheck ($report.port -eq 'free')
        if (-not $script:container) {
            Set-DialogStep 'build' 'Не удалось собрать образ. Проверьте подключение Docker к реестру образов и PyPI, свободное место и сертификаты. Не отключайте проверку TLS.'
            Write-Host 'Собираю образ технического стенда. При первом запуске нужен интернет для зависимостей.'
            $null = Invoke-DialogCompose @('build','app')
        }
        Set-DialogStep 'launch' 'Не удалось запустить изолированный стенд. Проверьте Docker Desktop и вывод diagnose.bat.'
        Write-Host 'Запускаю только локальный стенд.'
        $null = Invoke-DialogCompose @('up','--detach','--no-build','--no-recreate','app')
        Test-DialogOwnership
    }
    Set-DialogStep 'health' 'Приложение не ответило как локальный технический стенд. Проверьте diagnose.bat. Не загружайте на этот адрес данные.'
    Require-DialogCheck $report.running
    $until = [DateTime]::UtcNow.AddSeconds(90)
    while (-not (Test-DialogReady)) {
        if ([datetime]::UtcNow -gt $until) { throw 'not-ready' }
        Start-Sleep -Seconds 2
    }
    $report.ready = $true
    Set-DialogStep 'fixture' 'Не удалось проверить штатные восемь секунд тишины. Не удаляйте существующий том.'
    $state = (Invoke-DialogCompose @('exec','-T','app','python','-m','portal.stand','ensure')) | ConvertFrom-Json
    Require-DialogCheck ($state.fixture -and $state.duration -eq 8)
    $report.fixture = $true
    if (-not $state.enabled) {
        Write-Host 'Тестовый контакт отключён или срок 24 ч истёк. Для новой пробы остановите эту копию и извлеките комплект в новую папку. Старый том останется.'
    }
    Write-Host "Готово. Адрес $origin/"
    if (-not $NoInvite -and -not $state.coordinator) { New-DialogCode }
    elseif ($state.coordinator) { Write-Host 'Координатор уже существует. Для нового входа запустите access.bat. Это закроет прежний сеанс координатора.' }
    if (-not $NoBrowser) {
        try { Start-Process -FilePath "$origin/" }
        catch { Write-Host "Откройте в браузере $origin/" }
    }
}
function New-DialogCode {
    Set-DialogStep 'coordinator' 'Код не выдан. Проверьте, что этот технический стенд запущен.'
    Require-DialogCheck ($report.running -and (Test-DialogReady))
    $code = Invoke-DialogCompose @('exec','-T','app','python','-m','portal.manage','coordinator','--code','TECHCO')
    Require-DialogCheck ($code -cmatch '^[A-Za-z0-9_-]{43}$')
    Write-Host 'Личный одноразовый тестовый код координатора. Не передавайте его и не добавляйте в отчёт.'
    Write-Host $code
    $code = $null
}
function Backup-DialogStand {
    Set-DialogStep 'backup' 'Для снимка требуется работающий технический стенд этой папки. Проверьте место на диске.'
    Require-DialogCheck ($report.running -and (Test-DialogReady))
    $report.ready = $true
    $folder = Join-Path $work 'backups'
    [void][IO.Directory]::CreateDirectory($folder)
    $name = "technical-$stamp.zip"
    $dest = Join-Path $folder $name
    Require-DialogCheck (-not (Test-Path -LiteralPath $dest))
    $src = '/srv/transfer/' + $name
    $sum = Invoke-DialogCompose @('exec','-T','app','python','-m','portal.manage','backup',$src)
    Require-DialogCheck ($sum -cmatch '^[0-9a-f]{64}$')
    $null = Invoke-DialogDocker -Arguments @('cp',($script:container + ':' + $src),$dest)
    Require-DialogCheck ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash.ToLowerInvariant() -ceq $sum)
    Set-DialogStep 'restore-test' 'Снимок не прошёл пробное восстановление. Не используйте его вместо рабочей базы.'
    $verified = (Invoke-DialogCompose @('exec','-T','app','python','-m','portal.stand','check-backup',$src,$sum)) | ConvertFrom-Json
    Require-DialogCheck ($verified.test_restore -and $verified.fixture -and -not $verified.enabled)
    $report.backupChecked = $true
    "$sum  $name" | Out-File -LiteralPath ($dest + '.sha256') -Encoding ascii -NoClobber
    Write-Host "Снимок и контрольная сумма сохранены. Изолированное восстановление проверено. $dest"
    Write-Host "SHA-256 $sum"
}
try {
    [void][IO.Directory]::CreateDirectory($work)
    if ($Action -ne 'stop') { Test-DialogDistribution }
    Initialize-DialogEngine
    Test-DialogCompose
    Test-DialogOwnership
    Write-Host "Проект $project"
    switch ($Action) {
        'start' { Start-DialogStand }
        'stop' {
            Set-DialogStep 'stop' 'Не удалось остановить стенд. Пользовательские данные и тома сохранены.'
            if ($report.running) {
                $null = Invoke-DialogCompose @('stop','-t','25','app')
                Test-DialogOwnership
                Require-DialogCheck (-not $report.running)
            }
            Write-Host 'Технический стенд этой папки остановлен. Его данные и тома сохранены.'
        }
        'backup' { Backup-DialogStand }
        'access' { New-DialogCode }
        'diagnose' {
            if ($report.running) {
                $report.ready = Test-DialogReady
                if ($report.ready) {
                    $state = (Invoke-DialogCompose @('exec','-T','app','python','-m','portal.stand','status')) | ConvertFrom-Json
                    $report.fixture = $state.fixture
                }
            }
            Write-Host ('Версии Engine и Compose  ' + $report.engine + ' / ' + $report.compose)
            Write-Host ('Порт 8789  ' + $report.port + '   Готовность  ' + $report.ready)
            Set-DialogStep 'readiness' 'Порт занят другой программой, приложение не готово или не проверена техническая запись.'
            Require-DialogCheck ($report.port -ne 'busy' -and (-not $report.running -or ($report.ready -and $report.fixture)))
        }
    }
    $report.ok = $true
    $report.phase = 'done'
    if ($Action -eq 'diagnose') { Save-DialogDiagnostic }
    exit 0
} catch {
    Write-Host ("Проверка остановлена. " + $report.phase + ". " + $script:guide) -ForegroundColor Yellow
    try { Save-DialogDiagnostic } catch { Write-Host 'Не удалось сохранить диагностический файл.' }
    exit 1
}
