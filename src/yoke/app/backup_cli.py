"""Trusted local backup operations with explicit scope; no model configuration."""

import argparse
import json
from pathlib import Path

from yoke.storage.backup import create_backup, restore_backup, validate_backup


def backup_from_options(args: argparse.Namespace) -> int:
    if args.command == "backup":
        if args.backup_root is None or not args.backup_root.strip():
            raise ValueError("backup requires an explicit --backup-root directory.")
        if args.restore_dir is not None:
            raise ValueError("--restore-dir applies only to restore.")
        manifest = create_backup(
            Path(args.backup_root),
            Path(args.argument),
            includes=tuple(args.include),
            exclude_secrets=tuple(args.exclude_secret),
            quiesced=args.quiesced,
        )
    else:
        if args.backup_root is not None or args.include or args.exclude_secret or args.quiesced:
            raise ValueError("Backup source/include/quiescence options apply only to backup.")
        if args.command == "restore":
            if args.restore_dir is None or not args.restore_dir.strip():
                raise ValueError("restore requires --restore-dir naming a new directory.")
            manifest = restore_backup(Path(args.argument), Path(args.restore_dir))
        else:
            if args.restore_dir is not None:
                raise ValueError("--restore-dir applies only to restore.")
            manifest = validate_backup(Path(args.argument))
    print(
        json.dumps(
            {
                "operation": args.command,
                "validated": True,
                "file_count": len(manifest["files"]),
                "total_bytes": sum(item["size"] for item in manifest["files"]),
                "manifest": manifest,
            },
            indent=2,
        )
    )
    return 0
