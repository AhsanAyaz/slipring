import pytest

from slipring import cameras, config
from slipring.config import SetupError


@pytest.fixture
def machine(monkeypatch, tmp_path):
    """Pretend devices. add(number, name, index, link) plugs one in."""
    devices, links = tmp_path / "sys", tmp_path / "by-id"
    devices.mkdir(), links.mkdir()
    monkeypatch.setattr(cameras, "DEVICES", devices)
    monkeypatch.setattr(cameras, "LINKS", (links,))

    def add(number, name, index=0, link=None):
        (devices / f"video{number}").mkdir()
        (devices / f"video{number}/name").write_text(name + "\n")
        (devices / f"video{number}/index").write_text(f"{index}\n")
        if link:
            (links / link).symlink_to(f"/dev/video{number}")
            return str(links / link)
        return f"/dev/video{number}"
    return add


@pytest.fixture
def home(tmp_path):
    config.create(tmp_path / "home")
    return tmp_path / "home"


@pytest.fixture
def answer(monkeypatch):
    """Type these answers, as if in a terminal."""
    def typed(*answers):
        rest = iter(answers)
        monkeypatch.setattr(cameras, "_terminal", lambda: True)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(rest))
    return typed


def test_lists_each_real_camera_once_by_its_lasting_name(machine):
    machine(10, "Later: Later")
    machine(43, "Slipring")
    card = machine(0, "Game Capture HD60 S+: Game Capt", link="card-index0")
    machine(1, "Game Capture HD60 S+: Game Capt", index=1, link="card-index1")
    assert cameras.found() == [("Game Capture HD60 S+", card), ("Later", "/dev/video10")]


def test_the_only_camera_is_used_without_asking(machine, home):
    path = machine(0, "Webcam", link="webcam")
    assert cameras.choose("", home) == path
    assert config.load(home).camera == ""  # nothing was chosen, so a replacement works too


def test_a_chosen_camera_is_never_asked_about_again(machine, home):
    machine(0, "A"), machine(2, "B")
    assert cameras.choose("/dev/video2", home) == "/dev/video2"


def test_several_cameras_ask_once_and_remember(machine, home, answer, capsys):
    machine(0, "Capture Card", link="card")
    path = machine(2, "Webcam", link="webcam")
    answer("", "7", "webcam", "2")  # a typing mistake asks again
    assert cameras.choose("", home) == path
    assert "1  Capture Card" in capsys.readouterr().out
    assert config.load(home).camera == path


def test_choosing_again_keeps_the_other_settings(machine, home, answer):
    machine(0, "A"), machine(2, "B")
    text = '# mine\nhold = 0.6\ncamera = "/dev/video0"  # old\nmic = "x"\n'
    (home / "config.toml").write_text(text)
    answer("2")
    cameras.ask(home, current="/dev/video0")
    assert (home / "config.toml").read_text() == text.replace('"/dev/video0"  # old', '"/dev/video2"')


def test_settings_without_a_camera_line_get_one(home):
    (home / "config.toml").write_text("hold = 0.6")
    config.save_camera("/dev/video2", home)
    c = config.load(home)
    assert c.camera == "/dev/video2" and c.hold == 0.6


def test_the_current_camera_is_marked(machine, home, answer, capsys):
    machine(0, "A"), machine(2, "B", link="b")
    answer("2")
    cameras.ask(home, current="/dev/video2")
    assert [line for line in capsys.readouterr().out.splitlines() if "(now)" in line] == ["  2  B  (now)"]


def test_without_a_terminal_it_explains(machine, home, monkeypatch):
    machine(0, "A"), machine(2, "B")
    monkeypatch.setattr(cameras, "_terminal", lambda: False)
    with pytest.raises(SetupError, match="slipring camera"):
        cameras.choose("", home)


@pytest.mark.parametrize("stop", [EOFError, KeyboardInterrupt])
def test_leaving_the_question_changes_nothing(machine, home, answer, monkeypatch, stop):
    machine(0, "A"), machine(2, "B")
    answer()

    def leave(prompt=""):
        raise stop
    monkeypatch.setattr("builtins.input", leave)
    before = (home / "config.toml").read_text()
    with pytest.raises(SetupError, match="No camera chosen"):
        cameras.choose("", home)
    assert (home / "config.toml").read_text() == before


def test_no_camera_at_all_is_explained(machine, home):
    machine(43, "Slipring")
    with pytest.raises(SetupError, match="No camera found"):
        cameras.choose("", home)


def test_name_through_a_link(machine):
    assert cameras.name(machine(7, "Webcam: Webcam", link="w")) == "Webcam" and cameras.name("/dev/video8") is None
