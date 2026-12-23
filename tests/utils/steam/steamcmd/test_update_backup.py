"""Tests for keeping installed mods safe during clean SteamCMD updates."""

import os
from pathlib import Path

import pytest

from app.utils.steam.steamcmd.update_backup import ModUpdateBackup


@pytest.fixture
def mods(tmp_path: Path) -> Path:
    folder = tmp_path / "RimWorld" / "Mods"
    folder.mkdir(parents=True)
    return folder


def _install(mods: Path, folder: str, content: str = "old") -> Path:
    mod = mods / folder
    (mod / "About").mkdir(parents=True)
    (mod / "About" / "About.xml").write_text(content)
    return mod


def _version(mod: Path) -> str:
    return (mod / "About" / "About.xml").read_text()


def test_failed_update_restores_installed_mod(mods: Path) -> None:
    mod = _install(mods, "111")
    backup = ModUpdateBackup(mods)

    assert backup.stash("111", mod)
    assert not mod.exists()

    assert backup.restore_all() == (["111"], [])
    assert _version(mod) == "old"
    assert not backup.root.exists()


def test_successful_update_drops_backup(mods: Path) -> None:
    mod = _install(mods, "111")
    backup = ModUpdateBackup(mods)
    backup.stash("111", mod)
    _install(mods, "111", "new")

    backup.discard("111")

    assert backup.restore_all() == ([], [])
    assert _version(mod) == "new"
    assert not backup.root.exists()


def test_reported_success_without_files_still_restores(mods: Path) -> None:
    mod = _install(mods, "111")
    backup = ModUpdateBackup(mods)
    backup.stash("111", mod)

    backup.discard("111")
    backup.restore_all()

    assert _version(mod) == "old"


def test_partial_download_is_replaced_and_renamed_folder_kept(mods: Path) -> None:
    mod = _install(mods, "Harmony")
    backup = ModUpdateBackup(mods)
    backup.stash("111", mod)
    _install(mods, "111", "partial")

    backup.restore_all()

    assert _version(mod) == "old"
    assert not (mods / "111").exists()


def test_backup_is_outside_mods_folder(mods: Path) -> None:
    backup = ModUpdateBackup(mods)
    backup.stash("111", _install(mods, "111"))

    assert list(mods.iterdir()) == []


def test_locked_mod_is_updated_in_place(
    mods: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _install(mods, "111")
    backup = ModUpdateBackup(mods)

    def locked(src: object, dst: object) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr("app.utils.steam.steamcmd.update_backup.os.rename", locked)

    assert not backup.stash("111", mod)
    assert _version(mod) == "old"
    assert not backup.root.exists()


def test_stash_refuses_unrelated_paths(mods: Path, tmp_path: Path) -> None:
    backup = ModUpdateBackup(mods)
    workshop_copy = _install(tmp_path / "content", "111")
    numbered = _install(mods, "222")
    renamed = _install(mods, "Renamed")

    assert not backup.stash("111", workshop_copy)
    assert not backup.stash("../111", numbered)
    assert not backup.stash("222", renamed)
    assert not backup.stash("333", mods / "missing")
    assert workshop_copy.is_dir()
    assert renamed.is_dir()


@pytest.mark.skipif(os.name == "nt", reason="symlinks need extra rights on Windows")
def test_stash_leaves_linked_mods_alone(mods: Path, tmp_path: Path) -> None:
    source = _install(tmp_path / "dev", "111")
    (mods / "111").symlink_to(source, target_is_directory=True)

    assert not ModUpdateBackup(mods).stash("111", mods / "111")
    assert (mods / "111").is_symlink()


def test_other_download_does_not_touch_active_backups(mods: Path) -> None:
    active = ModUpdateBackup(mods)
    active.stash("111", _install(mods, "111"))

    finished = ModUpdateBackup(mods)
    finished.discard("111")
    assert finished.restore_all() == ([], [])

    assert not (mods / "111").exists()
    assert active.restore_all() == (["111"], [])


def test_recover_restores_after_crash_and_keeps_landed_updates(mods: Path) -> None:
    crashed = ModUpdateBackup(mods)
    crashed.stash("111", _install(mods, "Harmony"))
    crashed.stash("222", _install(mods, "222"))
    _install(mods, "222", "new")

    assert ModUpdateBackup(mods).recover() == ["111"]

    assert _version(mods / "Harmony") == "old"
    assert _version(mods / "222") == "new"
    assert not crashed.root.exists()


def test_recover_without_record_uses_steamcmd_folder_name(mods: Path) -> None:
    crashed = ModUpdateBackup(mods)
    crashed.stash("111", _install(mods, "Harmony"))
    (crashed.root / "111.json").write_text("not json")

    assert ModUpdateBackup(mods).recover() == ["111"]
    assert _version(mods / "111") == "old"
