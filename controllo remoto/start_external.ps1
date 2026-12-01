# Script per l'avvio permanente del Gateway all'esterno di Antigravity
$batPath = "c:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inferenza little coder\controllo remoto\launch_gateway.bat"
$commandLine = "cmd.exe /c `"$batPath`""

$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $commandLine }
if ($res.ReturnValue -eq 0) {
    Write-Output "SUCCESS: Gateway avviato con PID $($res.ProcessId)"
} else {
    Write-Error "ERRORE durante l'avvio: codice $($res.ReturnValue)"
}
