"""Run the real PowerShell entry points with a simulated Docker / OpenQQ boundary.

No live containers, QQ connections, or Windows processes are changed: ``docker``,
process queries and ``Start-Process`` are replaced by PowerShell functions that
record what the scripts asked for.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHELL = shutil.which("powershell") or shutil.which("pwsh")
ASTR = "a" * 64
NAP = "b" * 64
STARTUP = r"^dafeiyu-data-\d{8}-\d{6}-startup\.tgz$"


def docker_time(epoch, offset=0):
    """Docker 的时间格式：9 位小数；offset 为时区小时数。"""
    base = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch + offset * 3600))
    return base + ".123456789" + (f"+{offset:02d}:00" if offset else "Z")

HARNESS = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$cfg = Get-Content -LiteralPath $env:DF_TEST_CONFIG -Raw -Encoding UTF8 | ConvertFrom-Json
$global:DFTestEngine = [bool]$cfg.engine
$global:DFTestDesktop = [bool]$cfg.desktop
$global:DFTestAstrRunning = [bool]$cfg.running
$global:DFTestAstrExists = -not ($cfg.missing -eq 'astrbot')
$global:DFTestNapRunning = [bool]$cfg.napRunning
$global:DFTestStoppedAstr = $false
$global:DFTestOpenQQ = [bool]$cfg.openqqRunning
$global:DFTestOpenQQLaunched = $false
$global:DFTestOpenQQProbes = 0
$statusPath = Join-Path $env:DF_TEST_OPENQQ '.runtime\status.json'
function Record($kind, $value) {
    @{kind=$kind; value=$value} | ConvertTo-Json -Compress -Depth 6 |
        Add-Content -LiteralPath $env:DF_TEST_EVENTS -Encoding UTF8
}
function WriteStatus($phase, $ageSeconds = 0) {
    New-Item -ItemType Directory -Force -Path (Split-Path $statusPath) | Out-Null
    @{phase=$phase; updatedAt=[DateTime]::UtcNow.AddSeconds(-$ageSeconds).ToString('o')} | ConvertTo-Json |
        Set-Content -LiteralPath $statusPath -Encoding UTF8
}
if ($cfg.statusPhase) { WriteStatus $cfg.statusPhase ([int]$cfg.statusAgeSeconds) }
function docker {
    $a = @($args | ForEach-Object { [string]$_ })
    Record 'docker' $a
    $global:LASTEXITCODE = 0
    $joined = $a -join ' '
    if ($joined -like 'context inspect*') { $cfg.endpoint; return }
    if ($a[0] -eq 'info') {
        if ($global:DFTestEngine) { '28.0.1' }
        elseif (-not $cfg.infoFalseSuccess) { $global:LASTEXITCODE = 1 }
        return
    }
    if ($joined -like 'desktop start*') {
        if ($cfg.startFail) { $global:LASTEXITCODE = 1; return }
        $global:DFTestDesktop = $true
        $global:DFTestEngine = -not $cfg.engineTimeout
        return
    }
    if ($joined -like 'desktop stop*') {
        if ($cfg.desktopStopFail) { $global:LASTEXITCODE = 1; return }
        if (-not $cfg.desktopStillRunning) {
            $global:DFTestEngine = $false; $global:DFTestDesktop = $false
        }
        return
    }
    if ($a[0] -eq 'volume' -and $a[1] -eq 'inspect') {
        if ($cfg.noVolume) { $global:LASTEXITCODE = 1 }
        return
    }
    if ($a[0] -eq 'inspect' -and $a -contains '--type=volume') {
        if ($cfg.noVolume) { $global:LASTEXITCODE = 1 }
        return
    }
    if ($a[0] -eq 'run' -and $joined -like '*target=/out*') {
        # 备份：在绑定到 /out 的宿主目录里留下脚本指定的临时文件
        $bind = @($a | Where-Object { $_ -like 'type=bind,*target=/out' })[0]
        $out = $bind -replace '^type=bind,source=', '' -replace ',target=/out$', ''
        if (-not $cfg.backupNoFile) { [IO.File]::WriteAllText((Join-Path $out $a[-1]), 'new') }
        if ($cfg.startsDuringBackup) { $global:DFTestAstrRunning = $true }
        if ($cfg.backupFail) { $global:LASTEXITCODE = 2; 'No space left on device' }
        return
    }
    if ($a[0] -eq 'run') {
        if ($cfg.emptyVolume) { $global:LASTEXITCODE = 1 }
        return
    }
    if ($a[0] -eq 'exec') {
        if (-not $cfg.noClient) {
            '  sl  local_address rem_address   st'
            '   0: 0100007F:1837 0100007F:C350 01 00000000:00000000'
        }
        return
    }
    if ($a[0] -eq 'compose') {
        if ($a -contains 'ps') {
            $service = $a[-1]
            if ($service -eq 'astrbot' -and $global:DFTestAstrExists) { 'a' * 64 }
            if ($service -eq 'napcat' -and $cfg.napExists) { 'b' * 64 }
            return
        }
        if ($a -contains 'up') {
            if ($cfg.composeFail) { $global:LASTEXITCODE = 1; return }
            $global:DFTestAstrExists = $true; $global:DFTestAstrRunning = $true; return
        }
    }
    if ($a[0] -eq 'inspect') {
        if ($cfg.inspectFail) { $global:LASTEXITCODE = 1; return }
        $isAstr = $a[-1] -eq ('a' * 64)
        $running = if ($isAstr) { $global:DFTestAstrRunning } else { $global:DFTestNapRunning }
        $exitCode = if ($global:DFTestStoppedAstr -and $isAstr -and $cfg.killed) { 137 } else { 0 }
        $state = @{Running=$running; Paused=[bool]$cfg.paused; Restarting=$false;
          Status=$(if ($running) {'running'} else {'exited'});
          ExitCode=$exitCode; OOMKilled=$false}
        if ($cfg.startedAt) { $state.StartedAt = $cfg.startedAt }
        if ($cfg.finishedAt) { $state.FinishedAt = $cfg.finishedAt }
        $state | ConvertTo-Json -Compress
        return
    }
    if ($a[0] -eq 'port') { '127.0.0.1:16185'; return }
    if ($a[0] -eq 'stop') {
        if ($cfg.stopFail) { $global:LASTEXITCODE = 1; return }
        if ($a[-1] -eq ('a' * 64)) {
            $global:DFTestStoppedAstr = $true
            if (-not $cfg.stillRunning) { $global:DFTestAstrRunning = $false }
        } else { $global:DFTestNapRunning = $false }
        return
    }
    if ($a[0] -eq 'ps') {
        if ($cfg.listFail) { $global:LASTEXITCODE = 1; return }
        if ($cfg.other) { 'other-app' }
        return
    }
    throw "Unexpected Docker command: $joined"
}
function Get-Command {
    param($Name, $ErrorAction)
    if ($Name -eq 'docker') { return [pscustomobject]@{Source='docker'} }
    if ($Name -eq 'node') { return [pscustomobject]@{Source='node.exe'} }
    if ($Name -eq 'pythonw' -and $cfg.python) {
        return [pscustomobject]@{Source='pythonw.exe'}
    }
}
function Get-Process {
    param($Name, $ErrorAction)
    if ($Name -contains 'QQ') {
        if ($cfg.qqRunning) { [pscustomobject]@{Id=777; ProcessName='QQ'} }
        return
    }
    if ($global:DFTestDesktop) { [pscustomobject]@{Id=123; ProcessName='Docker Desktop'} }
}
function Get-CimInstance {
    param($ClassName, $Filter, $ErrorAction)
    if ($Filter -like "Name = 'node.exe'*") {
        if ($global:DFTestOpenQQLaunched) {
            $global:DFTestOpenQQProbes++
            if ($cfg.openqqStartDelayQueries -and $global:DFTestOpenQQProbes -ge $cfg.openqqStartDelayQueries) {
                $global:DFTestOpenQQ = $true
                if ($cfg.loginPhase) { WriteStatus $cfg.loginPhase }
            }
            if ($cfg.openqqExitAfterQueries -and $global:DFTestOpenQQProbes -ge $cfg.openqqExitAfterQueries) {
                $global:DFTestOpenQQ = $false
            }
        }
        Record 'openqq-probe' @{present=$global:DFTestOpenQQ; afterLaunch=$global:DFTestOpenQQLaunched}
        if ($global:DFTestOpenQQ) {
            [pscustomobject]@{ProcessId=5555; CommandLine='"node.exe" src/main.mjs start'}
        }
        [pscustomobject]@{ProcessId=5556; CommandLine='"node.exe" other-tool.js'}
        return
    }
    if ($cfg.cimFail) { throw 'Process query denied' }
    if ($cfg.watchdog -eq 'missing') { return }
    $command = if ($cfg.watchdog -eq 'foreign') { 'pythonw.exe C:\other\watchdog.py' }
               else { 'pythonw.exe "' + (Join-Path $PSScriptRoot 'deploy-windows\watchdog.py') + '"' }
    [pscustomobject]@{ProcessId=4242; CommandLine=$command}
}
function Stop-Process {
    param($Id, [switch]$Force, $ErrorAction)
    Record 'stop-process' $Id
    if ($cfg.watchdogStopFail) { throw 'Process stop denied' }
}
function Start-Process {
    param($FilePath, $ArgumentList, $WorkingDirectory, $WindowStyle, [switch]$PassThru)
    Record 'start-process' @{path=$FilePath; args=@($ArgumentList); style=$WindowStyle; cwd=$WorkingDirectory}
    if ($FilePath -like '*ollama app.exe') { $cfg.ollamaDown = [bool]$cfg.ollamaBroken; return }
    if ($FilePath -eq 'powershell.exe') {
        $global:DFTestOpenQQLaunched = $true
        $global:DFTestOpenQQProbes = 0
        $global:DFTestOpenQQ = -not ($cfg.openqqDies -or $cfg.openqqNeverStarts -or $cfg.openqqStartDelayQueries)
        if ($cfg.loginPhase -and ($global:DFTestOpenQQ -or $cfg.earlyReady)) { WriteStatus $cfg.loginPhase }
        return [pscustomobject]@{Id=4242; HasExited=[bool]$cfg.openqqDies}
    }
    [pscustomobject]@{Id=4242}
}
function Invoke-WebRequest {
    param($Uri, [switch]$UseBasicParsing, $TimeoutSec, $ErrorAction)
    if ([string]$Uri -like '*:11434/*') {
        if ($cfg.ollamaDown) { throw 'Ollama unavailable' }
        return [pscustomobject]@{StatusCode=200}
    }
    Record 'http' ([string]$Uri)
    if ($cfg.panelFail) { throw 'Panel unavailable' }
    [pscustomobject]@{StatusCode=200}
}
function Start-Sleep { param($Seconds, $Milliseconds); [System.Threading.Thread]::Sleep(25) }
$entry = Join-Path $PSScriptRoot $cfg.entry
$callArgs = @{DockerTimeoutSeconds=1}
if ($cfg.entry -like '*daily.ps1') { $callArgs.Action = $cfg.action } else { $callArgs.NoPause = $true }
if ($cfg.action -eq 'Start') {
    $callArgs.ReadyTimeoutSeconds = 1
    $callArgs.LoginTimeoutSeconds = 1
    $callArgs.NoWatchdog = -not $cfg.python
    if ($cfg.noOpenQQ) { $callArgs.NoOpenQQ = $true }
    if ($cfg.entry -like '*daily.ps1') { $callArgs.ConnectTimeoutSeconds = 1 }
} else {
    $callArgs.StopTimeoutSeconds = 120
    $callArgs.KeepDocker = [bool]$cfg.keepDocker
}
if ($cfg.busy) {
    # An independent process holds the real named mutex for this fixture.
    $lockPath = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'deploy-windows')).ToLowerInvariant()
    $sha = [Security.Cryptography.SHA256]::Create()
    $hash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($lockPath))).Replace('-', '')
    $mutex = New-Object Threading.Mutex($false, ('Local\DafeiyuLifecycle-' + $hash))
    [void]$mutex.WaitOne()
    $callArgs | ConvertTo-Json | Set-Content (Join-Path $PSScriptRoot 'call.json')
    $child = 'try { $p = Get-Content -Raw $env:DF_CHILD_ARGS | ConvertFrom-Json; $h=@{}; $p.psobject.Properties | ForEach-Object {$h[$_.Name]=$_.Value}; & $env:DF_CHILD_ENTRY @h } catch { Write-Output $_; exit 1 }'
    $env:DF_CHILD_ARGS = Join-Path $PSScriptRoot 'call.json'
    $env:DF_CHILD_ENTRY = $entry
    & ([Diagnostics.Process]::GetCurrentProcess().MainModule.FileName) -NoProfile -ExecutionPolicy Bypass -Command $child
    exit $LASTEXITCODE
}
try { & $entry @callArgs } catch { Write-Output "ERROR: $($_.Exception.Message)"; exit 1 }
exit $LASTEXITCODE
'''


@unittest.skipUnless(SHELL, "PowerShell is required")
class WindowsLifecycleTests(unittest.TestCase):
    def run_case(self, action="Stop", **overrides):
        cfg = dict(action=action, engine=True, desktop=True, running=True,
                   endpoint="npipe:////./pipe/docker_engine", watchdog="missing",
                   entry="启动大肥鱼.ps1" if action == "Start" else "安全关闭大肥鱼.ps1")
        if action == "Start":
            # 默认：OpenQQ 已在跑且已登录，客户端已连上 6199
            cfg.update(openqqRunning=True, statusPhase="session_ready")
        cfg.update(overrides)
        with tempfile.TemporaryDirectory(prefix="dafeiyu lifecycle ") as temp:
            folder = Path(temp)
            kit = folder / "deploy-windows"
            kit.mkdir()
            openqq = folder / "OpenQQ"
            (openqq / "src").mkdir(parents=True)
            (openqq / "src" / "main.mjs").write_text("// stub", encoding="utf-8")
            for name in ("启动大肥鱼.ps1", "安全关闭大肥鱼.ps1"):
                shutil.copy2(ROOT / name, folder / name)
            for name in ("daily.ps1", "watchdog.py", "compose.yaml"):
                shutil.copy2(ROOT / "deploy-windows" / name, kit / name)
            if not cfg.get("noOpenQQDir"):
                (kit / ".env").write_text(f"TZ=Asia/Shanghai\nOPENQQ_DIR={openqq}\n", encoding="utf-8")
            backups = kit / "backups"
            for name in cfg.get("oldBackups", []):
                backups.mkdir(exist_ok=True)
                (backups / name).write_text("old", encoding="utf-8")
                if name in cfg.get("backupTimes", {}):
                    os.utime(backups / name, (cfg["backupTimes"][name],) * 2)
            for name in cfg.get("hostDirs", []):
                (kit / "data" / name).mkdir(parents=True)
            if cfg.get("backupDir"):
                with (kit / ".env").open("a", encoding="utf-8") as f:
                    f.write(f"BACKUP_DIR={folder / cfg['backupDir']}\n")
                backups = folder / cfg["backupDir"]
            if cfg["watchdog"] != "missing":
                (kit / "logs").mkdir()
                (kit / "logs" / "watchdog.pid").write_text("4242", encoding="utf-8")
            config = folder / "config.json"
            config.write_text(json.dumps(cfg), encoding="utf-8")
            harness = folder / "harness.ps1"
            harness.write_text(HARNESS, encoding="utf-8-sig")
            events_path = folder / "events.jsonl"
            env = dict(os.environ, DF_TEST_CONFIG=str(config), DF_TEST_EVENTS=str(events_path),
                       DF_TEST_OPENQQ=str(openqq), LOCALAPPDATA=str(folder / "local"))
            if cfg.get("ollamaInstalled"):
                app = folder / "local" / "Programs" / "Ollama" / "ollama app.exe"
                app.parent.mkdir(parents=True)
                app.write_text("stub", encoding="utf-8")
            # These tests must never inherit a real remote Docker override or OpenQQ location.
            env.pop("DOCKER_HOST", None)
            env.pop("OPENQQ_DIR", None)
            if cfg.get("remoteEnv"):
                env["DOCKER_HOST"] = "tcp://example.invalid:2375"
            result = subprocess.run([SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                                    capture_output=True, encoding="utf-8", errors="replace", env=env, timeout=30)
            events = [json.loads(line) for line in events_path.read_text(encoding="utf-8-sig").splitlines()] if events_path.exists() else []
            self.backups = {f.name: f.read_text(encoding="utf-8") for f in backups.iterdir()} if backups.exists() else {}
            return result, events

    def commands(self, events):
        return [event["value"] for event in events if event["kind"] == "docker"]

    def launches(self, events, path):
        return [e["value"] for e in events if e["kind"] == "start-process" and e["value"]["path"] == path]

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_failed(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    # ---------- 关闭 ----------

    def test_stop_drains_brain_then_desktop(self):
        result, events = self.run_case(watchdog="ours")
        self.assert_ok(result)
        commands = self.commands(events)
        stops = [cmd for cmd in commands if cmd[0] == "stop"]
        self.assertEqual([cmd[-1] for cmd in stops], [ASTR])
        self.assertTrue(all("120" in cmd for cmd in stops))
        self.assertLess(next(i for i, e in enumerate(events) if e["kind"] == "stop-process"),
                        next(i for i, e in enumerate(events) if e["kind"] == "docker" and e["value"][0] == "stop"))
        self.assertTrue(any(cmd[:2] == ["desktop", "stop"] for cmd in commands))
        self.assertFalse(any("--force" in cmd or "down" in cmd or "rm" in cmd or "volume" in cmd for cmd in commands))

    def test_stop_also_stops_manually_started_napcat_after_astrbot(self):
        result, events = self.run_case(napExists=True, napRunning=True)
        self.assert_ok(result)
        self.assertEqual([cmd[-1] for cmd in self.commands(events) if cmd[0] == "stop"], [ASTR, NAP])

    def test_stop_leaves_openqq_logged_in(self):
        result, events = self.run_case(openqqRunning=True)
        self.assert_ok(result)
        self.assertFalse(any(e["kind"] == "stop-process" for e in events))
        self.assertIn("OpenQQ", result.stdout)

    def test_other_containers_keep_docker_running(self):
        result, events = self.run_case(other=True)
        self.assert_ok(result)
        self.assertFalse(any(cmd[:2] == ["desktop", "stop"] for cmd in self.commands(events)))
        self.assertIn("other-app", result.stdout)

    def test_keep_docker_option(self):
        result, events = self.run_case(keepDocker=True)
        self.assert_ok(result)
        self.assertFalse(any(cmd[:2] == ["desktop", "stop"] for cmd in self.commands(events)))

    def test_already_off_is_idempotent_without_starting_docker(self):
        result, events = self.run_case(engine=False, desktop=False, running=False)
        self.assert_ok(result)
        self.assertFalse(any(cmd[0] in ("stop", "compose", "desktop") for cmd in self.commands(events)))

    def test_docker_info_zero_exit_with_empty_version_is_not_ready(self):
        # Docker 28 info --format returns 0 even when its daemon is absent.
        result, events = self.run_case(engine=False, desktop=False, running=False, infoFalseSuccess=True)
        self.assert_ok(result)
        self.assertFalse(any(cmd[0] in ("stop", "compose", "desktop") for cmd in self.commands(events)))

    def test_already_stopped_containers_are_not_stopped_again(self):
        result, events = self.run_case(running=False)
        self.assert_ok(result)
        self.assertFalse(any(cmd[0] == "stop" for cmd in self.commands(events)))

    def test_stop_failure_keeps_desktop_and_reports_error(self):
        for scenario in ({"stopFail": True}, {"stillRunning": True}, {"inspectFail": True}, {"listFail": True}):
            with self.subTest(scenario=scenario):
                result, events = self.run_case(**scenario)
                self.assert_failed(result)
                self.assertFalse(any(cmd[:2] == ["desktop", "stop"] for cmd in self.commands(events)))

    def test_forced_kill_is_reported_and_keeps_docker(self):
        result, events = self.run_case(killed=True, napExists=True, napRunning=True)
        self.assert_failed(result)
        self.assertIn("137", result.stdout + result.stderr)
        self.assertEqual([cmd[-1] for cmd in self.commands(events) if cmd[0] == "stop"], [ASTR, NAP])
        self.assertFalse(any(cmd[:2] == ["desktop", "stop"] for cmd in self.commands(events)))

    def test_unreachable_running_desktop_is_not_treated_as_stopped(self):
        result, events = self.run_case(engine=False, desktop=True)
        self.assert_failed(result)
        self.assertFalse(any(cmd[:2] == ["desktop", "stop"] for cmd in self.commands(events)))

    def test_foreign_watchdog_pid_is_never_killed(self):
        result, events = self.run_case(watchdog="foreign")
        self.assert_ok(result)
        self.assertFalse(any(event["kind"] == "stop-process" for event in events))

    def test_watchdog_stop_and_query_errors_block_shutdown(self):
        for scenario in ({"cimFail": True}, {"watchdogStopFail": True}):
            with self.subTest(scenario=scenario):
                result, events = self.run_case(watchdog="ours", **scenario)
                self.assert_failed(result)
                self.assertFalse(any(cmd[0] == "stop" for cmd in self.commands(events)))

    def test_desktop_failure_or_timeout_is_not_success(self):
        for scenario in ({"desktopStopFail": True}, {"desktopStillRunning": True}):
            with self.subTest(scenario=scenario):
                result, _ = self.run_case(**scenario)
                self.assert_failed(result)

    # ---------- 关闭时备份数据卷 ----------

    def backup_runs(self, events):
        return [c for c in self.commands(events) if c[0] == "run" and any("target=/out" in a for a in c)]

    def test_stop_backs_up_volume_after_exit_and_before_docker_quits(self):
        result, events = self.run_case(hostDirs=["config", "plugins"])
        self.assert_ok(result)
        commands = self.commands(events)
        runs = self.backup_runs(events)
        self.assertEqual(len(runs), 1)
        at = commands.index(runs[0])
        self.assertLess(next(i for i, c in enumerate(commands) if c[0] == "stop"), at)
        self.assertLess(at, next(i for i, c in enumerate(commands) if c[:2] == ["desktop", "stop"]))
        self.assertIn("type=volume,source=dafeiyu-astrbot-data,target=/d,readonly", runs[0])
        for name in ("config", "plugins"):
            self.assertTrue(any(a.endswith(f"target=/h/host-{name},readonly") for a in runs[0]))
        self.assertEqual(len(self.backups), 1)
        name, content = next(iter(self.backups.items()))
        self.assertRegex(name, r"^dafeiyu-data-\d{8}\.tgz$")
        self.assertEqual(content, "new")

    def test_backup_keeps_newest_seven_and_never_touches_other_files(self):
        old = [f"dafeiyu-data-202001{d:02d}.tgz" for d in range(1, 10)]
        result, _ = self.run_case(oldBackups=old + ["手动备份.tgz", "dafeiyu-data-keep.tgz"])
        self.assert_ok(result)
        self.assertLessEqual({"手动备份.tgz", "dafeiyu-data-keep.tgz"}, set(self.backups))
        dated = sorted(n for n in self.backups if n[13:21].isdigit())
        self.assertEqual(len(dated), 7)
        self.assertEqual(dated[:6], old[3:])

    def test_failed_backup_keeps_old_ones_and_docker(self):
        old = [f"dafeiyu-data-202001{d:02d}.tgz" for d in range(1, 10)]
        for scenario in ({"backupFail": True}, {"backupNoFile": True}):
            with self.subTest(scenario=scenario):
                result, events = self.run_case(oldBackups=old, **scenario)
                self.assert_failed(result)
                self.assertIn("备份", result.stdout + result.stderr)
                self.assertEqual(set(self.backups), set(old))
                self.assertFalse(any(c[:2] == ["desktop", "stop"] for c in self.commands(events)))

    def test_no_backup_after_forced_kill_or_without_volume(self):
        result, events = self.run_case(killed=True)
        self.assert_failed(result)
        self.assertFalse(self.backup_runs(events))
        # docker run 会顺手新建不存在的卷，所以没有卷时不能走到备份
        result, events = self.run_case(noVolume=True)
        self.assert_ok(result)
        self.assertFalse(self.backup_runs(events))
        self.assertIn("没有备份", result.stdout)

    def test_backup_dir_can_be_changed_in_env(self):
        result, _ = self.run_case(backupDir="别处 备份")
        self.assert_ok(result)
        self.assertEqual(len(self.backups), 1)

    # ---------- 启动前补备份 ----------

    def startup_case(self, finished_ago=3600, backup_ago=None, name="dafeiyu-data-20200101.tgz", **overrides):
        """容器已退出；finished_ago / backup_ago 是距现在的秒数。"""
        now = time.time()
        cfg = dict(running=False, startedAt=docker_time(now - finished_ago - 3600),
                   finishedAt=docker_time(now - finished_ago))
        if backup_ago is not None:
            cfg.update(oldBackups=[name], backupTimes={name: now - backup_ago})
        cfg.update(overrides)
        return self.run_case("Start", **cfg)

    def startup_backups(self):
        return [n for n in self.backups if re.match(STARTUP, n)]

    def assert_started(self, result, events):
        self.assert_ok(result)
        self.assertTrue(any(c[0] == "compose" and "up" in c for c in self.commands(events)))

    def test_start_backs_up_unsaved_data_before_astrbot_comes_up(self):
        result, events = self.startup_case(finished_ago=3600, backup_ago=7200, hostDirs=["config"])
        self.assert_started(result, events)
        commands, runs = self.commands(events), self.backup_runs(events)
        self.assertEqual(len(runs), 1)
        up = next(i for i, c in enumerate(commands) if c[0] == "compose" and "up" in c)
        self.assertLess(next(i for i, c in enumerate(commands) if "/d/data_v4.db" in c), commands.index(runs[0]))
        self.assertLess(commands.index(runs[0]), up)
        self.assertIn("type=volume,source=dafeiyu-astrbot-data,target=/d,readonly", runs[0])
        self.assertTrue(any(a.endswith("target=/h/host-config,readonly") for a in runs[0]))
        self.assertEqual(len(self.startup_backups()), 1)
        self.assertEqual(self.backups[self.startup_backups()[0]], "new")
        self.assertEqual(len(self.backups), 2)  # 旧的一份 + 启动备份，没有残留临时文件

    def test_start_skips_backup_when_nothing_changed_since_last_one(self):
        cases = ({"name": "dafeiyu-data-20200101.tgz"}, {"name": "dafeiyu-data-20200101-120000-startup.tgz"},
                 # 同一时刻的 +08:00 写法：按字面比会晚 8 小时
                 {"finishedAt": docker_time(time.time() - 3600, 8)})
        for scenario in cases:
            with self.subTest(scenario=scenario):
                result, events = self.startup_case(finished_ago=3600, backup_ago=3000, **scenario)
                self.assert_started(result, events)
                self.assertFalse(self.backup_runs(events))
                self.assertIn("不重复备份", result.stdout)

    def test_start_backs_up_when_unsure(self):
        now = time.time()
        zero = "0001-01-01T00:00:00Z"
        manual = "dafeiyu-data-20261222-导入前.tgz"
        cases = {
            "容器不存在": dict(missing="astrbot", backup_ago=10),
            "FinishedAt 零值": dict(finishedAt=zero, backup_ago=10),
            "FinishedAt 缺失": dict(finishedAt=None, backup_ago=10),
            "FinishedAt 无法解析": dict(finishedAt="???", backup_ago=10),
            "退出时间早于启动时间": dict(startedAt=docker_time(now - 60), backup_ago=10),
            "没有任何备份": dict(),
            "只有手动文件": dict(backup_ago=10, name=manual),
            "备份时间在未来": dict(backup_ago=-86400),
        }
        for label, scenario in cases.items():
            with self.subTest(label):
                result, events = self.startup_case(**scenario)
                self.assert_started(result, events)
                self.assertEqual(len(self.backup_runs(events)), 1)
                self.assertEqual(len(self.startup_backups()), 1)

    def test_start_never_backs_up_running_container(self):
        result, events = self.startup_case(running=True, finished_ago=3600, backup_ago=7200)
        self.assert_started(result, events)
        self.assertFalse(self.backup_runs(events))
        # Docker 开机自动拉起她时补不了备份，要让人知道
        self.assertIn("没有备份", result.stdout + result.stderr)
        result, events = self.startup_case(running=True, finished_ago=3600, backup_ago=3000)
        self.assert_started(result, events)
        self.assertFalse(self.backup_runs(events))
        self.assertNotIn("没有备份", result.stdout + result.stderr)

    def test_startup_backup_is_dropped_if_astrbot_starts_meanwhile(self):
        result, events = self.startup_case(startsDuringBackup=True, backup_ago=7200)
        self.assert_started(result, events)
        self.assertEqual(len(self.backup_runs(events)), 1)
        self.assertEqual(set(self.backups), {"dafeiyu-data-20200101.tgz"})

    def test_startup_backup_never_replaces_todays_and_has_its_own_retention(self):
        # 前后两天都放上，跨零点也成立
        days = [time.strftime("%Y%m%d", time.localtime(time.time() + d * 86400)) for d in (-1, 0, 1)]
        daily = [f"dafeiyu-data-202001{d:02d}.tgz" for d in range(1, 7)] + [f"dafeiyu-data-{d}.tgz" for d in days]
        startup = [f"dafeiyu-data-202001{d:02d}-120000-startup.tgz" for d in range(1, 6)]
        manual = ["dafeiyu-data-20261222-导入前.tgz", "dafeiyu-data-20200101-startup.tgz", "手动.tgz"]
        files = daily + startup + manual
        old = time.time() - 86400
        result, events = self.startup_case(oldBackups=files, backupTimes={n: old for n in files})
        self.assert_started(result, events)
        for name in daily + manual:
            self.assertEqual(self.backups.get(name), "old", name)
        kept = sorted(self.startup_backups())
        self.assertEqual(len(kept), 3)
        self.assertEqual(kept[:2], startup[-2:])
        self.assertEqual(self.backups[kept[2]], "new")
        # 关闭时只清理按天的那一组
        result, _ = self.run_case(oldBackups=files)
        self.assert_ok(result)
        self.assertLessEqual(set(startup + manual), set(self.backups))
        self.assertEqual(len([n for n in self.backups if re.match(r"^dafeiyu-data-\d{8}\.tgz$", n)]), 7)

    def test_failed_startup_backup_warns_but_still_starts(self):
        for scenario in ({"backupFail": True}, {"backupNoFile": True}):
            with self.subTest(scenario=scenario):
                result, events = self.startup_case(backup_ago=7200, **scenario)
                self.assert_started(result, events)
                self.assertIn("启动前的备份没有成功", result.stdout + result.stderr)
                self.assertEqual(self.backups, {"dafeiyu-data-20200101.tgz": "old"})

    # ---------- 启动：容器与数据卷 ----------

    def ollama_launches(self, events):
        return [e for e in events if e["kind"] == "start-process" and e["value"]["path"].endswith("ollama app.exe")]

    def test_start_opens_ollama_only_when_it_is_down(self):
        result, events = self.run_case("Start", running=False, ollamaDown=True, ollamaInstalled=True)
        self.assert_ok(result)
        self.assertEqual(len(self.ollama_launches(events)), 1)
        self.assertNotIn("Ollama 没有运行", result.stdout)
        result, events = self.run_case("Start", running=False, ollamaInstalled=True)
        self.assert_ok(result)
        self.assertFalse(self.ollama_launches(events))

    def test_missing_or_broken_ollama_only_warns(self):
        for extra in ({}, {"ollamaInstalled": True, "ollamaBroken": True}):
            with self.subTest(extra=extra):
                result, events = self.run_case("Start", running=False, ollamaDown=True, **extra)
                self.assert_ok(result)
                self.assertIn("Ollama 没有运行", result.stdout + result.stderr)
                self.assertIn("大肥鱼已启动", result.stdout)

    def test_docker_restart_does_not_bring_astrbot_up_before_the_backup(self):
        text = (ROOT / "deploy-windows" / "compose.yaml").read_text(encoding="utf-8")
        astrbot = text.split("  astrbot:", 1)[1].split("  napcat:", 1)[0]
        self.assertIn("restart: on-failure", astrbot)

    def test_start_boots_docker_and_brings_up_only_astrbot(self):
        result, events = self.run_case("Start", engine=False, desktop=False, running=False)
        self.assert_ok(result)
        commands = self.commands(events)
        self.assertTrue(any(cmd[:2] == ["desktop", "start"] for cmd in commands))
        ups = [cmd for cmd in commands if cmd[0] == "compose" and "up" in cmd]
        self.assertEqual(len(ups), 1)
        self.assertEqual(ups[0][-1], "astrbot")
        for flag in ("--no-deps", "--no-build", "--detach"):
            self.assertIn(flag, ups[0])
        self.assertEqual(ups[0][ups[0].index("--pull") + 1], "never")
        self.assertFalse(any("napcat" in cmd and ("up" in cmd or "start" in cmd) for cmd in commands))
        self.assertFalse(any(cmd[0] in ("build", "pull") or "build" == cmd[-1] for cmd in commands))
        self.assertEqual([e["value"] for e in events if e["kind"] == "http"], ["http://127.0.0.1:16185/"])

    def test_start_checks_data_volume_before_up(self):
        result, events = self.run_case("Start")
        self.assert_ok(result)
        commands = self.commands(events)
        probe = next(i for i, c in enumerate(commands) if c[0] == "run")
        up = next(i for i, c in enumerate(commands) if c[0] == "compose" and "up" in c)
        self.assertLess(probe, up)
        run = commands[probe]
        self.assertIn("type=volume,source=dafeiyu-astrbot-data,target=/d,readonly", run)
        self.assertIn("/d/data_v4.db", run)

    def test_missing_or_empty_volume_refuses_to_start_blank_instance(self):
        for scenario in ({"noVolume": True}, {"emptyVolume": True}):
            with self.subTest(scenario=scenario):
                result, events = self.run_case("Start", **scenario)
                self.assert_failed(result)
                self.assertIn("migrate-data-volume.ps1", result.stdout + result.stderr)
                self.assertFalse(any(c[0] == "compose" and "up" in c for c in self.commands(events)))

    def test_running_napcat_is_stopped_before_astrbot_comes_up(self):
        result, events = self.run_case("Start", napExists=True, napRunning=True)
        self.assert_ok(result)
        commands = self.commands(events)
        stop = next(i for i, c in enumerate(commands) if c[0] == "stop" and c[-1] == NAP)
        up = next(i for i, c in enumerate(commands) if c[0] == "compose" and "up" in c)
        self.assertLess(stop, up)

    def test_stopped_napcat_is_left_alone(self):
        result, events = self.run_case("Start", napExists=True, napRunning=False)
        self.assert_ok(result)
        self.assertFalse(any(c[0] == "stop" for c in self.commands(events)))

    def test_start_creates_missing_astrbot_container_from_compose(self):
        result, events = self.run_case("Start", missing="astrbot", running=False)
        self.assert_ok(result)
        self.assertTrue(any(c[0] == "compose" and "up" in c for c in self.commands(events)))

    def test_start_errors_do_not_report_readiness(self):
        for scenario in ({"startFail": True, "engine": False}, {"engineTimeout": True, "engine": False},
                         {"composeFail": True, "running": False}, {"panelFail": True}, {"paused": True}):
            with self.subTest(scenario=scenario):
                result, events = self.run_case("Start", python=True, **scenario)
                self.assert_failed(result)
                self.assertNotIn("大肥鱼已启动", result.stdout)
                self.assertFalse(self.launches(events, "pythonw.exe"))

    # ---------- 启动：OpenQQ ----------

    def test_running_openqq_is_reused_not_relaunched(self):
        result, events = self.run_case("Start")
        self.assert_ok(result)
        self.assertFalse(self.launches(events, "powershell.exe"))
        self.assertTrue(any(c[0] == "exec" for c in self.commands(events)))
        self.assertIn("大肥鱼已启动", result.stdout)

    def test_openqq_is_launched_in_visible_window_and_waits_for_login(self):
        result, events = self.run_case("Start", python=True, openqqRunning=False, statusPhase="session_ready",
                                       loginPhase="session_ready")
        self.assert_ok(result)
        launches = self.launches(events, "powershell.exe")
        self.assertEqual(len(launches), 1)
        self.assertEqual(launches[0]["style"], "Normal")
        self.assertIn("-NoExit", launches[0]["args"])
        self.assertTrue(any("node src/main.mjs start" in a for a in launches[0]["args"]))
        self.assertTrue(launches[0]["cwd"].endswith("OpenQQ"))
        # 监控在登录完成之后才启动
        kinds = [(e["kind"], e["value"].get("path") if isinstance(e["value"], dict) else None) for e in events]
        self.assertLess(kinds.index(("start-process", "powershell.exe")), kinds.index(("start-process", "pythonw.exe")))

    def test_delayed_node_start_reaches_login_and_starts_monitor_once(self):
        # 窗口已经创建，前三次查询后 Node 才出现；真实入口不能立即误报退出。
        result, events = self.run_case("Start", python=True, openqqRunning=False,
                                       statusPhase="starting", openqqStartDelayQueries=3,
                                       loginPhase="session_ready")
        self.assert_ok(result)
        self.assertEqual(len(self.launches(events, "powershell.exe")), 1)
        self.assertEqual(len(self.launches(events, "pythonw.exe")), 1)
        probes = [e["value"]["present"] for e in events
                  if e["kind"] == "openqq-probe" and e["value"]["afterLaunch"]]
        # 状态读取与进程查询不是原子操作，允许 ready 在下一轮才被读取。
        self.assertEqual(probes[:3], [False, False, True])
        self.assertTrue(all(probes[2:]))

    def test_fresh_ready_status_still_requires_running_openqq_process(self):
        # 新状态文件不能代替进程已启动；监控必须等到进程实际出现。
        result, events = self.run_case("Start", python=True, openqqRunning=False,
                                       statusPhase="starting", openqqStartDelayQueries=3,
                                       loginPhase="session_ready", earlyReady=True)
        self.assert_ok(result)
        probes = [e["value"]["present"] for e in events if e["kind"] == "openqq-probe"]
        self.assertTrue(probes[-1])
        self.assertEqual(len(self.launches(events, "pythonw.exe")), 1)

    def test_never_started_node_times_out_without_claiming_window_exited(self):
        result, events = self.run_case("Start", python=True, openqqRunning=False,
                                       openqqNeverStarts=True, statusPhase="starting")
        self.assert_failed(result)
        self.assertIn("未检测到 OpenQQ 进程启动", result.stdout + result.stderr)
        self.assertNotIn("OpenQQ 窗口退出了", result.stdout + result.stderr)
        self.assertFalse(self.launches(events, "pythonw.exe"))

    def test_observed_node_exiting_before_login_is_failure(self):
        result, events = self.run_case("Start", python=True, openqqRunning=False,
                                       statusPhase="starting", openqqExitAfterQueries=2,
                                       loginPhase="hook_installed")
        self.assert_failed(result)
        self.assertIn("OpenQQ 窗口退出了", result.stdout + result.stderr)
        probes = [e["value"]["present"] for e in events
                  if e["kind"] == "openqq-probe" and e["value"]["afterLaunch"]]
        self.assertEqual(probes, [True, False])
        self.assertFalse(self.launches(events, "pythonw.exe"))

    def test_stale_ready_status_from_previous_run_is_not_trusted(self):
        # status.json 还停在上次的 session_ready，新拉起的 OpenQQ 一直没写状态 → 应等到超时
        result, events = self.run_case("Start", python=True, openqqRunning=False, statusPhase="session_ready",
                                       statusAgeSeconds=3600)
        self.assert_failed(result)
        self.assertIn("登录", result.stdout + result.stderr)
        self.assertFalse(self.launches(events, "pythonw.exe"))

    def test_qq_already_running_blocks_openqq_launch(self):
        result, events = self.run_case("Start", python=True, openqqRunning=False, qqRunning=True)
        self.assert_failed(result)
        self.assertIn("退出所有 QQ", result.stdout + result.stderr)
        self.assertFalse(self.launches(events, "powershell.exe"))
        self.assertFalse(self.launches(events, "pythonw.exe"))
        # AstrBot 照样起来了
        self.assertTrue(any(c[0] == "compose" and "up" in c for c in self.commands(events)))

    def test_openqq_failure_phases_are_reported(self):
        for phase in ("offline", "failed", "hook_error"):
            with self.subTest(phase=phase):
                result, _ = self.run_case("Start", openqqRunning=True, statusPhase=phase)
                self.assert_failed(result)
                self.assertNotIn("大肥鱼已启动", result.stdout)

    def test_login_timeout_is_not_success(self):
        result, _ = self.run_case("Start", openqqRunning=True, statusPhase="hook_installed")
        self.assert_failed(result)
        self.assertIn("没等到 QQ 登录完成", result.stdout + result.stderr)

    def test_openqq_window_exiting_is_reported(self):
        result, _ = self.run_case("Start", openqqRunning=False, openqqDies=True, loginPhase="starting")
        self.assert_failed(result)
        self.assertIn("OpenQQ 窗口退出了", result.stdout + result.stderr)

    def test_no_onebot_connection_is_not_success(self):
        result, _ = self.run_case("Start", entry="deploy-windows/daily.ps1", noClient=True)
        self.assert_failed(result)
        self.assertIn("6199", result.stdout + result.stderr)

    def test_missing_openqq_dir_or_opt_out_skips_openqq(self):
        for scenario in ({"noOpenQQDir": True}, {"noOpenQQ": True}):
            with self.subTest(scenario=scenario):
                result, events = self.run_case("Start", openqqRunning=False, **scenario)
                self.assert_ok(result)
                self.assertFalse(self.launches(events, "powershell.exe"))
                self.assertFalse(any(c[0] == "exec" for c in self.commands(events)))

    # ---------- 监控 / 安全 ----------

    def test_monitor_is_started_hidden_and_existing_one_is_reused(self):
        result, events = self.run_case("Start", python=True)
        self.assert_ok(result)
        starts = self.launches(events, "pythonw.exe")
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0]["style"], "Hidden")
        result, events = self.run_case("Start", python=True, watchdog="ours")
        self.assert_ok(result)
        self.assertFalse(self.launches(events, "pythonw.exe"))

    def test_remote_docker_context_or_environment_is_refused(self):
        for scenario in ({"endpoint": "ssh://example.invalid"}, {"remoteEnv": True}):
            with self.subTest(scenario=scenario):
                result, events = self.run_case(**scenario)
                self.assert_failed(result)
                self.assertFalse(any(cmd[0] == "stop" for cmd in self.commands(events)))

    def test_concurrent_operation_is_rejected_before_touching_docker(self):
        result, events = self.run_case(busy=True)
        self.assert_failed(result)
        self.assertFalse(self.commands(events))
        self.assertIn("另一个", result.stdout + result.stderr)



class ComposeShutdownTests(unittest.TestCase):
    """AstrBot runs as PID 1 and only handles SIGINT; Docker's default SIGTERM is ignored
    and every `docker stop` ended in a forced kill (137). Keep the stop signal pinned."""

    def compose(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is required")
        return yaml.safe_load((ROOT / "deploy-windows" / "compose.yaml").read_text(encoding="utf-8"))

    def test_astrbot_stops_with_sigint_and_a_grace_period(self):
        service = self.compose()["services"]["astrbot"]
        self.assertEqual(service.get("stop_signal"), "SIGINT")
        self.assertIn("stop_grace_period", service)

    def test_napcat_profile_and_external_data_volume(self):
        compose = self.compose()
        self.assertEqual(compose["services"]["napcat"].get("profiles"), ["napcat"])
        self.assertTrue(compose["volumes"]["astrbot-data"].get("external"))


if __name__ == "__main__":
    unittest.main()
