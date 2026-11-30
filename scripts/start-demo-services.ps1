param(
    [Parameter(Mandatory)][string]$Python,
    [int]$WebPort = 7081,
    [int]$AiPort = 8090
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$pythonExe = (Get-Command $Python -ErrorAction Stop).Source
$web = Join-Path $root 'src/FilmContest.Web'
$runtime = Join-Path $web 'App_Data/demo'
$output = Join-Path $runtime "web-$WebPort"
$certificate = Join-Path $runtime 'localhost.pem'
$certificateKey = Join-Path $runtime 'localhost.key'

New-Item -ItemType Directory -Force -Path $runtime | Out-Null
dotnet dev-certs https --check --trust
if ($LASTEXITCODE -ne 0) { throw 'Trust the .NET localhost development certificate before running the demo.' }
dotnet dev-certs https --export-path $certificate --format PEM --no-password
if ($LASTEXITCODE -ne 0) { throw 'Could not export the localhost certificate.' }
dotnet build $web -o $output -p:UseAppHost=false -m:1
if ($LASTEXITCODE -ne 0) { throw 'Website build failed.' }

function Start-FilmService($executable, $arguments, $directory, $logName, $statusUrl) {
    $processOptions = @{
        FilePath = $executable
        ArgumentList = $arguments
        WorkingDirectory = $directory
        WindowStyle = 'Hidden'
        RedirectStandardOutput = Join-Path $runtime "$logName-out.log"
        RedirectStandardError = Join-Path $runtime "$logName-error.log"
        PassThru = $true
    }
    $process = Start-Process @processOptions
    for ($attempt = 0; $attempt -lt 90; $attempt++) {
        if ($process.HasExited) { throw "Service exited. See $($processOptions.RedirectStandardError)." }
        $health = curl.exe --silent --fail --max-time 2 $statusUrl
        if ($LASTEXITCODE -eq 0 -and ($health | ConvertFrom-Json).status -eq 'ready') {
            return $process
        }
        Start-Sleep -Seconds 1
    }
    $process.Kill()
    throw "Service startup timed out. See $($processOptions.RedirectStandardError)."
}

$aiUrl = "https://localhost:$AiPort"
$webUrl = "https://localhost:$WebPort"
$tagModel = 'torchvision/mobilenet-v3-small-imagenet1k-v1'
$key = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$settings = @{
    ASPNETCORE_ENVIRONMENT = 'Development'
    AI_API_KEY = $key
    AI_TAG_MODEL = $tagModel
    AI_TAGS_ONLY = '1'
    TORCH_HOME = $runtime
    OMP_NUM_THREADS = '2'
    MKL_NUM_THREADS = '2'
    AI__Endpoint = "$aiUrl/analyze"
    AI__ApiKey = $key
    AI__ModelVersion = $tagModel
}
$previous = @{}
$aiProcess = $null
try {
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $settings[$name])
    }
    $aiArgs = @('-m','uvicorn','app:app','--host','127.0.0.1','--port',"$AiPort",
        '--ssl-certfile',('"{0}"' -f $certificate),'--ssl-keyfile',('"{0}"' -f $certificateKey))
    $aiProcess = Start-FilmService $pythonExe $aiArgs (Join-Path $root 'ai-service') "ai-$AiPort" "$aiUrl/health"
    $webArgs = @(('"{0}"' -f (Join-Path $output 'FilmContest.Web.dll')), '--urls', $webUrl)
    $webProcess = Start-FilmService 'dotnet' $webArgs $web "demo-web-$WebPort" "$webUrl/health/ready"
    Write-Host "FilmRoom $webUrl (PID $($webProcess.Id)); AI $aiUrl (PID $($aiProcess.Id))"
} catch {
    if ($aiProcess -and -not $aiProcess.HasExited) { $aiProcess.Kill() }
    throw
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name])
    }
}
