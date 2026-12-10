# NIST's Fire Dynamics Simulator from its official Linux bundle, for the cases that
# scripts/modeling/fds.py writes. The bundle is not kept in the repo: fetch it first, then
# build with the folder it landed in as the context:
#
#   uv.exe run python scripts/modeling/fetch.py \
#     https://github.com/firemodels/fds/releases/download/FDS-6.11.2/FDS-6.11.2_SMV-6.11.3_lnx.sh \
#     fds-6.11.2-lnx.sh
#   wsl -d Debian --cd <repo> -- docker build -t kiln-fds:6.11.2 \
#     -f scripts/modeling/fds-image/Dockerfile scratch/sources
#
# "y" takes the installer's defaults: it unpacks to /root/FDS/FDS6 with Intel's MPI beside it.
FROM debian:stable-slim
RUN apt-get update && apt-get install -y --no-install-recommends bash ca-certificates procps \
    && rm -rf /var/lib/apt/lists/*
COPY fds-6.11.2-lnx.sh /tmp/fds.sh
RUN bash /tmp/fds.sh y && rm /tmp/fds.sh
ENV PATH=/root/FDS/FDS6/bin:/root/FDS/FDS6/bin/intelmpi/bin:$PATH
ENV LD_LIBRARY_PATH=/root/FDS/FDS6/bin/intelmpi/lib:/usr/lib64
ENV FI_PROVIDER_PATH=/root/FDS/FDS6/bin/intelmpi/prov
ENV I_MPI_ROOT=/root/FDS/FDS6/bin/intelmpi
ENV OMP_NUM_THREADS=1
WORKDIR /case
