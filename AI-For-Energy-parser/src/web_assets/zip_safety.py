from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import zipfile


@dataclass(frozen=True)
class ZipSafetyPolicy:
    max_members: int = 5000
    max_member_bytes: int = 250 * 1024 * 1024
    max_total_uncompressed_bytes: int = 2 * 1024 * 1024 * 1024
    max_compression_ratio: float = 150.0


class SafeZipExtractor:
    def __init__(
        self,
        policy: ZipSafetyPolicy | None = None,
    ):
        self.policy = (
            policy
            or ZipSafetyPolicy()
        )

    @staticmethod
    def _safe_member_path(
        root: Path,
        member_name: str,
    ) -> Path:
        target = (
            root
            / member_name
        ).resolve()

        root_resolved = (
            root.resolve()
        )

        if (
            target != root_resolved
            and root_resolved
            not in target.parents
        ):
            raise RuntimeError(
                "ZIP path traversal rejected"
            )

        return target

    def inspect_and_extract(
        self,
        *,
        zip_path: str | Path,
        output_root: str | Path,
    ) -> dict:
        zip_path = Path(
            zip_path
        )

        output_root = Path(
            output_root
        )

        output_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        extracted = []
        rejected = []

        with zipfile.ZipFile(
            zip_path,
            "r",
        ) as archive:
            infos = (
                archive.infolist()
            )

            if (
                len(
                    infos
                )
                > self.policy.max_members
            ):
                raise RuntimeError(
                    "ZIP member count exceeds safety policy"
                )

            total_uncompressed = sum(
                info.file_size
                for info
                in infos
            )

            if (
                total_uncompressed
                > self.policy.max_total_uncompressed_bytes
            ):
                raise RuntimeError(
                    "ZIP total uncompressed size exceeds safety policy"
                )

            for info in infos:
                if info.is_dir():
                    continue

                if (
                    info.file_size
                    > self.policy.max_member_bytes
                ):
                    rejected.append(
                        {
                            "member":
                            info.filename,

                            "reason":
                            "MEMBER_TOO_LARGE",
                        }
                    )

                    continue

                compressed = max(
                    info.compress_size,
                    1,
                )

                ratio = (
                    info.file_size
                    / compressed
                )

                if (
                    ratio
                    > self.policy.max_compression_ratio
                ):
                    rejected.append(
                        {
                            "member":
                            info.filename,

                            "reason":
                            "SUSPICIOUS_COMPRESSION_RATIO",
                        }
                    )

                    continue

                try:
                    target = (
                        self._safe_member_path(
                            output_root,
                            info.filename,
                        )
                    )
                except Exception:
                    rejected.append(
                        {
                            "member":
                            info.filename,

                            "reason":
                            "PATH_TRAVERSAL",
                        }
                    )

                    continue

                target.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                with archive.open(
                    info,
                    "r",
                ) as source:
                    target.write_bytes(
                        source.read()
                    )

                extracted.append(
                    str(
                        target
                    )
                )

        return {
            "members_discovered":
            len(
                infos
            ),

            "members_extracted":
            len(
                extracted
            ),

            "members_rejected":
            len(
                rejected
            ),

            "extracted":
            extracted,

            "rejected":
            rejected,
        }
