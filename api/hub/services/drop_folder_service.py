import shutil
from datetime import datetime
from pathlib import Path
from django.conf import settings

from api.hub.security.manifest_validator import ManifestValidator
from api.hub.importers.library_xml_importer import LibraryXmlImporter
from api.hub.importers.accounting_csv_importer import AccountingCsvImporter


def stage_starter_kit_files(drop_dir: Path) -> list[str]:
    """
    Copies pristine starter kit export files and manifests into the working drop folder
    without moving/deleting the original starter kit artifacts.
    """
    starter_drop = settings.BASE_DIR / "IT312_Final_Project_Starter_Kit" / "drop_folder"
    drop_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    if not starter_drop.exists():
        return copied
    for item in starter_drop.iterdir():
        if item.is_file():
            shutil.copy2(item, drop_dir / item.name)
            copied.append(item.name)
    return copied


def run_drop_folder_pipeline(drop_dir: Path | None = None, archive_dir: Path | None = None, logs_dir: Path | None = None) -> dict:
    """
    R1 & R14: Scans drop_dir, verifies HMAC-signed manifests, runs XML/CSV importers,
    writes a timestamped log, and moves successfully processed files to archive_dir.
    """
    drop_dir = Path(drop_dir or (settings.BASE_DIR / "drop_folder"))
    archive_dir = Path(archive_dir or (settings.BASE_DIR / "archive"))
    logs_dir = Path(logs_dir or (settings.BASE_DIR / "logs"))

    drop_dir.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    log_file = logs_dir / f"drop_folder_{datetime.now().strftime('%Y-%m-%d')}.log"
    log_lines = []

    def write_log(msg: str):
        line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
        log_lines.append(line)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    write_log(f"=== Starting Drop Folder Processing: {drop_dir} ===")

    processed_files = []
    rejected_files = []

    data_files = sorted(
        f for f in drop_dir.iterdir()
        if f.is_file() and not f.name.endswith(".manifest.json")
    )

    if not data_files:
        write_log("No dropped export files found to process.")
        write_log("=== Drop Folder Processing Finished ===")
        return {
            "processed_files": processed_files,
            "rejected_files": rejected_files,
            "log_file": str(log_file),
            "logs": log_lines,
        }

    validator = ManifestValidator()

    for data_file in data_files:
        manifest_file = drop_dir / f"{data_file.name}.manifest.json"
        write_log(f"Processing candidate file: {data_file.name}")

        is_valid, manifest_or_error = validator.verify_file(str(data_file), record_if_valid=True)
        if not is_valid:
            write_log(f"SECURITY ALERT - {manifest_or_error}")
            rejected_files.append({"file": data_file.name, "reason": manifest_or_error})
            continue

        manifest = manifest_or_error
        source = manifest.get("source", "").lower()
        write_log(
            f"Manifest verified OK (Nonce: {manifest.get('nonce')[:8]}..., "
            f"Source: {source}, Hash: {manifest.get('sha256')[:10]}...)"
        )

        try:
            if source == "library" or data_file.suffix.lower() == ".xml":
                results = LibraryXmlImporter(str(data_file)).process()
            elif source == "accounting" or data_file.suffix.lower() == ".csv":
                results = AccountingCsvImporter(str(data_file)).process()
            else:
                msg = f"Unknown source '{source}' for file {data_file.name}"
                write_log(f"WARNING: {msg}")
                rejected_files.append({"file": data_file.name, "reason": msg})
                continue

            write_log(
                f"{source.capitalize()} import complete: "
                f"{results['valid_records']} valid, {results['rejected_records']} rejected."
            )

            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            archived_data_name = f"{data_file.stem}_{timestamp_str}{data_file.suffix}"
            archived_manifest_name = f"{data_file.stem}_{timestamp_str}{data_file.suffix}.manifest.json"

            shutil.move(str(data_file), str(archive_dir / archived_data_name))
            if manifest_file.exists():
                shutil.move(str(manifest_file), str(archive_dir / archived_manifest_name))

            write_log(f"Successfully archived to {archived_data_name}")
            processed_files.append({
                "file": data_file.name,
                "archived_as": archived_data_name,
                "source": source,
                "valid_records": results["valid_records"],
                "rejected_records": results["rejected_records"],
            })

        except Exception as e:
            msg = f"EXCEPTION while processing {data_file.name}: {e}"
            write_log(msg)
            rejected_files.append({"file": data_file.name, "reason": str(e)})

    write_log("=== Drop Folder Processing Finished ===")
    return {
        "processed_files": processed_files,
        "rejected_files": rejected_files,
        "log_file": str(log_file),
        "logs": log_lines,
    }
