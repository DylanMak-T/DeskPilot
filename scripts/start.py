"""Local HTTPS launcher. The signing key never leaves memory."""

import datetime as dt
import ipaddress
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def address():
    if os.getenv("LAN_IP"):
        return os.environ["LAN_IP"]
    interface = subprocess.check_output(
        ["/sbin/route", "-n", "get", "default"], text=True
    )
    name = next(
        x.split(":")[1].strip() for x in interface.splitlines() if "interface:" in x
    )
    for candidate in dict.fromkeys([name, "en0", "en1"]):
        if not candidate.startswith("en"):
            continue
        r = subprocess.run(
            ["/usr/sbin/ipconfig", "getifaddr", candidate],
            capture_output=True,
            check=False,
            text=True,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    sys.exit("未找到局域网，请检查 Wi-Fi。")


def cert(folder, ip):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    key, leaf, root = [folder / f for f in ("server.key", "server.pem", "DeskPilot.cer")]
    now = dt.datetime.now(dt.UTC)
    if key.exists() and leaf.exists() and root.exists():
        active = x509.load_pem_x509_certificate(leaf.read_bytes())
        if (
            active.not_valid_after_utc > now + dt.timedelta(days=1)
            and x509.IPAddress(ip)
            in active.extensions.get_extension_for_class(
                x509.SubjectAlternativeName
            ).value
        ):
            return key, leaf, root
    authority = rsa.generate_private_key(65537, 2048)
    private = rsa.generate_private_key(65537, 2048)

    def cn(name):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])

    issuer = cn("DeskPilot Local " + secrets.token_hex(4))

    def make(subject, pub, ca):
        return (
            x509.CertificateBuilder()
            .serial_number(x509.random_serial_number())
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(pub.public_key())
            .not_valid_before(now - dt.timedelta(minutes=10))
            .not_valid_after(now + dt.timedelta(days=30))
            .add_extension(
                x509.BasicConstraints(ca=ca, path_length=0 if ca else None),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(pub.public_key()), False
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(
                    authority.public_key()
                ),
                False,
            )
            .add_extension(
                x509.KeyUsage(True, False, not ca, False, False, ca, ca, False, False),
                True,
            )
        )

    ca = make(issuer, authority, True).sign(authority, hashes.SHA256())
    san = x509.SubjectAlternativeName(
        [x509.IPAddress(ip), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    )
    server = (
        make(cn(str(ip)), private, False)
        .add_extension(san, False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(authority, hashes.SHA256())
    )
    key.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    key.chmod(0o600)
    leaf.write_bytes(server.public_bytes(serialization.Encoding.PEM))
    root.write_bytes(ca.public_bytes(serialization.Encoding.DER))
    return key, leaf, root


if __name__ == "__main__":
    os.umask(0o077)
    ip = ipaddress.IPv4Address(address())
    if not ip.is_private or ip.is_loopback or ip.is_link_local:
        sys.exit("请选择家庭局域网地址。")
    port = int(os.getenv("PORT", "8443"))
    folder = Path(os.environ.get("REMOTE_DATA", ROOT / "data"))
    from app.storage import exclusive

    lock = exclusive(folder)
    key, leaf, root = cert(folder, ip)
    os.environ["REMOTE_LINK"] = f"https://{ip}:{port}"
    print(
        f"DeskPilot 电脑配对页 https://127.0.0.1:{port}  手机 {os.environ['REMOTE_LINK']}",
        flush=True,
    )
    print(
        "本机证书",
        root,
        "SHA256",
        x509.load_der_x509_certificate(root.read_bytes())
        .fingerprint(hashes.SHA256())
        .hex(),
        flush=True,
    )
    sockets = []
    for host in ("127.0.0.1", str(ip)):
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            sys.exit("端口不可用，检查本机服务或选择其他端口。")
        sockets.append(sock)
    cfg = uvicorn.Config(
        "app.main:create",
        factory=True,
        proxy_headers=False,
        ssl_certfile=str(leaf),
        ssl_keyfile=str(key),
        access_log=False,
    )
    import asyncio

    from app.desktop import show
    from playwright.async_api import Error

    async def serve():
        server = uvicorn.Server(cfg)

        async def window():
            while not server.started:
                await asyncio.sleep(0.2)
            try:
                await show(leaf, str(port))
            except (Error, OSError, RuntimeError):
                if not server.should_exit:
                    print("配对窗口已关闭或无法打开，请检查 Chrome 并重新启动。")

        task = asyncio.create_task(window()) if "--window" in sys.argv else None
        try:
            await server.serve(sockets=sockets)
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(serve())
