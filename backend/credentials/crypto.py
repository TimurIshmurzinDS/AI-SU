import os

from cryptography.fernet import Fernet
from dotenv import load_dotenv


load_dotenv()


ENCRYPTION_KEY = os.getenv(
    "CREDENTIAL_ENCRYPTION_KEY"
)

if not ENCRYPTION_KEY:
    raise RuntimeError(
        "CREDENTIAL_ENCRYPTION_KEY is not configured"
    )


fernet = Fernet(
    ENCRYPTION_KEY.encode()
)


def encrypt_secret(
    secret: str,
) -> str:
    return (
        fernet
        .encrypt(secret.encode())
        .decode()
    )


def decrypt_secret(
    encrypted_secret: str,
) -> str:
    return (
        fernet
        .decrypt(
            encrypted_secret.encode()
        )
        .decode()
    )


def mask_secret(
    secret: str,
) -> str:
    if len(secret) <= 8:
        return "вЂўвЂўвЂўвЂўвЂўвЂўвЂўвЂў"

    return (
        secret[:4]
        + "вЂўвЂўвЂўвЂўвЂўвЂўвЂўвЂў"
        + secret[-4:]
    )
