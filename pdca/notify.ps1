# Text arrives through environment variables, so this file stays ASCII.
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
function Protect-Text([string]$s) { [System.Security.SecurityElement]::Escape($s) }
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml("<toast activationType=`"protocol`" launch=`"$(Protect-Text $env:PDCA_URL)`"><visual><binding template=`"ToastGeneric`"><text>$(Protect-Text $env:PDCA_TITLE)</text><text>$(Protect-Text $env:PDCA_BODY)</text></binding></visual></toast>")
$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId)
$notifier.Show((New-Object Windows.UI.Notifications.ToastNotification $xml))
if ($notifier.Setting -ne 'Enabled') { [Console]::Error.WriteLine("disabled: $($notifier.Setting)"); exit 3 }
