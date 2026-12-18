"""Self-signed TLS certificate, generated offline.

    python src/auth/make_cert.py                    # localhost / 127.0.0.1 only
    python src/auth/make_cert.py 192.168.1.20 plant-pc   # plus the addresses other devices will use
Writes data/tls/cert.pem and data/tls/key.pem (the key is private: data/tls/ is git-ignored).
"""
import datetime
import ipaddress
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

OUT = Path(__file__).parents[2] / "data" / "tls"


def san(name):
    try:
        return x509.IPAddress(ipaddress.ip_address(name))
    except ValueError:
        return x509.DNSName(name)


def make(extra=(), out=OUT, days=825):
    out.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "revlock-rag")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName([san("localhost"), san("127.0.0.1"), *map(san, extra)]), critical=False)
            .sign(key, hashes.SHA256()))
    (out / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (out / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return out / "cert.pem", out / "key.pem"


if __name__ == "__main__":
    print("Yazıldı:", *make(sys.argv[1:]))
