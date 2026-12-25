#!/bin/bash
# (Re)start the one lab process. Stops only the previous lab process and the containers it left.
cd "$(dirname "$0")/.."
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.Name -eq 'python.exe' -and \$_.CommandLine -match '-m cifix\.lab\.serve' } | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force }"
docker ps -aq --filter label=cifix=1 | xargs -r docker rm -f > /dev/null
exec ./.venv/Scripts/python.exe -m cifix.lab.serve "${1:-3}" >> experiments/out/serve.txt 2>&1
