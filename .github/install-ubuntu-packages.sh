#!/usr/bin/env bash
# The hosted runner also has third-party feeds. These jobs need only Ubuntu.
set -euo pipefail
sources=/etc/apt/sources.list.d/ubuntu.sources
if [[ ! -s "$sources" ]]; then
    sources=/etc/apt/sources.list
fi
test -s "$sources"
opts=(-o "Dir::Etc::sourcelist=$sources" -o Dir::Etc::sourceparts=- -o Acquire::Retries=3)
sudo apt-get "${opts[@]}" update
sudo apt-get "${opts[@]}" install -y "$@"
