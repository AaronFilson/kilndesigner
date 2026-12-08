#!/bin/bash
# run.sh <processes> <case>...: run the FDS cases scratch/fds/<case>/<case>.fds one after
# another in the kiln-fds container (see the Dockerfile beside this). Called through WSL, so
# the paths are Linux paths and Git Bash rewrites none of them:
#
#   wsl -d Debian --cd <repo> -- bash scripts/modeling/fds-image/run.sh 4 hog-150 hog-900
#
# FDS's own log goes to scratch/fds/<case>/run.log; its last lines are printed as each case
# ends. A case takes from minutes to hours: start this in the background. A case that fails
# doesn't stop the ones after it.
root="$(cd "$(dirname "$0")/../../.." && pwd)"
processes="$1"
shift
for name in "$@"; do
  folder="$root/scratch/fds/$name"
  echo "== $name"
  docker run --rm --shm-size=1g -v "$folder:/case" kiln-fds:6.11.2 \
    mpiexec -n "$processes" fds "$name.fds" > "$folder/run.log" 2>&1
  tail -n 4 "$folder/run.log"
done
