# The workstation: Docker at boot

**Status:** Deployed. See the [status legend](../README.md#status-legend).

Also two halves, and the Linux one is already done — it just doesn't look
like it.

**Linux** runs two independent Docker daemons and it matters which one you
are talking to. The system `docker.service` is enabled and comes up at boot,
and containers with a `unless-stopped` restart policy come back with it (the
k3d cluster does). Docker Desktop is a *separate* daemon behind a *separate*
socket, shipped as a **user** service that is disabled by default:

    systemctl --user enable docker-desktop     # start it at logon

The trap is that `docker context ls` decides which daemon the CLI talks to.
With the `desktop-linux` context selected while Desktop is not running, a
plain `docker ps` fails with a socket error that reads like "Docker is not
installed" — while the system daemon is up the whole time, quietly running
your containers. `docker context use default` points the CLI at the system
daemon; containers started under one daemon are invisible to the other.

**Windows** is Docker Desktop's own setting — Settings → General → *Start
Docker Desktop when you sign in*. Deliberately not scripted here: Docker
Desktop manages its own autostart, and a second mechanism fighting it is
worse than the toggle.
