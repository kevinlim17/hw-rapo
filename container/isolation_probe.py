"""Runs inside the worker (submitted by verify.py): what can a job reach? Prints JSON; every value should be true."""
import json, os, socket, sys, uuid

def cannot_write(d):
    f = os.path.join(d, f".probe-{uuid.uuid4().hex}")
    try:
        open(f, "w").close()
    except OSError:
        return os.path.isdir(d)
    os.unlink(f)
    return False

def cannot_connect(host, port):
    try:
        socket.create_connection((host, port), timeout=3).close()
    except OSError:
        return True
    return False

readonly = sys.argv[1:]
secrets = [".ssh", ".aws", ".netrc", ".git-credentials", ".gitconfig", ".config", ".docker", ".claude", ".claude.json",
           ".ouroboros", ".bash_history", ".zsh_history", ".zshrc", "vitis/.git"]
sockets = ["/var/run/docker.sock", "/run/docker.sock", f"/run/user/{os.getuid()}/docker.sock"]
out = {
    "vitis_read_only": all(cannot_write(d) for d in ("/root/Xilinx", "/root/Xilinx/Vitis/2024.2", "/root/Xilinx/Vivado/2024.2")),
    "sources_read_only": bool(readonly) and all(cannot_write(d) for d in readonly),
    "no_network": all(cannot_connect(*a) for a in (("1.1.1.1", 443), ("8.8.8.8", 53), ("archive.ubuntu.com", 80)))
                  and os.listdir("/sys/class/net") == ["lo"],
    "no_docker_socket": not any(map(os.path.exists, sockets)) and not any("docker.sock" in l for l in open("/proc/mounts")),
    "no_credentials": not any(os.path.lexists("/root/" + s) for s in secrets),
}
print(json.dumps(dict(out, home=sorted(os.listdir("/root")))))
