from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.utils.steam.steamcmd.wrapper import SteamcmdInterface


def test_console_log_path() -> None:
    iface = SteamcmdInterface.__new__(SteamcmdInterface)
    iface.steamcmd_install_path = "/steamcmd"
    assert iface.console_log_path == Path("/steamcmd/logs/console_log.txt")


def test_process_environment_is_unchanged_outside_linux(tmp_path: Path) -> None:
    iface = SteamcmdInterface.__new__(SteamcmdInterface)
    iface.system = "Windows"
    iface.steamcmd_prefix = str(tmp_path)

    assert iface._get_process_environment() is None
    assert not (tmp_path / "home").exists()


def test_process_environment_resolves_relative_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    iface = SteamcmdInterface.__new__(SteamcmdInterface)
    iface.system = "Linux"
    iface.steamcmd_prefix = "instance"

    environment = iface._get_process_environment()

    assert environment is not None
    assert environment == {
        "HOME": str(tmp_path / "instance" / "home"),
        "XDG_CONFIG_HOME": str(tmp_path / "instance" / "home" / ".config"),
        "XDG_DATA_HOME": str(tmp_path / "instance" / "home" / ".local" / "share"),
    }
    assert Path(environment["HOME"]).is_absolute()


@patch.object(
    SteamcmdInterface, "_build_download_script", return_value="/tmp/script.txt"
)
def test_download_mods_sets_console_log_path(
    mock_build_script: MagicMock, tmp_path: Path
) -> None:
    iface = SteamcmdInterface.__new__(SteamcmdInterface)
    iface.setup = True
    iface.system = "Linux"
    iface.steamcmd_prefix = str(tmp_path)
    iface.steamcmd = "/steamcmd/steamcmd.sh"
    iface.steamcmd_install_path = "/steamcmd"
    iface.steamcmd_steam_path = "/steam/steam"
    iface.validate_downloads = False

    runner = MagicMock()
    runner._pending_steamcmd_batches = []

    iface.download_mods(["12345"], runner)

    assert runner._steamcmd_console_log_path == str(
        Path("/steamcmd/logs/console_log.txt")
    )
    mock_build_script.assert_called_once_with(["12345"])
    runner.execute.assert_called_once_with(
        "/steamcmd/steamcmd.sh",
        ['+runscript "/tmp/script.txt"'],
        1,
        environment={
            "HOME": str(tmp_path / "home"),
            "XDG_CONFIG_HOME": str(tmp_path / "home" / ".config"),
            "XDG_DATA_HOME": str(tmp_path / "home" / ".local" / "share"),
        },
    )
    assert (tmp_path / "home" / ".config").is_dir()
    assert (tmp_path / "home" / ".local" / "share").is_dir()


class TestEnsureModsLink:
    @pytest.fixture
    def iface(self, tmp_path: Path) -> SteamcmdInterface:
        iface = SteamcmdInterface.__new__(SteamcmdInterface)
        iface.steamcmd_content_path = str(tmp_path / "steam" / "content")
        return iface

    @pytest.fixture
    def mods(self, tmp_path: Path) -> Path:
        mods = tmp_path / "GOG Games" / "RimWorld" / "Mods"
        mods.mkdir(parents=True)
        return mods

    @staticmethod
    def _link(iface: SteamcmdInterface) -> Path:
        return Path(iface.steamcmd_content_path) / "294100"

    def test_creates_missing_link(self, iface: SteamcmdInterface, mods: Path) -> None:
        assert iface.ensure_mods_link(str(mods))
        assert self._link(iface).resolve() == mods.resolve()

    @pytest.mark.parametrize("old_folder_exists", [True, False])
    def test_repoints_stale_link(
        self,
        iface: SteamcmdInterface,
        mods: Path,
        tmp_path: Path,
        old_folder_exists: bool,
    ) -> None:
        old_mods = tmp_path / "Old" / "Mods"
        old_mods.mkdir(parents=True)
        (old_mods / "keep.txt").write_text("mine")
        assert iface.ensure_mods_link(str(old_mods))
        if not old_folder_exists:
            old_mods.rename(tmp_path / "moved")

        assert iface.ensure_mods_link(str(mods))

        assert self._link(iface).resolve() == mods.resolve()
        kept = old_mods if old_folder_exists else tmp_path / "moved"
        assert (kept / "keep.txt").read_text() == "mine"

    def test_correct_link_is_left_alone(
        self, iface: SteamcmdInterface, mods: Path
    ) -> None:
        iface.ensure_mods_link(str(mods))
        with patch.object(SteamcmdInterface, "create_symlink") as create:
            assert iface.ensure_mods_link(str(mods))
        create.assert_not_called()

    def test_folder_with_mods_is_never_replaced(
        self, iface: SteamcmdInterface, mods: Path
    ) -> None:
        (self._link(iface) / "111").mkdir(parents=True)
        assert iface.ensure_mods_link(str(mods))
        assert (self._link(iface) / "111").is_dir()

    def test_workshop_folder_inside_steamcmd_is_respected(
        self, iface: SteamcmdInterface, mods: Path
    ) -> None:
        link = self._link(iface)
        link.mkdir(parents=True)
        assert iface.ensure_mods_link(str(mods), str(link))
        assert list(mods.iterdir()) == []
        assert link.resolve() == link.parent.resolve() / "294100"

    def test_write_check_leaves_nothing_behind(
        self, iface: SteamcmdInterface, mods: Path
    ) -> None:
        assert iface.downloads_write_error() is None  # Not created yet
        iface.ensure_mods_link(str(mods))
        assert iface.downloads_write_error() is None
        assert list(mods.iterdir()) == []

    def test_write_check_reports_denied_folder(
        self, iface: SteamcmdInterface, mods: Path
    ) -> None:
        iface.ensure_mods_link(str(mods))
        with patch.object(Path, "write_bytes", side_effect=PermissionError("denied")):
            assert isinstance(iface.downloads_write_error(), PermissionError)
