# 注册开机启动。请在已经完成 waimaoban init 的环境里运行。
# 用法：powershell -File deploy/windows/install-task.ps1 -Python "C:\path\to\python.exe" -Workdir "E:\Cursor_work\waimaoban"

param(
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$Workdir
)

$action = New-ScheduledTaskAction -Execute $Python -Argument "-m waimaoban run" -WorkingDirectory $Workdir
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName "Waimaoban" -Action $action -Trigger $trigger -Settings $settings -Force
Write-Output "已登记开机启动任务 Waimaoban。进程退出后会重试，最多 3 次。"
