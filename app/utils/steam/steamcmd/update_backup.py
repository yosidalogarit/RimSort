"""Keep the installed copy of a mod until its SteamCMD update has landed."""

import json
import os
import shutil
from pathlib import Path

from loguru import logger

from app.utils.generic import handle_remove_read_only
from app.utils.json_utils import atomic_json_dump
from app.utils.symlink import is_junction_or_link

BACKUP_FOLDER_NAME = ".rimsort-update-backup"


class ModUpdateBackup:
    """Moves mods aside for a clean update and puts them back if it fails.

    Backups live next to the local mods folder rather than inside it, where
    RimWorld would load them as duplicates. Staying on the same volume keeps
    every move an atomic rename, so a mod is never half moved.
    """

    def __init__(self, local_mods_folder: str | Path) -> None:
        """:param local_mods_folder: The folder SteamCMD downloads mods into."""
        self.mods_folder = Path(local_mods_folder).resolve()
        self.root = self.mods_folder.parent / BACKUP_FOLDER_NAME
        # Only what this instance moved aside: another download may own the rest
        self._stashed: set[str] = set()

    def stash(self, publishedfileid: str, mod_path: str | Path) -> bool:
        """Move an installed mod aside so SteamCMD can write a clean copy.

        :param publishedfileid: Workshop ID of the mod.
        :param mod_path: Folder the mod is currently installed in.
        :return: True if moved. False leaves the mod to be updated in place.
        """
        source = Path(mod_path)
        download_path = self.mods_folder / publishedfileid
        if (
            not publishedfileid.isdecimal()
            or not source.is_dir()
            or is_junction_or_link(source)
            or source.parent.resolve() != self.mods_folder
            or self._backup_path(publishedfileid).exists()
            or (source.name != publishedfileid and download_path.exists())
        ):
            return False

        manifest = self._manifest_path(publishedfileid)
        try:
            self.root.mkdir(exist_ok=True)
            atomic_json_dump({"folder_name": source.name}, str(manifest))
            os.rename(source, self._backup_path(publishedfileid))
        except OSError as e:
            logger.warning(f"Updating {source} in place, unable to move it aside: {e}")
            manifest.unlink(missing_ok=True)
            self._remove_root_if_empty()
            return False
        self._stashed.add(publishedfileid)
        return True

    def discard(self, publishedfileid: str) -> None:
        """Drop a backup once the updated mod is confirmed to be on disk."""
        if publishedfileid in self._stashed and self._has_landed(publishedfileid):
            self._stashed.remove(publishedfileid)
            self._delete_backup(publishedfileid)

    def restore_all(self) -> tuple[list[str], list[str]]:
        """Put back every mod moved aside here whose update did not complete.

        :return: Workshop IDs that were restored, and those that could not be.
            The latter are retried by the next :meth:`recover`.
        """
        restored: list[str] = []
        failed: list[str] = []
        pending = sorted(self._stashed)
        self._stashed.clear()
        for publishedfileid in pending:
            backup = self._backup_path(publishedfileid)
            download_path = self.mods_folder / publishedfileid
            try:
                if download_path.exists():
                    # Only a partial download can be here: a finished one would
                    # have been discarded, and stash() moved the old copy away.
                    shutil.rmtree(download_path, onerror=handle_remove_read_only)
                os.rename(backup, self._original_path(publishedfileid))
            except OSError as e:
                logger.error(f"Unable to restore {backup}: {e}")
                failed.append(publishedfileid)
                continue
            self._manifest_path(publishedfileid).unlink(missing_ok=True)
            restored.append(publishedfileid)
        self._remove_root_if_empty()
        return restored, failed

    def recover(self) -> list[str]:
        """Resolve backups left behind when RimSort closed during an update.

        SteamCMD may have finished on its own after RimSort went away, so an
        updated mod is kept. SteamCMD only records a new version once it is
        complete, so a partial one is still offered as an update.

        :return: Workshop IDs that were restored.
        """
        self._stashed.update(self._leftovers())
        for publishedfileid in self._leftovers():
            self.discard(publishedfileid)
        return self.restore_all()[0]

    def _backup_path(self, publishedfileid: str) -> Path:
        return self.root / publishedfileid

    def _manifest_path(self, publishedfileid: str) -> Path:
        return self.root / f"{publishedfileid}.json"

    def _original_path(self, publishedfileid: str) -> Path:
        """Folder to restore into, falling back to the SteamCMD folder name."""
        try:
            data = json.loads(
                self._manifest_path(publishedfileid).read_text(encoding="utf-8")
            )
            name = Path(str(data["folder_name"])).name
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.warning(f"No usable backup record for {publishedfileid}: {e}")
            name = ""
        return self.mods_folder / (name or publishedfileid)

    def _leftovers(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(
            entry.name
            for entry in self.root.iterdir()
            if entry.name.isdecimal() and entry.is_dir()
        )

    def _has_landed(self, publishedfileid: str) -> bool:
        download_path = self.mods_folder / publishedfileid
        return download_path.is_dir() and any(download_path.iterdir())

    def _delete_backup(self, publishedfileid: str) -> None:
        backup = self._backup_path(publishedfileid)
        try:
            if backup.exists():
                shutil.rmtree(backup, onerror=handle_remove_read_only)
        except OSError as e:
            logger.warning(f"Unable to delete backup {backup}: {e}")
            return
        self._manifest_path(publishedfileid).unlink(missing_ok=True)
        self._remove_root_if_empty()

    def _remove_root_if_empty(self) -> None:
        try:
            self.root.rmdir()
        except OSError:
            # Missing, or still holding other backups
            pass
