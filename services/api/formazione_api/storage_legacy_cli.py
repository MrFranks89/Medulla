"""CLI per inventario, backup verificato e migrazione idempotente storage legacy Render -> Supabase."""
from __future__ import annotations

import argparse
import json
import sys

from .storage_legacy_migration import (
    build_legacy_inventory,
    create_verified_backup,
    migrate_legacy_storage,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrazione sicura file legacy Render -> Supabase.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_inv = sub.add_parser("inventory", help="Inventario read-only dei file locali.")
    p_inv.add_argument("--data-dir", required=True)

    p_bkp = sub.add_parser("backup", help="Backup verificato SHA-256 fuori dalla directory dati.")
    p_bkp.add_argument("--data-dir", required=True)
    p_bkp.add_argument("--backup-dir", required=True)

    p_mig = sub.add_parser("migrate", help="Migrazione idempotente verso Supabase Storage.")
    p_mig.add_argument("--data-dir", required=True)
    p_mig.add_argument("--backup-dir", default=None)
    p_mig.add_argument("--apply", action="store_true", help="Esegue il trasferimento (default: dry-run).")

    args = parser.parse_args(argv)
    if args.cmd == "inventory":
        out = build_legacy_inventory(args.data_dir)
    elif args.cmd == "backup":
        out = create_verified_backup(args.data_dir, args.backup_dir)
    else:
        out = migrate_legacy_storage(args.data_dir, backup_dir=args.backup_dir, dry_run=not args.apply)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("status", "PASS") == "PASS" or args.cmd in ("inventory", "backup") else 2


if __name__ == "__main__":
    sys.exit(main())
