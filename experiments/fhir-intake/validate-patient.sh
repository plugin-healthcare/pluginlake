#!/usr/bin/env bash
set -euo pipefail
inputs=$(cd "${1:?supply a directory containing the pinned archives and JAR}" && pwd -P)
here=$(cd "$(dirname "$0")" && pwd -P)
image=eclipse-temurin@sha256:a537de6c822c90df73cdb163e26947a99d80ee0488ce7904bd33ac8ccddcafc0

docker run --rm --pull=never --network=none --read-only --user 65534:65534 \
  --cpus=2 --memory=4g --memory-swap=4g --pids-limit=256 \
  --tmpfs /tmp:rw,noexec,nosuid,size=256m --tmpfs /work:rw,nosuid,noexec,size=1g,mode=1777 \
  -v "$inputs:/inputs:ro" -v "$here/inputs.sha256:/manifest:ro" -v "$here/patient.json:/patient.json:ro" \
  "$image" timeout -k 5s 110s bash -euc '
    cd /inputs
    sha256sum --check /manifest >&2
    cache=/work/.fhir/packages
    mkdir -p "$cache"
    printf "[cache]\nversion = 4\n[packages]\n" > "$cache/packages.ini"
    while read -r digest filename; do
      case "$filename" in
        *.tgz)
          stem=${filename%.tgz}
          key="${stem%-*}#${stem##*-}"
          mkdir "$cache/$key"
          tar -xzf "$filename" -C "$cache/$key" --no-same-owner
          printf "%s = 20261222000000\n" "$key" >> "$cache/packages.ini"
          ;;
      esac
    done < /manifest
    status=0
    java -Xmx2g -Duser.home=/work -jar /inputs/validator_cli.jar /patient.json \
      -version 4.0.1 -tx n/a -output /work/outcome.json >&2 || status=$?
    if test -s /work/outcome.json; then cat /work/outcome.json; else exit 1; fi
    exit "$status"
  '
