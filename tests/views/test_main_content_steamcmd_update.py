"""Tests for how MainContent prepares SteamCMD downloads and updates."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.views.main_content_panel import MainContent


@pytest.fixture
def ready(
    main_content: tuple[MainContent, list[bool]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> tuple[MainContent, Path]:
    mc, _ = main_content
    steamcmd_exe = tmp_path / "steamcmd.exe"
    steamcmd_exe.write_text("")
    mods = tmp_path / "RimWorld" / "Mods"
    (mods / "111").mkdir(parents=True)
    (mods / "111" / "version").write_text("old")

    mc.steamcmd_wrapper.steamcmd = str(steamcmd_exe)
    mc.steamcmd_wrapper.downloads_write_error.return_value = None  # type: ignore[attr-defined]
    mc.steam_browser = None
    mc.steamcmd_runner = None
    instance = mc.settings.instances[mc.settings.current_instance]
    instance.local_folder = str(mods)
    mc.metadata_controller.mods_metadata = {  # type: ignore[misc]
        str(mods / "111"): MagicMock(published_file_id="111")
    }
    monkeypatch.setattr("app.views.main_content_panel.RunnerPanel", MagicMock())
    return mc, mods


@pytest.mark.parametrize("clean", [True, False])
def test_update_moves_mod_aside_only_when_enabled(
    ready: tuple[MainContent, Path], clean: bool
) -> None:
    mc, mods = ready
    mc.settings.steamcmd_delete_before_update = clean

    mc._do_update_mods_with_steamcmd(["111"])

    mc.steamcmd_wrapper.download_mods.assert_called_once()  # type: ignore[attr-defined]
    assert (mods / "111").exists() is not clean


def test_plain_download_never_moves_mods(ready: tuple[MainContent, Path]) -> None:
    mc, mods = ready
    mc.settings.steamcmd_delete_before_update = True

    mc._do_download_mods_with_steamcmd(["111"])

    assert (mods / "111" / "version").read_text() == "old"


def test_refused_update_leaves_mod_installed(
    ready: tuple[MainContent, Path],
) -> None:
    mc, mods = ready
    mc.settings.steamcmd_delete_before_update = True
    mc.steamcmd_wrapper.ensure_mods_link.return_value = False  # type: ignore[attr-defined]

    mc._do_update_mods_with_steamcmd(["111"])

    mc.steamcmd_wrapper.download_mods.assert_not_called()  # type: ignore[attr-defined]
    assert (mods / "111" / "version").read_text() == "old"


def test_unwritable_mods_folder_stops_before_moving_mods(
    ready: tuple[MainContent, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    mc, mods = ready
    warning = MagicMock()
    monkeypatch.setattr("app.views.main_content_panel.dialogue.show_warning", warning)
    mc.settings.steamcmd_delete_before_update = True
    mc.steamcmd_wrapper.downloads_write_error.return_value = PermissionError("denied")  # type: ignore[attr-defined]

    mc._do_update_mods_with_steamcmd(["111"])

    mc.steamcmd_wrapper.download_mods.assert_not_called()  # type: ignore[attr-defined]
    assert (mods / "111" / "version").read_text() == "old"
    assert warning.call_args.kwargs["details"] == "denied"


@pytest.mark.parametrize("accepted", [True, False])
def test_missing_steamcmd_offers_setup_then_continues(
    ready: tuple[MainContent, Path], tmp_path: Path, accepted: bool
) -> None:
    mc, _ = ready
    wrapper = mc.steamcmd_wrapper
    wrapper.steamcmd = str(tmp_path / "later.exe")
    wrapper.setup = False

    def set_up() -> None:
        if accepted:
            Path(wrapper.steamcmd).write_text("")
            wrapper.setup = True

    wrapper.on_steamcmd_not_found.side_effect = set_up  # type: ignore[attr-defined]

    mc._do_download_mods_with_steamcmd(["111"])

    assert wrapper.download_mods.called is accepted  # type: ignore[attr-defined]


def test_interrupted_update_is_recovered(ready: tuple[MainContent, Path]) -> None:
    mc, mods = ready
    mc._stash_mods_for_update(["111"])
    assert not (mods / "111").exists()

    mc.recover_interrupted_updates()

    assert (mods / "111" / "version").read_text() == "old"
