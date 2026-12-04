"""X.509 v3 PKI Certificate Management Service for Internal CA, TLS, and ESP32 Edge Devices."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.admin import AuditLog, ManagedCertificate
from app.repositories.admin_repo import CertificateRepository
from app.schemas.admin import CertificateVerifyResponse


def _build_name(common_name: str, org: str = "DexMimic Robotics Lab (NURE)") -> x509.Name:
    return x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "UA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, org),
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
        ]
    )


def _generate_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class CertificateService:
    def __init__(self, db: AsyncSession, certs_dir: Path | None = None) -> None:
        self.db = db
        self.certs_dir = certs_dir or Path(settings.certificates_dir)
        self.cert_repo = CertificateRepository(db)

    def _ca_key_path(self) -> Path:
        return self.certs_dir / "ca_key.pem"

    async def bootstrap_or_load_ca(
        self, *, actor_id: UUID
    ) -> tuple[ManagedCertificate, x509.Certificate, rsa.RSAPrivateKey]:
        existing_ca = await self.cert_repo.get_active_ca()
        ca_key_path = self._ca_key_path()

        if existing_ca is not None and ca_key_path.is_file():
            ca_cert = x509.load_pem_x509_certificate(existing_ca.pem_certificate.encode("utf-8"))
            ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
            assert isinstance(ca_key, rsa.RSAPrivateKey)
            return existing_ca, ca_cert, ca_key

        self.certs_dir.mkdir(parents=True, exist_ok=True)
        ca_key = _generate_rsa_key()
        subject = _build_name("DexMimic Internal Root CA")
        now = datetime.now(UTC)
        not_after = now + timedelta(days=3650)

        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now)
            .not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .sign(ca_key, hashes.SHA256())
        )

        ca_key_path.write_bytes(
            ca_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        pem_cert = ca_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
        fp_hex = ca_cert.fingerprint(hashes.SHA256()).hex()
        serial_hex = format(ca_cert.serial_number, "x")

        ca_record = ManagedCertificate(
            serial_number=serial_hex,
            common_name="DexMimic Internal Root CA",
            cert_type="ca",
            device_code=None,
            subject_dn=ca_cert.subject.rfc4514_string(),
            issuer_dn=ca_cert.issuer.rfc4514_string(),
            fingerprint_sha256=fp_hex,
            not_before=now,
            not_after=not_after,
            status="active",
            pem_certificate=pem_cert,
            issued_by=actor_id,
        )
        created = await self.cert_repo.add(ca_record)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.ca_bootstrap",
                resource_type="managed_certificate",
                resource_id=str(created.id),
                status="success",
                details=f"serial={serial_hex}, fp={fp_hex[:16]}...",
            )
        )
        await self.db.flush()
        return created, ca_cert, ca_key

    async def issue_certificate(
        self,
        *,
        common_name: str,
        cert_type: str,
        valid_days: int,
        san_dns: list[str],
        device_code: str | None,
        actor_id: UUID,
    ) -> tuple[ManagedCertificate, str]:
        _, ca_cert, ca_key = await self.bootstrap_or_load_ca(actor_id=actor_id)
        leaf_key = _generate_rsa_key()
        now = datetime.now(UTC)
        not_after = now + timedelta(days=valid_days)

        eku = (
            [ExtendedKeyUsageOID.SERVER_AUTH]
            if cert_type == "server_tls"
            else [ExtendedKeyUsageOID.CLIENT_AUTH]
        )
        dns_names = [x509.DNSName(name) for name in (san_dns or [common_name])]

        leaf_cert = (
            x509.CertificateBuilder()
            .subject_name(_build_name(common_name))
            .issuer_name(ca_cert.subject)
            .public_key(leaf_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now)
            .not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=True,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=False,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(x509.ExtendedKeyUsage(eku), critical=False)
            .add_extension(x509.SubjectAlternativeName(dns_names), critical=False)
            .sign(ca_key, hashes.SHA256())
        )

        cert_pem = leaf_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
        key_pem = leaf_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        fp_hex = leaf_cert.fingerprint(hashes.SHA256()).hex()
        serial_hex = format(leaf_cert.serial_number, "x")

        record = ManagedCertificate(
            serial_number=serial_hex,
            common_name=common_name,
            cert_type=cert_type,
            device_code=device_code,
            subject_dn=leaf_cert.subject.rfc4514_string(),
            issuer_dn=leaf_cert.issuer.rfc4514_string(),
            fingerprint_sha256=fp_hex,
            not_before=now,
            not_after=not_after,
            status="active",
            pem_certificate=cert_pem,
            issued_by=actor_id,
        )
        created = await self.cert_repo.add(record)
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.cert_issue",
                resource_type="managed_certificate",
                resource_id=str(created.id),
                status="success",
                details=f"cn={common_name}, type={cert_type}, serial={serial_hex}",
            )
        )
        await self.db.flush()
        return created, key_pem

    async def verify_certificate(self, *, cert_id: UUID) -> CertificateVerifyResponse:
        record = await self.cert_repo.get_by_id(cert_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found."
            )

        ca_record = await self.cert_repo.get_active_ca()
        if ca_record is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Internal Root CA not initialized."
            )

        ca_cert = x509.load_pem_x509_certificate(ca_record.pem_certificate.encode("utf-8"))
        leaf_cert = x509.load_pem_x509_certificate(record.pem_certificate.encode("utf-8"))
        ca_pub = ca_cert.public_key()
        assert isinstance(ca_pub, rsa.RSAPublicKey)

        sig_valid = False
        try:
            assert leaf_cert.signature_hash_algorithm is not None
            ca_pub.verify(
                leaf_cert.signature,
                leaf_cert.tbs_certificate_bytes,
                padding.PKCS1v15(),
                leaf_cert.signature_hash_algorithm,
            )
            sig_valid = True
        except (InvalidSignature, ValueError):
            sig_valid = False

        now = datetime.now(UTC)
        in_window = leaf_cert.not_valid_before_utc <= now <= leaf_cert.not_valid_after_utc
        not_revoked = record.status == "active"

        return CertificateVerifyResponse(
            certificate_id=record.id,
            serial_number=record.serial_number,
            common_name=record.common_name,
            signature_valid=sig_valid,
            within_validity_window=in_window,
            not_revoked=not_revoked,
            overall_valid=(sig_valid and in_window and not_revoked),
            status=record.status,
        )

    async def rotate_certificate(
        self,
        *,
        cert_id: UUID,
        valid_days: int,
        actor_id: UUID,
    ) -> tuple[ManagedCertificate, str]:
        old = await self.cert_repo.get_by_id(cert_id)
        if old is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found."
            )
        if old.cert_type == "ca":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Root CA rotation requires dedicated ceremony; "
                    "rotate leaf certificates instead."
                ),
            )

        new_cert, new_key = await self.issue_certificate(
            common_name=old.common_name,
            cert_type=old.cert_type,
            valid_days=valid_days,
            san_dns=[old.common_name],
            device_code=old.device_code,
            actor_id=actor_id,
        )
        old.status = "rotated"
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.cert_rotate",
                resource_type="managed_certificate",
                resource_id=str(old.id),
                status="success",
                details=f"old_serial={old.serial_number} -> new_serial={new_cert.serial_number}",
            )
        )
        await self.db.flush()
        return new_cert, new_key

    async def revoke_certificate(
        self,
        *,
        cert_id: UUID,
        reason: str,
        actor_id: UUID,
    ) -> ManagedCertificate:
        record = await self.cert_repo.get_by_id(cert_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Certificate not found."
            )
        if record.cert_type == "ca":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot revoke active Internal Root CA via API.",
            )
        record.status = "revoked"
        record.revoked_at = datetime.now(UTC)
        record.revocation_reason = reason
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                action="pki.cert_revoke",
                resource_type="managed_certificate",
                resource_id=str(record.id),
                status="success",
                details=f"serial={record.serial_number}, reason={reason}",
            )
        )
        await self.db.flush()
        await self.db.refresh(record)
        return record

    async def generate_crl_pem(self, *, actor_id: UUID) -> str:
        _, ca_cert, ca_key = await self.bootstrap_or_load_ca(actor_id=actor_id)
        now = datetime.now(UTC)
        builder = (
            x509.CertificateRevocationListBuilder()
            .issuer_name(ca_cert.subject)
            .last_update(now)
            .next_update(now + timedelta(days=7))
        )
        revoked_certs = await self.cert_repo.list_revoked()
        for rc in revoked_certs:
            revoked_entry = (
                x509.RevokedCertificateBuilder()
                .serial_number(int(rc.serial_number, 16))
                .revocation_date(rc.revoked_at or now)
                .build()
            )
            builder = builder.add_revoked_certificate(revoked_entry)

        crl = builder.sign(private_key=ca_key, algorithm=hashes.SHA256())
        return crl.public_bytes(serialization.Encoding.PEM).decode("utf-8")
