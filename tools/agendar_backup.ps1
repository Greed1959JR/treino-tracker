# Agenda o backup do banco para todo domingo as 20h (se o PC estiver desligado, roda quando ligar).
# Rodar uma vez:  powershell -ExecutionPolicy Bypass -File tools\agendar_backup.ps1
# Desfazer:       Unregister-ScheduledTask -TaskName "Treino Tracker - backup"
$raiz = Split-Path -Parent $PSScriptRoot
$acao = New-ScheduledTaskAction -Execute "$raiz\.venv\Scripts\pythonw.exe" -Argument "tools\backup_banco.py" -WorkingDirectory $raiz
$quando = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 8pm
$opcoes = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "Treino Tracker - backup" -Action $acao -Trigger $quando -Settings $opcoes -Force -ErrorAction Stop | Out-Null
Write-Host "Pronto: backup agendado para todo domingo as 20h, na pasta $raiz\backups"
