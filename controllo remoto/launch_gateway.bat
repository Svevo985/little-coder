@echo off
REM =====================================================================
REM  Little Coder Remote Gateway - Processo Esterno Windows Standalone
REM  Avviato al di fuori del contesto e del ciclo di vita di Antigravity
REM =====================================================================

cd /d "c:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inferenza little coder\controllo remoto"

set "LITTLE_CODER_PERMISSION_MODE=accept-all"
set "LITTLE_CODER_BASH_ALLOW=git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false,nohup,bash,sh,mvn,./mvnw,mvn.cmd,gradle,./gradlew,artemis,docker,pkill,kill,ps,netstat,sleep,wait,cmd,powershell"

set "PYTHONPATH=."

REM Avvio del server Uvicorn su 0.0.0.0:8787 con redirect log continuo
"C:\Program Files\Python312\python.exe" -m uvicorn gateway_main:app --app-dir . --host 0.0.0.0 --port 8787 --workers 1 > "gateway_service.log" 2>&1
